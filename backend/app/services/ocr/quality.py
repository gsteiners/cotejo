"""Whether the text inside a scanned PDF can be trusted: a few pages are read again from their pictures, and the two are compared.

Counting known words would not do, as it blames a book for quoting Latin. The steps, for each file:

  1. its pages are taken: three spread through the book, and two among those with most notes, which often are in another language or in small type;
  2. if none of the first is a picture, the file was born digital, and there is nothing to measure;
  3. Tesseract reads the picture of each, in the language of the book and in English;
  4. the score of a page is how many words the two have in common, whatever their order, as columns may be read in another one. That of the book is the
     page in the middle, so that one odd page, as a table or a stained one, does not decide it.

The result goes with the SHA-256 of the file (`text_quality`), so one measured before it is imported is not measured again, and one that changes is. What it means is
said by `state_of` when it is asked for, and not stored. The limits come from the 39 scanned books of a real library: one with a useless text had 53%, one with
mistakes in every page 88%, one with good text and bad notes 93% and 79%, and all the others over 94%, with notes over 92%.

Everything is done by one thread, in the background: first the files the user asked for (`_ask`), then, if the setting `text_quality` is on, the main PDF of each work,
after the reading queue is empty. Without Tesseract nothing happens, and `progress` says why. When it ends, `pagewise.py` looks for the bad pages of each book.
"""

import json
import logging
import multiprocessing
import re
import signal
import sqlite3
import threading
from collections import Counter
from datetime import datetime
from pathlib import Path
from statistics import mean, median
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

from app.db import db_session
from app.services import documents, pdf, zotero
from app.services.citations.engine import language_of
from app.services.llm_provider import get_settings
from app.services.ocr import tesseract

log = logging.getLogger(__name__)
VERSION = 1  # raise it when the measure changes: every file is then measured again
GOOD, BAD = 0.90, 0.75
GOOD_NOTES = 0.85  # Tesseract itself makes more mistakes in small type
FEW = 40  # words: a page with fewer, as one with a picture or a title, says nothing
DRAW_SECONDS = 120
SPREAD = (0.2, 0.5, 0.8)
NAMES = {"PT": "português", "EN": "inglês", "ES": "espanhol", "FR": "francês", "DE": "alemão", "IT": "italiano"}
UNSURE = 60  # when half of what Tesseract reads in a page is under this, as in a table that lies on its side, it is not the one to judge
NOTE_RE = re.compile(r"^\W{0,2}(\d{1,3})[^\w\n]{1,3}(?=[^\W\d])", re.M)  # a line that begins with a number, as `35. AUTHOR, Title`
BROKEN_RE = re.compile("[-\u00ad\u2010\u00ac]\\s*\n\\s*")  # a word that goes on in the next line

Row = Dict[str, Any]


# --------------------------------------------------------------------------- one file


class Measured(NamedTuple):
    scanned: bool
    score: Optional[float] = None
    notes: Optional[float] = None
    pages: Sequence[Tuple[int, float, bool, int, int]] = ()  # as in `pages_json`
    language: str = ""


def words_of(text: str) -> List[str]:
    return re.findall(r"[^\W\d_]{2,}", BROKEN_RE.sub("", text).lower())


def agreement(ours: Sequence[str], theirs: Sequence[str]) -> float:
    """From 0 to 1, how much of two texts is the same, whatever the order."""
    return 2 * (Counter(ours) & Counter(theirs)).total() / max(1, len(ours) + len(theirs))


def _written(seen: Sequence[tesseract.Seen]) -> str:
    text, last = "", None
    for w in seen:
        text += ("" if last is None else " " if w.line == last else "\n") + w.text
        last = w.line
    return text


def _notes_in(text: str) -> int:
    """How many lines seem to be notes: numbered, and one after the other. Tables, prices and contents have numbers too, but not in order."""
    numbers = [int(n) for n in NOTE_RE.findall(text)]
    after = sum(0 < b - a <= 3 for a, b in zip(numbers, numbers[1:]))  # some are lost in a bad text
    return after if after >= len(numbers) * 0.4 else 0


def choose(texts: Sequence[str]) -> Tuple[List[List[int]], List[int]]:
    """The pages to look at: for each of three points of the book, one and those that may take its place; and those with most notes."""
    lengths = [len(t.strip()) for t in texts]
    full = sorted(lengths)[int(len(lengths) * 0.8)]
    wordy = [n for n, size in enumerate(lengths, 1) if size > 300 and size >= full / 2]
    if len(wordy) < len(texts) / 3:  # there is hardly any text, which is what is to be known
        wordy = list(range(1, len(texts) + 1))
    begins = sorted({int(len(wordy) * at) for at in SPREAD})
    spread = [wordy[a:min(a + 4, b)] for a, b in zip(begins, [*begins[1:], len(wordy)])]
    counts = {n: _notes_in(texts[n - 1]) for n in wordy}
    first_ones = {some[0] for some in spread}
    return spread, [n for n in sorted(counts, key=lambda n: -counts[n]) if counts[n] >= 2 and n not in first_ones][:2]


Apart = Callable[..., Any]  # runs what draws in another process


def _here(work: Callable[..., Any], *args: Any) -> Any:
    return work(*args)


def reading_in(texts: Sequence[str], language: str, tool: tesseract.Tool) -> Tuple[str, List[str]]:
    """The language of a book, by its own text or by what Zotero says, and those that Tesseract is to read it in."""
    language = language_of("\n".join(texts[len(texts) // 4:])[:60000]) or language
    if language and tesseract.CODES.get(language) not in tool.languages:
        raise tesseract.TesseractError(f"Falta no Tesseract o idioma desta obra: {NAMES.get(language, language)}.")
    wanted = {tesseract.CODES[language], "eng"} if language else {"por", "eng"}
    return language, sorted(wanted & tool.languages, key=lambda c: c != tesseract.CODES.get(language)) or sorted(tool.languages)[:1]


class Compared(NamedTuple):
    score: Optional[float] = None  # None when it says nothing, and `why`: `digital` (it is no picture), `few` (words), `unsure` (nor could Tesseract read it) or `failed`
    ours: int = 0  # words
    theirs: int = 0
    why: str = ""


def compare(file: Path, tool: tesseract.Tool, codes: Sequence[str], text: str, num: int, apart: Apart) -> Compared:
    """A page read again from its picture, and compared."""
    if not apart(pdf.is_scanned, file, num):
        return Compared(why="digital")
    picture, dpi = apart(pdf.picture_to_read, file, num)
    seen = tesseract.read(tool, picture, codes, dpi)
    ours, theirs = words_of(text), words_of(_written(seen))
    why = "few" if len(theirs) < FEW else "unsure" if median(w.sure for w in seen) < UNSURE else ""
    return Compared(None if why else round(agreement(ours, theirs), 3), len(ours), len(theirs), why)


def _look(file: Path, tool: tesseract.Tool, codes: Sequence[str], text: str, num: int, for_notes: bool, apart: Apart) -> Optional[Tuple[int, float, bool, int, int]]:
    """The same, as it is kept. None when it says nothing."""
    c = compare(file, tool, codes, text, num, apart)
    return None if c.score is None else (num, c.score, for_notes, c.ours, c.theirs)


def measure(file: Path, tool: tesseract.Tool, language: str = "", apart: Apart = _here) -> Measured:
    """Reads the pages and compares. `language` is the one Zotero says, for a file whose own text does not tell."""
    texts = apart(pdf.texts_of, file)
    spread, noted = choose(texts)
    if not any(apart(pdf.is_scanned, file, some[0]) for some in spread):
        return Measured(False)
    language, codes = reading_in(texts, language, tool)

    def look(num: int, for_notes: bool) -> Optional[Tuple[int, float, bool, int, int]]:
        return _look(file, tool, codes, texts[num - 1], num, for_notes, apart)

    pages = [p for some in spread if (p := next((found for n in some if (found := look(n, False))), None))]
    if not pages:
        raise tesseract.TesseractError("Não achei nas imagens deste PDF páginas com texto que eu possa comparar.")
    return _summed(pages + [p for n in noted if n not in {q[0] for q in pages} and (p := look(n, True))], language)


def _summed(pages: Sequence[Tuple[int, float, bool, int, int]], language: str) -> Measured:
    notes = [p[1] for p in pages if p[2]]
    return Measured(True, median(p[1] for p in pages if not p[2]), mean(notes) if notes else None, sorted(pages), language)


def measure_as(file: Path, tool: tesseract.Tool, before: Measured, apart: Apart = _here) -> Measured:
    """Measures a copy in the same pages as the original was, so that the two may be compared."""
    texts = apart(pdf.texts_of, file)
    codes = reading_in((), before.language, tool)[1]
    pages = [p for num, _, noted, *_ in before.pages if (p := _look(file, tool, codes, texts[num - 1], num, bool(noted), apart))]
    if not any(not p[2] for p in pages):
        raise tesseract.TesseractError("Não achei nas imagens deste PDF páginas com texto que eu possa comparar.")
    return _summed(pages, before.language)


# --------------------------------------------------------------------------- what is known


def state_of(row: Any) -> str:
    """`digital`, `good`, `notes` (only they are bad), `fair`, `bad` or `none` (pictures with no text)."""
    if not row["scanned"]:
        return "digital"
    body = [p for p in json.loads(row["pages_json"]) if not p[2]]
    if sum(ours < 0.15 * theirs for _, _, _, ours, theirs in body) > len(body) / 2:
        return "none"
    if row["score"] < BAD:
        return "bad"
    if row["score"] < GOOD:
        return "fair"
    return "notes" if row["notes"] is not None and row["notes"] < GOOD_NOTES else "good"


def _told(conn: sqlite3.Connection, row: Any, document_id: int = 0) -> Row:
    printed = dict(conn.execute("SELECT page_num, printed_page FROM pages WHERE document_id = ?", (document_id,)).fetchall()) if row["scanned"] else {}
    return {
        "state": state_of(row), "score": row["score"], "notes": row["notes"], "measured_at": row["measured_at"],
        "pages": [{"page_num": n, "printed_page": printed.get(n, ""), "score": score, "notes": bool(noted)} for n, score, noted, *_ in json.loads(row["pages_json"])],
    }


def _known(conn: sqlite3.Connection, digest: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM text_quality WHERE sha256 = ? AND version = ?", (digest, VERSION)).fetchone()


def measured(conn: sqlite3.Connection, digest: str) -> Optional[Measured]:
    """What was measured of a file, if it was."""
    row = _known(conn, digest)
    return Measured(bool(row["scanned"]), row["score"], row["notes"], json.loads(row["pages_json"]), row["language"]) if row else None


def _keep(conn: sqlite3.Connection, digest: str, m: Measured) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO text_quality (sha256, version, scanned, score, notes, pages_json, language, measured_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (digest, VERSION, m.scanned, m.score, m.notes, json.dumps(m.pages), m.language, f"{datetime.now():%Y-%m-%d %H:%M}"),
    )


# --------------------------------------------------------------------------- the queue


class Job(NamedTuple):
    key: str  # `w12`, a work, or `zABCD1234`, an item of Zotero
    file: Path
    title: str
    language: str
    document_id: int = 0  # 0 when it is not here yet
    again: bool = False


_lock = threading.Lock()
_thread: Optional[threading.Thread] = None
_stopping = threading.Event()
_pool: Any = None  # one process that reads and draws the PDFs, alive while there is a queue
_asked: "Dict[str, Job]" = {}  # by the user, in order
_answers: Dict[str, str] = {}  # item of Zotero: the SHA-256 of its file
_problems: Dict[str, str] = {}  # why one could not be measured; tried again when the user asks, or changes the settings, or the program opens
_measuring: Optional[Job] = None

MAIN = "FROM documents d JOIN works w ON w.id = d.work_id WHERE d.is_main = 1 AND d.format = 'pdf' AND d.status = 'read' AND d.missing = 0"


def _begin() -> None:
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # the server closes this process itself


def _apart(work: Callable[..., Any], *args: Any) -> Any:
    """PyMuPDF lets nothing else of Python run while it draws, so it does it in another process."""
    global _pool
    if _pool is None:
        _pool = multiprocessing.get_context("spawn").Pool(1, _begin)
    try:
        return _pool.apply_async(work, args).get(DRAW_SECONDS)
    except multiprocessing.TimeoutError as e:
        _close_pool()
        raise ValueError("O desenho desta página demorou demais e foi interrompido.") from e


def _close_pool() -> None:
    global _pool
    pool, _pool = _pool, None
    if pool:
        pool.terminate()


def tool_of(conn: sqlite3.Connection) -> tesseract.Tool:
    return tesseract.find(get_settings(conn)["tessdata_dir"])


def _is_on(conn: sqlite3.Connection) -> bool:
    return get_settings(conn)["text_quality"] == "1"


def _waiting(conn: sqlite3.Connection) -> List[sqlite3.Row]:
    """The works to be measured by themselves."""
    if not _is_on(conn):
        return []
    rows = conn.execute(
        f"SELECT d.*, w.title, w.language {MAIN} AND NOT EXISTS (SELECT 1 FROM text_quality WHERE sha256 = d.sha256 AND version = ?) ORDER BY d.id", (VERSION,)
    ).fetchall()
    return [r for r in rows if _key(r["work_id"]) not in _problems]


def _is_reading(conn: sqlite3.Connection) -> bool:
    wanted = "('reading')" if documents.is_paused(conn) else "('pending', 'reading')"
    return bool(conn.execute(f"SELECT 1 FROM documents WHERE status IN {wanted} AND missing = 0").fetchone())


def _key(work_id: int) -> str:
    return f"w{work_id}"


def _job(conn: sqlite3.Connection, doc: sqlite3.Row, again: bool = False) -> Optional[Job]:
    file = documents.resolve_document(conn, doc)
    return Job(_key(doc["work_id"]), file, doc["title"], doc["language"], doc["id"], again) if file else None


def _next() -> Optional[Tuple[Job, tesseract.Tool]]:
    """The next file; None ends the thread, under the lock so that `start` cannot miss it."""
    global _thread, _measuring
    with _lock:
        _measuring = None
        with db_session() as conn:
            tool = tool_of(conn)
            if not _stopping.is_set() and not tool.problem:
                if _asked:
                    _measuring = _asked.pop(next(iter(_asked)))
                elif not _is_reading(conn):
                    for doc in _waiting(conn):
                        if job := _job(conn, doc):
                            _measuring = job
                            break
                        _problems[_key(doc["work_id"])] = "O arquivo não está no caminho indicado."
        if _measuring:
            return _measuring, tool
        _close_pool()
        from app.services.ocr import pagewise  # which imports this module

        if not _stopping.is_set():
            pagewise.start()  # before this one ends, or the page would see that nothing is running and stop asking
        _thread = None
        return None


def _do(job: Job, tool: tesseract.Tool) -> None:
    digest = documents.sha256(job.file)
    with db_session() as conn:
        doc = conn.execute("SELECT * FROM documents WHERE id = ?", (job.document_id,)).fetchone()
        if doc and doc["sha256"] and doc["sha256"] != digest:
            raise ValueError("O arquivo mudou depois da leitura. Sincronize com o Zotero.")
        known = None if job.again else _known(conn, digest)
    found = None if known else measure(job.file, tool, job.language, _apart)
    with db_session() as conn:
        if found:
            _keep(conn, digest, found)
        conn.execute("UPDATE documents SET sha256 = ? WHERE id = ? AND sha256 = ''", (digest, job.document_id))  # of one sent by the user it was not known
    if not job.document_id:
        _answers[job.key] = digest


def _work_through_queue() -> None:
    while taken := _next():
        job, tool = taken
        try:
            _do(job, tool)
            _problems.pop(job.key, None)
        except Exception as e:
            if _stopping.is_set():
                continue  # it was ended halfway, and `_next` ends the thread
            if not isinstance(e, ValueError):
                log.exception("measuring %s", job.key)
            _problems[job.key] = str(e) if isinstance(e, ValueError) else f"Não consegui ler o arquivo: {e or type(e).__name__}"


def start(again: bool = False) -> None:
    """Measures what is waiting, in the background. Does nothing if that is already happening. With `again`, also what could not be measured before."""
    global _thread
    with _lock:
        if again:
            _problems.clear()
        if _thread is None or not _thread.is_alive():
            _stopping.clear()
            _thread = threading.Thread(target=_work_through_queue, name="quality", daemon=True)
            _thread.start()


def _ask(jobs: Sequence[Job]) -> None:
    """Files the user wants to know about now, before the others."""
    with _lock:
        for job in jobs:
            _problems.pop(job.key, None)
            _answers.pop(job.key, None)
            _asked[job.key] = job
    start()


def ask_work(conn: sqlite3.Connection, work_id: int) -> None:
    """Measures the main PDF of a work, also when it was measured already."""
    if problem := tool_of(conn).problem:
        raise ValueError(problem)
    doc = conn.execute(f"SELECT d.*, w.title, w.language {MAIN} AND w.id = ?", (work_id,)).fetchone()
    job = doc and _job(conn, doc, again=True)
    if not job:
        raise ValueError("Esta obra não tem um PDF lido para verificar.")
    _ask([job])


def ask_items(items: Sequence[zotero.Item], where: zotero.Folders, conn: sqlite3.Connection) -> None:
    """Measures the PDF of each of these items of Zotero, the one that importing would read."""
    if problem := tool_of(conn).problem:
        raise ValueError(problem)
    jobs = []
    for i in items:
        files = [zotero.attachment_path(where, f.key, f.path) for f in i.files if f.format == "pdf"]
        if file := next((f for f in files if f and f.is_file()), None):
            jobs.append(Job(f"z{i.key}", file, i.title, i.language))
        else:
            _problems[f"z{i.key}"] = "O arquivo não está no caminho indicado." if files else "Este item não tem um PDF."
    _ask(jobs)


def stop() -> None:
    """When the program closes: what was being measured is measured again when it opens."""
    _stopping.set()
    tesseract.stop()
    _close_pool()


def progress(conn: sqlite3.Connection) -> Row:
    """What is known of each work and of the items asked for, and what is still to be measured."""
    tool = tool_of(conn)
    works: Dict[int, Row] = {}
    for d in conn.execute(f"SELECT d.id AS document_id, d.work_id, q.* {MAIN.replace(' WHERE', ' LEFT JOIN text_quality q ON q.sha256 = d.sha256 AND q.version = ? WHERE')}", (VERSION,)).fetchall():
        problem = _problems.get(_key(d["work_id"]), "")
        if d["version"] or problem:
            works[d["work_id"]] = {**(_told(conn, d, d["document_id"]) if d["version"] else {"state": "", "pages": []}), "problem": problem}
    now = _measuring
    items: Dict[str, Row] = {}
    for key, digest in list(_answers.items()):
        if row := _known(conn, digest):
            items[key[1:]] = {**_told(conn, row), "problem": ""}
    items.update({key[1:]: {"state": "", "pages": [], "problem": problem} for key, problem in list(_problems.items()) if key[0] == "z"})
    queue = {} if tool.problem else {**({now.key: now} if now else {}), **dict(_asked)}
    waiting = [] if tool.problem else [k for r in _waiting(conn) if (k := _key(r["work_id"])) not in queue]
    return {
        "on": _is_on(conn), "problem": tool.problem, "languages": sorted(tool.languages), "folder": tool.folder,
        "measuring": now.title if now else "", "waiting": len(queue) + len(waiting), "running": bool(_thread and _thread.is_alive()),
        "queue": [k[1:] for k in queue if k[0] == "z"], "queued_works": [int(k[1:]) for k in queue if k[0] == "w"],
        "works": works, "items": items,
    }
