"""Makes an invented library about the theatre, to show and to try Cotejo with nothing of anybody in it:

    cd backend; uv run python ../scripts/demo/make.py ../build/acervo      # a folder that is not there yet, or is empty

What goes in is only what somebody would have done: the PDFs are read by the program, and the citations are those that it found, with its mistakes. So this is
also a test of the engine (`tests/test_demo.py`). It is always the same: the books, the dates and the keys do not depend on the day nor on the computer, but for
the address of the folder of the dissertation, which the program keeps.

In the folder, `data` is what `COTEJO_DATA_DIR` asks for, with the dissertation inside it, in `dissertacao`. Nothing of it goes to git.

- `library.py`   the works, and the sentences that most of them are made of
- `texts/`       the works to be read from end to end, and the dissertation
- `books.py`, `press.py`, `chapters.py`    the PDFs, and the chapters in .docx
- `study.py`     the highlights, the codes and the rest of what was thought of it all
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from unittest import mock

HERE = Path(__file__).resolve().parent
NOBODY = "http://127.0.0.1:9"
Words = Tuple[int, int, int]  # the page, and where in its text something begins and ends


def isolated(folder: Path) -> Path:
    """Everything that Cotejo would reach outside goes to where nobody is, and the library to a new folder: never to one that has something."""
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        sys.exit(f"{folder} already has something in it: give a folder that is not there yet")
    data = folder / "data"
    data.mkdir(parents=True)
    for name in ("ZOTERO", "KOOFR", "DEEPL", "AI", "OPENALEX", "UPDATES"):
        os.environ[f"COTEJO_{name}_URL"] = NOBODY
    os.environ.update(COTEJO_DATA_DIR=str(data), COTEJO_OBSIDIAN_DIR="", COTEJO_ZOTERO_DIR=str(data / "no-zotero"), COTEJO_TABLET_DIR="none", COTEJO_TESSERACT="none")
    os.environ.pop("COTEJO_DB_PATH", None)
    sys.path[:0] = [str(HERE), str(HERE.parents[1] / "backend")]
    from app import db
    assert Path(db.DB_PATH).resolve().parent == data.resolve(), "app.db was imported before, and has another library"
    return data


class Clock(datetime):
    """The day on which each thing is said to have been done."""
    at = datetime(2026, 9, 14, 10)

    @classmethod
    def now(cls, tz: Any = None) -> datetime:
        return cls.at.replace(tzinfo=tz)


def _on(day: str, hour: int = 10) -> None:
    Clock.at = datetime.fromisoformat(f"{day} {hour:02}:00:00")


class Study:
    def __init__(self, data: Path):
        self.data, self.ids, self.documents, self.keys = data, {}, {}, 0

    def key(self, kind: str) -> str:
        """As those of Zotero, which has none of these works."""
        self.keys += 1
        return f"{kind}{self.keys:0{8 - len(kind)}}"

    # ------------------------------------------------------------------- the library

    def works(self, books: Dict[str, bytes]) -> None:
        from app.db import db_session
        from app.services.citations.identify import relink
        from app.services.ingestor import ingest_uploaded_pdf
        from library import SHELVES, WORKS

        for key, w in sorted(WORKS.items(), key=lambda kw: kw[1].year):  # the cited before those that cite them
            with db_session() as conn:
                self.ids[key] = ingest_uploaded_pdf(conn, f"{key}.pdf", books[key], w.title, w.author, w.year, w.publisher, True)["work_id"]
        with db_session() as conn:
            conn.executemany("INSERT INTO collections (key, name, parent_key) VALUES (?, ?, ?)", [(k, name, parent or None) for k, (name, parent) in SHELVES.items()])
            for key, work_id in self.ids.items():
                w = WORKS[key]
                conn.execute(
                    "UPDATE works SET work_type = ?, language = ?, zotero_key = ?, starred = ? WHERE id = ?",
                    (w.kind, w.language.upper(), self.key("OBRA"), key in ("restelo", "quillmoor", "serrado"), work_id),
                )
                conn.execute("INSERT INTO collection_works VALUES (?, ?)", (w.shelf, work_id))
                self.documents[key] = conn.execute("SELECT id FROM documents WHERE work_id = ?", (work_id,)).fetchone()[0]
                conn.execute("UPDATE documents SET zotero_key = ? WHERE id = ?", (self.key("PDF"), self.documents[key]))
            relink(conn)

    # ------------------------------------------------------------------- reading

    def find(self, conn: Any, key: str, words: str) -> Words:
        from app.services.pages import load_pages
        pattern = re.compile(r"\s+".join(map(re.escape, words.split())))
        for page in load_pages(conn, self.documents[key]):
            if m := pattern.search(page.text):
                return page.num, m.start(), m.end()
        raise LookupError(f"{key} does not say “{words}”")

    def mark(self, conn: Any, key: str, where: Words, color: str, codes: Any, comment: str = "", essential: bool = False) -> None:
        """A highlight as Zotero would have it, and not one waiting to be sent to it."""
        from app.db import insert_row
        from app.services import highlights
        doc = conn.execute("SELECT * FROM documents WHERE id = ?", (self.documents[key],)).fetchone()
        num, a, b = where
        tags = sorted([f"cod: {c}" for c in codes] + ["essencial"] * essential)
        insert_row(conn, "highlights", {
            "document_id": doc["id"], "zotero_key": self.key("NOTA"), "kind": "highlight", "color": color, "comment": comment, "tags_json": json.dumps(tags, ensure_ascii=False),
            **highlights._passage(conn, doc, (num, a), (num, b)),
        })

    def read(self) -> None:
        from app.db import db_session, insert_row
        from app.services import highlights, note_html
        from app.services.pages import load_pages
        from study import AT_MOST, BY_WORD, CODES, FIGURE, MARKS, NOTES

        with db_session() as conn:
            for key, marks in MARKS.items():
                for m in marks:
                    self.mark(conn, key, self.find(conn, key, m.words), *m[1:])
            for key in (k for k in self.ids if k not in MARKS):
                done = 0
                for page in load_pages(conn, self.documents[key]):
                    for m in re.finditer(r"[^.“”]{25,240}\.", page.text[page.body_start:page.body_end]):
                        found = next(((code, color) for pattern, code, color in BY_WORD if re.search(pattern, m[0], re.I)), None)
                        if found and done < AT_MOST and (m.start() + page.num + len(key)) % 3 and not re.search(r"\d\d|[A-Z]\w+ \(", m[0]):
                            start = page.body_start + m.start() + len(m[0]) - len(m[0].lstrip())
                            self.mark(conn, key, (page.num, start, page.body_start + m.end()), found[1], [found[0]])
                            done += 1
            key, caption, codes, comment = FIGURE
            doc = conn.execute("SELECT * FROM documents WHERE id = ?", (self.documents[key],)).fetchone()
            num, *_ = self.find(conn, key, caption)
            insert_row(conn, "highlights", {
                "document_id": doc["id"], "zotero_key": self.key("NOTA"), "kind": highlights.CROP, "color": "#2ea8e5", "comment": comment,
                "tags_json": json.dumps([f"cod: {c}" for c in sorted(codes)], ensure_ascii=False), **highlights._crop(conn, doc, num, self.picture(num)),
            })
            conn.executemany("INSERT INTO code_meta (key, color, memo, updated_at) VALUES (?, ?, ?, ?)", [(c, color, memo, int(Clock.at.timestamp() * 1000)) for c, (color, memo) in CODES.items()])
            for key, html in NOTES.items():
                written = note_html.clean(html)
                assert written.whole, f"the editor does not know all of the note of {key}"
                item = conn.execute("SELECT zotero_key FROM works WHERE id = ?", (self.ids[key],)).fetchone()[0]
                insert_row(conn, "reading_notes", {"zotero_key": self.key("LIDA"), "item_key": item, "base": written.html, "mine": written.html, "revision": 1, "tagged": 1, "changed_at": Clock.at.timestamp()})

    def picture(self, num: int) -> List[float]:
        import pymupdf
        file = next((self.data / "pdfs").glob("*quillmoor.pdf"))
        with pymupdf.open(file) as doc:
            return list(doc[num - 1].get_image_info()[0]["bbox"])

    # ------------------------------------------------------------------- what was checked, and thought

    def checked(self) -> None:
        """Three works were gone over, and a fourth is halfway. What the program is not sure of waits for whoever opens the demonstration."""
        from app.db import db_session
        from app.services import checking, corrections

        with db_session() as conn:
            # The program joined the title of this note with the name of its author. Nobody would confirm it so.
            wrong = conn.execute("SELECT id FROM citation_events WHERE citing_work_id = ? AND cited_title LIKE 'Crônicas do Largo Otávio%'", (self.ids["restelo"],)).fetchone()
            if wrong:
                corrections.update(conn, wrong["id"], {"cited_author_name": "Otávio Brejaúva", "cited_title": "Crônicas do Largo", "cited_year": 1911})
            for key, share in (("restelo", 1), ("pintassilgo", 1), ("quillmoor", 2), ("serrado", 2)):
                rows = conn.execute("SELECT id, confidence FROM citation_events WHERE citing_work_id = ? ORDER BY start_page, start_pos, id", (self.ids[key],)).fetchall()
                for n, r in enumerate(rows):
                    if r["confidence"] != "low" and n % share == 0:
                        corrections.confirm(conn, r["id"])
            checking.close(conn, self.ids["pintassilgo"])

    def thought(self) -> None:
        from app.db import db_session
        from app.routes import hypotheses, library
        from app.services import currents, vocabulary
        from study import BUNDLE, CURRENTS, HYPOTHESES, TERMS

        with db_session() as conn:
            made: Dict[str, Optional[int]] = {"": None}
            for name, parent, description, color, authors in CURRENTS:
                made[name] = currents.create(conn, name, description, color, made[parent])
                for author in authors:
                    currents.add(conn, made[name], author)
            for kind, entries in TERMS.items():
                for name, ways in entries.items():
                    vocabulary.save(conn, kind, name, ways.split(","))
        for title, claim, falls, evidence in HYPOTHESES:
            h = hypotheses.create(hypotheses.HypothesisCreate(title=title, claim=claim, falsification_criterion=falls))["id"]
            for side, key, words in evidence:
                pattern = f"%{words}%"
                with db_session() as conn:
                    marked = conn.execute("SELECT id FROM highlights WHERE document_id = ? AND text LIKE ?", (self.documents[key], pattern)).fetchone()
                    cited = conn.execute("SELECT id FROM citation_events WHERE citing_work_id = ? AND quote_passage LIKE ?", (self.ids[key], pattern)).fetchone()
                if marked:
                    hypotheses.add_highlights(h, hypotheses.HighlightsSet(ids=[marked[0]], side=side))
                elif cited:
                    hypotheses.set_evidence(h, hypotheses.EvidenceSet(event_id=cited[0], side=side))
                else:
                    raise LookupError(f"Nothing in {key} says “{words}”")
        name, description, items = BUNDLE
        bundle = library.create_bundle(library.BundleCreate(name=name, description=description))["id"]
        for key, note in items:
            library.put_bundle_item(bundle, library.BundleItem(work_id=self.ids[key], note=note))

    # ------------------------------------------------------------------- writing

    def write(self, pages: Any) -> None:
        """Two versions of the dissertation, with a snapshot of each, so that there is something to compare."""
        from app.db import db_session
        from app.services import anchors, dissertation, goals, manuscript, snapshots, through_lines
        from chapters import chapters
        from study import GOALS, LINES

        folder = self.data / "dissertacao"
        folder.mkdir()

        def save(version: int) -> Dict[str, bytes]:
            files = chapters(pages, version)
            for name, content in files.items():
                (folder / name).write_bytes(content)
            return files

        def place(conn: Any, chapter: str, begins: str) -> Dict[str, Any]:
            found = [p for p in anchors.paragraphs(conn, "", "")["items"] if p["chapter"].startswith(chapter) and p["excerpt"].startswith(begins)]
            if len(found) != 1:
                raise LookupError(f"{len(found)} paragraphs of {chapter} begin with “{begins}”")
            return {**{k: found[0][k] for k in ("chapter", "at", "section")}, "text": found[0]["excerpt"]}

        def add(only: Any) -> None:
            for title, note, state, chapter, begins, day in only:
                _on(day)
                with db_session() as conn:
                    goals.create(conn, {"title": title, "note": note, "state": state, **({"place": place(conn, chapter, begins)} if begins else {})})

        save(1)
        _on("2026-10-05", 18)
        with db_session() as conn:
            dissertation.choose(conn, folder=str(folder), divide="teatro")
            snapshots.keep(conn, "Primeira versão")
        add(g for g in GOALS if g[5] < "2026-11-01")
        files = save(2)
        _on("2026-11-09", 21)
        with db_session() as conn:
            snapshots.keep(conn, "Depois da orientação")
        add(g for g in GOALS if g[5] >= "2026-11-01")
        with db_session() as conn:
            goals.follow(conn)
            of = {"term": {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM vocabulary")}, "hypothesis": {r["title"]: r["id"] for r in conn.execute("SELECT id, title FROM hypotheses")}}
            for name, note, (kind, about), marks in LINES:
                line = through_lines.create(conn, {"name": name, "note": note, "anchor": {"kind": kind, "key": str(of[kind][about])}})
                for chapter, begins, role, said in marks:
                    through_lines.mark(conn, line, {"place": place(conn, chapter, begins), "role": role, "note": said})
            for name, content in files.items():
                manuscript.save(conn, name, manuscript.review(conn, content))


def make(folder: Path) -> Path:
    data = isolated(folder)
    import app.main  # noqa: F401  all the modules, for their clocks
    from app.db import db_session, init_db, rebuild_fts
    from app.services import highlights
    from books import all_books

    books, pages = all_books()
    study = Study(data)
    clocks = [mock.patch.object(m, "datetime", Clock) for name, m in list(sys.modules.items()) if name.startswith("app.") and getattr(m, "datetime", None) is datetime]
    for patch in (*clocks, mock.patch.object(highlights, "new_key", lambda: study.key("NOTA"))):
        patch.start()
    init_db()
    for step in (lambda: study.works(books), study.read, study.checked, study.thought, lambda: study.write(pages)):
        step()
        _on(f"{Clock.at:%Y-%m-%d}", 15)
    with db_session() as conn:
        rebuild_fts(conn)
    mock.patch.stopall()
    return data


if __name__ == "__main__":
    asked = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    asked.add_argument("folder", type=Path)
    made = make(asked.parse_args().folder.absolute())
    print(made)
