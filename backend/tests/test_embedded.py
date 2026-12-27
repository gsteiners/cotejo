"""The highlights that another program kept inside a PDF, which Zotero does not know of until it opens the file."""

import json
import os
from unittest import mock

import pymupdf

from app import db
from app.services import embedded, reviewing
from tests import files
from tests.test_reviewing import ReviewCase
from tests.test_zotero import LINKED

BLUE = (0, 0, 1)


def marked(*marks, pages=(("The actors came to", "the stage at night", "and nobody spoke"), ("The curtain fell", "before the last line")), rotation=0) -> bytes:
    """A PDF with highlights in it: the page, the kind, the words, and what else is said of each."""
    doc = pymupdf.open(stream=files.pdf_pages(pages), filetype="pdf")
    for num, kind, words, more in marks:
        page = doc[num - 1]
        quads = [q for w in words for q in page.search_for(w, quads=True)]
        annot = getattr(page, f"add_{kind}_annot")(quads)
        annot.set_colors(stroke=more.get("color", BLUE))
        annot.set_info(content=more.get("comment", ""))
        annot.set_flags(more.get("flags", 4))
        annot.update()
    for page in doc:
        page.set_rotation(rotation)
    return doc.tobytes()


TWO = marked((1, "highlight", ["actors came to", "the stage"], {}), (2, "underline", ["last line"], {"comment": "a cena final"}))


class EmbeddedCase(ReviewCase):
    def setUp(self):
        super().setUp()
        embedded._failed.clear()
        apart = mock.patch.object(embedded, "_read_apart", embedded.read)
        apart.start()
        self.addCleanup(apart.stop)
        with db.db_session() as conn:
            conn.execute("DELETE FROM embedded_marks")

    def put(self, content: bytes) -> None:
        file = LINKED / "pecas.pdf"
        file.write_bytes(content)
        self.day = getattr(self, "day", 10**18) + 10**9
        os.utime(file, ns=(self.day, self.day))  # another date, however fast the test is

    def look(self) -> None:
        embedded._work()

    def inside(self):
        return [h for h in self.call("GET", f"/api/works/{self.id}/highlights")["items"] if h["embedded"]]


class TestReading(EmbeddedCase):
    def read(self, *marks, **how):
        self.put(marked(*marks, **how))
        return embedded.read(LINKED / "pecas.pdf")

    def test_the_words_the_colour_and_the_comment(self):
        one, two = self.read((2, "underline", ["last line"], {"comment": " a cena final "}), (1, "highlight", ["actors came to", "the stage"], {}))
        self.assertEqual((one["kind"], one["text"], one["color"], one["comment"], one["page_num"]), ("highlight", "actors came to the stage", "#0000ff", "", 1))
        self.assertEqual((two["kind"], two["text"], two["comment"], two["page_num"]), ("underline", "last line", "a cena final", 2))
        self.assertEqual(len(json.loads(one["position_json"])["rects"]), 2)

    def test_words_apart_do_not_bring_what_is_between_them(self):
        self.assertEqual(self.read((1, "highlight", ["actors", "nobody"], {}))[0]["text"], "actors nobody")

    def test_a_page_that_is_turned(self):
        for rotation in (90, 180, 270):
            self.assertEqual(self.read((1, "highlight", ["the stage"], {}), rotation=rotation)[0]["text"], "the stage", rotation)

    def test_what_only_repeats_the_passage_is_no_comment(self):
        self.assertEqual(self.read((1, "highlight", ["the stage"], {"comment": "the  stage"}))[0]["comment"], "")

    def test_what_is_no_highlight_or_is_hidden_is_left_out(self):
        self.assertEqual(self.read((1, "strikeout", ["nobody"], {}), (1, "highlight", ["the stage"], {"flags": pymupdf.PDF_ANNOT_IS_HIDDEN})), [])

    def test_two_that_are_the_same_are_one(self):
        self.assertEqual(len(self.read((1, "highlight", ["the stage"], {}), (1, "highlight", ["the stage"], {}))), 1)


class TestInTheLibrary(EmbeddedCase):
    def test_they_are_shown_and_counted_without_zotero_knowing_of_them(self):
        self.since()
        self.assertEqual(self.left()["inside"], 0)
        self.put(TWO)
        self.look()
        self.assertEqual(self.left(), {"todo": 5, "inside": 2})
        self.assertEqual([h["text"] for h in self.inside()], ["actors came to the stage", "last line"])
        self.assertTrue(all(embedded.is_ours(h["zotero_key"]) and len(h["zotero_key"]) == 8 for h in self.inside()))
        self.call("PATCH", f"/api/highlights/{self.inside()[0]['id']}", {"comment": "sim"}, status=400)
        self.assertEqual(self.queue()["waiting"], 0, "nothing goes to Zotero")

    def test_a_second_look_and_a_second_synchronisation_change_nothing(self):
        self.put(TWO)
        self.look()
        self.sync()  # the file is another one
        before = self.inside()
        self.look()
        self.assertEqual(self.sync()["updated"], [])
        self.assertEqual(self.inside(), before)
        with mock.patch.object(embedded, "read") as read:
            self.look()
        read.assert_not_called()

    def test_they_follow_the_file(self):
        self.put(TWO)
        self.look()
        kept = self.inside()[1]
        self.put(marked((2, "underline", ["last line"], {"comment": "a cena final", "color": (1, 0, 0)}), (1, "highlight", ["nobody"], {})))
        self.look()
        nobody, line = self.inside()
        self.assertEqual((nobody["text"], line["id"], line["color"]), ("nobody", kept["id"], "#ff0000"))
        self.put(files.pdf_pages([["The curtain fell"]]))
        self.look()
        self.assertEqual(self.inside(), [])

    def test_what_zotero_has_in_the_same_place_is_not_repeated(self):
        self.put(TWO)
        first = json.loads(embedded.read(LINKED / "pecas.pdf")[0]["position_json"])
        first["rects"] = [[round(v + 0.4, 2) for v in r] for r in first["rects"]]
        self.z.highlight(self.file, "INSIDE01", "actors came to the stage", 0, embedded=1, position=first)
        self.sync()
        self.look()
        self.assertEqual([h["zotero_key"] for h in self.inside() if not embedded.is_ours(h["zotero_key"])], ["INSIDE01"])
        self.assertEqual(len(self.inside()), 2)
        self.assertEqual(self.sync()["updated"], [])

    def test_once_imported_in_zotero_they_are_old_and_still_to_go_over(self):
        self.since()
        self.put(TWO)
        self.look()
        places = [json.loads(m["position_json"]) for m in embedded.read(LINKED / "pecas.pdf")]
        for n, where in enumerate(places, 1):
            new = self.z.highlight(self.file, f"IMPORT0{n}", f"outra leitura {n}", where["pageIndex"], position={**where, "rects": [[v + 0.3 for v in r] for r in where["rects"]]})
            self.z.write("UPDATE items SET dateAdded = '2026-12-30 10:00:00' WHERE itemID = ?", new)
        self.sync()
        self.assertEqual(self.inside(), [], "also before the file is read again")
        self.assertEqual([self.standing()[f"IMPORT0{n}"] for n in (1, 2)], ["todo", "todo"])
        self.assertEqual(self.left(), {"todo": 7, "inside": 0})

    def test_a_file_that_cannot_be_read_keeps_what_was_known_of_it(self):
        self.put(TWO)
        self.look()
        self.put(b"%PDF-1.4")
        with self.assertLogs(embedded.log, "WARNING"):
            self.look()
        self.look()  # it is not tried for ever
        self.assertEqual(len(self.inside()), 2)

    def test_the_work_goes_with_all_that_was_read(self):
        self.put(TWO)
        self.look()
        self.call("DELETE", f"/api/works/{self.id}")
        with db.db_session() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM embedded_marks WHERE marks_json != '[]'").fetchone()[0], 0)


class TestTakenOut(EmbeddedCase):
    """Files that Zotero had already imported when we saw them for the first time."""

    def made(self, *ages):
        """Highlights made these seconds before the file was written."""
        self.since()
        written = int((LINKED / "pecas.pdf").stat().st_mtime)
        for n, age in enumerate(ages):
            new = self.z.highlight(self.file, f"T{n:07}", f"fala {n}", n)
            self.z.write("UPDATE items SET dateAdded = datetime(?, 'unixepoch') WHERE itemID = ?", written - age, new)
        with mock.patch.object(reviewing, "limit", lambda conn: "2000-01-01 00:00:00"):  # all of them would be new
            self.sync()
            return [self.standing()[f"T{n:07}"] for n in range(len(ages))]

    def test_those_made_as_the_file_was_written_are_old(self):
        self.assertEqual(self.made(0, 1, 2), ["todo"] * 3)

    def test_those_made_by_hand_are_new(self):
        self.assertEqual(self.made(20, 45, 90, 3600, -2, -300), ["new"] * 6)

    def test_many_take_longer(self):
        ages = [n / 50 for n in range(1000)]
        self.assertEqual(embedded._made_at_once(ages), 1000)
        self.assertEqual(embedded._made_at_once([*ages, 300]), 1000, "one made by hand before them")
        self.assertEqual(embedded._made_at_once([10 + n for n in range(50)]), 0)


class TestApart(ReviewCase):
    def test_in_another_process(self):
        (LINKED / "pecas.pdf").write_bytes(TWO)
        self.addCleanup(embedded._close_pool)
        self.assertEqual(len(embedded._read_apart(LINKED / "pecas.pdf")), 2)
