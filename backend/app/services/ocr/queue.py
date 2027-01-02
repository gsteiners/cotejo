"""Does the text of a scanned PDF again, in a copy: the queue, one work at a time. The original is only read.

The steps, for each work:

  1. `layer.look` says which pages can be done, or why the file cannot;
  2. every page is read by Tesseract and by Windows, two at a time, and by the model, if the user wants it, one at a time (`_Lane`). What each says is kept in
     `data/ocr/<document>`, so that closing the program, pausing or failing loses nothing: `p0012.json` has the two first and `m0012.txt` the model;
  3. `layer.make` settles each word (`vote.py`) and writes `copia.pdf`;
  4. each page is judged by the reader that writes nothing (`_judged`), and one that came out worse stays as it was in the original;
  5. the copy is only offered if nothing changed but the text (`layer.differences`), if each highlight still has text under it, and, when it is of the whole
     book, if its text agrees with the pictures more than that of the original did (`_better`).

The user may ask for the whole book or for some pages, and for others later: those done stay, and are not read again. The copy that is there is only replaced by
one that was accepted (`done_json`), so that giving up, or pages that could not be done, leave it as it was (`_stand`). It is always written from the first
original, also when a copy is in its place in Zotero.

`relatorio.json` has what was changed, what was taken as dirt and the doubts, page by page, and `t0012.json` the words of a page as they were settled. The state
of each work is in `ocr_jobs`. What the user says of the words of a copy (`doubts.py`) is put again in the one that is made after it.

A model of this computer shares the graphics card with the translator, for which it waits, and with the review of the citations, which waits for it
(`readers.busy`). One of a service gets the pictures of the pages over the internet, and waits for nobody.
"""

import json
import logging
import multiprocessing
import shutil
import signal
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from statistics import mean
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

from app import system
from app.db import DB_PATH, db_session, json_loads
from app.services import documents, highlights, pdf, translation
from app.services.llm_provider import AIError, AIUnavailable, Model, get_settings, model_for, model_named, sees_pictures, wake
from app.services.ocr import fixes, gain, layer, originals, quality, readers, tesseract

log = logging.getLogger(__name__)
FOLDER = DB_PATH.parent / "ocr"
READERS = 2  # processes that draw, and pages that Tesseract reads at once: with more, the computer would be slow for who is working in it
DRAW_SECONDS, BUILD_SECONDS = 180, 3600
GIVE_UP = 3  # failures of the model in a row
ROOM = 500 * 1024 * 1024  # bytes that must be left in the disk
USUAL = {"pages": 1.2, "model": 20.0, "service": 10.0}  # seconds a page, until some are done
AFTER = 0.3  # and, for each page of the book, what comes after reading: comparing the copy with the original and counting the citations
KNOWN = 4  # pages done, for the time left to be told by them
WORTH = 0.01  # how much better the copy has to be
WORSE = 0.02  # and how much worse a page may be: in 800 pages of three real books, the judge was wrong by more than this in one
JUDGES = 8  # words that the judge has to have read in a page. In a table there are few

NO_ORIGINAL = "O original desta obra não está mais guardado, ou mudou. Sem ele, não dá para corrigir mais o texto."
NO_JUDGE = (
    "Para refazer só algumas páginas é preciso o leitor do Windows ou um modelo que leia imagens: sem eles, não há quem diga se cada uma ficou melhor."
    if system.WINDOWS else "Para refazer só algumas páginas é preciso um modelo que leia imagens: sem ele, não há quem diga se cada uma ficou melhor."
)
NONE_BETTER = "O texto refeito destas páginas ficou pior que o do PDF, e elas ficaram como estavam."

Row = Dict[str, Any]

_lock = threading.Lock()
_thread: Optional[threading.Thread] = None
_stopping = threading.Event()
_halt = threading.Event()  # the work being done was paused or thrown away
_pool: Any = None
_now = 0  # the document being done
_doing = ""  # looking | reading | building | checking | counting
_lent = 0  # how many are using the other processes besides the queue
_lanes: Dict[str, "_Lane"] = {}

JOBS = "FROM ocr_jobs j JOIN documents d ON d.id = j.document_id JOIN works w ON w.id = d.work_id"
# Whether the file in the library is a copy made here, put there by `exchange.py`: the original is then in `originals.py`, and the job goes on being of it.
IN_PLACE = "EXISTS (SELECT 1 FROM pdf_exchanges x WHERE x.attachment_key = d.zotero_key AND x.state = 'done' AND x.new_sha256 = d.sha256 AND x.old_sha256 = j.sha256)"


class _Halted(Exception):
    """The program is closing, or the user stopped this work."""


# --------------------------------------------------------------------------- other processes


def _begin() -> None:
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # the server closes these processes itself


def _apart(work: Callable[..., Any], *args: Any, seconds: int = DRAW_SECONDS) -> Any:
    global _pool
    with _lock:
        if _stopping.is_set():
            raise _Halted
        if _pool is None:
            _pool = multiprocessing.get_context("spawn").Pool(READERS, _begin)
        asked = _pool.apply_async(work, args)
    until = time.monotonic() + seconds
    while True:
        try:
            return asked.get(1)
        except multiprocessing.TimeoutError as e:
            if _stopping.is_set():
                raise _Halted from e
            if time.monotonic() > until:
                _close_pool()
                raise ValueError("Uma página demorou demais e o trabalho foi interrompido.") from e


@contextmanager
def lent() -> Iterator[Callable[..., Any]]:
    """The other processes, for who works on a copy that is ready, whether or not the queue is at work."""
    global _lent
    with _lock:
        _lent += 1
    try:
        yield _apart
    finally:
        with _lock:
            _lent -= 1
            if not _lent and (_thread is None or not _thread.is_alive()):
                _close_pool()


def _close_pool() -> None:
    global _pool
    pool, _pool = _pool, None
    if pool:
        pool.terminate()


# --------------------------------------------------------------------------- one page


def _page_file(folder: Path, num: int) -> Path:
    return folder / f"p{num:04}.json"


def _model_file(folder: Path, num: int) -> Path:
    return folder / f"m{num:04}.txt"


def _write(file: Path, text: str) -> None:
    """Whole or not at all, as one that is there is not made again."""
    beside = file.with_suffix(".tmp")
    beside.write_text(text, "utf-8")
    beside.replace(file)


class _Lane:
    """The pages that one kind of reader has to go through, in one or more threads, and how long each takes."""

    def __init__(self, todo: Sequence[int], total: int, read: Callable[[int], None], threads: int):
        self.left, self.total, self.read = list(todo), total, read
        self.done, self.begun, self.error = 0, time.monotonic(), None  # type: int, float, Optional[Exception]
        self._lock = threading.Lock()
        self.threads = [threading.Thread(target=self._work, name="ocr-page", daemon=True) for _ in range(threads)]

    def _work(self) -> None:
        while not (_stopping.is_set() or _halt.is_set() or any(lane.error for lane in _lanes.values())):
            with self._lock:
                if not self.left:
                    return
                num = self.left.pop(0)
            try:
                self.read(num)
            except Exception as e:
                self.error = self.error or e
                return
            with self._lock:
                self.done += 1

    def missing(self) -> int:
        return len(self.left) + sum(t.is_alive() for t in self.threads)

    def seconds(self, usual: float) -> float:
        pace = (time.monotonic() - self.begun) / self.done if self.done >= KNOWN else usual
        return self.missing() * pace


def _read_page(file: Path, folder: Path, tool: tesseract.Tool, codes: Sequence[str], windows: readers.Windows, num: int) -> None:
    picture, dpi, width = _apart(layer.picture, file, num)
    seen = windows.read(picture)
    lines = tesseract.read_lines(tool, picture, codes, dpi)
    _write(_page_file(folder, num), json.dumps({"width": width, "lines": readers.kept(lines), "windows": seen}, ensure_ascii=False))


class _ModelReader:
    def __init__(self, file: Path, folder: Path, cfg: Dict[str, str], model: Model):
        self.file, self.folder, self.cfg, self.model, self.failures = file, folder, cfg, model, 0

    def __call__(self, num: int) -> None:
        while self.model.is_local and translation.resting() and not (_stopping.wait(1) or _halt.is_set()):
            pass
        if _stopping.is_set() or _halt.is_set():
            raise _Halted
        try:
            said = readers.ask_model(self.cfg, self.model, _apart(layer.picture, self.file, num)[0])
            self.failures = 0
        except AIUnavailable:
            raise
        except AIError:
            self.failures += 1
            if self.failures >= GIVE_UP:
                raise
            said = ""  # a page without this reader
        _write(_model_file(self.folder, num), said)


# --------------------------------------------------------------------------- one work


def _marks_under(file: Path, marks: Sequence[Row]) -> List[str]:
    """Of these highlights, the keys of those with text under them."""
    pages = {num: pdf.read_one_page(file, num) for num in {m["page_num"] for m in marks}}
    return [m["zotero_key"] for m in marks if (at := highlights.place_on(m, pages[m["page_num"]], None)) and at.get("end", 0) > at.get("start", 0)]


def _said(folder: Path, num: int) -> Tuple[Tuple[str, List[str]], ...]:
    """The words that the readers that write nothing saw in a page, the best of them first."""
    read, model = layer.kept(folder, num)
    return ("model", quality.words_of(model)), ("windows", quality.words_of(" ".join(w[0] for w in read["windows"] or ())))


def _judged(before: Path, after: Path, folder: Path, nums: Sequence[int], chosen: bool) -> List[int]:
    """Of these pages, those whose new text is worse than the one that they had. Where there is no judge, one that the user chose is worse if it has more words."""
    old, new, worse = pdf.texts_of(before), pdf.texts_of(after), []
    for num in nums:
        ours, theirs = quality.words_of(old[num - 1]), quality.words_of(new[num - 1])
        words = next((said for _, said in _said(folder, num) if len(said) >= JUDGES), None)
        if words is not None:
            if quality.agreement(theirs, words) < quality.agreement(ours, words) - WORSE:
                worse.append(num)
        elif chosen and len(theirs) > len(ours):
            worse.append(num)
    return worse


def _agreement(file: Path, folder: Path, todo: Sequence[int], few: int = quality.FEW) -> Optional[Tuple[str, float]]:
    """How much the text of a file agrees with the reader that does not write it: the model or, without it, Windows. It read all the pages, and not five."""
    texts = pdf.texts_of(file)
    found: Dict[str, List[float]] = {"model": [], "windows": []}
    for num in todo:
        for name, words in _said(folder, num):
            if len(words) >= few:
                found[name].append(quality.agreement(quality.words_of(texts[num - 1]), words))
    name = "model" if len(found["model"]) > len(todo) / 3 else "windows"
    return (name, round(mean(found[name]), 3)) if found[name] else None


def _better(before: Optional[quality.Measured], after: Optional[quality.Measured], ours: Optional[Tuple[str, float]], theirs: Optional[Tuple[str, float]]) -> bool:
    """Whether the copy is worth having: no part of it worse than in the original, and one at least better."""
    pairs = [(b, a) for b, a in ((before and before.score, after and after.score), (before and before.notes, after and after.notes), (ours and ours[1], theirs and theirs[1])) if b is not None and a is not None]
    return bool(pairs) and all(a > b - WORTH for b, a in pairs) and any(a >= b + WORTH for b, a in pairs)


def _original(job: sqlite3.Row, doc: sqlite3.Row, library: Path, kept: Optional[Path]) -> Tuple[Path, str]:
    """The file that a copy is written from, and its digest: that of the library or, when one of our copies is there, the one that is kept."""
    if kept:
        if _apart(documents.sha256, kept) != job["sha256"]:
            raise ValueError(NO_ORIGINAL)
        return kept, job["sha256"]
    digest = _apart(documents.sha256, library)
    if doc["sha256"] and doc["sha256"] != digest:
        raise ValueError("O arquivo mudou depois da leitura. Sincronize com o Zotero.")
    return library, digest


def _do(job: sqlite3.Row, tool: tesseract.Tool) -> None:
    """All the steps. Raises `layer.Refused` when there is to be no copy."""
    global _doing, _lanes
    started, document_id = time.monotonic(), job["document_id"]
    with db_session() as conn:
        doc = conn.execute("SELECT d.*, w.language, w.reading_only FROM documents d JOIN works w ON w.id = d.work_id WHERE d.id = ?", (document_id,)).fetchone()
        library, cfg = documents.resolve_document(conn, doc), get_settings(conn)
        marks = [dict(m) for m in conn.execute("SELECT * FROM highlights WHERE document_id = ? AND kind IN ('highlight', 'underline') AND page_num > 0", (document_id,)).fetchall()]
        printed = dict(conn.execute("SELECT page_num, printed_page FROM pages WHERE document_id = ? AND printed_page != ''", (document_id,)).fetchall())
        in_place = conn.execute(f"SELECT {IN_PLACE} {JOBS} WHERE d.id = ?", (document_id,)).fetchone()[0]
        kept = originals.kept(conn, doc["zotero_key"], job["sha256"]) if in_place else None
    if not library:
        raise ValueError("O arquivo não está no caminho indicado.")
    if in_place and not kept:
        raise ValueError(NO_ORIGINAL)
    _doing = "looking"
    file, digest = _original(job, doc, library, kept)
    size, folder = file.stat().st_size, _folder(document_id)
    done: List[int] = json_loads(job["done_json"], [])
    if job["sha256"] != digest or not folder.is_dir():  # what the readers said is of another file
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        done = []
        _keep(document_id, done_json="[]")
    if shutil.disk_usage(folder).free < size + ROOM:
        raise ValueError(f"Falta espaço no disco: a cópia desta obra precisa de {(size + ROOM) // 1024**2} MB livres.")
    asked: Optional[List[int]] = json_loads(job["asked_json"], None)
    whole = asked is None
    look = (layer.Look(job["pages"], json.loads(job["todo_json"])) if whole and job["sha256"] == digest and job["pages"]
            else _apart(layer.look, file, None if whole else [n for n in asked if n not in done], seconds=BUILD_SECONDS))
    new = look.todo  # to be judged; those of the copy that is there were
    if not new:
        raise layer.Refused(next(iter(look.left.values()), "Estas páginas não existem neste PDF."))
    todo = new if whole else sorted({*done, *new})
    _keep(document_id, sha256=digest, pages=look.pages, todo_json=json.dumps(todo))
    language, codes = quality.reading_in(_apart(pdf.texts_of, file), doc["language"], tool)

    windows = readers.Windows(language)
    lanes: Dict[str, _Lane] = {}
    try:
        if not whole and not job["model"] and not windows.is_there():
            raise layer.Refused(NO_JUDGE)
        _doing = "reading"
        lanes["pages"] = _Lane([n for n in todo if not _page_file(folder, n).is_file()], len(new), lambda n: _read_page(file, folder, tool, codes, windows, n), READERS)
        if job["model"]:
            model = model_named(job["model"])  # the one of when it was asked, whatever was chosen since
            if model.is_local:
                wake(cfg)
                readers.busy.set()
            lanes["model"] = _Lane([n for n in new if not _model_file(folder, n).is_file()], len(new), _ModelReader(file, folder, cfg, model), 1)
        _lanes = lanes
        for lane in lanes.values():
            for t in lane.threads:
                t.start()
        for lane in lanes.values():
            for t in lane.threads:
                t.join()
    finally:
        readers.busy.clear()
        windows.close()
    if _stopping.is_set() or _halt.is_set():
        raise _Halted
    for lane in lanes.values():
        if lane.error:
            raise lane.error

    _doing = "building"
    copy, report = folder / "nova.pdf", folder / "relatorio.novo.json"  # beside those that are there, until they are accepted
    try:
        with fixes.writing:
            with db_session() as conn:
                fixed = fixes.of_document(conn, document_id)
            build = lambda nums: _apart(layer.make, file, folder, copy, nums, {n: f for n, f in fixed.items() if n in nums}, digest, printed, seconds=BUILD_SECONDS)
            told = build(todo)
            worse = set(_apart(_judged, file, copy, folder, [n for n in new if n not in fixed], not whole, seconds=BUILD_SECONDS))
            if not whole and marks:  # in a whole book this refuses the copy, below
                there, after = (set(_apart(_marks_under, f, marks, seconds=BUILD_SECONDS)) for f in (file, copy))
                worse |= {m["page_num"] for m in marks if m["zotero_key"] in there - after} & set(new)
            if worse >= set(new):
                raise layer.Refused(NONE_BETTER)
            if worse:
                todo = [n for n in todo if n not in worse]
                told = build(todo)
                fixes.forget_rows(folder, worse)
        _write(report, json.dumps(told["pages"], ensure_ascii=False))
        _doing = "checking"
        before = after = None
        if whole:
            with db_session() as conn:
                before = quality.measured(conn, digest)
            try:
                before = before or quality.measure(file, tool, doc["language"], _apart)
                before = before if before.scanned else None
                after = before and quality.measure_as(copy, tool, before, _apart)
            except tesseract.TesseractError:  # no page of those is one to compare
                before = after = None
        few = quality.FEW if whole else JUDGES
        ours, theirs = _apart(_agreement, file, folder, todo, few, seconds=BUILD_SECONDS), _apart(_agreement, copy, folder, todo, few, seconds=BUILD_SECONDS)
        placed, under = (set(_apart(_marks_under, f, marks, seconds=BUILD_SECONDS)) for f in (file, copy))
        named = lambda nums: [{"page_num": n, "printed_page": printed.get(n, "")} for n in sorted(nums)]
        pages, last = told["pages"].values(), json_loads(job["result_json"], {})
        result = {
            "pages": look.pages, "redone": len(todo), "windows": told["windows"], "model": told["model"], "size": copy.stat().st_size,
            "worse": named(({p["page_num"] for p in last.get("worse") or ()} if done else set()) - set(todo) | worse), "left": named(look.left),
            "changes": sum(len(p["changes"]) + len(p["numbered"]) for p in pages), "dropped": sum(len(p["dropped"]) for p in pages),
            "doubts": sum(len(p["doubts"]) for p in pages), "alone": sum(d["alone"] for p in pages for d in p["doubts"]),
            "notes": sum(len(p["notes"]) for p in pages), "called": sum(len(p["called"]) for p in pages), "lost": sum(len(p["lost"]) for p in pages),
            "before": {"score": before and before.score, "notes": before and before.notes, "all": ours and ours[1]},
            "after": {"score": after and after.score, "notes": after and after.notes, "all": theirs and theirs[1]}, "judge": theirs[0] if theirs else "",
            "cites": None, "marks": len(marks), "marks_placed": len(under), "seconds": round(time.monotonic() - started),
        }
        if not done:  # a copy that is refused is told with what it had
            _keep(document_id, result_json=json.dumps(result))
        with ThreadPoolExecutor(READERS) as each:  # every page is drawn twice, which is most of the time when few were read
            parts = [each.submit(_apart, layer.differences, file, copy, todo, range(k, look.pages + 1, READERS), seconds=BUILD_SECONDS) for k in range(1, READERS + 1)]
        if problem := next(filter(None, (p.result() for p in parts)), ""):
            raise layer.Refused(f"A cópia não foi aceita: {problem}")
        if lost := placed - under:
            raise layer.Refused(f"A cópia não foi aceita: há destaques que ficariam sem texto ({len(lost)}).")
        if whole and not _better(before, after, ours, theirs):
            raise layer.Refused("O texto refeito não ficou melhor que o do PDF, e a cópia foi descartada.")
        if _apart(documents.sha256, file) != digest:
            raise ValueError("O arquivo mudou durante o trabalho. Sincronize com o Zotero e recomece.")
        if not doc["reading_only"]:
            _doing = "counting"
            said = json_loads(doc["profile_set_json"], {})
            try:
                known = ((last.get("cites") or {}).get("before")) if done else None  # of the same original
                with ThreadPoolExecutor(2) as both:  # each reads the whole book, which may take a minute
                    was = None if known else both.submit(_apart, gain.count, file, said, seconds=BUILD_SECONDS)
                    now = both.submit(_apart, gain.of_copy, copy, said, report, seconds=BUILD_SECONDS)
                result["cites"] = {"before": known or was.result(), "after": now.result()}
            except _Halted:
                raise
            except Exception:  # the copy is good all the same
                log.exception("the citations of the copy of document %s", document_id)
        with fixes.writing:
            try:
                copy.replace(folder / "copia.pdf")
            except PermissionError as e:
                raise ValueError("A cópia está aberta em outro programa. Feche-a e tente de novo.") from e
            report.replace(folder / "relatorio.json")
            fixes.note_written(folder, fixes.signs({n: f for n, f in fixed.items() if n in todo}))
            _keep(document_id, result_json=json.dumps(result), todo_json=json.dumps(todo), done_json=json.dumps(todo))
    finally:
        copy.unlink(missing_ok=True)
        report.unlink(missing_ok=True)


def _stand(conn: sqlite3.Connection, document_id: int, problem: str = "") -> bool:
    """Goes back to the copy that there was before more pages were asked for. False when there is none."""
    return (_folder(document_id) / "copia.pdf").is_file() and conn.execute(
        "UPDATE ocr_jobs SET state = 'ready', paused = 0, asked_json = done_json, todo_json = done_json, problem = ? WHERE document_id = ? AND done_json != '[]'", (problem, document_id)
    ).rowcount > 0


def _folder(document_id: int) -> Path:
    return FOLDER / str(document_id)


def _keep(document_id: int, **values: Any) -> None:
    with db_session() as conn:
        conn.execute(f"UPDATE ocr_jobs SET {', '.join(f'{k} = ?' for k in values)} WHERE document_id = ?", (*values.values(), document_id))


# --------------------------------------------------------------------------- the queue


def _next() -> Optional[Tuple[sqlite3.Row, tesseract.Tool]]:
    """The next work; None ends the thread, under the lock so that `start` cannot miss it."""
    global _thread, _now, _doing, _lanes
    with _lock:
        _now, _doing, _lanes = 0, "", {}
        _halt.clear()
        with db_session() as conn:
            tool = quality.tool_of(conn)
            job = None if _stopping.is_set() or tool.problem else conn.execute(
                "SELECT * FROM ocr_jobs WHERE state IN ('waiting', 'working') AND paused = 0 ORDER BY state = 'working' DESC, asked_at, document_id LIMIT 1"
            ).fetchone()
            if job:
                conn.execute("UPDATE ocr_jobs SET state = 'working' WHERE document_id = ?", (job["document_id"],))
                _now = job["document_id"]
                return job, tool
        if not _lent:
            _close_pool()
        _thread = None
        return None


def _work_through_queue() -> None:
    while taken := _next():
        job, tool = taken
        document_id = job["document_id"]
        ended: Dict[str, Any] = {}
        try:
            _do(job, tool)
            ended = {"state": "ready", "problem": ""}
        except _Halted:
            pass
        except layer.Refused as e:
            with db_session() as conn:
                stands = _stand(conn, document_id, str(e))
            if not stands:
                (_folder(document_id) / "copia.pdf").unlink(missing_ok=True)
                ended = {"state": "refused", "problem": str(e)}
        except Exception as e:
            if not (_stopping.is_set() or _halt.is_set()):
                if not isinstance(e, (ValueError, AIError)):
                    log.exception("the text of document %s", document_id)
                ended = {"state": "failed", "problem": str(e) if isinstance(e, (ValueError, AIError)) else f"Não consegui ler o arquivo: {e or type(e).__name__}"}
        if ended:
            ended["ended_at"] = f"{datetime.now():%Y-%m-%d %H:%M}"
            with db_session() as conn:  # not when the user gave it up at the last moment
                conn.execute(f"UPDATE ocr_jobs SET {', '.join(f'{k} = ?' for k in ended)} WHERE document_id = ? AND state = 'working'", (*ended.values(), document_id))
        with db_session() as conn:
            gone = not conn.execute("SELECT 1 FROM ocr_jobs WHERE document_id = ?", (document_id,)).fetchone()
        if gone:  # thrown away meanwhile
            shutil.rmtree(_folder(document_id), ignore_errors=True)


def start() -> None:
    """Goes on with what is waiting, in the background, and stops the work being done if it was paused or thrown away. To be called after what changed is saved."""
    global _thread
    with _lock:
        if _now:
            with db_session() as conn:
                if not conn.execute("SELECT 1 FROM ocr_jobs WHERE document_id = ? AND paused = 0 AND state IN ('waiting', 'working')", (_now,)).fetchone():
                    _halt.set()
        if _thread is None or not _thread.is_alive():
            _stopping.clear()
            _thread = threading.Thread(target=_work_through_queue, name="ocr", daemon=True)
            _thread.start()


def is_working() -> bool:
    """Whether a work is being done now."""
    return bool(_now)


def closing() -> bool:
    """Whether what failed did so because the program is closing."""
    return _stopping.is_set()


def stop() -> None:
    """When the program closes: the pages being read are read again when it opens, and those done stay."""
    _stopping.set()
    _halt.set()
    tesseract.stop()
    _close_pool()


# --------------------------------------------------------------------------- what the user asks


def _of_work(conn: sqlite3.Connection, work_id: int) -> sqlite3.Row:
    job = conn.execute(f"SELECT j.* {JOBS} WHERE d.work_id = ?", (work_id,)).fetchone()
    if not job:
        raise ValueError("O texto desta obra não está sendo refeito.")
    return job


def ask(conn: sqlite3.Connection, work_id: int, with_model: bool, pages: Optional[Sequence[int]] = None) -> None:
    """Puts a work in the queue, the whole of it or only these pages, or goes on with one that failed, from where it was. The pages of a copy that is ready stay in it."""
    if problem := quality.tool_of(conn).problem:
        raise ValueError(problem)
    doc = conn.execute(f"SELECT d.* {quality.MAIN} AND w.id = ?", (work_id,)).fetchone()
    if not doc or not documents.resolve_document(conn, doc):
        raise ValueError("Esta obra não tem um PDF lido para refazer.")
    job = conn.execute("SELECT * FROM ocr_jobs WHERE document_id = ?", (doc["id"],)).fetchone()
    if job and job["state"] in ("waiting", "working"):
        raise ValueError("O texto desta obra já está sendo refeito.")
    done = json_loads(job["done_json"], []) if job else []
    if conn.execute("SELECT 1 FROM pdf_exchanges WHERE attachment_key = ? AND attachment_key != '' AND state = 'done' AND new_sha256 = ?", (doc["zotero_key"], doc["sha256"])).fetchone():
        # our copy is in the library, and would be taken for an original
        if not (done and conn.execute(f"SELECT {IN_PLACE} {JOBS} WHERE d.id = ?", (doc["id"],)).fetchone()[0]) or pages is None and job["asked_json"] == "":
            raise ValueError("O PDF do Zotero já é uma cópia com o texto refeito. Para refazê-lo desde o começo, desfaça a troca primeiro.")
        if not originals.kept(conn, doc["zotero_key"], job["sha256"]):
            raise ValueError(NO_ORIGINAL)
    elif job and doc["sha256"] and doc["sha256"] != job["sha256"]:  # the copy is of another file
        done = []
    cfg = get_settings(conn)
    if with_model and not sees_pictures(cfg):
        raise ValueError("A IA está desligada, ou o modelo escolhido não lê imagens.")
    if pages is not None and not set(pages) - set(done):
        raise ValueError("Escolha as páginas a refazer." if not pages else "O texto destas páginas já foi refeito.")
    conn.execute(
        """INSERT INTO ocr_jobs (document_id, model, asked_at, asked_json) VALUES (?, ?, ?, ?)
           ON CONFLICT (document_id) DO UPDATE SET model = excluded.model, asked_at = excluded.asked_at, asked_json = excluded.asked_json, state = 'waiting', paused = 0, problem = ''""",
        (doc["id"], str(model_for(cfg, pictures=True)) if with_model else "", f"{datetime.now():%Y-%m-%d %H:%M:%S}", "" if pages is None else json.dumps(sorted({*done, *pages}))),
    )
    if not done:
        conn.execute("UPDATE ocr_jobs SET result_json = '{}', done_json = '[]' WHERE document_id = ?", (doc["id"],))
    if not (job and job["state"] == "failed" and job["asked_json"] == "" and pages is None):  # what was looked at was in other pages, or lacks those that came out worse
        conn.execute("UPDATE ocr_jobs SET pages = 0 WHERE document_id = ?", (doc["id"],))


def pause(conn: sqlite3.Connection, work_id: int, paused: bool) -> None:
    job = _of_work(conn, work_id)
    conn.execute("UPDATE ocr_jobs SET paused = ? WHERE document_id = ?", (paused, job["document_id"]))


def take_off(conn: sqlite3.Connection, work_id: int) -> Optional[int]:
    """Out of the queue, with what the user said of the copy. Once that is saved, `forget` deletes the copy and all that the readers said. When only more pages were
    asked for, it is these that are given up, the copy stays, and None is given."""
    job = _of_work(conn, work_id)
    if job["state"] != "ready" and _stand(conn, job["document_id"]):
        return None
    conn.execute("DELETE FROM ocr_jobs WHERE document_id = ?", (job["document_id"],))
    return job["document_id"]


def forget(document_ids: Sequence[int]) -> None:
    """Deletes the folders of documents that are no longer in the queue. That of the one being done is deleted by its thread, when it stops."""
    start()
    for document_id in document_ids:
        if document_id != _now:
            shutil.rmtree(_folder(document_id), ignore_errors=True)


def ready(conn: sqlite3.Connection, work_id: int) -> Tuple[sqlite3.Row, Path]:
    """The job of a work whose copy is ready, and the folder where that is."""
    job = _of_work(conn, work_id)
    folder = _folder(job["document_id"])
    if job["state"] != "ready" or not (folder / "copia.pdf").is_file():
        raise ValueError("A cópia desta obra não está pronta.")
    return job, folder


def unsent(conn: sqlite3.Connection, attachment_key: str, job: sqlite3.Row, fixed: Dict[int, List[fixes.Fix]]) -> List[int]:
    """The pages in which our copy that is in Zotero, in the place of this original, does not have what the user said, or that were done again since."""
    row = conn.execute("SELECT written_json FROM pdf_exchanges WHERE attachment_key = ? AND old_sha256 = ? AND state = 'done' ORDER BY id DESC LIMIT 1", (attachment_key, job["sha256"])).fetchone()
    if not row:
        return []
    there, done = json_loads(row["written_json"], {}), set(json_loads(job["done_json"], []))
    return sorted(done & set(fixes.lacking(there, fixed)) | done ^ set(there.get("pages", done)))


def sent(folder: Path, job: sqlite3.Row) -> str:
    """What `unsent` needs to know later of a copy that is put in Zotero now."""
    return json.dumps({**fixes.written(folder), "pages": json_loads(job["done_json"], [])})


def offer(work_id: int) -> Row:
    """What there is to say before the user asks: who can read the pages, and about how long each takes."""
    with db_session() as conn:
        doc = conn.execute(f"SELECT d.*, w.language, (SELECT COUNT(*) FROM pages WHERE document_id = d.id) AS pages {quality.MAIN} AND w.id = ?", (work_id,)).fetchone()
        file = doc and documents.resolve_document(conn, doc)
        cfg, tool = get_settings(conn), quality.tool_of(conn)
        job = doc and conn.execute("SELECT done_json, asked_json, state FROM ocr_jobs WHERE document_id = ?", (doc["id"],)).fetchone()
    if not file:
        raise ValueError("Esta obra não tem um PDF lido para refazer.")
    windows = readers.Windows(doc["language"])
    try:
        there = windows.is_there()
    finally:
        windows.close()
    done = json_loads(job["done_json"], []) if job else []
    pages, model = doc["pages"], model_for(cfg, pictures=True) if sees_pictures(cfg) else None
    return {
        "problem": tool.problem, "windows": there, "model": model.name if model else "", "service": model.service if model else "", "pages": pages, "size": file.stat().st_size,
        "page_seconds": USUAL["pages"], "rest_seconds": pages * AFTER, "page_seconds_with_model": USUAL["service" if model and model.service else "model"], "done": done, "asked": sorted(set(json_loads(job["asked_json"], [])) - set(done)) if job and job["state"] == "failed" else [],
    }


def progress(conn: sqlite3.Connection) -> Row:
    """Each work asked for."""
    lanes, jobs = dict(_lanes), {}
    for j in conn.execute(
        f"""SELECT j.*, d.work_id, d.zotero_key, d.sha256 AS now, w.title, (SELECT COUNT(*) FROM ocr_fixes WHERE document_id = j.document_id) AS fixes, {IN_PLACE} AS in_place
            {JOBS} ORDER BY j.asked_at, j.document_id"""
    ).fetchall():
        current = j["document_id"] == _now
        left = {name: lane.missing() for name, lane in lanes.items()} if current else {}
        done = json_loads(j["done_json"], [])
        todo = len(json_loads(j["todo_json"], [])) - (len(done) if j["asked_json"] and j["state"] != "ready" else 0)
        jobs[j["work_id"]] = {
            "title": j["title"], "state": j["state"], "paused": bool(j["paused"]), "problem": j["problem"], "model": j["model"], "chosen": bool(j["asked_json"]), "copied": len(done), "doing": _doing if current else "",
            "pages": todo, "done": max(0, todo - max(left.values())) if left else 0,
            "seconds_left": round(max(lane.seconds(USUAL[name]) for name, lane in lanes.items())) if left else None,
            "measured": bool(left) and all(lane.done >= KNOWN or not lane.missing() for lane in lanes.values()),
            "fixes": j["fixes"], "in_place": bool(j["in_place"]), "unsent": len(unsent(conn, j["zotero_key"], j, fixes.of_document(conn, j["document_id"]))) if j["in_place"] else 0,
            "outdated": j["state"] == "ready" and bool(j["now"]) and j["now"] != j["sha256"] and not j["in_place"], "result": json_loads(j["result_json"], {}) or None, "ended_at": j["ended_at"],
        }
    return {"problem": quality.tool_of(conn).problem, "running": any(j["state"] in ("waiting", "working") and not j["paused"] for j in jobs.values()), "works": jobs}
