"""Checking a copy whose text was done again: what the user says of its words, and what the copy gets of it."""

import json
import shutil
import unittest
from unittest import mock

import pymupdf

from app import db
from app.services import pdf
from app.services.ocr import doubts, fixes, gain, layer, vote
from app.services.ocr.fixes import Fix
from tests import files
from tests.test_rescan import QueueCase, line, text_of

ROWS = ["O ator entrou em cena com a más-", "cara nova e toda plateia aplaudiu"]


def rows():
    return vote.settle([line(text, 100 + 30 * n) for n, text in enumerate(ROWS)]).rows


def boxes(page, *words):
    return [list(w.box) for r in page for w in r.words if w.text in words]


class FixesTest(unittest.TestCase):
    def said(self, *said, sha256="a", page=None):
        """The page after somebody said something of the words of a place, each time in the page as it was left."""
        page, lost = page or rows(), []
        for n, (words, text, note) in enumerate(said):
            fix = Fix(n, 1, boxes(page, *words), " ".join(words), 0, text, note, "a")
            lost += fixes.over(page, [fix], sha256)
        return page, lost

    def written(self, *said):
        return text_of(vote.Page(self.said(*said)[0]))

    def test_a_word(self):
        self.assertEqual(self.written((["ator"], "autor", 0)), "O autor entrou em cena com a más-\ncara nova e toda plateia aplaudiu")

    def test_the_number_of_a_note(self):
        self.assertIn("em cena^12 com", self.written((["cena"], "cena", 12)))

    def test_what_is_no_text_goes_and_an_empty_line_with_it(self):
        self.assertEqual(self.written((["O"], "", 0)).splitlines()[0], "ator entrou em cena com a más-")
        self.assertEqual(len(self.written((ROWS[0].split(), "", 0)).splitlines()), 1)

    def test_many_words_become_one_and_one_becomes_many(self):
        self.assertIn("O ator reentrou cena", self.written((["entrou", "em"], "reentrou", 0)))
        self.assertIn("O ator bem entrou em", self.written((["ator"], "ator bem", 0)))

    def test_one_that_goes_on_in_the_next_line(self):
        page = rows()
        both = [(r, w) for r in page for w in r.words if w.text in ("más-", "cara")]
        self.assertEqual(fixes.said(both), "máscara")
        self.assertEqual(self.written((["más-", "cara"], "mascote", 0)), "O ator entrou em cena com a mas-\ncote nova e toda plateia aplaudiu")

    def test_many_words_in_two_lines(self):
        self.assertEqual(self.written((["com", "a", "más-", "cara", "nova"], "sem o figurino novo", 0)), "O ator entrou em cena sem o\nfigurino novo e toda plateia aplaudiu")

    def test_one_thing_after_the_other(self):
        self.assertIn("O ator sai de cena com", self.written((["entrou", "em"], "sai de", 0), (["cena"], "cena", 0)))
        self.assertIn("O ator reentrou cena", self.written((["entrou", "em"], "reeentrou", 0), (["reeentrou"], "reentrou", 0)))

    def test_what_has_no_place_any_more(self):
        fix = Fix(7, 1, [[900, 900, 950, 920]], "ator", 0, "autor", 0, "a")
        self.assertEqual(fixes.over(rows(), [fix], "a"), [7])
        # In another file the word has to be the same.
        other = Fix(8, 1, boxes(rows(), "ator"), "rei", 0, "rainha", 0, "a")
        self.assertEqual((fixes.over(rows(), [other], "a"), fixes.over(rows(), [other], "b")), ([], [8]))

    def test_a_page_is_kept_as_it_was(self):
        folder = db.DATA_DIR / "palavras"
        folder.mkdir()
        self.addCleanup(shutil.rmtree, folder)
        page = rows()
        page[0].words[1].note, page[0].words[1].after = 3, ","
        fixes.keep_rows(folder, 1, page, 0.5)
        again = fixes.rows_of(folder, 1)
        self.assertEqual((text_of(vote.Page(again)), again[0].words[1].box[0]), (text_of(vote.Page(page)), page[0].words[1].box[0] / 2))
        with self.assertRaises(ValueError):
            fixes.rows_of(folder, 2)


class CalledTest(unittest.TestCase):
    def test_a_number_taken_for_a_sign(self):
        for ours, theirs, note in (
            ("palco.'", "palco.4", ("palco.", 4)),
            ("palco”*", 'palco".14', ("palco”.", 14)),
            ("palco,”", "pal- co,33", ("palco,", 33)),
            ("palco).º", "palco).42", ("palco).", 42)),
            ("bastidores”,", 'bastidores"i6,', ("bastidores”,", 6)),  # nor when it read another word
            ("Bilheteria”?", "Bilheterla . » 23", ("Bilheteria”?", 23)),  # what came before the number is not to be trusted
            ("XVIII,", "secTxv111,", None),
            ("palco", "palca", None),
            ("1902.", "1902.3", None),
            ("palco", "palco0", None),
        ):
            self.assertEqual(doubts._called({"text": ours, "model": "", "windows": theirs}), note, theirs)


class GainTest(unittest.TestCase):
    def test_a_note_that_is_called_nowhere(self):
        subjects = "cenário figurino ponto camarim bilheteiro maestro cortina aplauso cartaz".split()
        pages = []
        for p in range(8):
            text = [f"O {subjects[(p * 5 + n) % 9]} do ato {p * 20 + n} foi longo e o {subjects[(p + n * 2) % 9]} saiu de cena mais tarde." for n in range(20)]
            text[12] += "" if p == 4 else f"^{2 * p + 1}^"
            text[15] += f"^{2 * p + 2}^"
            pages.append((text, [f"{2 * p + n} PRADO, Ana. Livro {n} do palco {p}. Rio: Editora, 19{n}{p}, p. {p + 1}." for n in (1, 2)]))
        file = db.DATA_DIR / "notas.pdf"
        file.write_bytes(files.footnoted_pdf(pages))
        self.addCleanup(file.unlink)
        report = db.DATA_DIR / "relatorio.json"
        self.addCleanup(report.unlink, missing_ok=True)
        words = pdf.read_one_page(file, 2)
        note = next(w for w in words.words if words.text[w.start:w.end] == "PRADO,")
        text = next(w for w in words.words if words.text[w.start:w.end] == "foi")
        report.write_text(json.dumps({"2": {"doubts": [{"boxes": [list(w[2:6])]} for w in (note, text)]}}), "utf-8")
        found = gain.of_copy(file, {}, report)
        self.assertEqual((found["notes"], found["called"], found["citations"]), (16, 15, 16))
        self.assertEqual(found["missing"], [{"number": 9, "page": 5, "first": 5, "last": 5}])
        self.assertEqual([d["cited"] for d in json.loads(report.read_text("utf-8"))["2"]["doubts"]], [True, False])
        self.assertEqual(gain.count(file, {})["citations"], 16)


class CheckTest(QueueCase):
    """In each page Tesseract is not sure of `noite`, which it reads as `norte`, and Windows reads `noite`; of `Editora` nobody is sure."""

    def setUp(self):
        super().setUp()
        self.wrong = {"noite": {"text": "norte", "sure": 50}, "Editora,": {"text": "Editara,", "sure": 50}}
        self.ask()
        self.assertEqual(self.ended()["state"], "ready")

    def check(self, **more) -> dict:
        return self.call("GET", f"/api/works/{self.id}/ocr/check", **more)

    def say(self, d: dict, text: str, note: int | None = None, status: int = 200) -> dict:
        return self.call("POST", f"/api/works/{self.id}/ocr/fixes", {"page": d["page_num"], "boxes": d["boxes"], "text": text, "note": note}, status=status)

    def copy(self, num: int) -> str:
        with pymupdf.open(stream=self.get_file(f"/api/works/{self.id}/ocr/copy"), filetype="pdf") as doc:
            return doc[num - 1].get_text()

    def test_the_number_of_the_note_stays_unless_it_is_said(self):
        first = self.check()["doubts"][0]
        self.assertEqual([(f["text"], f["note"]) for f in self.say(first, "noite", 7)["fixes"]], [("noite", 7)])
        self.assertEqual([(f["text"], f["note"]) for f in self.say(first, "noites")["fixes"]], [("noites", 7)])
        self.assertEqual([(f["text"], f["note"]) for f in self.say(first, "noites", 0)["fixes"]], [("noites", 0)])

    def test_from_a_doubt_to_the_copy(self):
        seen = self.check()
        first = seen["doubts"][0]
        self.assertEqual((first["page_num"], first["text"], first["options"], first["windows"], first["group"], first["fix"]), (1, "norte", ["noite"], "noite", "against", None))
        self.assertEqual({(d["group"], d["page_num"]) for d in seen["doubts"] if d["page_num"] > 10}, {("cited", 11), ("cited", 12)})
        self.assertEqual({d["options"][0] for d in seen["doubts"] if d["page_num"] > 10}, {"Editora,"})
        self.assertEqual((seen["behind"], seen["fixes"], len(seen["pages"])), (0, [], 12))

        before = self.copy(2)
        answer = self.say(first, "noite")
        self.assertEqual((answer["behind"], [(f["was"], f["text"], f["kept"]) for f in answer["fixes"]]), (1, [("norte", "noite", False)]))
        self.assertEqual(self.check()["doubts"][0]["fix"], answer["fix"])
        page = self.call("GET", f"/api/works/{self.id}/ocr/pages/1")
        self.assertEqual([(w["text"], w["fix"] == answer["fix"], w["doubt"]) for w in page["words"]][4], ("noite", True, True))
        self.assertEqual(self.call("GET", "/api/ocr")["works"][str(self.id)]["fixes"], 1)

        # The copy gets it when it is asked for, and only that page changes.
        self.assertEqual((self.copy(1).count("noite"), self.copy(1).count("norte"), self.copy(2)), (1, 27, before))
        self.assertEqual(self.check()["behind"], 0)
        self.assertEqual(layer.differences(self.file, self.folder() / "copia.pdf", list(range(1, 13))), "")
        self.assertEqual(self.file.read_bytes(), self.content)

        # Saying something else of the same place takes its place, and taking it back leaves the page as it was.
        again = self.say(first, "tarde", 7)
        self.assertEqual((again["fix"], len(again["fixes"])), (answer["fix"], 1))
        self.assertIn("tarde7", self.copy(1).replace("\n", ""))
        self.assertEqual(self.call("DELETE", f"/api/works/{self.id}/ocr/fixes/{again['fix']}")["fixes"], [])
        self.assertEqual(self.check()["behind"], 1)
        self.assertEqual((self.copy(1).count("noite"), self.copy(1).count("norte")), (0, 28))
        self.call("DELETE", f"/api/works/{self.id}/ocr/fixes/{again['fix']}", status=400)

    def test_what_is_right_changes_nothing_and_what_cannot_be_is_refused(self):
        first, second, *_ = self.check()["doubts"]
        answer = self.say(first, first["text"])
        self.assertEqual((answer["behind"], answer["fixes"][0]["kept"]), (0, True))
        self.assertIn("ж", self.say(second, "ж", status=400)["detail"])
        self.say({"page_num": 1, "boxes": [[0, 0, 1, 1]]}, "x", status=400)
        self.say({"page_num": 99, "boxes": [[0, 0, 1, 1]]}, "x", status=400)

    def test_a_copy_made_again_has_what_was_said(self):
        first, second, *_ = self.check()["doubts"]
        self.say(first, "tarde")
        self.say(second, "norte")
        self.ask(with_model=True)  # the model and Windows agree, and `norte` goes, but where the user said that it was right
        self.assertEqual(self.ended()["state"], "ready")
        words = self.copy(1).split()
        self.assertEqual((words.count("tarde"), words.count("norte"), words.count("noite")), (1, 1, 26))
        seen = self.check()
        self.assertEqual((seen["behind"], [f["lost"] for f in seen["fixes"]], [d for d in seen["doubts"] if d["page_num"] == 1]), (0, [False, False], []))

    def test_the_highlights(self):
        with db.db_session() as conn:
            page = pdf.read_one_page(self.folder() / "copia.pdf", 3)
            w = [w for w in page.words if page.text[w.start:w.end] == "norte"][0]
            position = json.dumps({"pageIndex": 2, "rects": [[w.x0, page.height - w.y1, w.x1 + 40, page.height - w.y0]]})
            conn.execute("UPDATE highlights SET position_json = ?, page_num = 3, text = 'da noiiite nao' WHERE zotero_key = 'NOTE0001'", (position,))
        near = [d for d in self.check()["doubts"] if d["group"] == "mark"]
        self.assertEqual([(d["page_num"], d["text"]) for d in near], [(3, "norte")])
        self.say(near[0], "noite")
        answer = self.call("GET", f"/api/works/{self.id}/ocr/marks")
        mark = answer["changed"][0]
        self.assertEqual((answer["same"], mark["page_num"], mark["places"][0]["page_num"]), (0, 3, 3))
        self.assertTrue("".join(t for t, _ in mark["now"]).startswith("noite"), mark)
        with db.db_session() as conn:
            conn.execute("UPDATE highlights SET text = ? WHERE zotero_key = 'NOTE0001'", (" ".join(t for t, _ in mark["now"]),))
        self.assertEqual(self.call("GET", f"/api/works/{self.id}/ocr/marks"), {"changed": [], "same": 1})

    def test_a_page_that_came_out_different_is_not_written(self):
        self.say(self.check()["doubts"][0], "noite")
        copy = (self.folder() / "copia.pdf").read_bytes()
        with mock.patch.object(layer, "differences", return_value="O sumário mudou."):
            self.assertIn("O sumário mudou", self.call("POST", f"/api/works/{self.id}/ocr/write", status=400)["detail"])
        self.assertEqual(((self.folder() / "copia.pdf").read_bytes(), sorted(p.name for p in self.folder().glob("*.pdf"))), (copy, ["copia.pdf"]))
        self.assertEqual(self.call("POST", f"/api/works/{self.id}/ocr/write"), {"behind": 0})

    def test_without_a_copy_or_with_another_file(self):
        with db.db_session() as conn:
            conn.execute("UPDATE documents SET sha256 = 'outro' WHERE work_id = ?", (self.id,))
        self.assertIn("refaça-a", self.check(status=400)["detail"])
        self.say(dict(page_num=1, boxes=[[0, 0, 1, 1]]), "x", status=400)
        self.call("DELETE", f"/api/works/{self.id}/ocr")
        self.check(status=400)
        with db.db_session() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM ocr_fixes").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
