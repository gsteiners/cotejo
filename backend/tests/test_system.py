"""What depends on the system: each one is tried in both, by saying that the program is in the other."""

import os
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from app import db, system
from app.services import zotero
from app.services.ocr import tesseract
from tests import corpus
from tests.test_api import client


def inside(*names: str) -> Path:
    folder = Path(tempfile.mkdtemp(dir=db.DATA_DIR)).joinpath(*names)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


class TestDataFolder(unittest.TestCase):
    def setUp(self):
        self.root, self.home = inside(), inside()
        change = mock.patch.object(Path, "home", lambda: self.home)
        change.start()
        self.addCleanup(change.stop)

    def _in(self, windows: bool, **env: str) -> Path:
        with mock.patch.object(system, "WINDOWS", windows), mock.patch.dict(os.environ, env):
            for name in {"LOCALAPPDATA", "XDG_DATA_HOME"} - env.keys():
                os.environ.pop(name, None)
            return system.data_folder(self.root)

    def test_a_clone_keeps_them_in_its_own_folder(self):
        for windows in (True, False):
            self.assertEqual(self._in(windows, LOCALAPPDATA=str(self.home), XDG_DATA_HOME=str(self.home)), self.root / "data")

    def test_an_installed_one_keeps_them_apart_from_the_program(self):
        (self.root / system.INSTALLED).touch()
        self.assertEqual(self._in(True, LOCALAPPDATA=str(self.home / "L")), self.home / "L" / "Cotejo")
        self.assertEqual(self._in(True), self.home / "AppData" / "Local" / "Cotejo")
        self.assertEqual(self._in(False), self.home / ".local" / "share" / "cotejo")
        self.assertEqual(self._in(False, XDG_DATA_HOME="/outra"), Path("/outra/cotejo"))
        self.assertEqual(self._in(False, XDG_DATA_HOME="pela/metade"), self.home / ".local" / "share" / "cotejo")


class TestNewerDatabase(unittest.TestCase):
    def setUp(self):
        self.file = inside() / "t.db"
        change = mock.patch.object(db, "DB_PATH", self.file)
        change.start()
        self.addCleanup(change.stop)

    def test_is_refused_and_left_as_it_was(self):
        conn = sqlite3.connect(self.file)
        conn.execute("CREATE TABLE works (id INTEGER PRIMARY KEY, of_another_day TEXT)")
        conn.execute(f"PRAGMA user_version = {len(db.MIGRATIONS) + 1}")
        conn.commit()
        conn.close()
        before = self.file.read_bytes()
        with self.assertRaises(db.NewerDatabase) as raised:
            db.init_db()
        self.assertIn("atualize o programa", str(raised.exception))
        self.assertIn("update the program", str(raised.exception))
        self.assertEqual(self.file.read_bytes(), before)
        self.assertEqual([f.name for f in self.file.parent.iterdir()], ["t.db"])

    def test_one_of_this_version_opens_again(self):
        db.init_db()
        db.init_db()
        with db.db_session() as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], len(db.MIGRATIONS))


class TestZoteroOfLinux(unittest.TestCase):
    def setUp(self):
        self.home = inside()
        for change in (mock.patch.object(Path, "home", lambda: self.home), mock.patch.object(system, "WINDOWS", False), mock.patch.dict("os.environ", {"COTEJO_ZOTERO_DIR": ""})):
            change.start()
            self.addCleanup(change.stop)

    def _zotero(self, *own: str, data: str = "", library: Path = None, attachments: str = "") -> None:
        profile = self.home.joinpath(*own, ".zotero", "zotero", "x.default")
        profile.mkdir(parents=True)
        told = [("dataDir", data), ("baseAttachmentPath", attachments)]
        (profile / "prefs.js").write_text("".join(f'user_pref("extensions.zotero.{k}", {zotero.json.dumps(v)});\n' for k, v in told if v), "utf-8")
        if library:
            library.mkdir(parents=True)
            (library / "zotero.sqlite").touch()

    def _found(self) -> zotero.Folders:
        return zotero.folders({"zotero_dir": "", "zotero_attachments": ""})

    def test_that_of_zotero_org(self):
        self._zotero(data=str(self.home / "Livros"), library=self.home / "Livros", attachments="/media/anexos")
        self.assertEqual(self._found(), (self.home / "Livros", Path("/media/anexos")))

    def test_that_of_flatpak_says_a_folder_that_only_it_sees(self):
        own = (".var", "app", "org.zotero.Zotero")
        self._zotero(*own, data=str(self.home / "Zotero"), library=self.home.joinpath(*own, "Zotero"))
        self.assertEqual(self._found().data, self.home.joinpath(*own, "Zotero"))

    def test_that_of_flatpak_with_the_library_elsewhere(self):
        self._zotero(".var", "app", "org.zotero.Zotero", data=str(self.home / "Livros"), library=self.home / "Livros")
        self.assertEqual(self._found().data, self.home / "Livros")

    def test_that_of_snap(self):
        own = ("snap", "zotero-snap", "common")
        self._zotero(*own, library=self.home.joinpath(*own, "Zotero"))
        self.assertEqual(self._found().data, self.home.joinpath(*own, "Zotero"))

    def test_one_that_was_left_behind_does_not_hide_the_other(self):
        self._zotero(data=str(self.home / "Antiga"))
        self._zotero("snap", "zotero-snap", "common", library=self.home / "snap" / "zotero-snap" / "common" / "Zotero")
        self.assertEqual(self._found().data, self.home / "snap" / "zotero-snap" / "common" / "Zotero")

    def test_without_any_it_is_the_usual_one(self):
        self.assertEqual(self._found(), (self.home / "Zotero", None))


class TestLanguagesOfTesseract(unittest.TestCase):
    def setUp(self):
        self.program, self.languages = inside("bin") / "tesseract", inside("share", "tessdata")
        self.program.touch()
        for name in ("por", "eng", "osd"):
            (self.languages / f"{name}.traineddata").touch()
        for change in (mock.patch.object(tesseract, "SCOOP", inside()), mock.patch.dict(os.environ, {"COTEJO_TESSERACT": str(self.program)})):
            change.start()
            self.addCleanup(change.stop)
        os.environ.pop("TESSDATA_PREFIX", None)
        tesseract._asked.cache_clear()
        self.addCleanup(tesseract._asked.cache_clear)

    def _find(self, said: str) -> tesseract.Tool:
        with mock.patch.object(subprocess, "run", return_value=SimpleNamespace(stdout=said.encode())) as run:
            found = tesseract.find()
            self.assertEqual(tesseract.find(), found)
        self.assertEqual(run.call_count, 1)  # it is asked once, and not at each screen
        return found

    def test_are_where_it_says(self):
        found = self._find(f'List of available languages in "{self.languages}/" (3):\neng\nosd\npor\n')
        self.assertEqual((Path(found.folder), found.languages, found.problem), (self.languages, {"por", "eng"}, ""))

    def test_version_4_does_not_say_where(self):
        said = "List of available languages (1):\neng\n"
        with mock.patch.object(tesseract, "SHARES", ()):
            self.assertEqual(self._find(said).problem, tesseract.NO_LANGUAGES)
        tesseract._asked.cache_clear()
        ubuntu = inside("tesseract-ocr", "4.00", "tessdata")
        (ubuntu / "eng.traineddata").touch()
        with mock.patch.object(tesseract, "SHARES", (ubuntu.parents[2],)):
            self.assertEqual(Path(self._find(said).folder), ubuntu)


class TestSaid(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        corpus.load()

    def test_the_screen_knows_the_system(self):
        self.assertEqual(client().get("/api/bootstrap").json()["system"], system.NAME)


if __name__ == "__main__":
    unittest.main()
