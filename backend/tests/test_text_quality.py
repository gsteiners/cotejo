"""How good the text of a scanned PDF is, with an invented Tesseract; and, if there is a real one in this computer with Portuguese, with it too."""

import io
import os
import time
import unittest
from collections import Counter
from unittest import mock

import numpy as np
import pymupdf
from PIL import Image

from app import db
from app.services import documents, pdf
from app.services.ocr import pagewise, quality, tesseract
from tests import files
from tests.test_zotero import FOLDER, LINKED, ZoteroCase

TOOL = tesseract.Tool("tesseract", "languages", frozenset({"por", "eng"}))
BOOK = files.long_book()
TEXTS = [page.get_text() for page in pymupdf.open(stream=BOOK, filetype="pdf")]


def spoil(text: str) -> str:
    """A text in which most words were read wrong."""
    return " ".join(w if n % 3 == 0 else w[:1] + "ii" + w[1:] for n, w in enumerate(text.split()))


def spoil_notes(text: str) -> str:
    return spoil(text) if "Editora" in text else text


def seen(text: str, sure: float = 95) -> list:
    return [tesseract.Seen(w, sure, 0, 0, 1, 1, str(n)) for n, line in enumerate(text.splitlines()) for w in line.split()]


class Reader:
    """In the place of Tesseract: it reads each page as it was before being photographed."""

    def __init__(self, sure=lambda num: 95):
        self.sure, self.pages, self.languages = sure, [], []

    def draw(self, file, num):
        return str(num).encode(), 200

    def read(self, tool, picture, languages, dpi):
        num = int(picture)
        self.pages.append(num)
        self.languages.append(list(languages))
        return seen(TEXTS[num - 1], self.sure(num))

    def begin(self, case, tool=TOOL):
        for where, name, what in ((pdf, "picture_to_read", self.draw), (tesseract, "read", self.read), (tesseract, "find", lambda chosen="": tool)):
            patch = mock.patch.object(where, name, what)
            patch.start()
            case.addCleanup(patch.stop)
        return self


def state(m: quality.Measured) -> str:
    return quality.state_of({"scanned": m.scanned, "score": m.score, "notes": m.notes, "pages_json": quality.json.dumps(m.pages)})


class MeasureTest(unittest.TestCase):
    def measured(self, content: bytes, reader=None, **more) -> quality.Measured:
        file = db.DATA_DIR / "medido.pdf"
        file.write_bytes(content)
        self.addCleanup(file.unlink, missing_ok=True)
        self.reader = (reader or Reader()).begin(self)
        return quality.measure(file, TOOL, **more)

    def test_a_good_text(self):
        m = self.measured(files.scanned(BOOK))
        self.assertEqual((state(m), m.score, m.notes, m.language), ("good", 1, 1, "PT"))
        self.assertEqual(Counter(p[2] for p in m.pages), {False: 3, True: 2})
        self.assertEqual([p[0] for p in m.pages if p[2]], [11, 12])
        self.assertEqual(self.reader.languages[0], ["por", "eng"])

    def test_a_bad_text(self):
        m = self.measured(files.scanned(BOOK, read=spoil), language="PT")
        self.assertEqual(state(m), "bad")

    def test_only_the_notes_are_bad(self):
        m = self.measured(files.scanned(BOOK, read=spoil_notes))
        self.assertEqual((state(m), m.score), ("notes", 1))
        self.assertLess(m.notes, 0.75)

    def test_no_text(self):
        self.assertEqual(state(self.measured(files.scanned(BOOK, read=lambda text: ""))), "none")

    def test_born_digital(self):
        self.assertEqual(state(self.measured(BOOK)), "digital")
        self.assertEqual(self.reader.pages, [])

    def test_a_page_that_tesseract_cannot_read_does_not_count(self):
        first = quality.choose(TEXTS)[0][0][0]
        m = self.measured(files.scanned(BOOK), Reader(lambda num: 30 if num == first else 95))
        self.assertNotIn(first, [p[0] for p in m.pages])
        self.assertEqual(Counter(p[2] for p in m.pages)[False], 3)
        with self.assertRaisesRegex(ValueError, "Não achei"):
            self.measured(files.scanned(BOOK), Reader(lambda num: 30))

    def test_the_language_has_to_be_there(self):
        file = db.DATA_DIR / "medido.pdf"
        file.write_bytes(files.scanned(BOOK))
        self.addCleanup(file.unlink)
        with self.assertRaisesRegex(ValueError, "português"):
            quality.measure(file, tesseract.Tool("tesseract", "x", frozenset({"eng"})))

    def test_the_order_of_the_words_does_not_count(self):
        self.assertEqual(quality.agreement(quality.words_of("o ator entrou em cena"), quality.words_of("em cena\no ator entrou")), 1)
        self.assertEqual(quality.agreement(quality.words_of("o cená-\nrio"), quality.words_of("o cenário")), 1)
        self.assertEqual(quality.agreement([], []), 0)

    def test_notes_are_numbered_in_order(self):
        self.assertEqual(quality._notes_in("35. Prado, Livro\nRio, 1980.\n36. Lima, Livro\n38.Nunes, Livro"), 2)
        for other in ("20 anos\n10 anos\n8 anos\n9 anos\n6 anos\n10 anos", "1 vol.\n1 vol.\n1 vol.", "35\nO ensaio\n36\nA estreia\n38\nO aplauso"):
            self.assertEqual(quality._notes_in(other), 0, other)


class PictureTest(unittest.TestCase):
    def test_marks_are_left_out(self):
        """Neither a highlight kept in the file nor a green pen in the picture may hide the letters."""
        doc = pymupdf.open()
        page = doc.new_page(width=200, height=200)
        page.draw_rect((0, 0, 200, 100), fill=(0.4, 1, 0.4), color=None)
        page.insert_text((20, 160), "palco", fontsize=30)
        page.add_highlight_annot((10, 120, 150, 170))
        file = db.DATA_DIR / "marcado.pdf"
        file.write_bytes(doc.tobytes())
        self.addCleanup(file.unlink)
        picture, dpi = pdf.picture_to_read(file, 1, 400)
        points = np.asarray(Image.open(io.BytesIO(picture)))
        self.assertEqual((points.shape, dpi), ((400, 400), 144))
        self.assertGreater(points[:200].min(), 250)
        self.assertGreater(points[250, 25], 250)
        self.assertLess(points[200:].min(), 50)
        self.assertFalse(pdf.is_scanned(file, 1))

    def test_a_photograph_is_known(self):
        file = db.DATA_DIR / "foto.pdf"
        file.write_bytes(files.scanned(files.pdf_pages([["O palco"]], rotation=90)))
        self.addCleanup(file.unlink)
        self.assertTrue(pdf.is_scanned(file, 1))
        self.assertIn("O palco", pdf.texts_of(file)[0])


class ToolTest(unittest.TestCase):
    def test_the_words_come_with_their_places(self):
        rows = ["level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext",
                "4\t1\t1\t1\t1\t0\t10\t20\t90\t12\t-1\t", "5\t1\t1\t1\t1\t1\t10\t20\t40\t12\t96.5\tO", "5\t1\t1\t1\t1\t2\t55\t20\t45\t12\t91\tpalco", "5\t1\t1\t1\t2\t1\t10\t40\t45\t12\t95\t "]
        self.assertEqual(tesseract._words("\n".join(rows)), [("O", 96.5, 10, 20, 50, 32, "1.1.1"), ("palco", 91, 55, 20, 100, 32, "1.1.1")])
        with self.assertRaises(tesseract.TesseractError):
            tesseract._words("")

    def test_what_is_missing_is_said(self):
        self.assertEqual(tesseract.find().problem, tesseract.MISSING)  # `COTEJO_TESSERACT` says that there is none
        with mock.patch.dict(os.environ, {"COTEJO_TESSERACT": __file__}):
            self.assertEqual(tesseract.find(str(FOLDER)).problem, tesseract.NO_LANGUAGES)


class QueueTest(ZoteroCase):
    def setUp(self):
        super().setUp()
        apart = mock.patch.object(quality, "_apart", lambda work, *args: work(*args))  # starting a process takes a second
        apart.start()
        self.addCleanup(apart.stop)
        self.addCleanup(self.finish)
        self.finish()
        quality._answers.clear()
        quality._problems.clear()
        with db.db_session() as conn:
            conn.execute("DELETE FROM text_quality")
        self.reader = Reader().begin(self)
        self.file = LINKED / "Z/zipf.pdf"
        self.file.write_bytes(files.scanned(BOOK, read=spoil))

    def finish(self):
        self.wait()
        for _ in range(1000):
            if not any(m._thread and m._thread.is_alive() for m in (quality, pagewise)):  # in this order, as one starts the other
                return
            time.sleep(0.02)
        self.fail("the measuring did not finish")

    def quality(self):
        self.finish()
        return self.call("GET", "/api/text-quality")

    def test_a_work_is_measured_after_it_is_read(self):
        self.bring(items=["BOOK0001", "THES0001"])
        now = self.quality()
        book, thesis = self.work("BOOK0001")["id"], self.work("THES0001")["id"]
        self.assertEqual({k: now[k] for k in ("on", "problem", "waiting", "running", "measuring")}, {"on": True, "problem": "", "waiting": 0, "running": False, "measuring": ""})
        self.assertEqual({int(k): w["state"] for k, w in now["works"].items()}, {book: "bad", thesis: "digital"})
        self.assertEqual(len(now["works"][str(book)]["pages"]), 3 + sum(p["notes"] for p in now["works"][str(book)]["pages"]))

    def test_the_same_file_is_not_measured_twice(self):
        self.bring(items=["BOOK0001"])
        self.quality()
        pages = len(self.reader.pages)
        quality.start(again=True)
        self.sync()
        self.quality()
        self.assertEqual(len(self.reader.pages), pages)
        self.call("POST", f"/api/works/{self.work('BOOK0001')['id']}/text-quality")  # only when the user asks
        self.quality()
        self.assertEqual(len(self.reader.pages), 2 * pages)

    def test_one_that_changes_is_measured_again(self):
        self.bring(items=["BOOK0001"])
        book = str(self.work("BOOK0001")["id"])
        self.assertEqual(self.quality()["works"][book]["state"], "bad")
        self.file.write_bytes(files.scanned(BOOK))
        self.sync()
        self.assertEqual(self.quality()["works"][book]["state"], "good")

    def test_before_importing(self):
        self.call("POST", "/api/zotero/text-quality", {"items": ["BOOK0001", "EDIT0001"]})
        now = self.quality()
        self.assertEqual((now["works"], now["items"]["BOOK0001"]["state"]), ({}, "bad"))
        self.assertEqual(now["items"]["EDIT0001"]["problem"], "O arquivo não está no caminho indicado.")
        pages = len(self.reader.pages)
        self.bring(items=["BOOK0001"])
        self.assertEqual(self.quality()["works"][str(self.work("BOOK0001")["id"])]["state"], "bad")
        self.assertEqual(len(self.reader.pages), pages)

    def test_turned_off_only_what_is_asked_for(self):
        self.call("POST", "/api/settings", {"text_quality": "0"})
        self.bring(items=["BOOK0001"])
        book = self.work("BOOK0001")["id"]
        now = self.quality()
        self.assertEqual((now["on"], now["works"], now["waiting"]), (False, {}, 0))
        self.call("POST", f"/api/works/{book}/text-quality")
        self.assertEqual(self.quality()["works"][str(book)]["state"], "bad")

    def test_without_tesseract(self):
        self.reader.begin(self, tesseract.Tool())
        self.bring(items=["BOOK0001"])
        now = self.quality()
        self.assertEqual((now["problem"], now["waiting"], now["works"]), (tesseract.MISSING, 0, {}))
        self.call("POST", f"/api/works/{self.work('BOOK0001')['id']}/text-quality", status=400)
        self.call("POST", "/api/zotero/text-quality", {"items": ["BOOK0001"]}, status=400)

    def test_what_fails_is_told_and_does_not_stop_the_others(self):
        self.reader.begin(self, tesseract.Tool("tesseract", "x", frozenset({"eng"})))
        self.bring(items=["BOOK0001", "THES0001"])
        now = self.quality()
        book, thesis = (str(self.work(k)["id"]) for k in ("BOOK0001", "THES0001"))
        self.assertIn("idioma", now["works"][book]["problem"])
        self.assertEqual(now["works"][thesis]["state"], "digital")
        self.assertEqual(now["waiting"], 0)

    def test_the_folder_of_the_languages(self):
        self.call("POST", "/api/settings", {"tessdata_dir": str(LINKED)}, status=400)
        (LINKED / "por.traineddata").touch()
        self.assertEqual(self.call("POST", "/api/settings", {"tessdata_dir": f'"{LINKED}"'})["tessdata_dir"], str(LINKED))

    def test_a_paused_reading_does_not_hold_it(self):
        self.bring(items=["BOOK0001"])
        with db.db_session() as conn:
            conn.execute("DELETE FROM text_quality")
            conn.execute("UPDATE documents SET status = 'pending' WHERE zotero_key = 'FILE0003'")
        documents.set_paused(True)
        quality.start()
        self.assertEqual(self.quality()["works"][str(self.work("BOOK0001")["id"])]["state"], "bad")


def real() -> tesseract.Tool:
    with mock.patch.dict(os.environ):
        os.environ.pop("COTEJO_TESSERACT")
        return tesseract.find()


class RealTest(unittest.TestCase):
    """With TESSDATA_PREFIX saying where the languages are, if they are not where they usually go."""

    def setUp(self):
        self.tool = real()
        if "por" not in self.tool.languages:
            self.skipTest("there is no Tesseract with Portuguese in this computer")

    def test_a_photographed_book(self):
        file = db.DATA_DIR / "real.pdf"
        file.write_bytes(files.scanned(BOOK, read=spoil_notes))
        self.addCleanup(file.unlink)
        m = quality.measure(file, self.tool, "PT")
        self.assertEqual(state(m), "notes")
        self.assertGreater(m.score, 0.95)


if __name__ == "__main__":
    unittest.main()
