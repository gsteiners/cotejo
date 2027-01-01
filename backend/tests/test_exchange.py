"""Putting the copy of a PDF in the place of the original and back, over an invented library. The program is stopped at each step, and opened again."""

import errno
import hashlib
import json
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import pymupdf

from app import db
from app.services import documents, highlights, tablet, zotero_write
from app.services.ocr import doubts, exchange, queue
from tests import files
from tests.test_rescan import BOOK, QueueCase
from tests.test_zotero import FOLDER, LINKED

MARK = "NOTE0001"


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


class Killed(BaseException):
    """The power went: nothing of the program may catch it."""


class ExchangeCase(QueueCase):
    made = None  # the original, its copy and what the queue says of it: made once, as it takes seconds

    def setUp(self):
        shutil.rmtree(exchange.ORIGINALS, ignore_errors=True)
        super().setUp()
        for where, name, value in (
            (tablet, "KNOWN", Path(tempfile.mkdtemp(dir=db.DATA_DIR)) / "tablet.json"), (exchange, "REPLACE_SECONDS", 0), (zotero_write, "start_sending", lambda: None), (threading, "excepthook", lambda args: None),
        ):
            patch = mock.patch.object(where, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.empty)
        self.empty()
        with db.db_session() as conn:
            self.doc = conn.execute("SELECT id FROM documents WHERE work_id = ? AND is_main = 1", (self.id,)).fetchone()[0]
        if ExchangeCase.made is None:
            self.ask()
            self.assertEqual(self.ended()["state"], "ready")
            with db.db_session() as conn:
                job = dict(conn.execute("SELECT * FROM ocr_jobs WHERE document_id = ?", (self.doc,)).fetchone())
            ExchangeCase.made = self.content, job, {f.name: f.read_bytes() for f in self.folder().iterdir()}
        else:
            _, job, found = ExchangeCase.made
            self.folder().mkdir(parents=True, exist_ok=True)
            for name, content in found.items():
                (self.folder() / name).write_bytes(content)
            with db.db_session() as conn:
                db.insert_row(conn, "ocr_jobs", {**job, "document_id": self.doc})
        self.copy = (self.folder() / "copia.pdf").read_bytes()
        self.assertNotEqual(self.copy, self.content)

    def write(self, read) -> None:
        """The book too has a highlight over the first line, with the text that is there."""
        if ExchangeCase.made is None:
            self.content = files.retold(BOOK, under=files.scanned(BOOK, read=lambda text: ""))  # other letters, and each word in its place
            self.file.write_bytes(self.content)
        else:
            self.content = ExchangeCase.made[0]
            self.file.write_bytes(self.content)
        with pymupdf.open(stream=self.content, filetype="pdf") as doc:
            page = doc[0]
            words = [w for w in page.get_text("words") if w[5:7] == page.get_text("words")[0][5:7]]
            self.height = page.rect.height
        box = [min(w[0] for w in words), self.height - max(w[3] for w in words), max(w[2] for w in words), self.height - min(w[1] for w in words)]
        self.old_text = " ".join(w[4] for w in words)
        self.z.write(
            "UPDATE itemAnnotations SET text = ?, pageLabel = '1', sortIndex = '00000|000000|00072', position = ? WHERE itemID = (SELECT itemID FROM items WHERE key = ?)",
            self.old_text, json.dumps({"pageIndex": 0, "rects": [box]}), MARK,
        )

    def empty(self):
        with db.db_session() as conn:
            for table in ("highlight_queue", "highlight_texts", "pdf_exchanges"):
                conn.execute(f"DELETE FROM {table}")

    def finish(self):
        thread = exchange._thread
        if thread is not None:
            thread.join(60)
            self.assertFalse(thread.is_alive(), "the exchange did not finish")
        super().finish()

    # --- what the user does

    @property
    def url(self) -> str:
        return f"/api/works/{self.id}/ocr/exchange"

    def look(self, back=False, status=200) -> dict:
        return self.call("GET", f"{self.url}?back={str(back).lower()}", status=status)

    def ids(self, back=False) -> list:
        return [b["id"] for b in self.look(back)["blocks"]]

    def exchange(self, back=False, status=200) -> dict:
        """Asks for it and waits for the end."""
        answer = self.call("DELETE" if back else "POST", self.url, status=status)
        self.finish()
        return self.standing() if status == 200 else answer

    def standing(self) -> dict:
        return self.call("GET", "/api/ocr")["exchanges"].get(str(self.id), {})

    def refused(self, name: str, back=False) -> None:
        """One reason alone, before and at the click, and nothing changed."""
        there = self.file.read_bytes() if self.file.is_file() else b""
        look = self.look(back)
        self.assertEqual([b["id"] for b in look["blocks"]], [name])
        self.assertEqual(self.exchange(back, status=409)["detail"], look["blocks"][0]["message"])
        self.assertEqual(self.file.read_bytes() if self.file.is_file() else b"", there)
        self.assertEqual(self.litter(), [])

    # --- what there is

    def row(self) -> dict:
        with db.db_session() as conn:
            return dict(conn.execute("SELECT * FROM pdf_exchanges ORDER BY id DESC LIMIT 1").fetchone())

    def litter(self) -> list:
        return [f.name for folder in (self.file.parent, exchange.ORIGINALS) if folder.is_dir() for f in folder.iterdir() if f.suffix in (".tmp", ".part")]

    def kept(self) -> list:
        return [f.read_bytes() for f in exchange.ORIGINALS.iterdir()] if exchange.ORIGINALS.is_dir() else []

    def document(self) -> dict:
        with db.db_session() as conn:
            return dict(conn.execute("SELECT * FROM documents WHERE id = ?", (self.doc,)).fetchone())

    def text(self) -> str:
        with db.db_session() as conn:
            return " ".join(conn.execute("SELECT text FROM pages WHERE document_id = ? AND page_num = 1", (self.doc,)).fetchone()[0].split())

    def mark(self) -> dict:
        with db.db_session() as conn:
            return dict(conn.execute("SELECT * FROM highlights WHERE zotero_key = ?", (MARK,)).fetchone())

    def noted(self) -> list:
        with db.db_session() as conn:
            return [tuple(r) for r in conn.execute("SELECT * FROM highlight_texts ORDER BY 1")]

    def queued(self) -> int:
        with db.db_session() as conn:
            return conn.execute("SELECT COUNT(*) FROM highlight_queue").fetchone()[0]

    def update_texts(self) -> None:
        stale = self.call("GET", f"/api/works/{self.id}/highlight-texts")["changed"]
        self.assertEqual([s["id"] for s in stale], [self.mark()["id"]])
        self.call("POST", "/api/highlights/texts", {"ids": [stale[0]["id"]]})
        self.assertNotEqual(self.mark()["text"], self.old_text)

    def received(self) -> None:
        """Zotero has all that was changed here in the highlights."""
        with db.db_session() as conn:
            conn.execute("DELETE FROM highlight_queue")

    def correct(self, word: str, text: str) -> dict:
        page = self.call("GET", f"/api/works/{self.id}/ocr/pages/1")
        there = next(w for w in page["words"] if w["text"] == word)
        return self.call("POST", f"/api/works/{self.id}/ocr/fixes", {"page": 1, "boxes": [there["box"]], "text": text})

    def is_exchanged(self) -> None:
        x = self.row()
        self.assertEqual((x["state"], x["problem"], self.file.read_bytes() == self.copy, self.kept() == [self.content], self.litter()), ("done", "", True, True, []))
        self.assertEqual((self.document()["status"], self.document()["sha256"]), ("read", digest(self.copy)))
        self.assertTrue(self.text().startswith("O figurino da 1ª noite não era"), self.text()[:60])

    def is_as_before(self, state: str) -> None:
        self.assertEqual((self.row()["state"], self.file.read_bytes() == self.content, self.litter()), (state, True, []))
        self.assertEqual((self.document()["status"], self.document()["sha256"]), ("read", digest(self.content)))
        self.assertTrue(self.text().startswith(self.old_text), self.text()[:60])
        self.assertEqual((self.mark()["text"], self.noted()), (self.old_text, []))


class TestExchange(ExchangeCase):
    def test_the_whole_way_there(self):
        with db.db_session() as conn:
            lines = conn.execute("SELECT text FROM pages WHERE document_id = ? AND page_num = 1", (self.doc,)).fetchone()[0].split("\n")
        start = len(lines[0]) + 1
        self.call("POST", f"/api/works/{self.id}/citations", {"document_id": self.doc, "start": [1, start], "end": [1, start + len(lines[1])], "cited_author_name": "Ana Prado", "cited_title": "O palco"})
        mine = [c for c in self.call("GET", f"/api/works/{self.id}")["citations"] if c["review"]]
        self.assertEqual([c["quote_passage"] for c in mine], [" ".join(lines[1].split())])
        look = self.look()
        self.assertEqual((look["blocks"], [w["id"] for w in look["warnings"]], look["file"]), ([], ["zotero"], "zipf.pdf"))
        self.assertEqual((look["size"], look["new_size"]), (len(self.content), len(self.copy)))
        others = {f.name: f.read_bytes() for f in self.file.parent.iterdir() if f != self.file}

        now = self.exchange()
        self.is_exchanged()
        self.assertEqual((now["state"], now["running"], now["problem"], now["done"]["kept"], now["done"]["size"]), ("", False, "", True, len(self.content)))
        self.assertEqual({f.name: f.read_bytes() for f in self.file.parent.iterdir() if f != self.file}, others)
        now = [c for c in self.call("GET", f"/api/works/{self.id}")["citations"] if c["review"]]
        self.assertEqual([(c["cited_author_name"], c["cited_title"], c["page_num"]) for c in now], [("Ana Prado", "O palco", 1)])
        self.assertRegex(now[0]["quote_passage"], r"^O \w+ da 1ª noite não era o \w+ que o público$", "the correction is over the new words")
        # The highlight has the text of before, and the new one is offered.
        self.assertEqual((self.mark()["text"], [n[0] for n in self.noted()]), (self.old_text, [MARK]))
        self.assertEqual((self.sync()["updated"], self.document()["status"]), ([], "read"), "to Zotero it is the same file")
        self.update_texts()

        # The copy is what is there: it is not behind, and it is not put there again.
        job = self.now()
        self.assertEqual((job["in_place"], job["outdated"], job["unsent"]), (True, False, 0))
        self.received()
        self.refused("same")

    def test_what_was_said_of_the_words_goes_too(self):
        self.correct("figurino", "FIGURINO")
        self.exchange()
        self.assertTrue(self.text().startswith("O FIGURINO da"), self.text()[:40])
        self.assertEqual(self.row()["new_sha256"], digest(self.file.read_bytes()))

    def test_a_work_only_to_be_read_stays_so(self):
        with db.db_session() as conn:
            conn.execute("UPDATE works SET reading_only = 1 WHERE id = ?", (self.id,))
            conn.execute("DELETE FROM citation_events WHERE citing_work_id = ?", (self.id,))
        self.exchange()
        self.is_exchanged()
        self.assertEqual(self.call("GET", f"/api/works/{self.id}")["citations"], [])

    def test_the_reading_may_fail_and_the_way_back_stays(self):
        with mock.patch.object(exchange, "parse_document", side_effect=ValueError("Não consegui ler este PDF: está danificado.")):
            now = self.exchange()
        self.assertEqual((now["problem"], bool(now["done"]), self.document()["status"]), ("Não consegui ler este PDF: está danificado.", True, "error"))
        self.assertEqual(self.file.read_bytes(), self.copy)
        self.exchange(back=True)
        self.is_as_before("undone")


class TestRefusals(ExchangeCase):
    def set(self, sql: str, *args) -> None:
        with db.db_session() as conn:
            conn.execute(sql, args)

    def test_a_file_inside_zotero(self):
        inside = FOLDER / "storage" / "FILE0001" / "zipf.pdf"
        inside.parent.mkdir(parents=True)
        inside.write_bytes(self.content)
        self.set("UPDATE documents SET path = 'storage:zipf.pdf' WHERE id = ?", self.doc)
        self.refused("storage")
        self.set("UPDATE documents SET path = ? WHERE id = ?", str(inside), self.doc)  # the same, by its whole path
        self.refused("storage")
        self.assertEqual(inside.read_bytes(), self.content)

    def test_a_file_that_did_not_come_from_zotero(self):
        shutil.copyfile(self.file, db.PDF_DIR / "meu.pdf")
        self.set("UPDATE documents SET source = 'upload', path = 'meu.pdf', zotero_key = '' WHERE id = ?", self.doc)
        self.assertIn("scope", self.ids())
        self.exchange(status=409)

    def test_a_file_that_is_not_there(self):
        self.file.unlink()
        self.refused("missing")

    def test_a_file_that_changed(self):
        self.file.write_bytes(self.content + b"\n")
        self.refused("changed")

    def test_no_copy(self):
        (self.folder() / "copia.pdf").unlink()
        self.refused("copy")

    def test_highlights_that_zotero_does_not_have_yet(self):
        self.call("PATCH", f"/api/highlights/{self.mark()['id']}", {"comment": "rever"})
        self.refused("queue")
        self.set("UPDATE highlight_queue SET theirs_json = '{}'")
        self.refused("clash")

    def test_what_was_asked_in_the_tablet(self):
        with mock.patch.object(exchange.tablet_requests, "_pending", lambda conn, said: [(None, self.id, "ready", None, "")]):
            self.refused("requests")
        for work_id, state in ((self.id, "forget"), (self.id + 1, "ready"), (None, "nowhere")):
            with mock.patch.object(exchange.tablet_requests, "_pending", lambda conn, said: [(None, work_id, state, None, "")]):
                self.assertEqual(self.ids(), [])
        with mock.patch.object(exchange.tablet_requests, "_framed", lambda conn, said: [(None, self.doc)]):
            self.refused("requests")

    def test_a_real_request_of_the_tablet(self):
        tablet._write({**tablet._known(), "requests": {"format": 1, "at": "2026-03-01T11:00:00Z", "requests": [], "figures": [
            {"about": {"title": "x", "attachment": "FILE0001", "size": 1}, "caption": [[1, 0], [1, 5]], "text": "O fig", "alone": True, "areas": None, "at": "2026-03-01T10:00:00.000Z"},
        ]}})
        self.refused("requests")

    def test_a_reading_under_way(self):
        for status in ("pending", "reading"):
            self.set("UPDATE documents SET status = ? WHERE id = ?", status, self.doc)
            self.refused("reading")
        self.set("UPDATE documents SET status = 'read' WHERE id = ?", self.doc)
        self.set("UPDATE ocr_jobs SET state = 'waiting' WHERE document_id = ?", self.doc)
        self.assertIn("reading", self.ids())

    def test_no_room(self):
        with mock.patch.object(exchange, "_free", lambda folder: queue.ROOM + len(self.content)):  # the same disk has to take both
            self.refused("room")

    @unittest.skipUnless(os.name == "nt", "only Windows keeps an open file from being replaced")
    def test_a_file_open_in_another_program(self):
        with self.file.open("rb"):
            self.refused("in_use")
        self.assertEqual(self.ids(), [])

    def test_a_file_that_is_opened_at_the_last_moment(self):
        with mock.patch.object(exchange.os, "replace", side_effect=lambda a, b, do=os.replace: do(a, b) if Path(b) != self.file else (_ for _ in ()).throw(PermissionError(13, "open"))):
            now = self.exchange()
        self.assertEqual((now["problem"], now["done"], now["state"]), (exchange.IN_USE, None, ""))
        self.is_as_before("cancelled")
        self.assertEqual(self.kept(), [self.content])
        self.assertEqual(self.exchange()["problem"], "")
        self.is_exchanged()

    def test_the_disk_gets_full(self):
        def full(source, target):
            Path(target).write_bytes(b"%PDF")
            raise OSError(errno.ENOSPC, "full")
        with mock.patch.object(exchange.shutil, "copyfile", full):
            self.assertIn("encheu", self.exchange()["problem"])
        self.is_as_before("cancelled")
        self.assertEqual((self.kept(), self.row()["kept"]), ([], ""))

    def test_a_copy_that_comes_out_wrong(self):
        with mock.patch.object(exchange.shutil, "copyfile", lambda source, target: Path(target).write_bytes(b"%PDF")):
            self.assertIn("não saiu igual", self.exchange()["problem"])
        self.is_as_before("cancelled")
        self.assertEqual(self.kept(), [])

    def test_something_changes_after_the_click(self):
        copying = exchange._copy

        def later(source, target, *more):
            copying(source, target, *more)
            if target.suffix == ".tmp":
                happens()

        def edit():
            self.call("PATCH", f"/api/highlights/{self.mark()['id']}", {"comment": "rever"})

        with mock.patch.object(exchange, "_copy", later):
            happens = edit
            self.assertIn("ainda não recebeu", self.exchange()["problem"])
            self.is_as_before("cancelled")
            self.empty()
            happens = lambda: self.file.write_bytes(b"%PDF of somebody else")
            self.assertEqual(self.exchange()["problem"], doubts.OUTDATED)
        self.assertEqual((self.file.read_bytes(), self.litter()), (b"%PDF of somebody else", []))

    def test_one_at_a_time(self):
        gate = threading.Event()
        with mock.patch.object(doubts, "up_to_date", side_effect=lambda work, do=doubts.up_to_date: (gate.wait(20), do(work))[1]):
            self.assertTrue(self.call("POST", self.url)["running"])
            self.assertEqual((self.standing()["state"], self.standing()["running"], self.standing()["halfway"]), ("preparing", True, False))
            self.call("POST", self.url, status=409)
            self.look(status=400)
            gate.set()
            self.finish()
        self.is_exchanged()

    def test_the_warnings(self):
        self.set("INSERT INTO maxqda_works (work_id, taken_at, documents_json, state_json) VALUES (?, '', '[]', '{}')", self.id)
        tablet._write({"koofr": [{"attachment": "FILE0001", "size": 1, "made": "2026-03-01T11:00:00Z", "bytes": 1}], "tablet": None, "looked_at": ""})
        look = self.look()
        self.assertEqual((look["blocks"], [w["id"] for w in look["warnings"]]), ([], ["zotero", "maxqda", "tablet"]))
        tablet._write({"koofr": [], "tablet": {"at": "2026-03-01T11:00:00Z", "books": [{"attachment": "FILE0001", "size": 1, "made": "2026-03-01T11:00:00Z"}]}, "looked_at": ""})
        self.assertIn("tablet", [w["id"] for w in self.look()["warnings"]])


class TestBack(ExchangeCase):
    def setUp(self):
        super().setUp()
        self.before = os.stat(self.file).st_mtime_ns
        self.exchange()
        self.is_exchanged()

    def test_without_the_texts(self):
        self.assertEqual((self.ids(True), [w["id"] for w in self.look(True)["warnings"]]), ([], ["zotero"]))
        now = self.exchange(back=True)
        self.is_as_before("undone")
        self.assertEqual((now["done"], now["problem"], self.kept(), os.stat(self.file).st_mtime_ns), (None, "", [self.content], self.before))
        self.assertEqual((self.now()["in_place"], self.now()["outdated"]), (False, False))
        self.assertEqual(self.ids(), [], "it may be exchanged again")
        self.exchange()
        self.is_exchanged()
        self.assertEqual(len(self.call("GET", "/api/originals")["items"]), 1)

    def test_the_texts_go_back_first(self):
        self.update_texts()
        self.assertEqual((self.queued(), self.ids(True)), (1, []), "the change that waits in the queue is the one that is taken back")
        self.assertEqual([w["id"] for w in self.look(True)["warnings"]], ["zotero", "texts"])
        done = []
        undo, read = highlights.take_back_texts, documents.read_document
        with mock.patch.object(highlights, "take_back_texts", lambda *args: (done.append("undo"), undo(*args))[1]), \
                mock.patch.object(documents, "read_document", lambda *args, **more: (done.append("read"), read(*args, **more))[1]):
            self.exchange(back=True)
        self.assertEqual(done, ["undo", "read"])
        self.is_as_before("undone")
        self.assertEqual(self.queued(), 0)

    def test_the_texts_that_zotero_already_has(self):
        self.update_texts()
        with db.db_session() as conn:
            conn.execute("DELETE FROM highlight_queue")
        self.exchange(back=True)
        self.is_as_before("undone")
        with db.db_session() as conn:
            self.assertEqual(json.loads(conn.execute("SELECT mine_json FROM highlight_queue").fetchone()[0])["text"], self.old_text)

    def undo_last(self) -> None:
        last = self.call("GET", f"/api/works/{self.id}/highlights")["undoable"]
        self.call("POST", f"/api/highlight-edits/{last['id']}/undo")

    def test_what_came_after_the_texts_stays(self):
        self.update_texts()
        self.call("PATCH", f"/api/highlights/{self.mark()['id']}", {"color": "#ff6666"})
        self.refused("queue", back=True)  # the colour is no text
        self.received()
        self.call("POST", f"/api/documents/{self.doc}/highlights", {"start": [1, 2], "end": [1, 10], "kind": "highlight", "color": "#ffd400"})
        self.received()
        self.assertEqual(self.ids(True), [])
        self.exchange(back=True)
        self.assertEqual((self.row()["state"], self.file.read_bytes() == self.content), ("undone", True))
        self.assertEqual((self.mark()["text"], self.mark()["color"]), (self.old_text, "#ff6666"))
        with db.db_session() as conn:
            made = [r[0] for r in conn.execute("SELECT text FROM highlights WHERE document_id = ? AND embedded = 0 AND zotero_key != ?", (self.doc, MARK))]
        self.assertIn("figurino", made, "a highlight made over the new text stays with it")
        # To undo what came later does not bring the new text again.
        self.undo_last()
        self.undo_last()
        self.assertEqual((self.mark()["text"], self.mark()["color"] == "#ff6666"), (self.old_text, False))

    def test_a_highlight_deleted_after_its_text_was_updated(self):
        self.update_texts()
        self.call("DELETE", f"/api/highlights/{self.mark()['id']}")
        self.received()
        self.exchange(back=True)
        self.undo_last()
        self.assertEqual(self.mark()["text"], self.old_text)

    def test_what_waits_for_zotero_keeps_it(self):
        self.call("PATCH", f"/api/highlights/{self.mark()['id']}", {"color": "#ff6666"})
        self.refused("queue", back=True)

    def test_a_clash_in_the_texts_keeps_it(self):
        self.update_texts()
        with db.db_session() as conn:
            conn.execute("UPDATE highlight_queue SET theirs_json = '{}'")
        self.refused("clash", back=True)

    def test_a_file_that_somebody_changed(self):
        self.file.write_bytes(self.copy + b"\n")
        self.refused("changed", back=True)

    def test_an_original_that_is_not_the_same(self):
        kept = next(exchange.ORIGINALS.iterdir())
        kept.write_bytes(b"%PDF")
        self.refused("original", back=True)
        kept.unlink()
        self.refused("original", back=True)

    def test_a_file_that_cannot_be_replaced_leaves_the_texts(self):
        self.update_texts()
        new = self.mark()["text"]
        with mock.patch.object(exchange, "_swap", side_effect=PermissionError(13, "open")):
            now = self.exchange(back=True)
        self.assertEqual((now["problem"], now["done"]["kept"], self.mark()["text"], self.queued()), (exchange.IN_USE, True, new, 1))
        self.assertEqual((self.row()["state"], self.document()["status"], self.file.read_bytes() == self.copy, self.litter()), ("done", "read", True, []))
        self.exchange(back=True)
        self.is_as_before("undone")

    def test_only_the_user_deletes_an_original(self):
        found = self.call("GET", "/api/originals")
        self.assertEqual([(i["work_id"], i["size"], i["needed"], i["busy"]) for i in found["items"]], [(self.id, len(self.content), True, False)])
        self.assertEqual((found["size"], found["folder"]), (len(self.content), str(exchange.ORIGINALS)))
        self.assertEqual(self.call("DELETE", f"/api/originals/{found['items'][0]['id']}")["items"], [])
        self.assertEqual((self.kept(), self.standing()["done"]["kept"]), ([], False))
        self.refused("original", back=True)
        self.assertEqual(self.file.read_bytes(), self.copy)
        self.call("DELETE", f"/api/originals/{found['items'][0]['id']}", status=400)

    def test_an_original_that_went_back_leaves_nothing(self):
        self.exchange(back=True)
        one = self.call("GET", "/api/originals")["items"][0]
        self.assertFalse(one["needed"])
        self.call("DELETE", f"/api/originals/{one['id']}")
        with db.db_session() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM pdf_exchanges").fetchone()[0], 0)
        self.assertEqual(self.file.read_bytes(), self.content)

    def test_the_original_outlives_the_work(self):
        self.call("DELETE", f"/api/works/{self.id}")
        self.assertEqual([(i["work_id"], bool(i["title"])) for i in self.call("GET", "/api/originals")["items"]], [(None, True)])
        self.bring(items=["BOOK0001"])
        self.id = self.work("BOOK0001")["id"]
        self.assertEqual(self.ids(True), [])
        self.exchange(back=True)
        self.assertEqual(self.file.read_bytes(), self.content)

    def test_nothing_to_undo(self):
        self.exchange(back=True)
        self.call("DELETE", self.url, status=409)
        self.look(True, status=400)


class TestAgain(ExchangeCase):
    """The user goes on correcting, and puts there a copy with more."""

    def setUp(self):
        super().setUp()
        self.exchange()
        self.is_exchanged()

    def rows(self) -> list:
        with db.db_session() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM pdf_exchanges ORDER BY id")]

    def test_three_times_and_back(self):
        with db.db_session() as conn:
            line = conn.execute("SELECT text FROM pages WHERE document_id = ? AND page_num = 1", (self.doc,)).fetchone()[0].split("\n")
        start = len(line[0]) + 1
        self.call("POST", f"/api/works/{self.id}/citations", {"document_id": self.doc, "start": [1, start], "end": [1, start + len(line[1])], "cited_author_name": "Ana Prado", "cited_title": "O palco"})
        self.update_texts()
        self.received()
        there = [self.file.read_bytes()]
        for n, (word, text) in enumerate((("figurino", "FIGURINO"), ("noite", "NOITE"), ("FIGURINO", "Figurino"))):
            answer = self.correct(word, text)
            self.assertEqual((answer["behind"], answer["unsent"], self.now()["unsent"], self.now()["in_place"]), (1, 1, 1, True))
            self.assertEqual(self.file.read_bytes(), there[-1], "nothing goes there by itself")
            look = self.look()
            self.assertEqual((look["blocks"], look["again"]), ([], True))
            self.exchange()
            there.append(self.file.read_bytes())
            x = self.row()
            self.assertEqual((x["state"], x["from_sha256"], x["old_sha256"], x["new_sha256"]), ("done", digest(there[-2]), digest(self.content), digest(there[-1])))
            self.assertIn(text, self.text())
            self.assertEqual((self.kept(), self.litter(), self.now()["unsent"]), ([self.content], [], 0), "only the first original is kept")
            if n == 0:  # the texts of the highlights follow the file, and something else is done to them
                self.update_texts()
                self.received()
                self.call("PATCH", f"/api/highlights/{self.mark()['id']}", {"comment": "rever"})
                self.call("POST", "/api/highlight-codes", {"ids": [self.mark()["id"]], "add": ["palco/luz"]})
                self.received()
        self.assertEqual(len(set(there)), 4)
        self.assertEqual([(c["cited_author_name"], c["page_num"]) for c in self.call("GET", f"/api/works/{self.id}")["citations"] if c["review"]], [("Ana Prado", 1)])
        self.assertEqual((self.standing()["done"]["size"], len(self.call("GET", "/api/originals")["items"])), (len(self.content), 1))

        self.exchange(back=True)
        self.is_as_before("undone")
        self.assertEqual(self.mark()["comment"], "rever")
        with db.db_session() as conn:
            self.assertIn("cod: palco/luz", conn.execute("SELECT tags_json FROM highlights WHERE zotero_key = ?", (MARK,)).fetchone()[0])
        self.assertEqual({x["state"] for x in self.rows()}, {"undone"})
        self.look(True, status=400)
        self.assertEqual([(c["cited_author_name"], c["page_num"]) for c in self.call("GET", f"/api/works/{self.id}")["citations"] if c["review"]], [("Ana Prado", 1)])
        self.assertFalse(self.call("GET", "/api/originals")["items"][0]["needed"])
        self.received()
        self.exchange()  # and there again, with all the corrections
        self.assertTrue(self.text().startswith("O Figurino da 1ª NOITE"), self.text()[:40])

    def test_nothing_new(self):
        self.refused("same")
        fix = self.correct("figurino", "FIGURINO")["fix"]
        self.assertEqual(self.ids(), [])
        self.assertEqual(self.call("DELETE", f"/api/works/{self.id}/ocr/fixes/{fix}")["unsent"], 0)
        self.refused("same")

    def test_a_correction_that_is_taken_back(self):
        fix = self.correct("figurino", "FIGURINO")["fix"]
        self.exchange()
        self.assertEqual(self.call("DELETE", f"/api/works/{self.id}/ocr/fixes/{fix}")["unsent"], 1)
        self.exchange()
        self.assertTrue(self.text().startswith("O figurino da"), self.text()[:40])

    def test_a_copy_already_written_still_waits(self):
        self.correct("figurino", "FIGURINO")
        self.call("POST", f"/api/works/{self.id}/ocr/write")
        found = self.call("GET", f"/api/works/{self.id}/ocr/check")
        self.assertEqual((found["behind"], found["unsent"], found["in_place"]), (0, 1, True))
        self.exchange()
        self.assertIn("FIGURINO", self.text())

    def test_without_the_original_no_word_is_corrected(self):
        self.correct("figurino", "FIGURINO")
        one = next(exchange.ORIGINALS.iterdir())
        one.write_bytes(b"%PDF")
        self.refused("original")
        with self.assertRaisesRegex(ValueError, "não está mais guardado"):
            doubts.up_to_date(self.id)
        self.assertNotIn(self.file.read_bytes(), [b"%PDF"])
        one.write_bytes(self.content)
        self.call("DELETE", f"/api/originals/{self.row()['id']}")
        self.refused("original")
        self.assertEqual(self.call("GET", f"/api/works/{self.id}/ocr/check", status=400)["detail"], doubts.NO_ORIGINAL)
        self.assertEqual(self.file.read_bytes(), self.copy)

    def test_the_original_goes_between_the_click_and_the_copy(self):
        self.correct("figurino", "FIGURINO")
        write = doubts.up_to_date

        def then_it_goes(work_id):
            done = write(work_id)
            next(exchange.ORIGINALS.iterdir()).unlink()
            return done

        with mock.patch.object(doubts, "up_to_date", then_it_goes):
            self.assertEqual(self.exchange()["problem"], doubts.NO_ORIGINAL)
        self.assertEqual((self.file.read_bytes(), self.kept(), self.litter()), (self.copy, [], []), "our copy is never kept as if it was the original")

    def test_the_copy_is_no_original(self):
        self.assertIn("desfaça a troca", self.call("POST", f"/api/works/{self.id}/ocr", {"with_model": False}, status=400)["detail"])
        self.call("DELETE", f"/api/works/{self.id}/ocr")
        self.assertIn("desfaça a troca", self.call("POST", f"/api/works/{self.id}/ocr", {"with_model": False}, status=400)["detail"])
        self.exchange(back=True)
        self.is_as_before("undone")

    def test_only_the_new_copy_needs_room(self):
        self.correct("figurino", "FIGURINO")
        with mock.patch.object(exchange, "_free", lambda folder: queue.ROOM + int(1.5 * len(self.copy))):
            self.assertEqual(self.ids(), [])

    def test_the_reading_may_fail_and_the_way_back_stays(self):
        self.correct("figurino", "FIGURINO")
        with mock.patch.object(exchange, "parse_document", side_effect=ValueError("Está danificado.")):
            self.assertEqual(self.exchange()["problem"], "Está danificado.")
        self.assertNotEqual(self.file.read_bytes(), self.copy)
        self.exchange(back=True)
        self.is_as_before("undone")


class TestStopped(ExchangeCase):
    """The program ends at each step, and opens again."""

    def stop(self, back: bool, where, name: str, turn: int = 1, after: bool = False, half: bool = False) -> None:
        """`turn`: the time it is called in which it ends, `after` doing it or not. `half`: a file is left in the middle."""
        do, turns = getattr(where, name), []

        def ending(*args, **more):
            turns.append(1)
            if len(turns) != turn:
                return do(*args, **more)
            if after:
                do(*args, **more)
            if half:
                Path(args[1]).write_bytes(b"%PDF")
            raise Killed

        with mock.patch.object(where, name, ending):
            self.call("DELETE" if back else "POST", self.url)
            exchange._thread.join(60)
        self.assertEqual(len(turns), turn)

    def open_again(self) -> None:
        exchange._now, exchange._thread = 0, None
        exchange.recover()
        documents.resume_reading()
        self.finish()

    def test_going(self):
        steps = [
            ("preparing", False, (doubts, "up_to_date")), ("keeping", False, (exchange, "_copy", 1, False, True)), ("keeping", False, (exchange, "_copy", 1, True)),
            ("placing", False, (exchange, "_copy", 2, False, True)), ("placing", False, (exchange, "_copy", 2, True)), ("replacing", False, (exchange, "_swap")),
            ("replacing", True, (exchange, "_swap", 1, True)), ("reading", True, (documents, "read_document")), ("reading", True, (documents, "read_document", 1, True)), ("reading", True, (exchange, "_tidy", 1, True)),
        ]
        for state, ends, how in steps:
            with self.subTest(state=state, how=how[1:]):
                shutil.rmtree(exchange.ORIGINALS, ignore_errors=True)
                self.stop(False, *how)
                self.assertEqual(self.row()["state"], state)
                self.open_again()
                if ends:
                    self.is_exchanged()
                    self.exchange(back=True)
                    self.is_as_before("undone")
                else:
                    self.is_as_before("cancelled")
                    self.assertEqual(self.standing()["problem"], exchange.INTERRUPTED)
                self.assertEqual(self.kept(), [] if state in ("preparing", "keeping") else [self.content], "the original is only there whole")

    def test_going_again(self):
        steps = [
            ("preparing", False, (doubts, "up_to_date")), ("placing", False, (exchange, "_copy", 1, False, True)), ("placing", False, (exchange, "_copy", 1, True)),
            ("replacing", False, (exchange, "_swap")), ("replacing", True, (exchange, "_swap", 1, True)), ("reading", True, (documents, "read_document")),
            ("reading", True, (documents, "read_document", 1, True)), ("reading", True, (exchange, "_tidy", 1, True)),
        ]
        self.exchange()
        words = ["figurino", "FIGURINO"]
        for state, ends, how in steps:
            with self.subTest(state=state, how=how[1:]):
                before, old = self.file.read_bytes(), self.standing()["done"]
                if not self.now()["unsent"]:
                    self.correct(*words)
                    words.reverse()
                self.stop(False, *how)
                self.assertEqual(self.row()["state"], state)
                self.open_again()
                self.assertEqual((self.kept(), self.litter(), self.document()["status"]), ([self.content], [], "read"))
                self.assertEqual(self.document()["sha256"], digest(self.file.read_bytes()))
                if ends:
                    self.assertNotEqual(self.file.read_bytes(), before)
                    self.assertEqual((self.row()["state"], self.now()["unsent"], self.now()["in_place"]), ("done", 0, True))
                    self.assertTrue(self.text().startswith(f"O {words[0]} da"), self.text()[:40])
                else:  # the copy that was there goes on in force
                    self.assertEqual((self.file.read_bytes(), self.row()["state"], self.standing()["done"], self.standing()["problem"]), (before, "cancelled", old, exchange.INTERRUPTED))
                    self.assertEqual((self.now()["unsent"], self.now()["in_place"], self.ids(), self.ids(True)), (1, True, [], []))
        self.exchange(back=True)
        self.is_as_before("undone")

    def test_a_file_that_nobody_knows_after_the_second(self):
        self.exchange()
        self.correct("figurino", "FIGURINO")
        self.stop(False, exchange, "_swap", 1, True)
        self.file.write_bytes(self.copy + b"\n%")
        self.open_again()
        self.assertEqual((self.row()["state"], self.file.read_bytes(), self.kept()), ("stuck", self.copy + b"\n%", [self.content]))

    def test_coming_back(self):
        steps = [
            ("back_placing", False, (exchange, "_copy", 1, False, True)), ("back_placing", False, (exchange, "_copy", 1, True)), ("back_replacing", False, (highlights, "take_back_texts", 1, True)),
            ("back_replacing", False, (exchange, "_swap")), ("back_replacing", True, (exchange, "_swap", 1, True)), ("back_reading", True, (documents, "read_document")),
            ("back_reading", True, (documents, "read_document", 1, True)), ("back_reading", True, (exchange, "_tidy", 1, True)),
        ]
        self.exchange()
        self.update_texts()
        new = self.mark()["text"]
        for state, ends, how in steps:
            with self.subTest(state=state, how=how[1:]):
                self.stop(True, *how)
                self.assertEqual(self.row()["state"], state)
                self.open_again()
                self.assertEqual(self.kept(), [self.content])
                if ends:
                    self.is_as_before("undone")
                    self.assertEqual(self.queued(), 0)
                    self.exchange()
                    self.update_texts()
                else:
                    self.assertEqual((self.row()["state"], self.standing()["problem"], self.mark()["text"], self.queued()), ("done", exchange.INTERRUPTED, new, 1))
                    self.assertEqual((self.file.read_bytes() == self.copy, self.litter(), self.document()["status"]), (True, [], "read"))

    def test_a_file_that_nobody_knows(self):
        self.stop(False, exchange, "_swap", 1, True)
        self.file.write_bytes(self.content + b"\n%")
        self.open_again()
        self.assertEqual((self.row()["state"], self.standing()["problem"]), ("stuck", exchange.STRANGE))
        self.assertEqual((self.file.read_bytes(), self.kept(), self.document()["sha256"]), (self.content + b"\n%", [self.content], digest(self.content + b"\n%")))

    def test_a_disk_that_is_not_there(self):
        self.stop(False, exchange, "_swap", 1, True)
        away = self.file.rename(LINKED / "longe.pdf")
        self.open_again()
        now = self.standing()
        self.assertEqual((now["problem"], now["halfway"], now["state"], self.document()["status"]), (exchange.AWAY, True, "replacing", "read"))
        away.rename(self.file)
        self.exchange()
        self.is_exchanged()

    def test_the_program_closes_while_it_reads(self):
        with mock.patch.object(queue, "closing", lambda: True), mock.patch.object(exchange, "parse_document", side_effect=queue._Halted):
            self.call("POST", self.url)
            exchange._thread.join(60)
        self.assertEqual((self.row()["state"], self.document()["status"]), ("reading", "reading"))
        self.open_again()
        self.is_exchanged()

    def test_synchronising_leaves_it_alone(self):
        self.stop(False, documents, "read_document")
        self.sync()
        self.assertEqual(self.document()["status"], "reading")
        self.open_again()
        self.is_exchanged()


if __name__ == "__main__":
    unittest.main()
