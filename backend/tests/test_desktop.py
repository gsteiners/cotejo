"""Opening with no terminal and closing from the screen. `RealTest` opens the program itself, in another process and with data of its own."""

import http.client
import json
import logging
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from app import db, desktop, system
from app.routes import program
from app.services import maxqda
from tests.test_api import client

BACKEND = Path(__file__).resolve().parents[1]


def free_port() -> int:
    """One with others free after it."""
    with closing(socket.socket()) as s:
        s.bind((desktop.HOST, 0))
        return s.getsockname()[1]


class TestRoute(unittest.TestCase):
    def setUp(self):
        self.end = mock.Mock()
        self.http = client()
        self.addCleanup(program.arrange, None, None)

    def test_one_in_a_terminal_is_not_closed_from_the_screen(self):
        self.assertFalse(self.http.get("/api/program").json()["closable"])
        self.assertEqual(self.http.post("/api/program/stop", json={}).status_code, 409)

    def test_closes(self):
        program.arrange(self.end, None)
        said = self.http.get("/api/program").json()
        self.assertTrue(said["closable"])
        self.assertEqual((said["name"], Path(said["folder"])), ("Cotejo", db.DATA_DIR.resolve()))
        self.assertEqual(self.http.post("/api/program/stop", json={}).json(), {"stopping": True, "doing": []})
        self.end.assert_called_once()

    def test_asks_before_leaving_something_halfway(self):
        program.arrange(self.end, None)
        with mock.patch.object(program.exchange, "running", lambda: True), mock.patch.dict(maxqda._progress, running=True):
            said = self.http.post("/api/program/stop", json={}).json()
            self.assertFalse(said["stopping"])
            self.assertEqual(len(said["doing"]), 2)
            self.end.assert_not_called()
            self.assertTrue(self.http.post("/api/program/stop", json={"force": True}).json()["stopping"])
        self.end.assert_called_once()

    def test_another_site_cannot_close_it(self):
        program.arrange(self.end, None)
        self.assertEqual(self.http.post("/api/program/stop", json={}, headers={"Origin": "http://example.com"}).status_code, 403)
        self.end.assert_not_called()

    def test_shows_the_folder_of_the_data(self):
        with mock.patch.object(system, "open_folder") as shown:
            self.assertTrue(self.http.post("/api/program/folder").json()["opened"])
        shown.assert_called_once_with(db.DATA_DIR)

    def test_what_is_kept_outside_has_the_usual_port(self):
        self.assertEqual(program.home("http://127.0.0.1:8123"), "http://127.0.0.1:8123")
        program.arrange(self.end, 8000)
        self.assertEqual(program.home("http://127.0.0.1:8001"), "http://127.0.0.1:8000")


class TestLog(unittest.TestCase):
    def _said(self, e: Exception) -> str:
        try:
            raise e
        except Exception:
            return desktop.Lines("%(message)s").format(logging.LogRecord("x", logging.ERROR, "", 0, "reading", (), sys.exc_info()))

    def test_has_no_words_of_the_user(self):
        said = self._said(ValueError("a plateia ouviu o ensaio"))
        self.assertNotIn("plateia", said)
        self.assertIn("ValueError", said)
        self.assertIn("_said", said)  # where it was

    def test_has_what_the_system_says(self):
        self.assertIn("database is locked", self._said(sqlite3.OperationalError("database is locked")))

    def test_neither_in_what_came_before(self):
        passage = "a plateia"
        try:
            try:
                raise KeyError(passage)
            except KeyError as e:
                raise OSError("disk full") from e
        except OSError:
            said = desktop.Lines().formatException(sys.exc_info())
        self.assertIn("disk full", said)
        self.assertIn("KeyError", said)
        self.assertNotIn("plateia", said)


class TestPorts(unittest.TestCase):
    def setUp(self):
        for name, value in {"PORT": free_port(), "OTHERS": 5}.items():
            change = mock.patch.object(desktop, name, value)
            change.start()
            self.addCleanup(change.stop)
        self.taken = desktop.take(desktop.PORT)
        self.addCleanup(self.taken.close)

    def _with(self, there):
        with mock.patch.object(desktop, "who", lambda port, seconds=3: there):
            s, port = desktop.find_port()
        if s:
            s.close()
        return bool(s), port - desktop.PORT

    def test_one_that_is_taken_is_not_taken_again(self):
        self.assertIsNone(desktop.take(desktop.PORT))

    def test_another_when_another_program_has_it(self):
        ours, after = self._with(None)
        self.assertTrue(ours)
        self.assertGreater(after, 0)

    def test_another_when_the_cotejo_there_has_another_library(self):
        self.assertTrue(self._with({"name": "Cotejo", "library": "of somebody else"})[0])

    def test_that_of_the_same_library_is_shown(self):
        self.assertEqual(self._with({"name": "Cotejo", "library": program.library()}), (False, 0))

    def test_never_beside_one_that_does_not_say_its_library(self):
        with self.assertRaises(desktop.Problem):
            self._with({"name": "Cotejo", "library": ""})


class TestHold(unittest.TestCase):
    def test_only_one_has_it_and_anybody_reads_it(self):
        file = Path(tempfile.mkdtemp(dir=db.DATA_DIR)) / "t.aberto"
        first = system.hold(file)
        first.write(b"{}")
        self.assertIsNone(system.hold(file))
        self.assertEqual(file.read_bytes(), b"{}")
        first.close()
        again = system.hold(file)
        self.assertIsNotNone(again)
        again.close()


class TestEnd(unittest.TestCase):
    def test_none_is_open(self):
        self.assertTrue(desktop.end())

    def test_the_user_lets_it_finish(self):
        with mock.patch.object(system, "hold", lambda file: None), mock.patch.object(desktop, "told", lambda seconds: {"port": 1, "pid": 0}), \
             mock.patch.object(desktop, "_ask_to_end", return_value={"stopping": False, "doing": ["Um PDF está sendo trocado no Zotero."]}) as asked, \
             mock.patch.object(system, "ask", return_value=False):
            self.assertFalse(desktop.end())
        asked.assert_called_once_with(1, False)

    def test_the_installer_knows_that_it_is_still_open(self):
        with mock.patch.object(desktop, "choose_language"), mock.patch.object(system, "tell") as told:
            for how, code in (({"return_value": True}, 0), ({"return_value": False}, desktop.OPEN_STILL), ({"side_effect": desktop.Problem("Não respondeu.")}, desktop.OPEN_STILL)):
                with mock.patch.object(desktop, "end", **how):
                    self.assertEqual(desktop.main(["--encerrar"]), code)
        told.assert_called_once_with("Não respondeu.")


class RealTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(dir=db.DATA_DIR))
        self.port = free_port()
        self.opened = self.folder / "opened"
        self.opened.mkdir()
        self.running = []
        browser = self.folder / "browser.py"  # in the place of that of the user
        browser.write_text("import os, sys\nopen(os.path.join(sys.argv[1], str(os.getpid())), 'w').write(sys.argv[2])\n", "utf-8")  # a file for each, as two may come at once
        self.env = {**os.environ, "COTEJO_DATA_DIR": str(self.folder), "COTEJO_PORT": str(self.port), "COTEJO_KOOFR_URL": "http://127.0.0.1:9", "COTEJO_OBSIDIAN_DIR": str(self.folder / "cofre"),
                    "BROWSER": " ".join(f'"{Path(p).as_posix()}"' for p in (sys.executable, browser, self.opened)) + " %s"}
        self.env.pop("COTEJO_DB_PATH", None)
        self.addCleanup(lambda: [p.kill() for p in self.running if p.poll() is None])

    def _run(self, *args: str) -> subprocess.Popen:
        p = subprocess.Popen([sys.executable, "-m", "app.desktop", *args], cwd=BACKEND, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.running.append(p)
        return p

    def _ask(self, method: str, path: str, body: str = ""):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        try:
            conn.request(method, path, body, {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{self.port}"})
            return json.loads(conn.getresponse().read())
        finally:
            conn.close()

    def _shown(self, times: int) -> None:
        until = time.monotonic() + 60
        while time.monotonic() < until:
            if len(list(self.opened.iterdir())) >= times:
                return
            time.sleep(0.05)
        self.fail("the page was not opened")

    def test_two_clicks_one_program_and_it_closes(self):
        both = [self._run(), self._run()]
        self._shown(2)
        self.assertEqual({f.read_text() for f in self.opened.iterdir()} - {""}, {f"http://127.0.0.1:{self.port}/"})
        until = time.monotonic() + 30
        while all(p.poll() is None for p in both) and time.monotonic() < until:
            time.sleep(0.05)
        self.assertEqual([p.poll() for p in both].count(None), 1)
        self.assertTrue(self._ask("GET", "/api/program")["closable"])
        self.assertTrue(self._ask("POST", "/api/program/stop", "{}")["stopping"])
        self.assertEqual([p.wait(30) for p in both], [0, 0])
        # Again, over the same library, and closed from outside.
        third = self._run()
        self._shown(3)
        self.assertEqual(self._run("--encerrar").wait(60), 0)
        self.assertEqual(third.wait(5), 0)
        log = (self.folder / "logs" / "cotejo.log").read_text("utf-8")
        self.assertEqual(log.count("closed"), 2)
        self.assertNotIn("ERROR", log)

    def test_a_click_while_it_closes_opens_it_again(self):
        first = self._run()
        self._shown(1)
        with socket.create_connection(("127.0.0.1", self.port)) as slow:  # a request that never ends, which holds the closing for some seconds
            slow.sendall(f"POST /api/program/stop HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nOrigin: http://127.0.0.1:{self.port}\r\nContent-Type: application/json\r\nContent-Length: 9\r\n\r\n{{".encode())
            self.assertTrue(self._ask("POST", "/api/program/stop", "{}")["stopping"])
            second = self._run()
            time.sleep(1)
            self.assertIsNone(first.poll(), "it closed too soon to try this")
            self._shown(2)
        self.assertEqual(first.wait(5), 0)
        self.assertIsNone(second.poll())
        self.assertEqual(self._run("--encerrar").wait(60), 0)
        self.assertEqual(second.wait(5), 0)
