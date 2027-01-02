"""Putting the copy of a PDF, whose text was done again, in the place of the original in the user's library, and bringing the original back.

It is the only place where the program writes among the files of Zotero, and only this: one work each time, when the user asks for it, by a copy made here that
went through all the checks (`doubts.up_to_date`), with the original kept in `data/originais`. The name of the file and its attachment stay the same. What is
inside the folder of Zotero (`storage:`) is left alone, as Zotero synchronises those files itself.

The user may go on correcting the copy and put it there again, as many times as they want. Each time is an exchange of its own, a row that begins with the copy of
before in its place (`from_sha256`), but the original is always the first (`old_sha256`): it is kept once, no copy of between is, and it is what comes back.

Each step is noted in `pdf_exchanges` before it begins, and the note is in the disk by then (`_noting`):

  preparing       the copy gets what the user said of its words
  keeping         the original is copied to `data/originais`, and that copy is compared with it; if it is there since an earlier exchange, it is only compared
  placing         the new PDF is copied to the folder of the original, with another name, and compared
  replacing       it takes the place of the original, in one operation
  reading         the work is read again; what the user did goes to the new text (`carry.py`)
  done

  back_placing    the original is copied to its folder, with another name, and compared
  back_replacing  the updates of the texts of the highlights that were made over the new PDF are undone, and the original takes its place again, all or nothing
  back_reading    the work is read again. The texts have to be as they were by then, or `carry.note_texts` would take them for texts of somebody else
  undone

When something fails, or the program was closed halfway (`recover`), what decides is which file is there, by its digest, and not the step alone (`_decide`):
before the change, all goes back to what it was; after it, what is missing is done; and a file that is neither is never touched.

`check` says what keeps it from being done (`blocks`) and what the user has to know before (`warnings`).
"""

import ctypes
import errno
import json
import logging
import os
import shutil
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Set

from app.db import db_session, insert_row
from app.services import documents, highlights, tablet, tablet_requests, zotero, zotero_write
from app.services.ingestor import parse_document
from app.services.llm_provider import get_settings
from app.services.ocr import doubts, fixes, originals as kept_ones, queue
from app.services.ocr.originals import ORIGINALS

log = logging.getLogger(__name__)
REPLACE_SECONDS = 5  # a file is often open for a moment, by this program or by an antivirus

BEFORE = ("preparing", "keeping", "placing", "back_placing")  # nothing changed in the file yet
AFTER = ("replacing", "reading", "back_replacing", "back_reading")
GOING = BEFORE + AFTER

IN_USE = "O arquivo está aberto em outro programa. Feche-o e tente de novo."
CHANGED_BACK = "O arquivo no Zotero mudou depois da troca e não é mais o que o Cotejo pôs lá. Não dá para desfazer sem perder essa mudança."
INTERRUPTED = "O programa foi fechado no meio, antes de mudar o arquivo do Zotero. Nada mudou."
AWAY = "O programa parou no meio e agora não encontra o arquivo do Zotero. Se ele fica em outro disco, ligue-o e tente de novo."
STRANGE = "O programa parou no meio, e o arquivo que está no Zotero não é nem o original nem o novo. Não mexi nele. O original continua guardado, nas Configurações."
NOTHING_NEW = "O PDF do Zotero já tem todas as suas correções."
CLOSE_TAB = "Se este PDF estiver aberto no Zotero, feche a aba antes. Uma aba antiga continuaria a criar destaques com o texto antigo."

Row = Dict[str, Any]
Said = Dict[str, str]  # {id, message}

_lock = threading.Lock()
_thread: Optional[threading.Thread] = None
_now = 0  # the exchange being done


# --------------------------------------------------------------------------- what is noted


@contextmanager
def _noting() -> Iterator[sqlite3.Connection]:
    """What is saved here is in the disk before the next step: usually SQLite may lose the last changes if the power goes."""
    with db_session() as conn:
        conn.execute("PRAGMA synchronous=FULL")
        yield conn


def _set(conn: sqlite3.Connection, exchange_id: int, **values: Any) -> None:
    conn.execute(f"UPDATE pdf_exchanges SET {', '.join(f'{k} = ?' for k in values)} WHERE id = ?", (*values.values(), exchange_id))


def _note(exchange_id: int, **values: Any) -> None:
    with _noting() as conn:
        _set(conn, exchange_id, **values)


def _row(exchange_id: int) -> sqlite3.Row:
    with db_session() as conn:
        return conn.execute("SELECT * FROM pdf_exchanges WHERE id = ?", (exchange_id,)).fetchone()


def _doc(conn: sqlite3.Connection, attachment_key: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT d.*, w.title, w.reading_only FROM documents d JOIN works w ON w.id = d.work_id WHERE d.zotero_key = ? AND d.source = 'zotero'", (attachment_key,)).fetchone()


def _moment() -> str:
    return f"{datetime.now():%Y-%m-%d %H:%M}"


def _marks_status(conn: sqlite3.Connection, attachment_key: str, status: str, was: Sequence[str]) -> int:
    """While a file is exchanged its document is `reading`, which synchronising leaves alone."""
    return conn.execute(
        "UPDATE documents SET status = ? WHERE zotero_key = ? AND source = 'zotero' AND status IN (SELECT value FROM json_each(?))", (status, attachment_key, json.dumps(was))
    ).rowcount


# --------------------------------------------------------------------------- before it


def _in_use(file: Path) -> bool:
    """Whether another program has the file open in a way that keeps it from being replaced. Zotero does not, which is why the user is told to close its tab."""
    if os.name != "nt":
        return False
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = ctypes.c_void_p
    kernel.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.CreateFileW(str(file), 0x00010000, 7, None, 3, 0, None)  # to delete it, letting the others do all they want
    if handle in (None, ctypes.c_void_p(-1).value):
        return ctypes.get_last_error() in (5, 32)  # refused, or open
    kernel.CloseHandle(handle)
    return False


def _digest(file: Path) -> str:
    """Empty when it cannot even be read now."""
    try:
        return documents.sha256(file)
    except OSError:
        return ""


def _is_stored(where: zotero.Folders, doc: sqlite3.Row, file: Optional[Path]) -> bool:
    return doc["path"].startswith("storage:") or bool(file and where.data and file.is_relative_to((where.data / "storage").resolve()))


def _free(folder: Path) -> int:
    return shutil.disk_usage(folder).free


def _lacking(needs: Sequence[tuple[Path, int]]) -> int:
    """The bytes that must be free, when some disk has less: what goes in each, and a margin."""
    disks: Dict[int, tuple[Path, int]] = {}
    for folder, size in needs:
        disk = folder.stat().st_dev
        disks[disk] = (folder, disks.get(disk, (folder, 0))[1] + size)
    return next((size + queue.ROOM for folder, size in disks.values() if _free(folder) < size + queue.ROOM), 0)


def _is_only_text(q: sqlite3.Row) -> bool:
    """Whether what waits for Zotero in a highlight is a new text and nothing else."""
    base, mine = json.loads(q["base_json"]), json.loads(q["mine_json"])
    return bool(base and mine) and highlights.same({**mine, "text": base["text"], "sort_index": base["sort_index"]}, base)


def _waiting(conn: sqlite3.Connection, doc: sqlite3.Row, sparing: Set[str] = frozenset()) -> List[Said]:
    """What is not finished with the work. `sparing` are highlights whose text the return takes back: if that is all that waits in one, it does not count."""
    found: List[Said] = []
    queued = [
        q for q in conn.execute("SELECT * FROM highlight_queue WHERE attachment_key IN (SELECT zotero_key FROM documents WHERE work_id = ? AND zotero_key != '')", (doc["work_id"],))
        if q["theirs_json"] or q["zotero_key"] not in sparing or not _is_only_text(q)
    ]
    if any(q["theirs_json"] for q in queued):
        found.append({"id": "clash", "message": "Há destaques desta obra que mudaram aqui e no Zotero. Escolha antes qual versão fica."})
    elif queued:
        found.append({"id": "queue", "message": "Há mudanças nos destaques desta obra que o Zotero ainda não recebeu. Abra o Zotero e espere o envio."})
    if tablet_requests.of_work(conn, tablet.asked(), doc["work_id"]):
        found.append({"id": "requests", "message": "Há correções do tablet para esta obra que ainda não foram resolvidas. Elas falam do texto de agora: resolva-as antes."})
    job = conn.execute("SELECT state, paused FROM ocr_jobs WHERE document_id = ?", (doc["id"],)).fetchone()
    if doc["status"] in ("pending", "reading"):
        found.append({"id": "reading", "message": "Esta obra está sendo lida, ou espera a vez. Tente de novo quando a leitura terminar."})
    elif job and job["state"] in ("waiting", "working"):
        found.append({"id": "reading", "message": "O texto desta obra está sendo refeito. Espere terminar."})
    return found


def _texts(conn: sqlite3.Connection, work_id: int, last_edit: int) -> List[sqlite3.Row]:
    """The updates of the texts of highlights made since the exchange and still in force, the latest first."""
    return conn.execute("SELECT id, changes_json FROM highlight_edits WHERE work_id = ? AND action = 'text' AND undone = 0 AND id > ? ORDER BY id DESC", (work_id, last_edit)).fetchall()


def _keys(texts: Sequence[sqlite3.Row]) -> Set[str]:
    return {key for t in texts for key in json.loads(t["changes_json"])}


def _warnings(conn: sqlite3.Connection, doc: sqlite3.Row) -> List[Said]:
    found = [{"id": "zotero", "message": CLOSE_TAB}]
    if conn.execute("SELECT 1 FROM maxqda_works WHERE work_id = ?", (doc["work_id"],)).fetchone():
        found.append({"id": "maxqda", "message": "Esta obra foi levada ao MAXQDA. Lá será preciso importá-la de novo, e o que você fez nela lá se perde."})
    if tablet.has(doc):
        found.append({"id": "tablet", "message": "Esta obra está no tablet. Sincronize-o antes, para trazer o que você fez lá. Depois da troca, o PDF chega ao tablet como outro livro, e o antigo continua lá."})
    return found


def _last_done(conn: sqlite3.Connection, doc: sqlite3.Row, digest: str) -> Optional[sqlite3.Row]:
    """The exchange in force: the one that put there the file that is there, or the latest."""
    return conn.execute("SELECT * FROM pdf_exchanges WHERE attachment_key = ? AND state = 'done' ORDER BY new_sha256 = ? DESC, id DESC LIMIT 1", (doc["zotero_key"], digest)).fetchone()


def _find(conn: sqlite3.Connection, work_id: int) -> sqlite3.Row:
    """The PDF of a work: the one whose text was done again or, without it, the main one."""
    row = conn.execute(
        """SELECT d.*, w.title, w.reading_only FROM documents d JOIN works w ON w.id = d.work_id LEFT JOIN ocr_jobs j ON j.document_id = d.id
           WHERE d.work_id = ? AND d.format = 'pdf' ORDER BY j.document_id IS NULL, d.is_main DESC, d.id LIMIT 1""",
        (work_id,),
    ).fetchone()
    if not row:
        raise ValueError("Esta obra não tem um PDF.")
    return row


def _look(conn: sqlite3.Connection, work_id: int, back: bool) -> Row:
    """All that `check` says, and what `start` needs to begin."""
    doc, blocks = _find(conn, work_id), []  # type: sqlite3.Row, List[Said]

    def block(name: str, message: str) -> None:
        blocks.append({"id": name, "message": message})

    where = zotero.folders(get_settings(conn))
    file = documents.resolve_document(conn, doc)
    file = file and file.resolve()
    old_size, new_size, needs = file.stat().st_size if file else 0, 0, []
    if doc["source"] != "zotero":
        block("scope", "Este PDF não veio do Zotero. A troca é só para arquivos vinculados do Zotero.")
    elif _is_stored(where, doc, file):
        block("storage", "Este PDF está guardado dentro do Zotero, que sincroniza esses arquivos por conta própria. A troca é só para arquivos vinculados, em uma pasta sua.")
    elif not file:
        block("missing", "O arquivo não está no caminho indicado.")
    texts: List[sqlite3.Row] = []
    digest = _digest(file) if file else ""
    done = _last_done(conn, doc, digest)
    if back:
        if not done:
            raise ValueError("Não há troca para desfazer nesta obra.")
        kept, new_size = ORIGINALS / done["kept"], done["old_size"]
        texts = _texts(conn, work_id, done["last_edit"])
        if not done["kept"]:
            block("original", "O original desta troca foi apagado.")
        elif _digest(kept) != done["old_sha256"]:
            block("original", "O original guardado não está mais na pasta dos originais, ou mudou.")
        if digest not in ("", done["new_sha256"]):
            block("changed", CHANGED_BACK)
        needs = [(file.parent, new_size)] if file else []
    elif not blocks:
        try:
            job, folder = queue.ready(conn, work_id)
            new_size = (folder / "copia.pdf").stat().st_size
            done = done if done and digest and (done["old_sha256"], done["new_sha256"]) == (job["sha256"], digest) else None
            needs = [(file.parent, new_size)] if done else [(ORIGINALS.parent, old_size), (file.parent, new_size)]
            if done:
                kept = kept_ones.kept(conn, doc["zotero_key"], job["sha256"])
                if not kept or _digest(kept) != job["sha256"]:
                    block("original", doubts.NO_ORIGINAL)
                elif not queue.unsent(conn, doc["zotero_key"], job, fixes.of_document(conn, doc["id"])):
                    block("same", NOTHING_NEW)
            elif digest not in ("", job["sha256"]):
                block("changed", doubts.OUTDATED)
        except ValueError as e:
            block("copy", str(e))
    if doc["source"] == "zotero":
        blocks += _waiting(conn, doc, _keys(texts))
    if file and not any(b["id"] in ("scope", "storage") for b in blocks):
        if not os.access(file, os.W_OK):
            block("in_use", "O arquivo está marcado como só de leitura. Tire essa marca nas propriedades dele.")
        elif _in_use(file) or not digest:
            block("in_use", IN_USE)
        if lacking := _lacking(needs):
            block("room", f"Falta espaço no disco: a troca precisa de {lacking // 1024**2} MB livres.")
    warnings = _warnings(conn, doc)
    if count := len(_keys(texts)):
        warnings.append({"id": "texts", "message": "O texto do destaque que você atualizou depois da troca volta a ser o de antes." if count == 1 else f"O texto dos {count} destaques que você atualizou depois da troca volta a ser o de antes."})
    return {"doc": doc, "file": file, "done": done, "blocks": blocks, "warnings": warnings, "size": old_size, "new_size": new_size}


def check(conn: sqlite3.Connection, work_id: int, back: bool) -> Row:
    """What the user sees before the last click. `again`: the file that is there is already a copy of ours."""
    if _unfinished(conn, _find(conn, work_id)["zotero_key"]):
        raise ValueError("A troca desta obra ainda não terminou.")
    look = _look(conn, work_id, back)
    return {
        "back": back, "again": bool(look["done"]) and not back, "title": look["doc"]["title"], "file": look["file"].name if look["file"] else Path(look["doc"]["path"]).name, "size": look["size"], "new_size": look["new_size"],
        "blocks": look["blocks"], "warnings": look["warnings"],
    }


# --------------------------------------------------------------------------- the files


def _copy(source: Path, target: Path, sha256: str, mtime: Optional[int] = None) -> None:
    """Copies a file, and only goes on when the copy is in the disk and is the same."""
    shutil.copyfile(source, target)
    with target.open("r+b") as f:
        os.fsync(f.fileno())
    if mtime is not None:
        os.utime(target, ns=(mtime, mtime))
    if documents.sha256(target) != sha256:
        raise ValueError("A cópia do arquivo não saiu igual, e a troca parou antes de mudar qualquer coisa. Tente de novo.")


def _swap(beside: Path, target: Path) -> None:
    until = time.monotonic() + REPLACE_SECONDS
    while True:
        try:
            return os.replace(beside, target)
        except PermissionError:
            if time.monotonic() > until:
                raise
            time.sleep(0.2)


def _why(e: Exception) -> str:
    if isinstance(e, ValueError):
        return str(e)
    if isinstance(e, PermissionError):
        return IN_USE
    if isinstance(e, OSError) and e.errno == errno.ENOSPC:
        return "O disco encheu no meio da troca. Nada mudou no Zotero."
    log.error("exchanging a PDF", exc_info=e)
    return f"A troca parou no meio: {e or type(e).__name__}"


# --------------------------------------------------------------------------- the steps


def _go(x: sqlite3.Row) -> None:
    with db_session() as conn:
        doc = _doc(conn, x["attachment_key"])
        if not doc:
            raise ValueError("Este arquivo não está mais no acervo.")
        job, _ = queue.ready(conn, doc["work_id"])
        if (job["document_id"], job["sha256"]) != (doc["id"], x["old_sha256"]):
            raise ValueError(doubts.OUTDATED)
    copy, target, again = doubts.up_to_date(doc["work_id"]), Path(x["target"]), x["from_sha256"] != x["old_sha256"]
    with fixes.writing:  # what is noted of the copy is of this one
        new, size, written = documents.sha256(copy), copy.stat().st_size, queue.sent(copy.parent, job)

    kept = x["kept"] or f"{x['attachment_key']}-{x['old_sha256'][:16]} {target.stem[:60].strip()}.pdf"
    _note(x["id"], state="keeping", new_sha256=new, new_size=size, written_json=written, kept=kept)
    ORIGINALS.mkdir(parents=True, exist_ok=True)
    if not (ORIGINALS / kept).is_file() or documents.sha256(ORIGINALS / kept) != x["old_sha256"]:  # it may be there since another exchange
        if again:  # what is in the library is a copy, and never to be taken for the original
            raise ValueError(doubts.NO_ORIGINAL)
        part = _part(kept)
        _copy(target, part, x["old_sha256"], target.stat().st_mtime_ns)
        os.replace(part, ORIGINALS / kept)

    beside = target.with_name(f"cotejo-{x['attachment_key']}-{x['id']}.tmp")
    _note(x["id"], state="placing", beside=beside.name)
    _copy(copy, beside, new)

    with highlights.mirror_lock:  # no synchronising in the middle
        if documents.sha256(target) != x["from_sha256"]:  # here, as the lock may take long to come
            raise ValueError(doubts.OUTDATED)
        with _noting() as conn:
            conn.execute("BEGIN IMMEDIATE")
            _ready_for_it(conn, x)
            _set(conn, x["id"], state="replacing", last_edit=x["last_edit"] if again else conn.execute("SELECT COALESCE(MAX(id), 0) FROM highlight_edits").fetchone()[0])
        _swap(beside, target)
        _note(x["id"], state="reading")
    _read(x["id"])


def _part(kept: str) -> Path:
    return ORIGINALS / f"{kept}.part"


def _ready_for_it(conn: sqlite3.Connection, x: sqlite3.Row, sparing: Set[str] = frozenset()) -> sqlite3.Row:
    """Looks again at what may have changed since the user clicked, and takes the document for this alone."""
    doc = _doc(conn, x["attachment_key"])
    if not doc:
        raise ValueError("Este arquivo não está mais no acervo.")
    if waiting := _waiting(conn, doc, sparing):
        raise ValueError(waiting[0]["message"])
    _marks_status(conn, x["attachment_key"], "reading", [doc["status"]])
    return doc


def _go_back(x: sqlite3.Row) -> None:
    target = Path(x["target"])
    kept, beside = ORIGINALS / x["kept"], target.with_name(x["beside"])
    _copy(kept, beside, x["old_sha256"], kept.stat().st_mtime_ns)
    with highlights.mirror_lock:
        if documents.sha256(target) != x["new_sha256"]:
            raise ValueError(CHANGED_BACK)
        with _noting() as conn:
            conn.execute("BEGIN IMMEDIATE")
            work_id = (_doc(conn, x["attachment_key"]) or {"work_id": 0})["work_id"]
            _ready_for_it(conn, x, _keys(_texts(conn, work_id, x["last_edit"])))
            _set(conn, x["id"], state="back_replacing")
        with _noting() as conn:  # if the file cannot be replaced, the texts stay as they are too
            highlights.take_back_texts(conn, work_id, x["last_edit"])
            _swap(beside, target)
            _set(conn, x["id"], state="back_reading")
    _read(x["id"])


def _read(exchange_id: int) -> None:
    """Reads the work again, whatever the file is by now, and closes the exchange. That the reading fails does not undo it: the file is there, and the user sees why."""
    x = _row(exchange_id)
    with db_session() as conn:
        doc = _doc(conn, x["attachment_key"])
    problem = x["problem"]
    if doc:
        try:
            with queue.lent() as apart:
                documents.read_document(doc["id"], lambda file, cites: apart(parse_document, file, cites, seconds=queue.BUILD_SECONDS), cites=not doc["reading_only"])
        except Exception as e:
            if queue.closing():
                raise
            if not isinstance(e, ValueError):
                log.exception("reading document %s", doc["id"])
            problem = str(e) or type(e).__name__
            with db_session() as conn:
                conn.execute("UPDATE documents SET status = 'error', error = ? WHERE id = ?", (problem, doc["id"]))
    _tidy(x)
    with _noting() as conn:
        _set(conn, exchange_id, state="undone" if x["state"].startswith("back") else "done", problem=problem, ended_at=_moment())
        if x["state"].startswith("back"):  # with the original, none of the copies that were there is in force
            conn.execute("UPDATE pdf_exchanges SET state = 'undone' WHERE attachment_key = ? AND old_sha256 = ? AND state = 'done'", (x["attachment_key"], x["old_sha256"]))
    zotero_write.start_sending()


# --------------------------------------------------------------------------- when it stopped halfway


def _tidy(x: sqlite3.Row) -> None:
    """Takes away what was only made for the way: it never touches the original nor the file of the user."""
    for file in ([Path(x["target"]).with_name(x["beside"])] if x["beside"] else []) + ([_part(x["kept"])] if x["kept"] else []):
        try:
            file.unlink(missing_ok=True)
        except OSError:  # it is still open: nothing depends on it
            log.warning("could not delete %s", file)


def _withdraw(x: sqlite3.Row, problem: str) -> None:
    """The file of the user is as it was before."""
    _tidy(x)
    kept = x["kept"] if x["kept"] and (ORIGINALS / x["kept"]).is_file() else ""  # it is there only whole and compared
    with _noting() as conn:
        _set(conn, x["id"], state="done" if x["state"].startswith("back") else "cancelled", kept=kept, problem=problem, ended_at=_moment())
        if x["state"] in AFTER:
            _marks_status(conn, x["attachment_key"], "read", ["reading"])


def _decide(exchange_id: int, problem: str) -> bool:
    """What to do with one that did not reach the end. Gives whether only the reading is missing."""
    x = _row(exchange_id)
    if x["state"] in BEFORE:
        _withdraw(x, problem)
        return False
    target, back = Path(x["target"]), x["state"].startswith("back")
    try:
        there = documents.sha256(target)
    except OSError:  # perhaps in a disk that is not plugged: it is looked at again the next time
        with _noting() as conn:
            _set(conn, x["id"], problem=AWAY)
            _marks_status(conn, x["attachment_key"], "read", ["reading"])
        return False
    if there == (x["old_sha256"] if back else x["new_sha256"]):
        with highlights.mirror_lock, _noting() as conn:
            doc = _doc(conn, x["attachment_key"])
            if x["state"] == "back_replacing" and doc:
                highlights.take_back_texts(conn, doc["work_id"], x["last_edit"])
            _marks_status(conn, x["attachment_key"], "reading", ["read", "pending", "error"])
            _set(conn, x["id"], state="back_reading" if back else "reading", problem="")
        return True
    if there == (x["new_sha256"] if back else x["from_sha256"]):
        _withdraw(x, problem)
        return False
    _tidy(x)
    with _noting() as conn:
        _set(conn, x["id"], state="stuck", problem=STRANGE, ended_at=_moment())
        _marks_status(conn, x["attachment_key"], "pending", ["reading"])  # it is read as any other that changed
    documents.start_reading()
    return False


def _unfinished(conn: sqlite3.Connection, attachment_key: str = "") -> List[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM pdf_exchanges WHERE state IN (SELECT value FROM json_each(?)) AND (? = '' OR attachment_key = ?) ORDER BY id", (json.dumps(GOING), attachment_key, attachment_key)
    ).fetchall()


def recover() -> None:
    """When the program opens, before the reading queue: an exchange that was halfway is finished or taken back. Only reading the work is left for later, in the background."""
    with db_session() as conn:
        left = [x["id"] for x in _unfinished(conn)]
    to_read = []
    for exchange_id in left:
        try:
            if _decide(exchange_id, INTERRUPTED):
                to_read.append(exchange_id)
        except Exception:  # the program must open all the same
            log.exception("the exchange %s that stopped halfway", exchange_id)
    if to_read:
        with _lock:
            _launch(to_read)


# --------------------------------------------------------------------------- doing


def _work(ids: Sequence[int]) -> None:
    global _now
    for exchange_id in ids:
        _now = exchange_id
        try:
            x = _row(exchange_id)
            (_read(x["id"]) if x["state"] in AFTER else _go_back(x) if x["state"].startswith("back") else _go(x))
        except Exception as e:
            if queue.closing():
                break  # `recover` goes on when the program opens
            try:
                if _decide(exchange_id, _why(e)):
                    _read(exchange_id)
            except Exception:
                log.exception("the exchange %s", exchange_id)
    _now = 0


def _launch(ids: Sequence[int]) -> None:
    global _thread, _now
    _now = ids[0]
    _thread = threading.Thread(target=_work, args=(ids,), name="exchange", daemon=True)
    _thread.start()


def running() -> bool:
    return _thread is not None and _thread.is_alive()


def start(work_id: int, back: bool) -> None:
    """Begins, in the background; `of_works` follows it. One that stopped halfway, as its disk was not there, goes on from where it was."""
    with _lock:
        if running():
            raise ValueError("Outra troca está em andamento. Espere terminar.")
        with db_session() as conn:
            left = _unfinished(conn, _find(conn, work_id)["zotero_key"])
        if left:
            if _decide(left[0]["id"], INTERRUPTED):
                _launch([left[0]["id"]])
            return
        with db_session() as conn:
            look = _look(conn, work_id, back)
        if look["blocks"]:
            raise ValueError(look["blocks"][0]["message"])
        doc, target = look["doc"], str(look["file"])
        with _noting() as conn:
            if back:
                exchange_id = look["done"]["id"]
                _set(conn, exchange_id, state="back_placing", target=target, beside=f"cotejo-{doc['zotero_key']}-{exchange_id}.tmp", problem="")
            else:
                conn.execute("DELETE FROM pdf_exchanges WHERE attachment_key = ? AND state = 'cancelled' AND kept = ''", (doc["zotero_key"],))
                job, _ = queue.ready(conn, work_id)
                last = look["done"]
                if last:  # those that were not made only say what this one is to say
                    conn.execute("DELETE FROM pdf_exchanges WHERE attachment_key = ? AND state = 'cancelled' AND kept = ?", (doc["zotero_key"], last["kept"]))
                exchange_id = insert_row(conn, "pdf_exchanges", {
                    "attachment_key": doc["zotero_key"], "title": doc["title"], "state": "preparing", "target": target, "old_sha256": job["sha256"], "at": _moment(),
                    **({"from_sha256": last["new_sha256"], **{k: last[k] for k in ("old_size", "kept", "last_edit")}} if last else {"from_sha256": job["sha256"], "old_size": look["size"]}),
                })
        _launch([exchange_id])


def of_works(conn: sqlite3.Connection) -> Dict[int, Row]:
    """
    How the exchange of each work is. `state` is the step, while there is one, and `halfway` that it stopped there. `problem` is why the last one, or the last return,
    was not made. `done` is the one in force, and `kept` whether its original is still there to go back.
    """
    found: Dict[int, Row] = {}
    for x in conn.execute("SELECT x.*, d.work_id, d.sha256 AS now FROM pdf_exchanges x JOIN documents d ON d.zotero_key = x.attachment_key AND d.source = 'zotero' ORDER BY x.id"):
        going, running = x["state"] in GOING, x["id"] == _now
        in_place = x["state"] == "done" and (x["new_sha256"] == x["now"] or bool(x["problem"]))  # if the reading failed, what is noted of the file is still of the other
        before = None if x["state"] == "done" else found.get(x["work_id"], {}).get("done")  # one in force stays so when what came after it was not made, or was undone
        found[x["work_id"]] = {
            "state": x["state"] if going else "", "running": running, "halfway": going and not running, "back": x["state"].startswith("back"), "problem": x["problem"],
            "done": {"at": x["at"], "size": x["old_size"], "kept": bool(x["kept"])} if in_place else before,
        }
    return found


# --------------------------------------------------------------------------- the originals


def originals(conn: sqlite3.Connection) -> Row:
    """Those that are kept, the newest first. `needed`: without it, the exchange cannot be undone, nor the text corrected any more."""
    rows: Dict[str, sqlite3.Row] = {}
    for x in conn.execute(
        """SELECT x.*, d.work_id FROM pdf_exchanges x LEFT JOIN documents d ON d.zotero_key = x.attachment_key AND d.source = 'zotero' WHERE x.kept != '' ORDER BY x.state IN ('undone', 'cancelled') DESC, x.id"""
    ):
        rows[x["kept"]] = x  # the same original may be of more than one: what counts is the one in force
    items = [
        {"id": x["id"], "title": x["title"], "work_id": x["work_id"], "at": x["at"], "size": file.stat().st_size, "needed": x["state"] not in ("undone", "cancelled"), "busy": x["state"] in GOING}
        for x in rows.values() if (file := ORIGINALS / x["kept"]).is_file()
    ]
    return {"folder": str(ORIGINALS), "size": sum(i["size"] for i in items), "items": sorted(items, key=lambda i: i["id"], reverse=True)}


def delete_original(conn: sqlite3.Connection, exchange_id: int) -> None:
    """Only when the user asks. An exchange in force stays noted, without the way back; of the others nothing is left to say."""
    x = conn.execute("SELECT * FROM pdf_exchanges WHERE id = ? AND kept != ''", (exchange_id,)).fetchone()
    if not x:
        raise ValueError("Este original não está mais guardado. Recarregue a lista.")
    conn.execute("BEGIN IMMEDIATE")
    if conn.execute("SELECT 1 FROM pdf_exchanges WHERE kept = ? AND state IN (SELECT value FROM json_each(?))", (x["kept"], json.dumps(GOING))).fetchone():
        raise ValueError("A troca desta obra ainda não terminou.")
    try:
        (ORIGINALS / Path(x["kept"]).name).unlink(missing_ok=True)
    except PermissionError as e:
        raise ValueError(IN_USE) from e
    conn.execute("DELETE FROM pdf_exchanges WHERE kept = ? AND state != 'done'", (x["kept"],))
    conn.execute("UPDATE pdf_exchanges SET kept = '' WHERE kept = ?", (x["kept"],))
