"""The highlights that another program kept inside a PDF, as Edge, Acrobat or a reader of a tablet do.

Zotero only knows of them after the file is opened in its reader, and says nothing of the others: a work read outside Zotero would look as if it had no
highlights. So they are read here from the file itself. The steps, for each PDF that came from Zotero:

  1. `read` takes the highlights and underlines of the file, with their boxes as Zotero would have them, and the words under these;
  2. they are kept in `embedded_marks`, with the size and the date of the file, and are only read again when it changes;
  3. `add` puts them in the mirror, `highlights`, beside those of Zotero, as `embedded` ones, which may be seen and not changed. One that Zotero has too, in the
     same place, is left out: when the file is opened there, or its annotations are imported, ours give way.

A file may have been imported in Zotero before we ever looked inside it, and its highlights would pass for new ones. `note_taken_out` knows them by the
date of the file: Zotero takes them out of it, and writes it again, right after making its own.

Their keys begin with 0, which those of Zotero never do (`is_ours`), and come from the place, so that a new reading gives the same ones.

Reading is done by one thread, in the background, when the program opens and after each synchronisation or reading: `start`. The files are never changed.
"""

import hashlib
import json
import logging
import multiprocessing
import re
import signal
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Set, Tuple

from app.db import db_session, insert_row
from app.services import documents, highlights, pdf, reviewing
from app.services.pages import Page, passage_text

log = logging.getLogger(__name__)
VERSION = 1  # raise it when `read` changes: every file is then read again
SECONDS = 600
DEFAULT_COLOR = "#ffd400"
LETTERS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

State = Dict[str, Any]


# --------------------------------------------------------------------------- one file


def is_ours(key: str) -> bool:
    return key.startswith("0")


def read(file: Path) -> List[State]:
    """The highlights inside a file, in the columns of `highlights.STATE`, in the order of the text."""
    found = []
    for page, marks in pdf.marked_pages(file):
        for kind, rects, comment, color in marks:
            where = {"pageIndex": page.num - 1, "rects": rects}
            under = _words_under(page, where)
            text = " ".join(passage_text([page], (page.num, page.words[a].start), (page.num, page.words[b].end)) for a, b in under)
            letters = re.sub(r"\W", "", text)
            found.append({
                "kind": kind, "text": text, "color": color or DEFAULT_COLOR, "tags_json": "[]",
                "comment": "" if letters and re.sub(r"\W", "", comment) == letters else comment,  # some programs write there what is highlighted
                **highlights._placed(page, page.words[under[0][0]].start if under else 0, where),
            })
    once = {(m["kind"], m["position_json"], m["comment"]): m for m in found}
    return sorted(once.values(), key=lambda m: m["sort_index"])


def _words_under(page: Page, where: Mapping[str, Any]) -> List[Tuple[int, int]]:
    """The words of a highlight, as stretches of the text: the first and the last of each."""
    placed = highlights.place_on({"kind": highlights.CROP, "position_json": json.dumps(where)}, page, None)
    under = {w.start for w in highlights.words_under(page, placed["boxes"])} if placed else set()
    stretches: List[Tuple[int, int]] = []
    for n, w in enumerate(page.words):
        if w.start in under:
            stretches[-1:] = [(stretches[-1][0], n)] if stretches and stretches[-1][1] == n - 1 else [*stretches[-1:], (n, n)]
    return stretches


def _key(attachment: str, mark: State) -> str:
    number = int.from_bytes(hashlib.sha256("|".join((attachment, mark["kind"], mark["position_json"], mark["comment"])).encode()).digest()[:8])
    key = ""
    for _ in range(7):
        number, n = divmod(number, len(LETTERS))
        key += LETTERS[n]
    return f"0{key}"


# --------------------------------------------------------------------------- in the mirror


def add(conn: sqlite3.Connection, document_id: int, attachment: str, found: Mapping[str, State]) -> Dict[str, State]:
    """The highlights of a file, by key, as Zotero has them, and with them those inside the file that Zotero does not have."""
    row = conn.execute("SELECT marks_json FROM embedded_marks WHERE document_id = ?", (document_id,)).fetchone()
    marks = json.loads(row[0]) if row else []
    if not marks:
        return dict(found)
    known: Dict[int, List[State]] = {}
    for h in found.values():
        known.setdefault(h["page_num"], []).append(h)
    printed = dict(conn.execute("SELECT page_num, printed_page FROM pages WHERE document_id = ? AND printed_page != ''", (document_id,)).fetchall())
    ours = {
        _key(attachment, m): {**m, "page_label": printed.get(m["page_num"], m["page_label"])}
        for m in marks if not any(reviewing.same_place(m, h) for h in known.get(m["page_num"], ()))
    }
    return {**found, **{key: {"zotero_key": key, **m, "embedded": 1} for key, m in ours.items()}}


def _show(conn: sqlite3.Connection, doc: sqlite3.Row) -> None:
    """Brings the mirror up to date with what was read of a file."""
    here = {r["zotero_key"]: dict(r) for r in conn.execute("SELECT * FROM highlights WHERE document_id = ?", (doc["id"],))}
    wanted = {k: h for k, h in add(conn, doc["id"], doc["zotero_key"], {k: h for k, h in here.items() if not is_ours(k)}).items() if is_ours(k)}
    conn.executemany("DELETE FROM highlights WHERE id = ?", [(h["id"],) for k, h in here.items() if is_ours(k) and k not in wanted])
    for key, h in wanted.items():
        if key not in here:
            insert_row(conn, "highlights", {**h, "document_id": doc["id"]})
        elif any(here[key][c] != v for c, v in h.items()):
            conn.execute(f"UPDATE highlights SET {', '.join(f'{c} = ?' for c in h)} WHERE id = ?", [*h.values(), here[key]["id"]])


def _made_at_once(ages: List[float]) -> int:
    """
    Of highlights made these seconds before their file was written, how many Zotero took out of it: it makes over fifty in a second, which nobody does by
    hand, and writes the file at the end. `ages` is in order, and what is counted is its beginning.
    """
    return max((n for n, age in enumerate(ages, 1) if age <= 3 + n / 20), default=0)


def note_taken_out(conn: sqlite3.Connection) -> None:
    """The highlights that Zotero took out of a file are old, though it dates them from that day."""
    for d in conn.execute("SELECT * FROM documents WHERE source = 'zotero' AND format = 'pdf' AND missing = 0").fetchall():
        made = conn.execute(
            """SELECT zotero_key, added_at FROM highlights JOIN highlight_reviews USING (zotero_key)
               WHERE document_id = ? AND embedded = 0 AND old = 0 AND added_at != ''
                 AND zotero_key NOT IN (SELECT c.key FROM highlight_edits e, json_each(e.changes_json) c WHERE e.work_id = ? AND e.action = 'create')""",  # those made here
            (d["id"], d["work_id"]),
        ).fetchall()
        file = documents.resolve_document(conn, d) if made else None
        if not file:
            continue
        written = file.stat().st_mtime
        ages = sorted((written - datetime.fromisoformat(m["added_at"]).replace(tzinfo=timezone.utc).timestamp(), m["zotero_key"]) for m in made)
        ages = [(age, key) for age, key in ages if age >= 0]
        taken = _made_at_once([age for age, _ in ages])
        conn.executemany("UPDATE highlight_reviews SET old = 1 WHERE zotero_key = ?", [(key,) for _, key in ages[:taken]])


# --------------------------------------------------------------------------- the queue

_lock = threading.Lock()
_thread: Optional[threading.Thread] = None
_again = False  # something was asked for while the thread was looking
_stopping = threading.Event()
_pool: Any = None  # one process, alive while there are files to read
_left = 0
_failed: Set[Tuple[int, Path, int, int]] = set()  # they are tried again when the program opens, or when they change


def _begin() -> None:
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # the server closes this process itself


def _read_apart(file: Path) -> List[State]:
    """PyMuPDF lets nothing else of Python run while it works, so it does it in another process."""
    global _pool
    if _pool is None:
        _pool = multiprocessing.get_context("spawn").Pool(1, _begin)
    try:
        return _pool.apply_async(read, (file,)).get(SECONDS)
    except multiprocessing.TimeoutError as e:
        _close_pool()
        raise ValueError("A leitura deste arquivo demorou demais e foi interrompida.") from e


def _close_pool() -> None:
    global _pool
    pool, _pool = _pool, None
    if pool:
        pool.terminate()


def _changed() -> List[Tuple[int, Path, int, int]]:
    """The files not read yet, or that are not as they were."""
    found = []
    with db_session() as conn:
        for d in conn.execute(
            """SELECT d.*, m.size AS had_size, m.mtime AS had_mtime, m.version FROM documents d LEFT JOIN embedded_marks m ON m.document_id = d.id
               WHERE d.source = 'zotero' AND d.format = 'pdf' AND d.missing = 0 ORDER BY d.is_main DESC, d.id"""
        ).fetchall():
            file = documents.resolve_document(conn, d)
            stat = file.stat() if file else None
            if stat and (stat.st_size, stat.st_mtime_ns, VERSION) != (d["had_size"], d["had_mtime"], d["version"]):
                found.append((d["id"], file, stat.st_size, stat.st_mtime_ns))
    return [f for f in found if f not in _failed]


def _look(document_id: int, file: Path, size: int, mtime: int) -> None:
    try:
        marks = _read_apart(file)
    except Exception as e:  # a damaged file can fail in many ways, and one may be open in another program: what was known of it stays
        if not _stopping.is_set():
            _failed.add((document_id, file, size, mtime))
            log.warning("the highlights inside document %s were not read: %s", document_id, e)
        return
    with highlights.mirror_lock, db_session() as conn:
        doc = conn.execute("SELECT * FROM documents WHERE id = ?", (document_id,)).fetchone()
        if doc:  # it may have been deleted meanwhile
            conn.execute(
                "INSERT OR REPLACE INTO embedded_marks (document_id, size, mtime, version, marks_json) VALUES (?, ?, ?, ?, ?)",
                (document_id, size, mtime, VERSION, json.dumps(marks, ensure_ascii=False)),
            )
            _show(conn, doc)


def _work() -> None:
    global _thread, _again, _left
    while True:
        with _lock:
            _again = False
        try:
            files = _changed()
            for n, file in enumerate(files):
                _left = len(files) - n
                if _stopping.is_set():
                    break
                _look(*file)
        except Exception:
            log.exception("looking for highlights inside the files")
        with _lock:
            _left = 0
            if _again and not _stopping.is_set():
                continue
            _close_pool()
            _thread = None
            return


def start() -> None:
    """Looks inside the files that are new or changed, in the background. If that is already happening, it looks once more at the end."""
    global _thread, _again
    with _lock:
        _again = True
        if _thread is None or not _thread.is_alive():
            _stopping.clear()
            _thread = threading.Thread(target=_work, name="embedded", daemon=True)
            _thread.start()


def stop() -> None:
    """When the program closes: what was not read is read when it opens."""
    _stopping.set()
    _close_pool()


def left() -> int:
    """How many files are still to be looked at."""
    return _left
