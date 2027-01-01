"""Doing the text of a scanned PDF again, in a copy: with invented readers and, if there is a real Tesseract in this computer with Portuguese, with it too."""

import json
import shutil
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import pymupdf

from app import db
from app.services import ai_queue, pdf
from app.services.llm_provider import AIError, AIUnavailable
from app.services.ocr import layer, quality, queue, readers, tesseract, vote
from app.services.ocr.tesseract import Line, Seen
from tests import files
from tests.test_text_quality import BOOK, TEXTS, TOOL, Reader, real, spoil
from tests.test_zotero import LINKED, ZoteroCase

WIDTH = 1000


def line(text: str, top: int = 100, sure=(), left: int = 100) -> Line:
    """A line of words, each letter with ten points; `sure` is of each word."""
    words, x = [], left
    for n, w in enumerate(text.split()):
        words.append(Seen(w, sure[n] if n < len(sure) else 96, x, top, x + 10 * len(w), top + 20, "0"))
        x += 10 * len(w) + 10
    return Line((left, top, x - 10, top + 20), 0, -4, 20, 0, words)


def by_windows(lines, **other) -> list:
    """The same words, but for those that it reads otherwise."""
    return [w._replace(text=other.get(w.text, w.text)) for row in lines for w in row.words]


def text_of(page: vote.Page) -> str:
    return "\n".join(" ".join(w.text + (f"^{w.note}" if w.note else "") + w.after for w in r.words) for r in page.rows)


class VoteTest(unittest.TestCase):
    ROWS = [line("O ator entrou em cena com a máscara"), line("e a plateia da cidade aplaudiu de pé", 130)]
    SAID = "O ator entrou em cena com a máscara\ne a plateia da cidade aplaudiu de pé"

    def settled(self, wrong: str, windows=None, model=None, sure=()):
        rows = [line(wrong, sure=sure), self.ROWS[1]]
        return vote.settle(rows, by_windows(rows, **(windows or {})), self.SAID if model is None else model)

    def test_all_agree(self):
        page = self.settled("O ator entrou em cena com a máscara")
        self.assertEqual((text_of(page), page.changes, page.doubts, page.dropped), (self.SAID, [], [], []))

    def test_two_against_tesseract(self):
        page = self.settled("O atar entrou em cena com a máscara", {"atar": "ator"})
        self.assertEqual((text_of(page), page.changes), (self.SAID, [("atar", "ator")]))

    def test_the_model_alone_changes_nothing(self):
        page = self.settled("O autor entrou em cena com a máscara")
        self.assertEqual((page.rows[0].words[1].text, page.changes), ("autor", []))
        self.assertEqual([(d.text, d.model) for d in page.doubts], [("autor", "ator")])

    def test_an_accent_that_windows_sees(self):
        self.assertEqual(self.settled("O ator entrou em cena com a mascara", {"mascara": "máscara"}).changes, [("mascara", "máscara")])

    def test_dirt_goes(self):
        rows = [line("ee O ator entrou em cena com a máscara", sure=[20]), self.ROWS[1]]
        page = vote.settle(rows, [w for w in by_windows(rows) if w.text != "ee"], self.SAID)
        self.assertEqual((text_of(page), page.dropped), (self.SAID, ["ee"]))

    def test_without_the_model_there_is_no_vote(self):
        page = self.settled("O atar entrou em cena com a máscara", {"atar": "ator"}, model="", sure=[96, 50])
        self.assertEqual((page.rows[0].words[1].text, page.changes, [d.windows for d in page.doubts]), ("atar", [], ["ator"]))

    def test_a_word_that_windows_skips(self):
        rows = [line("O ator entrou em cena com a máscara", sure=[96, 40]), line("cca ee", 200, sure=[40, 40])]
        page = vote.settle(rows, [w for w in by_windows(rows) if w.text not in ("ator", "cca", "ee")])
        self.assertEqual((text_of(page), page.dropped, [d.text for d in page.doubts]), ("O ator entrou em cena com a máscara", ["cca", "ee"], ["ator"]))

    def test_a_model_that_lost_itself_is_not_heard(self):
        page = self.settled("O atar entrou em cena com a máscara", {"atar": "ator"}, model="era uma vez um rei " * 8)
        self.assertEqual(page.changes, [])

    def test_the_numbers_of_the_notes(self):
        rows = [line("O ator entrou em cena.* A plateia saiu.” Veio a chuva."), line("7. Prado, Livro do palco", 700), line("8. Lima, Livro da cena", 730)]
        windows = by_windows(rows, **{"cena.*": "cena.7", "saiu.”": "saiu.”8"})
        page = vote.settle(rows, windows, "O ator entrou em cena.7 A plateia saiu.”8 Veio a chuva.\n7. Prado, Livro do palco\n8. Lima, Livro da cena")
        self.assertEqual((page.notes, page.called), ([7, 8], {7, 8}))
        self.assertEqual(text_of(page).splitlines()[0], "O ator entrou em cena.^7 A plateia saiu.”^8 Veio a chuva.")

    def test_page_numbers_by_their_neighbours(self):
        heads = {n: [line(f"{'I2' if n == 3 else 9 + n} O PALCO"), line("e a plateia da cidade aplaudiu", 130)] for n in range(1, 8)}
        pages = {n: vote.settle(rows, by_windows(rows, I2="12")) for n, rows in heads.items()}
        self.assertEqual(vote.number_pages(pages), [(3, "I2", "12")])
        alone = {3: vote.settle(heads[3], by_windows(heads[3], I2="12"))}  # a page done again by itself goes by the numbers that the others have already
        self.assertEqual(vote.number_pages(alone), [])
        self.assertEqual(vote.number_pages(alone, {n: str(9 + n) for n in heads if n != 3}), [(3, "I2", "12")])


class HocrTest(unittest.TestCase):
    def test_lines_and_their_words(self):
        said = """<?xml version="1.0"?><!DOCTYPE html PUBLIC "x" "y"><html xmlns="http://www.w3.org/1999/xhtml"><body><div class='ocr_page'><p class='ocr_par'>
            <span class='ocr_line' title="bbox 10 20 200 50; baseline 0.01 -6; x_size 28.5; x_descenders 6">
            <span class='ocrx_word' title='bbox 10 20 60 50; x_wconf 93'>O</span> <span class='ocrx_word' title='bbox 70 20 200 50; x_wconf 41'><strong>palco</strong></span></span>
            <span class='ocr_header' title="bbox 5 5 9 90; textangle 90; x_size 9"><span class='ocrx_word' title='bbox 5 5 9 90; x_wconf 80'>lado</span></span></p></div></body></html>"""
        said = said.replace(' xmlns="http://www.w3.org/1999/xhtml"', "")
        first, second = tesseract._lines(said)
        self.assertEqual(first, ((10, 20, 200, 50), 0.01, -6, 28.5, 0, [("O", 93, 10, 20, 60, 50, "0"), ("palco", 41, 70, 20, 200, 50, "0")]))
        self.assertEqual((second.angle, second.slope, second.words[0].text), (90, 0, "lado"))
        with self.assertRaises(tesseract.TesseractError):
            tesseract._lines("<html>")

    def test_kept_and_taken(self):
        rows = [line("O ator entrou"), line("em cena", 130)]
        self.assertEqual([r._replace(words=[w[:6] for w in r.words]) for r in readers.taken(json.loads(json.dumps(readers.kept(rows))))], [r._replace(words=[w[:6] for w in r.words]) for r in rows])


def read_as_printed(book: bytes, num: int, size: int = WIDTH) -> list:
    """What a perfect reader would say of a page of a document, in a picture of that width."""
    page = pymupdf.open(stream=book, filetype="pdf")[num - 1]
    scale, rows = size / page.rect.width, {}
    for x0, y0, x1, y1, text, block, row, _ in page.get_text("words"):
        rows.setdefault((block, row), []).append(Seen(text, 96, *(round(v * scale) for v in (x0, y0, x1, y1)), "0"))
    return [Line((min(w.x0 for w in ws), min(w.y0 for w in ws), max(w.x1 for w in ws), max(w.y1 for w in ws)), 0, -5, 25, 0, ws) for ws in rows.values()]


def under_the_picture(book: bytes) -> bytes:
    """As some scanners do it: the text is painted as any other, and the picture goes over it."""
    doc = pymupdf.open()
    for page in pymupdf.open(stream=book, filetype="pdf"):
        copy = doc.new_page(width=page.rect.width, height=page.rect.height)
        for n, text in enumerate(page.get_text().splitlines()):
            copy.insert_text((40, 50 + 16 * n), spoil(text), fontsize=10)
        copy.insert_image(copy.rect, pixmap=page.get_pixmap(dpi=100))
    return doc.tobytes()


class LayerTest(unittest.TestCase):
    def setUp(self):
        self.folder = db.DATA_DIR / "refeito"
        self.folder.mkdir()
        self.addCleanup(shutil.rmtree, self.folder)

    def file(self, content: bytes) -> Path:
        file = self.folder / "original.pdf"
        file.write_bytes(content)
        return file

    def made(self, content: bytes, book: bytes = BOOK):
        """The copy of a file, by a reader that sees what the book has."""
        source, copy = self.file(content), self.folder / "copia.pdf"
        todo = layer.look(source).todo
        for num in todo:
            (self.folder / f"p{num:04}.json").write_text(json.dumps({"width": WIDTH, "lines": readers.kept(read_as_printed(book, num)), "windows": None}), "utf-8")
        told = layer.make(source, self.folder, copy, todo)
        self.assertEqual(layer.differences(source, copy, todo), "")
        self.assertEqual(source.read_bytes(), content)
        return copy, told

    def assertReads(self, copy: Path, book: bytes = BOOK):
        for page, ours in zip(pymupdf.open(stream=book, filetype="pdf"), pdf.texts_of(copy)):
            self.assertEqual(ours.split(), page.get_text().split())

    def test_the_text_is_another_and_the_rest_the_same(self):
        for how, content in (("invisible", files.scanned(BOOK, read=spoil)), ("under the picture", under_the_picture(BOOK)), ("none", files.scanned(BOOK, read=lambda t: ""))):
            with self.subTest(how):
                copy, told = self.made(content)
                self.assertReads(copy)
                self.assertEqual(list(told["pages"]), list(range(1, 13)))

    def test_the_words_are_where_they_are_printed(self):
        copy, _ = self.made(files.scanned(BOOK, read=spoil))
        with pymupdf.open(copy) as ours, pymupdf.open(stream=BOOK, filetype="pdf") as printed:
            for a, b in zip(ours[0].get_text("words"), printed[0].get_text("words")):
                self.assertEqual(a[4], b[4])
                self.assertLess(max(abs(a[0] - b[0]), abs(a[2] - b[2])), 2, a[4])
                self.assertLess(abs((a[1] + a[3]) / 2 - (b[1] + b[3]) / 2), 4, a[4])

    def test_a_page_that_is_turned(self):
        for turn in (90, 180, 270):
            with self.subTest(turn):
                doc = pymupdf.open(stream=files.scanned(BOOK, read=spoil), filetype="pdf")
                for page in doc:  # the picture is turned the other way, so that it is seen as before
                    page.set_rotation(turn)
                content = doc.tobytes()
                source, copy = self.file(content), self.folder / "copia.pdf"
                page = doc[0]
                row = line("O palco da cidade")
                size = round(WIDTH * page.rect.width / 420)
                (self.folder / "p0001.json").write_text(json.dumps({"width": size, "lines": readers.kept([row]), "windows": None}), "utf-8")
                layer.make(source, self.folder, copy, [1])
                self.assertEqual(layer.differences(source, copy, [1]), "")
                with pymupdf.open(copy) as ours:
                    seen = ours[0]
                    words = [(w[4], pymupdf.Rect(w[:4]) * seen.rotation_matrix) for w in seen.get_text("words")]
                    self.assertEqual([w for w, _ in words], ["O", "palco", "da", "cidade"])
                    self.assertLess(abs(words[1][1].x0 - 120 * seen.rect.width / size), 2)

    def test_notes_links_outline_and_highlights_stay(self):
        doc = pymupdf.open(stream=files.scanned(BOOK, read=spoil), filetype="pdf")
        doc.set_toc([[1, "O palco", 1], [2, "Notas", 11]])
        doc[0].insert_link({"kind": pymupdf.LINK_GOTO, "from": pymupdf.Rect(10, 10, 50, 50), "page": 4})
        doc[1].add_highlight_annot((40, 40, 200, 60))
        copy, _ = self.made(doc.tobytes())
        with pymupdf.open(copy) as ours:
            self.assertEqual((len(ours.get_toc()), len(ours[0].get_links()), len(list(ours[1].annots()))), (2, 1, 1))

    def test_a_page_with_no_picture_stays_as_it_is(self):
        doc = pymupdf.open(stream=files.scanned(BOOK, read=spoil), filetype="pdf")
        doc.insert_pdf(pymupdf.open(stream=files.pdf_pages([["Folha escrita no computador"]]), filetype="pdf"), start_at=0)
        source = self.file(doc.tobytes())
        self.assertEqual(layer.look(source), layer.Look(13, list(range(2, 14))))
        self.assertEqual(layer.look(source, [1, 3, 99]), layer.Look(13, [3], {1: layer.NO_PICTURE.format(1)}))

    def test_what_is_refused(self):
        doc = pymupdf.open(stream=files.scanned(BOOK), filetype="pdf")
        doc[2].insert_text((60, 300), "CARIMBO", fontsize=30)
        locked = pymupdf.open(stream=files.scanned(BOOK), filetype="pdf").tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="x", user_pw="")
        self.assertEqual((layer.look(self.file(doc.tobytes()), [2, 3])[1:]), ([2], {3: layer.VISIBLE.format(3)}))  # of pages that were chosen, only it is left out
        for content, why in ((doc.tobytes(), "se vê sobre a imagem, na página 3"), (locked, "protegido"), (BOOK, "não são imagens")):
            with self.subTest(why), self.assertRaisesRegex(layer.Refused, why):
                layer.look(self.file(content))

    def test_what_changed_is_seen(self):
        source = self.file(files.scanned(BOOK, read=spoil))

        def other(change) -> str:
            doc = pymupdf.open(source)
            change(doc)
            copy = self.folder / "outra.pdf"
            doc.save(copy)
            doc.close()
            return layer.differences(source, copy, list(range(1, 13)))

        self.assertEqual(other(lambda doc: None), "")
        for change, why in ((lambda d: d.delete_page(3), "número de páginas"), (lambda d: d.set_toc([[1, "x", 1]]), "sumário"), (lambda d: d[2].set_rotation(90), "medidas da página 3"),
                            (lambda d: d[1].add_highlight_annot((10, 10, 90, 90)), "página 2"), (lambda d: d[4].draw_rect((0, 0, 90, 90), fill=(0, 0, 0)), "página 5")):
            with self.subTest(why):
                self.assertIn(why, other(change))

    def test_letters_that_the_font_does_not_have(self):
        self.assertEqual(layer.writable("“ação” — œuvre"), "“ação” — œuvre")
        self.assertEqual(layer.writable("Dvořák ﬁm"), "Dvorák fim")

    def test_only_the_text_leaves_the_page(self):
        stream = b"q 1 0 0 1 0 0 cm /I Do Q\nBT /F 9 Tf (um \\) ET dois) Tj ET BI /W 1 /H 1 /BPC 8 /CS /G ID \x01BT\n EI 0 0 9 9 re f"
        left = layer.without_text(stream)
        self.assertNotIn(b"dois", left)
        for part in (b"/I Do", b"\x01BT", b"0 0 9 9 re\nf"):
            self.assertIn(part, left)


class Windows:
    """In the place of the OCR of Windows. It reads what is printed."""

    there = True
    other = {}  # what it reads otherwise

    def __init__(self, language=""):
        pass

    def is_there(self):
        return self.there

    def read(self, picture):
        return [w._replace(text=self.other.get(w.text, w.text)) for row in read_as_printed(BOOK, int(picture)) for w in row.words] if self.there else None

    def close(self):
        pass


class QueueCase(ZoteroCase):
    """A book of the library whose text is bad, with invented readers."""

    def setUp(self):
        super().setUp()
        self.addCleanup(self.finish)
        self.finish()
        self.reader = Reader().begin(self)
        self.wrong = {}  # what Tesseract reads otherwise, and how sure of it
        self.read, self.asked, self.gate, self.model = [], [], threading.Event(), lambda num: TEXTS[num - 1]
        self.gate.set()

        def read_lines(tool, picture, languages, dpi):
            self.read.append(int(picture))
            self.assertTrue(self.gate.wait(20))
            return [row._replace(words=[w._replace(**self.wrong.get(w.text, {})) for w in row.words]) for row in read_as_printed(BOOK, int(picture))]

        def ask_model(cfg, model, picture):
            self.asked.append(int(picture))
            return self.model(int(picture))

        Windows.there = True
        for where, name, what in (
            (quality, "_apart", lambda work, *args: work(*args)), (queue, "_apart", lambda work, *args, seconds=0: work(*args)), (tesseract, "read_lines", read_lines),
            (layer, "picture", lambda file, num: (str(num).encode(), 200, WIDTH)), (readers, "Windows", Windows), (readers, "ask_model", ask_model),
            (queue, "sees_pictures", lambda cfg: True), (queue, "wake", lambda cfg: None),
        ):
            patch = mock.patch.object(where, name, what)
            patch.start()
            self.addCleanup(patch.stop)
        self.file = LINKED / "Z/zipf.pdf"
        self.write(spoil)
        with db.db_session() as conn:
            conn.executemany("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", [("llm_provider", "ollama"), ("llm_model", "leitor"), ("ai_review", "0")])
        self.bring(items=["BOOK0001"])
        self.id = self.work("BOOK0001")["id"]

    def write(self, read) -> None:
        self.content = files.scanned(BOOK, read=read)
        self.file.write_bytes(self.content)

    def finish(self):
        self.wait()
        for thread in (lambda: quality._thread, lambda: queue._thread):
            for _ in range(1500):
                if thread() is None or not thread().is_alive():
                    break
                time.sleep(0.02)
            else:
                self.fail("the queue did not finish")

    def ask(self, with_model=False, status=200, pages=None):
        return self.call("POST", f"/api/works/{self.id}/ocr", {"with_model": with_model, "pages": pages}, status=status)

    def now(self) -> dict:
        return self.call("GET", "/api/ocr")["works"].get(str(self.id))

    def ended(self) -> dict:
        self.finish()
        return self.now()

    def folder(self) -> Path:
        with db.db_session() as conn:
            return queue.FOLDER / str(conn.execute("SELECT id FROM documents WHERE work_id = ? AND is_main = 1", (self.id,)).fetchone()[0])

    def reading(self):
        for _ in range(500):
            if self.read:
                return
            time.sleep(0.01)
        self.fail("it did not begin")

    def get_file(self, url: str) -> bytes:
        from tests.test_zotero import client
        answer = client().get(url)
        self.assertEqual((answer.status_code, answer.headers["content-type"]), (200, "application/pdf"))
        return answer.content


class QueueTest(QueueCase):
    def test_a_copy_is_made_and_the_original_stays(self):
        offer = self.call("GET", f"/api/works/{self.id}/ocr")
        self.assertEqual((offer["pages"], offer["windows"], offer["problem"]), (12, True, ""))
        self.assertTrue(self.ask()["running"])
        job = self.ended()
        self.assertEqual((job["state"], job["problem"], job["pages"], job["outdated"]), ("ready", "", 12, False))
        r = job["result"]
        self.assertEqual((r["redone"], r["windows"], r["model"], r["marks"], r["judge"]), (12, 12, 0, 1, "windows"))
        self.assertLess(r["before"]["score"], 0.6)
        self.assertGreater(r["after"]["score"], 0.95)
        self.assertGreater(r["after"]["all"], r["before"]["all"])
        self.assertEqual((r["cites"]["after"]["citations"], r["cites"]["after"]["notes"]), (56, 56))
        self.assertLess(r["cites"]["before"]["citations"], 56)
        self.assertEqual(self.file.read_bytes(), self.content)
        copy = self.get_file(f"/api/works/{self.id}/ocr/copy")
        self.assertEqual(pymupdf.open(stream=copy, filetype="pdf")[0].get_text().split(), TEXTS[0].split())
        self.assertEqual(len(json.loads((self.folder() / "relatorio.json").read_text("utf-8"))), 12)
        self.ask(status=200)  # again, and nothing has to be read again
        self.assertEqual(self.ended()["state"], "ready")
        self.assertEqual(len(self.read), 12)

    def test_with_the_model(self):
        self.ask(with_model=True)
        job = self.ended()
        self.assertEqual((job["state"], job["result"]["model"], job["result"]["judge"], len(self.asked)), ("ready", 12, "model", 12))
        self.assertFalse(readers.busy.is_set())

    def test_the_model_waits_for_the_translation_and_the_review_for_the_model(self):
        waited = []

        def resting():
            waited.append(readers.busy.is_set())
            return len(waited) < 2

        with mock.patch.object(queue.translation, "resting", resting):
            self.ask(with_model=True)
            self.assertEqual(self.ended()["state"], "ready")
        self.assertTrue(waited[0])
        self.assertIs(ai_queue.readers.busy, readers.busy)

    def test_a_page_the_model_cannot_read_goes_without_it(self):
        def model(num):
            if num == 4:
                raise AIError("O modelo respondeu algo que não entendi.")
            return TEXTS[num - 1]

        self.model = model
        self.ask(with_model=True)
        job = self.ended()
        self.assertEqual((job["state"], job["result"]["model"]), ("ready", 11))

    def test_a_model_that_goes_away_is_told_and_what_was_read_stays(self):
        def model(num):
            raise AIUnavailable("O Ollama não respondeu.")

        self.model = model
        self.ask(with_model=True)
        job = self.ended()
        self.assertEqual((job["state"], job["problem"]), ("failed", "O Ollama não respondeu."))
        done = len(list(self.folder().glob("p*.json")))
        read = len(self.read)
        self.ask(with_model=False)
        self.assertEqual(self.ended()["state"], "ready")
        self.assertEqual(len(self.read) - read, 12 - done)

    def test_pausing_and_going_on(self):
        self.gate.clear()
        self.ask()
        self.reading()
        self.assertEqual(self.now()["doing"], "reading")
        self.ask(status=400)
        self.assertTrue(self.call("POST", f"/api/works/{self.id}/ocr/pause", {"paused": True})["works"][str(self.id)]["paused"])
        self.gate.set()
        job = self.ended()
        self.assertEqual((job["state"], job["paused"]), ("working", True))
        read = len(self.read)
        self.assertLess(read, 12)
        self.call("POST", f"/api/works/{self.id}/ocr/pause", {"paused": False})
        self.assertEqual(self.ended()["state"], "ready")
        self.assertEqual(sorted(self.read), list(range(1, 13)))

    def test_closing_the_program_and_opening_it(self):
        self.gate.clear()
        self.ask()
        self.reading()
        queue.stop()
        self.gate.set()
        self.finish()
        self.assertEqual(self.now()["state"], "working")
        queue.start()
        self.assertEqual(self.ended()["state"], "ready")
        self.assertEqual(sorted(self.read), list(range(1, 13)))

    def test_giving_up_deletes_all(self):
        self.gate.clear()
        self.ask()
        self.reading()
        folder = self.folder()
        self.assertTrue(folder.is_dir())
        self.assertEqual(self.call("DELETE", f"/api/works/{self.id}/ocr")["works"], {})
        self.gate.set()
        self.finish()
        self.assertFalse(folder.exists())
        self.assertEqual(self.file.read_bytes(), self.content)
        self.call("DELETE", f"/api/works/{self.id}/ocr", status=400)

    def test_deleting_the_work_deletes_the_copy(self):
        self.ask()
        self.ended()
        folder = self.folder()
        self.assertTrue((folder / "copia.pdf").is_file())
        self.call("DELETE", f"/api/works/{self.id}")
        self.finish()
        self.assertFalse(folder.exists())
        self.assertTrue(self.file.is_file())

    def test_one_that_was_good_already(self):
        self.write(lambda text: text)
        self.sync()
        self.wait()
        self.ask()
        job = self.ended()
        self.assertEqual(job["state"], "refused")
        self.assertIn("não ficou melhor", job["problem"])
        self.assertFalse((self.folder() / "copia.pdf").exists())
        self.call("GET", f"/api/works/{self.id}/ocr/copy", status=404)

    def test_one_that_cannot_be_done(self):
        self.file.write_bytes(BOOK)
        self.sync()
        self.wait()
        self.ask()
        job = self.ended()
        self.assertEqual((job["state"], self.read), ("refused", []))
        self.assertIn("não são imagens", job["problem"])

    def test_a_highlight_would_lose_its_text(self):
        with mock.patch.object(queue, "_marks_under", side_effect=[["NOTE0001"], []]):
            self.ask()
            job = self.ended()
        self.assertEqual(job["state"], "refused")
        self.assertIn("destaques", job["problem"])

    def test_a_file_that_changed(self):
        self.ask()
        self.ended()
        self.write(lambda text: spoil(spoil(text)))
        self.sync()
        self.wait()
        self.assertTrue(self.now()["outdated"])
        read = len(self.read)
        self.ask()
        job = self.ended()
        self.assertEqual((job["state"], job["outdated"], len(self.read) - read), ("ready", False, 12))

    def test_without_room_or_readers(self):
        with mock.patch.object(queue.shutil, "disk_usage", return_value=mock.Mock(free=10)):
            self.ask()
            job = self.ended()
        self.assertEqual(job["state"], "failed")
        self.assertIn("Falta espaço", job["problem"])
        Windows.there = False
        self.ask()
        job = self.ended()
        self.assertEqual((job["state"], job["result"]["windows"], job["result"]["judge"]), ("ready", 0, ""))
        self.reader.begin(self, tesseract.Tool())
        self.assertEqual(self.call("GET", "/api/ocr")["problem"], tesseract.MISSING)
        self.ask(status=400)


class RealTest(unittest.TestCase):
    """The whole way with the real Tesseract, without the processes."""

    def test_a_photographed_book(self):
        tool = real()
        if "por" not in tool.languages:
            self.skipTest("there is no Tesseract with Portuguese in this computer")
        folder = db.DATA_DIR / "real"
        folder.mkdir()
        self.addCleanup(shutil.rmtree, folder)
        source, copy = folder / "original.pdf", folder / "copia.pdf"
        source.write_bytes(files.scanned(BOOK, read=spoil))
        windows = Windows()
        with mock.patch.object(Windows, "there", False):
            with mock.patch.object(queue, "_apart", lambda work, *args, seconds=0: work(*args)):
                for num in (1, 11):
                    queue._read_page(source, folder, tool, ["por", "eng"], windows, num)
        layer.make(source, folder, copy, [1, 11])
        self.assertEqual(layer.differences(source, copy, [1, 11]), "")
        before, after = pdf.texts_of(source), pdf.texts_of(copy)
        for num in (1, 11):
            agreement = [quality.agreement(quality.words_of(t[num - 1]), quality.words_of(TEXTS[num - 1])) for t in (before, after)]
            self.assertLess(agreement[0], 0.6)
            self.assertGreater(agreement[1], 0.85)  # the numbers of the notes, one under the other, are taken for a column


if __name__ == "__main__":
    unittest.main()
