"""Doing again only some pages of a scanned PDF, and others later."""

import json
import unittest
from unittest import mock

import pymupdf

from app import db
from app.services import pages
from app.services.ocr import doubts, layer, queue, tesseract
from tests.test_exchange import ExchangeCase, digest
from tests.test_rescan import QueueCase, Windows
from tests.test_text_quality import TEXTS, spoil


def texts(content: bytes) -> list:
    with pymupdf.open(stream=content, filetype="pdf") as doc:
        return [page.get_text().split() for page in doc]


class SomePagesTest(QueueCase):
    def setUp(self):
        super().setUp()
        self.badly = set()  # the pages that Tesseract reads worse than who did it before
        read = tesseract.read_lines

        def read_lines(tool, picture, languages, dpi):
            lines = read(tool, picture, languages, dpi)
            return [r._replace(words=[w._replace(text="xx" + w.text[::-1]) for w in r.words]) for r in lines] if int(picture) in self.badly else lines

        patch = mock.patch.object(tesseract, "read_lines", read_lines)
        patch.start()
        self.addCleanup(patch.stop)

    def copy(self) -> list:
        return texts(self.get_file(f"/api/works/{self.id}/ocr/copy"))

    def redone(self) -> list:
        """Those whose text is the one that is printed; all the others have to be as they were."""
        there, before = self.copy(), texts(self.content)
        good = [n for n, text in enumerate(there, 1) if text == TEXTS[n - 1].split()]
        self.assertEqual([n for n, text in enumerate(there, 1) if text != before[n - 1]], good)
        return good

    def do(self, *nums, **more) -> dict:
        self.ask(pages=list(nums), **more)
        return self.ended()

    def worse(self, job: dict) -> list:
        return [p["page_num"] for p in job["result"]["worse"]]

    def test_only_these(self):
        job = self.do(5, 3, 3)
        self.assertEqual((job["state"], job["problem"], job["chosen"], job["pages"], job["copied"]), ("ready", "", True, 2, 2))
        r = job["result"]
        self.assertEqual((r["pages"], r["redone"], r["worse"], r["left"], r["judge"]), (12, 2, [], [], "windows"))
        self.assertGreater(r["after"]["all"], r["before"]["all"])
        self.assertTrue(r["cites"])  # what the engine finds in the whole of both files
        self.assertEqual((sorted(self.read), self.redone()), ([3, 5], [3, 5]))

    def test_others_later(self):
        self.do(3, 5)
        word = next(w for w in self.call("GET", f"/api/works/{self.id}/ocr/pages/3")["words"] if w["text"] == "noite")
        self.call("POST", f"/api/works/{self.id}/ocr/fixes", {"page": 3, "boxes": [word["box"]], "text": "tarde"})
        self.assertIn("já foi refeito", self.ask(pages=[3, 5], status=400)["detail"])
        self.assertEqual(self.do(5, 7)["result"]["redone"], 3)
        self.assertEqual(sorted(self.read), [3, 5, 7], "no page is read twice")
        self.assertEqual(self.copy()[2].count("tarde"), 1, "what the user said stays")
        self.assertEqual(self.call("GET", f"/api/works/{self.id}/ocr/check")["behind"], 0)
        self.ask()  # and now the whole book
        job = self.ended()
        self.assertEqual((job["state"], job["chosen"], job["copied"], sorted(self.read)), ("ready", False, 12, list(range(1, 13))))

    def test_a_page_that_came_out_worse_stays_as_it_was(self):
        self.badly = {5}
        job = self.do(3, 5)
        self.assertEqual((job["state"], self.worse(job), job["copied"]), ("ready", [5], 1))
        self.assertEqual(self.redone(), [3])
        page = self.call("GET", f"/api/works/{self.id}/ocr/pages/5")
        self.assertEqual((page["redone"], page["fixes"], " ".join(w["text"] for w in page["words"]).split() == texts(self.content)[4]), (False, [], True))
        self.assertEqual(self.call("POST", f"/api/works/{self.id}/ocr/fixes", {"page": 5, "boxes": [page["words"][0]["box"]], "text": "x"}, status=400)["detail"], doubts.NOT_REDONE)
        self.call("GET", f"/api/works/{self.id}/ocr/pages/99", status=400)
        self.assertEqual(self.worse(self.do(5, with_model=True)), [5])  # it may be asked again, with who reads better, and what is there stays
        self.assertEqual((self.now()["state"], self.now()["problem"], self.redone()), ("ready", queue.NONE_BETTER, [3]))

    def test_in_the_whole_book_too(self):
        self.badly = {5}
        self.ask()
        job = self.ended()
        self.assertEqual((job["state"], job["chosen"], self.worse(job)), ("ready", False, [5]))
        self.assertEqual(self.redone(), [n for n in range(1, 13) if n != 5])

    def test_none_is_better(self):
        self.badly = {5, 6}
        job = self.do(5, 6)
        self.assertEqual((job["state"], job["problem"], job["copied"]), ("refused", queue.NONE_BETTER, 0))
        self.assertEqual([f.name for f in self.folder().glob("*.pdf")], [])

    def test_what_goes_wrong_leaves_the_copy_that_is_there(self):
        self.do(3)
        there = (self.folder() / "copia.pdf").read_bytes()
        with mock.patch.object(layer, "differences", return_value="O sumário mudou."):
            job = self.do(5)
        self.assertEqual((job["state"], job["copied"], "O sumário mudou" in job["problem"], job["result"]["redone"]), ("ready", 1, True, 1))
        with mock.patch.object(queue.shutil, "disk_usage", return_value=mock.Mock(free=10)):
            job = self.do(5)
        self.assertEqual((job["state"], self.call("GET", f"/api/works/{self.id}/ocr")["asked"]), ("failed", [5]))
        self.call("DELETE", f"/api/works/{self.id}/ocr")  # only of what was asked now
        self.assertEqual((self.now()["state"], self.now()["copied"], (self.folder() / "copia.pdf").read_bytes() == there), ("ready", 1, True))
        self.call("DELETE", f"/api/works/{self.id}/ocr")
        self.assertIsNone(self.now())
        self.assertFalse(self.folder().exists())

    def test_giving_up_while_it_reads(self):
        self.do(3)
        self.gate.clear()
        self.read.clear()
        self.ask(pages=[5, 6, 7])
        self.reading()
        self.assertEqual((self.now()["pages"], self.now()["copied"]), (3, 1))
        self.call("DELETE", f"/api/works/{self.id}/ocr")
        self.gate.set()
        self.assertEqual((self.ended()["state"], self.redone()), ("ready", [3]))

    def test_closing_the_program_halfway(self):
        self.do(3)
        self.gate.clear()
        self.read.clear()
        self.ask(pages=[5, 6, 7, 8])
        self.reading()
        queue.stop()
        self.gate.set()
        self.finish()
        self.assertEqual(self.now()["state"], "working")
        queue.start()
        self.assertEqual((self.ended()["state"], sorted(self.read), self.redone()), ("ready", [5, 6, 7, 8], [3, 5, 6, 7, 8]))

    def test_a_highlight_would_lose_its_text(self):
        with mock.patch.object(queue, "_marks_under", side_effect=lambda file, marks: ["NOTE0001"] if file == self.file or file.name == "copia.pdf" else []):
            with db.db_session() as conn:
                num = conn.execute("SELECT page_num FROM highlights WHERE zotero_key = 'NOTE0001'").fetchone()[0]
            self.assertEqual(self.do(num)["problem"], queue.NONE_BETTER)

    def test_who_cannot_be_asked(self):
        self.ask(pages=[], status=400)
        self.ask(pages=[0], status=422)
        self.assertEqual(self.do(99)["state"], "refused")
        Windows.there = False
        job = self.do(3)
        self.assertEqual((job["state"], job["problem"], self.read), ("refused", queue.NO_JUDGE, []))
        self.assertEqual(self.do(3, with_model=True)["result"]["judge"], "model")

    def test_a_file_that_changed(self):
        self.do(3)
        self.write(lambda text: spoil(spoil(text)))
        self.sync()
        self.wait()
        self.assertTrue(self.now()["outdated"])
        self.assertEqual((self.do(5)["copied"], self.redone()), (1, [5]))

    def test_the_names_of_the_pages(self):
        with db.db_session() as conn:
            for num in range(1, 13):  # the first two are xi and xii, and then from 21, but for one that was not read
                conn.execute("UPDATE pages SET printed_page = ? WHERE page_num = ? AND document_id = (SELECT id FROM documents WHERE work_id = ? AND is_main = 1)",
                             ({1: "xi", 2: "xii", 6: ""}.get(num, str(18 + num)), num, self.id))
            for said, found in (
                ("21-23, 30", ([3, 4, 5, 12], [])), ("p. 24", ([6], [])), ("xi-xii; 29–30", ([1, 2, 11, 12], [])), ("129-30, 21", ([3], ["129-30"])), ("2, 3 do PDF", ([2, 3], [])),
                ("22 e 25", ([4, 7], [])), ("25-22, abc", ([], ["25-22", "abc"])), ("", ([], [])), ("28-9", ([10, 11], [])), ("pp. 21-22 in the PDF", ([], ["pp. 21-22 in the PDF"])),
            ):
                with self.subTest(said):
                    self.assertEqual(pages.chosen(conn, self.id, said), found)
        self.assertEqual(self.call("GET", f"/api/works/{self.id}/ocr/chosen?said=21,x"), {"pages": [3], "unknown": ["x"]})
        offer = self.call("GET", f"/api/works/{self.id}/ocr")
        self.assertEqual((offer["printed"]["3"], offer["done"], offer["asked"]), ("21", [], []))


class SomeInPlaceTest(ExchangeCase):
    """The copy is in Zotero, and the user asks for more pages."""

    def setUp(self):
        super().setUp()
        self.call("DELETE", f"/api/works/{self.id}/ocr")
        self.ask(pages=[1, 2])
        self.assertEqual(self.ended()["state"], "ready")
        self.exchange()
        self.there = self.file.read_bytes()

    def test_more_pages_and_there_again(self):
        self.assertEqual((self.row()["state"], json.loads(self.row()["written_json"])), ("done", {"pages": [1, 2]}))
        self.assertEqual((self.now()["in_place"], self.now()["unsent"], self.ids()), (True, 0, ["same"]))
        self.read.clear()
        self.ask(pages=[4])
        job = self.ended()
        self.assertEqual((job["state"], job["problem"], job["copied"], job["unsent"], self.read), ("ready", "", 3, 1, [4]))
        self.assertEqual(self.file.read_bytes(), self.there, "nothing goes there by itself")
        self.assertEqual((self.look()["blocks"], self.look()["again"]), ([], True))
        self.exchange()
        there, before = texts(self.file.read_bytes()), texts(self.content)
        self.assertEqual([n for n in range(1, 13) if there[n - 1] != before[n - 1]], [1, 2, 4])
        self.assertEqual((self.row()["old_sha256"], self.kept(), self.now()["unsent"]), (digest(self.content), [self.content], 0))
        self.ask()  # the rest of the book, from the original too
        self.assertEqual((self.ended()["copied"], self.now()["unsent"]), (12, 9))
        self.exchange()
        self.ask(status=400)
        self.exchange(back=True)
        self.is_as_before("undone")

    def test_without_the_original(self):
        one = next(iter(queue.originals.ORIGINALS.iterdir()))
        one.write_bytes(b"%PDF")
        self.ask(pages=[4])
        self.assertEqual((self.ended()["state"], self.now()["problem"]), ("failed", queue.NO_ORIGINAL))
        self.call("DELETE", f"/api/works/{self.id}/ocr")
        one.unlink()
        self.assertEqual(self.ask(pages=[4], status=400)["detail"], queue.NO_ORIGINAL)
        self.assertEqual((self.now()["state"], self.file.read_bytes()), ("ready", self.there))


if __name__ == "__main__":
    unittest.main()
