"""Which pages of a scanned PDF are bad: by their words, and by the picture of each, with an invented Tesseract."""

import time
import unittest
from contextlib import contextmanager
from hashlib import sha256
from unittest import mock

import pymupdf

from app import db
from app.services import pdf
from app.services.ocr import pagewise, quality, queue, tesseract
from tests import files
from tests.test_text_quality import BOOK, TEXTS, Reader
from tests.test_zotero import LINKED, ZoteroCase

BAD = 5  # a page that was printed on its side
LETTERS = str.maketrans("0123456789", "ghijklmnop")


def read_wrong(num: int, text: str) -> str:
    """Letters that make no word, and none twice."""
    return " ".join(sha256(f"{num} {n} {text}".encode()).hexdigest()[:9].translate(LETTERS) for n, _ in enumerate(text.split()))


def scanned(*bad: int, read=read_wrong) -> bytes:
    """The book photographed, with some pages whose text says nothing. No line is in two pages."""
    return files.scanned(BOOK, read=lambda line: next((read(num, line) for num in bad if line in TEXTS[num - 1]), line))


class WordsTest(unittest.TestCase):
    def test_a_page_read_wrong(self):
        texts = dict(enumerate(TEXTS, 1))
        self.assertEqual(pagewise.odd(texts), {})
        texts[BAD] = read_wrong(BAD, TEXTS[BAD - 1])
        self.assertEqual(list(pagewise.odd(texts)), [BAD])

    def test_the_cover_and_a_page_with_few_words_say_nothing(self):
        texts = dict(enumerate(TEXTS, 1))
        self.assertEqual(pagewise.odd({**texts, 1: read_wrong(1, TEXTS[0]), 6: "quadro virado sem leitura"}), {})

    def test_in_a_short_text_many_words_are_in_one_page_alone(self):
        def page(num, own):
            return " ".join([f"palco{chr(97 + n)}" for n in range(60 - own)] + [f"cena{chr(97 + num)}{chr(97 + n // 26)}{chr(97 + n % 26)}" for n in range(own)])

        self.assertEqual(pagewise.odd({1: page(1, 25), 2: page(2, 25), 3: page(3, 34), 4: page(4, 25)}), {})
        self.assertEqual(list(pagewise.odd({1: page(1, 5), 2: page(2, 5), 3: page(3, 34), 4: page(4, 5)})), [3])
        self.assertEqual(pagewise.odd({}), {})


class BlankTest(unittest.TestCase):
    def test_what_is_seen_through_the_paper(self):
        doc = pymupdf.open()
        for ink in (0.82, 0.1, None):  # the paper is a light grey
            page = doc.new_page(width=300, height=400)
            page.draw_rect(page.rect, fill=(0.87, 0.87, 0.87), color=None)
            page.draw_rect((295, 0, 300, 400), fill=(0, 0, 0), color=None)  # the edge
            if ink is not None:
                for n in range(6):
                    page.insert_text((40, 100 + 30 * n), "O ator entrou em cena", fontsize=16, color=(ink,) * 3)
        file = db.DATA_DIR / "verso.pdf"
        file.write_bytes(doc.tobytes())
        self.addCleanup(file.unlink)
        self.assertEqual([pdf.is_blank(file, n) for n in (1, 2, 3)], [True, False, True])


class PagesTest(ZoteroCase):
    def setUp(self):
        super().setUp()

        @contextmanager
        def lent():
            yield lambda work, *args: work(*args)  # starting a process takes a second

        for where, name, value in ((quality, "_apart", lambda work, *args: work(*args)), (queue, "lent", lent)):
            patch = mock.patch.object(where, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.finish)
        self.finish()
        quality._problems.clear()
        with db.db_session() as conn:
            for table in ("text_quality", "page_checks", "page_jobs", "odd_pages"):
                conn.execute(f"DELETE FROM {table}")
        self.reader = Reader().begin(self)
        self.file = LINKED / "Z/zipf.pdf"
        self.put(BAD)

    def put(self, *bad: int) -> None:
        self.file.write_bytes(scanned(*bad))

    def finish(self):
        self.wait()
        for _ in range(1500):
            if not any(m._thread and m._thread.is_alive() for m in (quality, pagewise)):
                return
            time.sleep(0.02)
        self.fail("the pages were not all looked at")

    def begin(self) -> None:
        self.bring(items=["BOOK0001"])
        self.id = self.work("BOOK0001")["id"]
        self.finish()
        self.reader.pages.clear()

    def now(self) -> dict:
        return self.call("GET", "/api/text-quality")["by_page"].get(str(self.id), {})

    def seem_bad(self) -> list:
        return [p["page_num"] for p in self.now().get("seem_bad", [])]

    def ask(self, status=200):
        return self.call("POST", f"/api/works/{self.id}/text-quality/pages", status=status)

    def pages(self) -> list:
        return self.call("GET", f"/api/works/{self.id}/text-quality/pages")["pages"]

    def until(self, check) -> None:
        for _ in range(500):
            if check():
                return
            time.sleep(0.01)
        self.fail("it did not come")

    def test_by_itself_after_each_reading(self):
        self.begin()
        found = self.call("GET", "/api/text-quality")
        self.assertEqual((found["works"][str(self.id)]["state"], self.seem_bad(), self.now()["check"]), ("good", [BAD], None), "a good book, with a bad page")
        self.assertEqual(self.reader.pages, [], "and nothing was read again for it")
        self.assertEqual([p["page_num"] for p in self.pages()[:1]], [BAD])
        self.put()
        self.sync()
        self.finish()
        self.assertEqual(self.seem_bad(), [])

    def test_an_empty_page_is_not_pointed_to(self):
        with mock.patch.object(pdf, "is_blank", lambda file, num: num == BAD):
            self.begin()
        self.assertEqual(self.seem_bad(), [])

    def test_a_page_that_cannot_be_drawn_is_pointed_to(self):
        with mock.patch.object(pdf, "is_blank", side_effect=ValueError("não abre")), self.assertLogs("app.services.ocr.pagewise", "ERROR"):
            self.begin()
        self.assertEqual(self.seem_bad(), [BAD])

    def test_one_born_digital_has_no_picture(self):
        self.file.write_bytes(BOOK)
        self.begin()
        self.assertIn("nasceu com texto", self.ask(400)["detail"])
        self.assertEqual(self.now(), {})

    def test_all_the_pages(self):
        self.file.write_bytes(scanned(8, read=lambda num, line: "cenário " * 12))
        self.begin()
        self.assertEqual(self.seem_bad(), [], "the words of page 8 are all in others")
        self.ask()
        self.finish()
        check = self.now()["check"]
        self.assertEqual((check["state"], check["done"], check["pages"], check["bad"], self.seem_bad()), ("done", len(TEXTS), len(TEXTS), 1, [8]))
        self.assertEqual(sorted(self.reader.pages), list(range(1, len(TEXTS) + 1)))
        pages = self.pages()
        scores = [p["score"] for p in pages if p["score"] is not None]
        self.assertEqual((pages[0]["page_num"], pages[0]["seems_bad"], scores), (8, True, sorted(scores)))
        self.assertEqual({p["why"] for p in pages if p["score"] is None} - {"few"}, set())
        self.assertEqual(check["left_out"], len(TEXTS) - len(scores))
        self.ask()  # again, from the beginning
        self.finish()
        self.assertEqual(len(self.reader.pages), 2 * len(TEXTS))

    def test_the_picture_wins_over_the_words(self):
        self.begin()
        with mock.patch.object(tesseract, "read", lambda tool, picture, languages, dpi: [
            tesseract.Seen(w, 95, 0, 0, 1, 1, "1")
            for line in TEXTS[int(picture) - 1].splitlines() for w in (read_wrong(BAD, line) if int(picture) == BAD else line).split()
        ]):  # it is what is printed there
            self.ask()
            self.finish()
        self.assertEqual(self.seem_bad(), [])

    def test_one_that_tesseract_cannot_read_either_stays(self):
        self.reader.sure = lambda num: 30 if num in (BAD, 7) else 95
        self.begin()
        self.ask()
        self.finish()
        self.assertEqual(self.seem_bad(), [BAD])
        self.assertEqual({p["page_num"]: p["why"] for p in self.pages() if p["why"] == "unsure"}, {BAD: "unsure", 7: "unsure"})

    def test_pausing_and_closing_lose_nothing(self):
        self.begin()
        read, gate = self.reader.read, []

        def slowly(*args):
            self.until(lambda: len(gate) < 3 or gate[-1] == "open")
            gate.append("page")
            return read(*args)

        with mock.patch.object(tesseract, "read", slowly):
            self.ask()
            self.until(lambda: len(gate) >= 3)
            self.call("PATCH", f"/api/works/{self.id}/text-quality/pages", {"paused": True})
            gate.append("open")
            self.finish()
        check = self.now()["check"]
        self.assertTrue(check["paused"])
        self.assertTrue(0 < check["done"] < len(TEXTS), check["done"])
        pagewise.start()
        self.finish()
        self.assertEqual(self.now()["check"]["done"], check["done"], "paused, it does not go on by itself")

        gate.clear()
        with mock.patch.object(tesseract, "read", slowly):
            self.call("PATCH", f"/api/works/{self.id}/text-quality/pages", {"paused": False})
            self.until(lambda: len(gate) >= 3)
            pagewise.stop()  # the program closes
            gate.append("open")
            self.finish()
        half = self.now()["check"]
        self.assertEqual((half["state"], half["paused"]), ("waiting", False))
        self.assertTrue(check["done"] <= half["done"] < len(TEXTS), half["done"])
        quality.start()  # and opens again
        self.finish()
        self.assertEqual((self.now()["check"]["state"], self.now()["check"]["done"]), ("done", len(TEXTS)))
        with db.db_session() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM page_checks WHERE why = 'failed'").fetchone()[0], 0)
        self.call("PATCH", f"/api/works/{self.id}/text-quality/pages", {"paused": True}, status=400)

    def test_a_page_that_fails_and_a_tesseract_that_does(self):
        self.begin()
        read = self.reader.read

        def fails(at):
            def one(tool, picture, languages, dpi):
                if int(picture) in at:
                    raise tesseract.TesseractError("Não li.")
                return read(tool, picture, languages, dpi)
            return mock.patch.object(tesseract, "read", one)

        with fails({7}):
            self.ask()
            self.finish()
        self.assertEqual((self.now()["check"]["state"], [p["page_num"] for p in self.pages() if p["why"] == "failed"]), ("done", [7]))
        with fails(set(range(4, 13))):
            self.ask()
            self.finish()
        check = self.now()["check"]
        self.assertEqual((check["state"], check["problem"]), ("failed", "Não li."))
        self.assertTrue(3 <= check["done"] <= 4, check["done"])
        self.ask()
        self.finish()
        self.assertEqual((self.now()["check"]["state"], self.now()["check"]["problem"], self.now()["check"]["done"]), ("done", "", len(TEXTS)))

    def test_another_file_begins_again(self):
        self.begin()
        self.ask()
        self.finish()
        self.put(BAD, 8)
        self.sync()
        self.finish()
        self.assertEqual((self.now()["check"], self.seem_bad()), (None, [BAD, 8]))

    def test_without_tesseract(self):
        self.begin()
        self.reader.begin(self, tesseract.Tool())
        self.assertEqual(self.ask(400)["detail"], tesseract.MISSING)
        self.assertEqual(self.seem_bad(), [BAD])

    def test_it_waits_for_a_text_being_redone(self):
        self.begin()
        with mock.patch.object(queue, "is_working", lambda: True):
            self.ask()
            self.until(lambda: (self.now()["check"] or {}).get("held"))
            self.assertEqual(self.reader.pages, [])
            self.call("PATCH", f"/api/works/{self.id}/text-quality/pages", {"paused": True})
            self.finish()

    def test_a_deleted_work(self):
        self.begin()
        self.ask()
        self.finish()
        self.call("DELETE", f"/api/works/{self.id}")
        with db.db_session() as conn:
            self.assertEqual([conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("page_jobs", "odd_pages")], [0, 0])


if __name__ == "__main__":
    unittest.main()
