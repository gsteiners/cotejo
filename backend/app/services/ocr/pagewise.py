"""The bad pages of a scanned PDF, one by one: `quality.py` reads only five and says how the book is, and one with a good text may have some that nobody can read,
as a table printed on its side.

There are two ways to find them:

  by the words    after each reading, by itself and without reading any picture. In a page that was read wrong, most words are in no other page of the book
                  (`odd`). It takes a moment, and only points: a page in Latin is odd too, and so the screen says that they *seem* illegible. An empty page
                  also has such words, those of its other side seen through the paper, but there is nothing in it to read: the picture tells (`pdf.is_blank`).
  by the picture  when the user asks, every page is read again by Tesseract and compared, as `quality.py` does with its five. That takes minutes, so what
                  is known of each page is saved at once, and pausing or closing the program loses nothing.

What the picture says of a page wins over its words, but not when it could not be read there either: those stay in the list (`_seems_bad`).

The first is kept in `odd_pages`, by document and reading; the second in `page_checks`, by the SHA-256 of the file, and what the user asked for in `page_jobs`.
The limit of the words comes from the 39 scanned books of a real library, in which it points to 19 pages of six of them. All of them were looked at.
"""

import json
import logging
import re
import sqlite3
import threading
from collections import Counter
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from app.db import db_session
from app.services import documents, pdf
from app.services.ocr import quality, queue, tesseract

log = logging.getLogger(__name__)
WORDS_VERSION = 1  # raise it when `odd`, or what is taken for an empty page, changes: every book is then looked at again
ALONE = 0.5  # how many of the words of a page are in no other
TIMES = 2  # and how many times more than in the page in the middle of the book: in a text of a few pages, many words are in one alone
FEW = 30  # words: a page with fewer says nothing
READERS = 2  # pages at once: with more, the computer would be slow for who is working in it
GIVE_UP = 3  # pages in a row that could not be read
USUAL = 2.0  # seconds a page, until some are done

Row = Dict[str, Any]


# --------------------------------------------------------------------------- by the words


def odd(texts: Mapping[int, str]) -> Dict[int, float]:
    """The pages that seem to have been read wrong, and how many of their words are in no other. The cover is left out."""
    pages = {num: re.findall(r"[^\W\d_]{3,}", text.lower()) for num, text in texts.items()}
    seen = Counter(word for words in pages.values() for word in set(words))
    alone = {num: sum(seen[w] == 1 for w in words) / len(words) for num, words in pages.items() if len(words) >= FEW}
    limit = max(ALONE, TIMES * median(alone.values())) if alone else 0
    return {num: round(share, 2) for num, share in alone.items() if share >= limit and num != 1}


def _look_at_words(doc: sqlite3.Row) -> None:
    with db_session() as conn:
        texts = dict(conn.execute("SELECT page_num, text FROM pages WHERE document_id = ?", (doc["id"],)).fetchall())
        file = documents.resolve_document(conn, doc)
    found: Dict[int, float] = {}
    try:
        found = odd(texts)
        if found and file:
            with queue.lent() as apart:
                found = {num: share for num, share in found.items() if not apart(pdf.is_blank, file, num)}
    except Exception:  # with a page that cannot be drawn, it is better to point to one too many
        if _stopping.is_set():
            return
        log.exception("looking at the words of document %s", doc["id"])
    with db_session() as conn:
        if conn.execute("SELECT 1 FROM documents WHERE id = ?", (doc["id"],)).fetchone():
            conn.execute("INSERT OR REPLACE INTO odd_pages (document_id, readings, version, pages_json) VALUES (?, ?, ?, ?)", (doc["id"], doc["readings"], WORDS_VERSION, json.dumps(found)))


# --------------------------------------------------------------------------- by the picture


def _check(job: sqlite3.Row, tool: tesseract.Tool) -> bool:
    """Reads the pages that are left. False when it was stopped before the end."""
    with db_session() as conn:
        doc = conn.execute("SELECT d.*, w.language FROM documents d JOIN works w ON w.id = d.work_id WHERE d.id = ?", (job["document_id"],)).fetchone()
        file = doc and documents.resolve_document(conn, doc)
    if not file:
        raise ValueError("O arquivo não está no caminho indicado.")
    if documents.sha256(file) != job["sha256"]:
        raise ValueError("O arquivo mudou depois da leitura. Sincronize com o Zotero.")
    with queue.lent() as apart:
        texts = apart(pdf.texts_of, file)
        with db_session() as conn:
            conn.execute("UPDATE page_jobs SET pages = ? WHERE document_id = ?", (len(texts), job["document_id"]))
            done = {r[0] for r in conn.execute("SELECT page_num FROM page_checks WHERE sha256 = ? AND version = ?", (job["sha256"], quality.VERSION))}
        codes = quality.reading_in(texts, doc["language"], tool)[1]
        return _go_through(file, texts, [n for n in range(1, len(texts) + 1) if n not in done], job["sha256"], tool, codes, apart)


def _go_through(file: Path, texts: Sequence[str], left: List[int], digest: str, tool: tesseract.Tool, codes: Sequence[str], apart: Callable[..., Any]) -> bool:
    failed: List[Exception] = []  # in a row
    errors: List[Exception] = []
    lock = threading.Lock()

    def work() -> None:
        while not (_stopping.is_set() or _halt.is_set() or errors):
            if queue.is_working():  # it reads two pages at once already
                _halt.wait(2)
                continue
            with lock:
                if not left:
                    return
                num = left.pop(0)
            try:
                try:
                    found = quality.compare(file, tool, codes, texts[num - 1], num, apart)
                except ValueError as e:
                    if _stopping.is_set():
                        return
                    with lock:
                        failed.append(e)
                        if len(failed) >= GIVE_UP:
                            raise
                    found = quality.Compared(why="failed")
                else:
                    with lock:
                        failed.clear()
                with db_session() as conn:
                    conn.execute(
                        "INSERT OR REPLACE INTO page_checks (sha256, page_num, version, score, ours, theirs, why) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (digest, num, quality.VERSION, found.score, found.ours, found.theirs, found.why),
                    )
                _pace(1)
            except Exception as e:
                errors.append(e)
                return

    _pace(0)
    workers = [threading.Thread(target=work, name="pagewise-page", daemon=True) for _ in range(READERS)]
    for w in workers:
        w.start()
    for w in workers:
        w.join()
    if _stopping.is_set() or _halt.is_set():
        return False
    if errors:
        with db_session() as conn:  # those before the last one that failed are to be tried again too
            conn.execute("DELETE FROM page_checks WHERE sha256 = ? AND why = 'failed'", (digest,))
        raise errors[0]
    return True


# --------------------------------------------------------------------------- the thread

_lock = threading.Lock()
_thread: Optional[threading.Thread] = None
_stopping = threading.Event()
_halt = threading.Event()  # the work being checked was paused, or is gone
_now = 0  # the document whose pages are being read
_begun: Tuple[float, int] = (0.0, 0)  # since when, and how many pages were read since then


def _pace(done: int) -> None:
    global _begun
    with _lock:
        _begun = (_begun[0], _begun[1] + done) if done else (datetime.now().timestamp(), 0)


JOBS = "FROM page_jobs j JOIN documents d ON d.id = j.document_id AND d.sha256 = j.sha256"


def _next() -> Optional[Tuple[str, sqlite3.Row, tesseract.Tool]]:
    """What is to be done, first the words, as they take a moment. None ends the thread, under the lock so that `start` cannot miss it."""
    global _thread, _now
    with _lock:
        _now = 0
        _halt.clear()
        with db_session() as conn:
            if not _stopping.is_set():
                tool = quality.tool_of(conn)
                doc = conn.execute(
                    f"""SELECT d.* {quality.MAIN.replace(' WHERE', ' JOIN text_quality q ON q.sha256 = d.sha256 AND q.scanned = 1 LEFT JOIN odd_pages o ON o.document_id = d.id WHERE')}
                        AND (o.document_id IS NULL OR o.readings != d.readings OR o.version != ?) ORDER BY d.id LIMIT 1""", (WORDS_VERSION,)
                ).fetchone()
                if doc:
                    return "words", doc, tool
                job = None if tool.problem else conn.execute(f"SELECT j.* {JOBS} WHERE j.state = 'waiting' AND j.paused = 0 AND d.status = 'read' ORDER BY j.asked_at, j.document_id LIMIT 1").fetchone()
                if job:
                    _now = job["document_id"]
                    return "pictures", job, tool
        _thread = None
        return None


def _work() -> None:
    while taken := _next():
        kind, row, tool = taken
        if kind == "words":
            _look_at_words(row)
            continue
        ended: Optional[Tuple[str, str]] = None
        try:
            if _check(row, tool):
                ended = "done", ""
        except Exception as e:
            if not (_stopping.is_set() or _halt.is_set()):
                if not isinstance(e, ValueError):
                    log.exception("the pages of document %s", row["document_id"])
                ended = "failed", str(e) if isinstance(e, ValueError) else f"Não consegui ler o arquivo: {e or type(e).__name__}"
        if ended:
            with db_session() as conn:
                conn.execute("UPDATE page_jobs SET state = ?, problem = ?, ended_at = ? WHERE document_id = ?", (*ended, f"{datetime.now():%Y-%m-%d %H:%M}", row["document_id"]))


def start() -> None:
    """Goes on with what there is to do, in the background, and stops the work being checked if it was paused or is gone. To be called after what changed is saved."""
    global _thread
    with _lock:
        if _now:
            with db_session() as conn:
                if not conn.execute(f"SELECT 1 {JOBS} WHERE j.document_id = ? AND j.paused = 0", (_now,)).fetchone():
                    _halt.set()
        if _thread is None or not _thread.is_alive():
            _stopping.clear()
            _thread = threading.Thread(target=_work, name="pagewise", daemon=True)
            _thread.start()


def stop() -> None:
    """When the program closes: the pages being read are read again when it opens."""
    _stopping.set()
    _halt.set()


# --------------------------------------------------------------------------- what the user asks


def _of_work(conn: sqlite3.Connection, work_id: int) -> sqlite3.Row:
    doc = conn.execute(f"SELECT d.*, w.title {quality.MAIN} AND w.id = ?", (work_id,)).fetchone()
    if not doc:
        raise ValueError("Esta obra não tem um PDF lido para verificar.")
    return doc


def ask(conn: sqlite3.Connection, work_id: int) -> None:
    """Has all the pages of a work compared with their pictures, or goes on with one that stopped. After the end, it begins again."""
    if problem := quality.tool_of(conn).problem:
        raise ValueError(problem)
    doc = _of_work(conn, work_id)
    known = quality.measured(conn, doc["sha256"])
    if known and not known.scanned:
        raise ValueError("Este PDF nasceu com texto: não há imagem das páginas para comparar.")
    if not doc["sha256"] or not documents.resolve_document(conn, doc):
        raise ValueError("O arquivo não está no caminho indicado.")
    job = conn.execute("SELECT * FROM page_jobs WHERE document_id = ? AND sha256 = ?", (doc["id"], doc["sha256"])).fetchone()
    if job and job["state"] == "done":
        conn.execute("DELETE FROM page_checks WHERE sha256 = ?", (doc["sha256"],))
    conn.execute(
        "INSERT OR REPLACE INTO page_jobs (document_id, sha256, state, paused, problem, pages, asked_at, ended_at) VALUES (?, ?, 'waiting', 0, '', ?, ?, '')",
        (doc["id"], doc["sha256"], job["pages"] if job else 0, f"{datetime.now():%Y-%m-%d %H:%M:%S}"),
    )


def pause(conn: sqlite3.Connection, work_id: int, paused: bool) -> None:
    if not conn.execute("UPDATE page_jobs SET paused = ? WHERE document_id = ? AND state = 'waiting'", (paused, _of_work(conn, work_id)["id"])).rowcount:
        raise ValueError("As páginas desta obra não estão sendo verificadas.")


# --------------------------------------------------------------------------- what is known


def _seems_bad(check: Optional[sqlite3.Row], is_odd: bool) -> bool:
    return check["score"] < quality.BAD if check and check["score"] is not None else is_odd


def _known(conn: sqlite3.Connection, doc: sqlite3.Row) -> Tuple[Dict[int, float], Dict[int, sqlite3.Row]]:
    """Of the pages of a document, those with odd words and those compared with their pictures."""
    words = conn.execute("SELECT pages_json FROM odd_pages WHERE document_id = ? AND readings = ?", (doc["id"], doc["readings"])).fetchone()
    checks = conn.execute("SELECT * FROM page_checks WHERE sha256 = ? AND version = ?", (doc["sha256"], quality.VERSION)).fetchall() if doc["sha256"] else []
    return {int(n): share for n, share in json.loads(words["pages_json"]).items()} if words else {}, {r["page_num"]: r for r in checks}


def _job_of(conn: sqlite3.Connection, doc: sqlite3.Row, checks: Mapping[int, sqlite3.Row]) -> Optional[Row]:
    job = conn.execute("SELECT * FROM page_jobs WHERE document_id = ? AND sha256 = ?", (doc["id"], doc["sha256"])).fetchone()
    if not job:
        return None
    current, (since, done) = doc["id"] == _now, _begun
    pace = (datetime.now().timestamp() - since) / done if current and done >= 2 * READERS else USUAL
    scores = [c["score"] for c in checks.values() if c["score"] is not None]
    return {
        "state": "working" if current and job["state"] == "waiting" else job["state"], "paused": bool(job["paused"]), "problem": job["problem"], "ended_at": job["ended_at"],
        "pages": job["pages"], "done": len(checks), "seconds_left": round(max(0, job["pages"] - len(checks)) * pace) if job["pages"] else None, "held": current and queue.is_working(),
        "bad": sum(s < quality.BAD for s in scores), "fair": sum(quality.BAD <= s < quality.GOOD for s in scores), "left_out": len(checks) - len(scores),
    }


def progress(conn: sqlite3.Connection) -> Row:
    """What `quality.progress` says, and of each work the pages that seem bad and how the comparing of all of them goes (`by_page`)."""
    found, works = quality.progress(conn), {}
    for doc in conn.execute(
        f"""SELECT d.* {quality.MAIN} AND (EXISTS (SELECT 1 FROM odd_pages WHERE document_id = d.id AND pages_json != '{{}}') OR EXISTS (SELECT 1 FROM page_jobs WHERE document_id = d.id AND sha256 = d.sha256))"""
    ).fetchall():
        words, checks = _known(conn, doc)
        printed = dict(conn.execute("SELECT page_num, printed_page FROM pages WHERE document_id = ?", (doc["id"],)).fetchall())
        works[doc["work_id"]] = {
            "seem_bad": [{"page_num": n, "printed_page": printed.get(n, "")} for n in sorted({*words, *checks}) if _seems_bad(checks.get(n), n in words)],
            "check": _job_of(conn, doc, checks),
        }
    return {**found, "by_page": works, "running": found["running"] or bool(_thread and _thread.is_alive())}


def bad_ones(conn: sqlite3.Connection, work_id: int) -> List[int]:
    """The pages of a scanned work that seem bad, by what is known of them until now."""
    doc = _of_work(conn, work_id)
    words, checks = _known(conn, doc)
    return [num for num, in conn.execute("SELECT page_num FROM pages WHERE document_id = ? ORDER BY page_num", (doc["id"],)) if _seems_bad(checks.get(num), num in words)]


def of_work(conn: sqlite3.Connection, work_id: int) -> Row:
    """Its pages, the worst first: those that seem bad and could not be compared, then the others by how much they agree with the picture, and last those that say nothing."""
    doc = _of_work(conn, work_id)
    words, checks = _known(conn, doc)
    pages = []
    for num, printed in conn.execute("SELECT page_num, printed_page FROM pages WHERE document_id = ?", (doc["id"],)).fetchall():
        check = checks.get(num)
        pages.append({"page_num": num, "printed_page": printed, "score": check["score"] if check else None, "why": check["why"] if check else "", "checked": bool(check), "seems_bad": _seems_bad(check, num in words)})
    pages.sort(key=lambda p: (p["score"] is None and not p["seems_bad"], p["score"] or 0, p["page_num"]))
    return {"title": doc["title"], "document_id": doc["id"], "pages": pages, "check": _job_of(conn, doc, checks)}
