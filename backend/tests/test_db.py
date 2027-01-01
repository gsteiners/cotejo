"""Migrations and stored PDF paths."""

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import db


class TestMigrations(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(dir=db.DATA_DIR))
        (self.dir / "pdfs").mkdir()
        for name, value in (("DATA_DIR", self.dir), ("PDF_DIR", self.dir / "pdfs"), ("DB_PATH", self.dir / "t.db")):
            p = mock.patch.object(db, name, value)
            p.start()
            self.addCleanup(p.stop)

    def _old_database(self, *paths):
        conn = sqlite3.connect(self.dir / "t.db")
        conn.executescript(db.SCHEMA_SQL)
        for i, p in enumerate(paths):
            conn.execute("INSERT INTO works (bib_key, title, slug, year, pdf_path) VALUES (?, 't', ?, 2000, ?)", (f"k{i}", f"s{i}", p))
        conn.commit()
        conn.close()

    def _paths(self):
        with db.db_session() as conn:
            return [r["path"] for r in conn.execute("SELECT path FROM documents ORDER BY id")]

    def test_path_from_a_moved_project_becomes_relative(self):
        (self.dir / "pdfs" / "book.pdf").write_bytes(b"%PDF-")
        gone = r"C:\elsewhere\data\pdfs\gone.pdf"
        self._old_database(r"C:\old\place\data\pdfs\book.pdf", gone, "")
        db.init_db()
        self.assertEqual(self._paths(), ["pdfs/book.pdf", gone])
        self.assertEqual(db.resolve_upload("pdfs/book.pdf"), (self.dir / "pdfs" / "book.pdf").resolve())
        self.assertIsNone(db.resolve_upload(gone))

    def test_migrations_run_once_and_back_up_first(self):
        self._old_database("")
        db.init_db()
        db.init_db()
        self.assertEqual(len(list((self.dir / "backups").glob("*.db"))), 1)
        with db.db_session() as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], len(db.MIGRATIONS))

    def test_printed_page_leaves_the_explanation(self):
        self._old_database("")
        conn = sqlite3.connect(self.dir / "t.db")
        conn.execute("ALTER TABLE citation_events DROP COLUMN printed_page")
        for text in (
            "Endnote 42 · Chapter 1 · p. 37 · primary source (archive)",
            "Endnote 3 · Notes · PDF p. 9 · secondary literature · note marker not found in body text",
            "Detected explicit citation",
        ):
            conn.execute("INSERT INTO citation_events (citing_work_id, cited_author_name, cited_title, explanation) VALUES (1, 'a', 't', ?)", (text,))
        conn.commit()
        conn.close()
        db.init_db()
        with db.db_session() as conn:
            rows = [tuple(r) for r in conn.execute("SELECT printed_page, explanation FROM citation_events ORDER BY id")]
        self.assertEqual(rows, [
            ("37", "Nota 42 · Chapter 1 · fonte primária (arquivo)"),
            ("", "Nota 3 · Notes · bibliografia · chamada não encontrada no texto"),
            ("", "Detected explicit citation"),
        ])

    def test_files_already_read_go_back_to_the_queue_for_their_positions(self):
        self._old_database("", "")
        conn = sqlite3.connect(self.dir / "t.db")
        conn.row_factory = sqlite3.Row
        for migrate in db.MIGRATIONS[:4]:
            migrate(conn)
        conn.execute("PRAGMA user_version = 4")
        conn.executemany(
            "INSERT INTO documents (work_id, source, path, format, is_main, status, error) VALUES (?, 'zotero', '', ?, ?, ?, ?)",
            [(1, "pdf", 1, "read", ""), (1, "epub", 0, "stored", ""), (2, "epub", 0, "stored", ""), (1, "pdf", 0, "stored", "")],
        )
        conn.commit()
        conn.close()
        db.init_db()
        with db.db_session() as conn:
            self.assertEqual([tuple(r) for r in conn.execute("SELECT is_main, status FROM documents ORDER BY id")],
                             [(1, "pending"), (0, "stored"), (1, "pending"), (0, "stored")])

    def test_the_boards_there_are_get_a_key(self):
        self._old_database("")
        conn = sqlite3.connect(self.dir / "t.db")
        conn.executescript(db.SCHEMA_SQL)
        conn.executemany("INSERT INTO boards (file) VALUES (?)", [("a",), ("b",)])
        conn.commit()
        conn.close()
        db.init_db()
        with db.db_session() as conn:
            keys = [r[0] for r in conn.execute("SELECT key FROM boards")]
        db.init_db()
        with db.db_session() as conn:
            self.assertEqual([r[0] for r in conn.execute("SELECT key FROM boards")], keys)
        self.assertEqual((len(set(keys)), {len(k) for k in keys}), (2, {32}))

    def test_an_exchange_in_force_says_what_its_copy_has(self):
        self._old_database("")
        conn = sqlite3.connect(self.dir / "t.db")
        conn.row_factory = sqlite3.Row
        for migrate in db.MIGRATIONS[:20]:
            migrate(conn)
        conn.execute("PRAGMA user_version = 20")
        conn.executemany("INSERT INTO documents (id, work_id, source, path, format, zotero_key) VALUES (?, 1, 'zotero', '', 'pdf', ?)", [(7, "A"), (8, "B"), (9, "C")])
        conn.executemany("INSERT INTO pdf_exchanges (attachment_key, title, state, target, old_sha256, new_sha256, at) VALUES (?, 't', ?, '', ?, ?, '')", [
            ("A", "done", "a0", "a1"), ("B", "undone", "b0", "b1"), ("C", "done", "c0", "c1"), ("gone", "done", "d0", "d1"),
        ])
        conn.executemany("INSERT INTO ocr_jobs (document_id, sha256, state, todo_json) VALUES (?, ?, ?, ?)", [(7, "a0", "ready", "[3, 4]"), (8, "b0", "failed", "[1]")])
        conn.commit()
        conn.close()
        for n in (7, 8):  # there is none of the third: nobody corrected anything in it
            (self.dir / "ocr" / str(n)).mkdir(parents=True)
            (self.dir / "ocr" / str(n) / "escrito.json").write_text('{"3": "x"}', "utf-8")
        db.init_db()
        with db.db_session() as conn:
            rows = [tuple(r) for r in conn.execute("SELECT from_sha256, written_json FROM pdf_exchanges ORDER BY id")]
            self.assertEqual([tuple(r) for r in conn.execute("SELECT asked_json, done_json FROM ocr_jobs ORDER BY document_id")], [("", "[3, 4]"), ("", "[]")])
        self.assertEqual(rows, [("a0", '{"3": "x", "pages": [3, 4]}'), ("b0", "{}"), ("c0", "{}"), ("d0", "{}")])

    def test_deleting_a_source_does_not_go_through_all_the_citations(self):
        self._old_database("")
        db.init_db()
        with db.db_session() as conn:
            columns = [r["from"] for r in conn.execute("PRAGMA foreign_key_list(citation_events)") if r["table"] == "cited_sources"]
            self.assertEqual(sorted(columns), ["cited_source_id", "via_source_id"])
            for column in columns:
                plan = " ".join(r["detail"] for r in conn.execute(f"EXPLAIN QUERY PLAN SELECT id FROM citation_events WHERE {column} = 1"))
                self.assertIn("USING", plan, column)

    def test_unused_tables_go_only_when_empty(self):
        self._old_database("")
        conn = sqlite3.connect(self.dir / "t.db")
        conn.execute("CREATE TABLE cohorts (id INTEGER)")
        conn.execute("CREATE TABLE triage_items (id INTEGER)")
        conn.execute("INSERT INTO triage_items VALUES (1)")
        conn.execute("CREATE TABLE iclr_drafts (title TEXT, abstract TEXT, sections_json TEXT)")
        conn.execute("INSERT INTO iclr_drafts VALUES ('Untitled manuscript', '', '[]')")
        conn.commit()
        conn.close()
        db.init_db()
        with db.db_session() as conn:
            names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master")}
        self.assertEqual(names & {"cohorts", "triage_items", "iclr_drafts"}, {"triage_items"})

    def test_new_database_makes_no_backup(self):
        db.init_db()
        self.assertFalse((self.dir / "backups").exists())

    def test_an_upload_outside_the_folder_is_refused(self):
        (self.dir / "secret.pdf").write_bytes(b"%PDF-")
        self.assertIsNone(db.resolve_upload("secret.pdf"))
        self.assertIsNone(db.resolve_upload("pdfs/../secret.pdf"))
        self.assertIsNone(db.resolve_upload(str(self.dir / "secret.pdf")))


if __name__ == "__main__":
    unittest.main()
