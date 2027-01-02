"""The invented library of `scripts/demo`, made from nothing in another process: what the engine reads in it, and that it is always the same and only itself."""

import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path

from tests import FOLDER

KINDS = {"archive": 48, "law": 1, "letter": 5, "newspaper": 32, "work": 279}
SURE = {"high": 344, "low": 4, "medium": 17}
NOTES, HERE, APUD = 335, 210, 15  # notes, citations of a work that is in the library, and those that come through another
MAKE = Path(__file__).resolve().parents[2] / "scripts" / "demo" / "make.py"
if MAKE.is_file():
    sys.path.append(str(MAKE.parent))
    import publish


def made(folder: Path) -> subprocess.Popen:
    # Without what isolates these tests: it must isolate itself.
    env = {k: v for k, v in os.environ.items() if not k.startswith("COTEJO_")}
    return subprocess.Popen([sys.executable, str(MAKE), str(folder)], env={**env, "PYTHONIOENCODING": "utf-8"}, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


@unittest.skipUnless(MAKE.is_file(), "the packages do not have the scripts")
class TestDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(dir=FOLDER))
        cls.folders = [cls.root / "one", cls.root / "two"]
        for p in [made(f) for f in cls.folders]:
            said = p.communicate(timeout=300)[0].decode("utf-8", "replace")
            if p.returncode:
                raise AssertionError(said)
        cls.conn = sqlite3.connect(cls.folders[0] / "data" / "meu_acervo.db")
        cls.addClassCleanup(shutil.rmtree, cls.root, True)
        cls.addClassCleanup(cls.conn.close)

    def count(self, sql: str) -> dict:
        return dict(self.conn.execute(sql).fetchall())

    def one(self, sql: str) -> int:
        return self.conn.execute(sql).fetchone()[0]

    def test_what_the_engine_finds(self):
        """Not by hand, so a change in the engine changes these numbers: look at what changed before writing them again."""
        self.assertEqual(self.count("SELECT cited_kind, COUNT(*) FROM citation_events GROUP BY 1"), KINDS)
        self.assertEqual(self.count("SELECT confidence, COUNT(*) FROM citation_events GROUP BY 1"), SURE)
        self.assertEqual(self.one("SELECT COUNT(*) FROM notes"), NOTES)
        self.assertEqual(self.one("SELECT COUNT(*) FROM citation_events WHERE cited_work_id IS NOT NULL"), HERE)
        self.assertEqual(self.one("SELECT COUNT(*) FROM citation_events WHERE via_source_id IS NOT NULL"), APUD)

    def test_every_page_has_its_number(self):
        for work, numbers in self.conn.execute("SELECT document_id, GROUP_CONCAT(printed_page) FROM (SELECT * FROM pages ORDER BY document_id, page_num) GROUP BY 1").fetchall():
            self.assertEqual(numbers.split(","), [str(11 + n) for n in range(numbers.count(",") + 1)], work)

    def test_there_is_something_of_each_thing(self):
        for table in ("highlights", "code_meta", "collections", "schools", "school_members", "vocabulary", "hypotheses", "reading_notes", "bundles", "closings", "revision_goals", "through_lines", "dissertation_snapshots"):
            self.assertGreater(self.one(f"SELECT COUNT(*) FROM {table}"), 1 if table not in ("bundles", "closings") else 0, table)
        self.assertEqual(self.count("SELECT kind, 1 FROM highlights GROUP BY 1"), {"highlight": 1, "image": 1})
        for stance in ("builds_on", "criticizes", "comparison"):
            self.assertGreater(self.one(f"SELECT COUNT(*) FROM citation_events WHERE stance = '{stance}'"), 10, stance)
        self.assertEqual(self.one("SELECT COUNT(*) FROM highlight_queue"), 0, "nothing waits to go to a Zotero")

    def test_the_reviewer_finds_the_mistakes_of_the_second_chapter(self):
        found = {name: json.loads(review) for name, review in self.conn.execute("SELECT name, review_json FROM manuscripts")}
        self.assertEqual({name: sorted(f["kind"] for f in r["findings"]) for name, r in found.items()}, {
            "1 A casa.docx": [], "2 A noite.docx": ["apud", "citation_format", "no_page", "no_reference", "not_cited"], "3 A estrada.docx": [],
        })
        self.assertEqual(sorted(q["status"] for r in found.values() for q in r["quotes"]), ["page"] + ["same"] * 8 + ["words"])
        self.assertFalse(any(r["zotero"] for r in found.values()), "the Zotero of this computer was read")

    def test_it_is_always_the_same(self):
        def files(folder: Path) -> dict:
            return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob("*") if p.suffix in (".pdf", ".docx")}

        def rows(folder: Path) -> list:
            # The address of the folder is all that is kept of the computer, in more than one way of writing it.
            with closing(sqlite3.connect(folder / "data" / "meu_acervo.db")) as conn:
                text = "\n".join(conn.iterdump())
            for way in (str(folder), folder.as_posix()):
                for written in (way, way.replace("\\", "\\\\")):
                    text = re.sub(re.escape(written), "@", text, flags=re.I)
            return text.splitlines()

        one, two = self.folders
        self.assertEqual(files(one), files(two))
        self.assertEqual(len(files(one)), 19)
        self.assertEqual(rows(one), rows(two))

    def test_a_folder_with_something_is_refused(self):
        process = made(self.folders[0])
        self.assertIn("already has something", process.communicate(timeout=60)[0].decode("utf-8", "replace"))
        self.assertEqual(process.returncode, 1)
        self.assertEqual(self.one("SELECT COUNT(*) FROM works"), 16)

    def test_the_program_in_the_browser(self):
        """What `frontend/prove/demo.ts` does in a real one, without it: no route may fail for what a browser does not have."""
        data = self.root / "browser"
        shutil.copytree(self.folders[1] / "data", data)
        env = {k: v for k, v in os.environ.items() if not k.startswith("COTEJO_")}
        done = subprocess.run([sys.executable, str(Path(__file__).with_name("in_browser.py"))], env={**env, "COTEJO_DATA_DIR": str(data), "PYTHONIOENCODING": "utf-8"},
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-3000:])
        said = json.loads(done.stdout)
        self.assertEqual({route: status for route, status in said["read"].items() if status >= 500}, {})
        self.assertGreater(sum(status == 200 for status in said["read"].values()), 80)
        self.assertEqual(said["useless"], [], "what is refused has another address by now")
        for status, words in said["refused"]:
            self.assertEqual((status, json.loads(words)["detail"]), (409, "This only works in the installed program. This is a demonstration, in the browser."))
        self.assertEqual((said["key"], said["language"], said["waiting"]), (409, 200, 0))
        self.assertEqual(tuple(said["widths"]), publish.WIDTHS)

    def test_nothing_of_this_computer_is_published(self):
        data, site = self.root / "published", self.root / "site"
        shutil.copytree(self.folders[1] / "data", data)
        site.mkdir()

        def pack(database: Path) -> None:
            with zipfile.ZipFile(site / "library.zip", "w") as z:
                z.write(database, "meu_acervo.db")

        pack(data / "meu_acervo.db")
        with self.assertRaisesRegex(SystemExit, "in this computer"):
            publish._guard(site, [self.folders[1]])
        packed, begin = publish.library(data)  # the library says where it was made, and not where this copy is
        self.assertEqual(sorted(begin), ["en", "pt"])
        publish.moved(data / "meu_acervo.db", self.folders[1] / "data")
        pack(data / "meu_acervo.db")
        publish._guard(site, [self.folders[1]])
        with closing(sqlite3.connect(data / "meu_acervo.db")) as conn:
            self.assertEqual(conn.execute("SELECT value FROM app_settings WHERE key = 'dissertation'").fetchone()[0].count(publish.WHERE), 1)
            conn.execute("UPDATE works SET title = 'Um livro de verdade' WHERE id = 1")
            conn.commit()
        pack(data / "meu_acervo.db")
        with self.assertRaisesRegex(SystemExit, "not only the one"):
            publish._guard(site, [self.folders[1]])


if __name__ == "__main__":
    unittest.main()
