"""New versions: a GitHub of this computer has them (`packaging/github.py`), and nothing is installed. `packaging/prove.*` do it with the real packages."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from app import db, system
from app.db import db_session
from app.routes import program
from app.services import updates
from app.version import VERSION
from tests.test_api import client

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "packaging"))
import github  # noqa: E402

sys.path.pop(0)
NEW = "99.0.0"


class Updates(unittest.TestCase):
    def setUp(self):
        db.init_db()
        self.http = client()
        self.folder = Path(tempfile.mkdtemp(dir=db.DATA_DIR))
        self.root = self.folder / "program"
        self.root.mkdir()
        (self.root / system.INSTALLED).write_text(VERSION)
        self.released = self.folder / "released"
        self.released.mkdir()
        self.package = b"a package " * 100_000
        for name in (f"Cotejo-Setup-{NEW}.exe", f"cotejo_{NEW}_amd64.deb"):
            (self.released / name).write_bytes(self.package)
        self.site = github.open_at(self.released, NEW)
        threading.Thread(target=self.site.serve_forever, daemon=True).start()
        self.addCleanup(self.site.server_close)
        self.addCleanup(self.site.shutdown)
        kept = self.folder / "atualizacao"
        for change in (
            mock.patch.dict(os.environ, COTEJO_UPDATES_URL=f"http://127.0.0.1:{self.site.server_port}"),
            mock.patch.multiple(updates, ROOT_DIR=self.root, FOLDER=kept, _failed_at=None, _ready=None, _worker=None, _now={"state": "", "done": 0, "total": 0, "problem": ""}),
            mock.patch.object(updates.shutil, "which", lambda name: f"/usr/bin/{name}"),
        ):
            change.start()
            self.addCleanup(change.stop)
        self._set(None, None)
        self.addCleanup(self._set, None, None)
        self.addCleanup(program.arrange, None, None)

    def _set(self, found, on):
        with db_session() as conn:
            conn.execute("DELETE FROM app_settings WHERE key IN ('updates', ?)", (updates.FOUND,))
            for key, value in ((updates.FOUND, found and json.dumps(found)), ("updates", on)):
                if value is not None:
                    conn.execute("INSERT INTO app_settings (key, value) VALUES (?, ?)", (key, value))

    def _get(self):
        return self.http.get("/api/program/update").json()

    def _post(self, what, **body):
        return self.http.post(f"/api/program/update/{what}", json=body)

    def _bring(self):
        self._get()
        self.assertEqual(self._post("download").status_code, 200)
        updates._worker.join(20)
        return self._get()


class TestKnowing(Updates):
    def test_tells_of_a_new_one(self):
        said = self._get()
        self.assertEqual((said["version"], said["size"], said["able"], said["on"]), (NEW, len(self.package), True, True))
        self.assertEqual(said["notes"], "O que há de novo\n\n• Atualização pela tela")
        self.assertTrue(said["page"].endswith(f"gsteiners/cotejo/releases/tag/v{NEW}"))

    def test_asks_once_a_day(self):
        with mock.patch.object(updates, "_latest", wraps=updates._latest) as asked:
            self._get(), self._get()
            self.assertEqual(asked.call_count, 1)
            self._set({"version": "", "notes": "", "size": 0, "at": (datetime.now() - timedelta(hours=25)).isoformat()}, None)
            self.assertEqual(self._get()["version"], NEW)
            self.assertEqual(asked.call_count, 2)

    def test_switched_off_it_only_asks_when_told(self):
        self.assertEqual(self.http.post("/api/settings", json={"updates": "0"}).json()["updates"], "0")
        with mock.patch.object(updates, "_latest", wraps=updates._latest) as asked:
            said = self._get()
            self.assertEqual((asked.call_count, said["version"], said["on"]), (0, None, False))
            self.assertEqual(self._post("look").json()["version"], NEW)

    def test_a_clone_asks_nothing(self):
        (self.root / system.INSTALLED).unlink()
        with mock.patch.object(updates, "_latest") as asked:
            self.assertFalse(self._get()["installed"])
            self._post("look")
            asked.assert_not_called()
        self.assertEqual(self._post("download").status_code, 409)

    def test_the_same_or_an_older_one_is_no_news(self):
        for version in (VERSION, "0.9.12"):
            self._set({"version": version, "notes": "", "size": 1, "at": datetime.now().isoformat()}, None)
            self.assertIsNone(self._get()["version"])
        self.assertGreater(updates._order("1.10.0"), updates._order("1.9.0"))

    def test_none_was_published_yet(self):
        (self.released / "none").touch()
        said = self._post("look")
        self.assertEqual((said.status_code, said.json()["version"]), (200, None))

    def test_one_with_no_package_for_this_system(self):
        for f in self.released.iterdir():
            f.unlink()
        self.assertIsNone(self._get()["version"])

    def test_a_strange_answer_goes_nowhere(self):
        for tag in ("v1.2", "v9.9.9/../../x", "latest", "v99.0.0 "):
            with mock.patch.object(updates.httpx.Response, "json", lambda _: {"tag_name": tag, "assets": []}):
                self.assertEqual(updates._latest()["version"], "")

    def test_with_no_internet_it_says_so_only_when_asked(self):
        with mock.patch.dict(os.environ, COTEJO_UPDATES_URL="http://127.0.0.1:9"):
            with mock.patch.object(updates, "_latest", wraps=updates._latest) as asked:
                self.assertEqual((self._get()["version"], self._get()["problem"]), (None, ""))
                self.assertEqual(asked.call_count, 1)  # not at each page
            said = self._post("look")
            self.assertEqual(said.status_code, 409)
            self.assertIn("internet", said.json()["detail"])

    def test_only_this_computer_goes_in_the_place_of_github(self):
        with mock.patch.dict(os.environ, COTEJO_UPDATES_URL="http://example.com"), self.assertRaises(RuntimeError):
            updates._addresses()


class TestBringing(Updates):
    def test_brings_it_whole(self):
        said = self._bring()
        self.assertEqual((said["state"], said["done"], said["problem"]), ("ready", len(self.package), ""))
        file, = updates.FOLDER.iterdir()
        self.assertEqual(file.read_bytes(), self.package)
        self.assertEqual(file.name, updates._file(NEW))

    def test_a_spoiled_one_is_refused_and_deleted(self):
        (self.released / "wrong").touch()
        said = self._bring()
        self.assertEqual(said["state"], "")
        self.assertIn("estragado", said["problem"])
        self.assertEqual(list(updates.FOLDER.iterdir()), [])
        program.arrange(mock.Mock(), None)
        self.assertEqual(self._post("install").status_code, 409)
        (self.released / "wrong").unlink()
        self.assertEqual(self._bring()["state"], "ready")

    def test_one_with_no_sum_is_refused(self):
        with mock.patch.object(github.GitHub, "sums", lambda _: "x"):
            self.assertIn("soma", self._bring()["problem"])

    def test_closing_the_program_stops_it(self):
        with mock.patch.object(updates._stop, "is_set", lambda: True):
            self.assertEqual(self._bring()["state"], "")
        updates.clean()
        self.assertEqual(list(updates.FOLDER.iterdir()), [])

    def test_cleans_only_its_own(self):
        updates.FOLDER.mkdir()
        for name in ("mine.txt", updates._file(NEW), updates._file(VERSION), updates._file("0.9.0"), f"{updates._file(NEW)}.part"):
            (updates.FOLDER / name).touch()
        updates.clean()
        self.assertEqual({f.name for f in updates.FOLDER.iterdir()}, {"mine.txt", updates._file(NEW)})


class TestInstalling(Updates):
    def setUp(self):
        super().setUp()
        program.arrange(mock.Mock(), None)
        self.over = threading.Event()
        self.code = 1
        self.addCleanup(self.over.set)
        running = mock.Mock(wait=lambda: self.over.wait(20) and self.code)
        begin = mock.patch.object(updates.subprocess, "Popen", return_value=running)
        self.begun = begin.start()
        self.addCleanup(begin.stop)

    def _ended(self):
        self.over.set()
        until = time.monotonic() + 10
        while self._get()["state"] == "installing" and time.monotonic() < until:
            time.sleep(0.01)
        return self._get()

    def test_the_package_does_it(self):
        for windows in (True, False):
            with self.subTest(windows=windows), mock.patch.object(system, "WINDOWS", windows), mock.patch.object(subprocess, "CREATE_NO_WINDOW", 0, create=True):
                updates._now["state"] = ""
                self._bring()
                self.assertEqual(self._post("install").json()["state"], "installing")
                command, how = self.begun.call_args
                self.assertIn(str(updates.FOLDER / updates._file(NEW)), command[0])
                self.assertEqual("/ABRIR=1" in command[0], windows)
                self.assertEqual("pkexec" in " ".join(command[0]), not windows)
                self.assertEqual(how["cwd"], updates.FOLDER)
                updates._say(state="")

    def test_says_when_it_was_not_done(self):
        for self.code, word in ((126, "senha"), (1, "continua como estava")):
            self.over.clear()
            self._bring()
            self._post("install")
            said = self._ended()
            self.assertEqual(said["state"], "ready")  # to be tried again
            self.assertIn(word, said["problem"])

    def test_asks_before_leaving_something_halfway_and_only_once(self):
        self._bring()
        with mock.patch.object(program.exchange, "running", lambda: True):
            said = self._post("install").json()
            self.assertEqual((said["state"], len(said["doing"])), ("ready", 1))
            self.begun.assert_not_called()
            self.assertEqual(self._post("install", force=True).json()["state"], "installing")
            self.assertTrue(self.http.post("/api/program/stop", json={}).json()["stopping"])  # asked by the package
            self._ended()
            self.assertFalse(self.http.post("/api/program/stop", json={}).json()["stopping"])

    def test_one_changed_after_it_came_is_refused(self):
        self._bring()
        (updates.FOLDER / updates._file(NEW)).write_bytes(b"another")
        said = self._post("install")
        self.assertEqual(said.status_code, 409)
        self.begun.assert_not_called()
        self.assertEqual(self._bring()["state"], "ready")  # brought again

    def test_the_system_may_not_let_it_open(self):
        self._bring()
        self.begun.side_effect = OSError("blocked")
        said = self._post("install")
        self.assertEqual(said.status_code, 409)
        self.assertEqual(self._get()["state"], "ready")

    def test_without_pkexec_the_system_shows_the_package(self):
        with mock.patch.object(system, "WINDOWS", False), mock.patch.object(updates.shutil, "which", lambda name: None if name == "pkexec" else name), mock.patch.object(system, "open_folder") as shown:
            self._bring()
            self.assertEqual(self._post("install").json()["state"], "shown")
        shown.assert_called_once_with(updates.FOLDER / f"cotejo_{NEW}_amd64.deb")

    def test_one_in_a_terminal_is_not_changed_from_the_screen(self):
        program.arrange(None, None)
        self._bring()
        self.assertEqual(self._post("install").status_code, 409)

    def test_another_site_cannot_ask_for_it(self):
        for what in ("look", "download", "install"):
            self.assertEqual(self.http.post(f"/api/program/update/{what}", json={}, headers={"Origin": "http://example.com"}).status_code, 403)


@unittest.skipIf(system.WINDOWS, "a shell")
class TestShell(unittest.TestCase):
    """What goes on after the program is closed, with a `pkexec` and a `cotejo` of ours."""

    def _run(self, code, pid):
        folder = Path(tempfile.mkdtemp(dir=db.DATA_DIR))
        for name, text in (("pkexec", f'echo "$@"; exit {code}'), ("cotejo", f"echo opened >{folder}/opened")):
            (folder / name).write_text(f"#!/bin/sh\n{text}\n")
            (folder / name).chmod(0o755)
        ended = subprocess.run(["/bin/sh", "-c", updates._LINUX, "sh", "/x/a b.deb", str(folder / "said"), str(pid)], env={"PATH": f"{folder}:{os.environ['PATH']}"})
        return ended.returncode, (folder / "opened").exists(), (folder / "said").read_text()

    def test_opens_again_only_one_that_was_closed(self):
        gone = subprocess.Popen(["true"])
        gone.wait()
        self.assertEqual(self._run(0, gone.pid)[1], True)
        self.assertEqual(self._run(100, gone.pid)[1], True)
        code, opened, said = self._run(126, os.getpid())
        self.assertEqual((code, opened), (126, False))
        self.assertIn("install -y -o DPkg::Lock::Timeout=120 /x/a b.deb", said)


del Updates  # only what the others share


if __name__ == "__main__":
    unittest.main()
