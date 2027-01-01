"""Doing the text of a scanned PDF again, in a copy."""

import sqlite3
from typing import Annotated, Any, Callable, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.db import db_session
from app.services import pages
from app.services.ocr import doubts, exchange, pagewise, queue

router = APIRouter(prefix="/api", tags=["ocr"])


class Ask(BaseModel):
    with_model: bool = False
    pages: Optional[List[Annotated[int, Field(ge=1)]]] = Field(default=None, max_length=20000)  # without them, the whole book


class Pause(BaseModel):
    paused: bool


def _change(work: Callable[[sqlite3.Connection], None]) -> Dict[str, Any]:
    with db_session() as conn:
        try:
            work(conn)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
    queue.start()
    return status()


@router.get("/ocr")
def status() -> Dict[str, Any]:
    with db_session() as conn:
        found, exchanges = queue.progress(conn), exchange.of_works(conn)
    return {**found, "running": found["running"] or any(e["running"] for e in exchanges.values()), "exchanges": exchanges}


@router.post("/works/{work_id}/ocr")
def ask(work_id: int, req: Ask) -> Dict[str, Any]:
    return _change(lambda conn: queue.ask(conn, work_id, req.with_model, req.pages))


@router.post("/works/{work_id}/ocr/pause")
def pause(work_id: int, req: Pause) -> Dict[str, Any]:
    return _change(lambda conn: queue.pause(conn, work_id, req.paused))


@router.delete("/works/{work_id}/ocr")
def throw_away(work_id: int) -> Dict[str, Any]:
    gone: List[int] = []

    def give_up(conn: sqlite3.Connection) -> None:
        if document_id := queue.take_off(conn, work_id):
            gone.append(document_id)

    _change(give_up)
    queue.forget(gone)
    return status()


@router.get("/works/{work_id}/ocr")
def offer(work_id: int) -> Dict[str, Any]:
    try:
        found = queue.offer(work_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    with db_session() as conn:
        try:
            bad = pagewise.bad_ones(conn, work_id)
        except ValueError:  # nothing is known of its pages
            bad = []
        labels = dict(conn.execute("SELECT p.page_num, p.printed_page FROM pages p JOIN documents d ON d.id = p.document_id WHERE d.work_id = ? AND d.is_main = 1 AND p.printed_page != ''", (work_id,)).fetchall())
    return {**found, "bad": bad, "printed": labels}


@router.get("/works/{work_id}/ocr/chosen")
def chosen(work_id: int, said: str = Query(max_length=2000)) -> Dict[str, Any]:
    """Which pages are those that the user names."""
    with db_session() as conn:
        found, unknown = pages.chosen(conn, work_id, said)
    return {"pages": found, "unknown": unknown}


@router.get("/works/{work_id}/ocr/copy")
def get_copy(work_id: int) -> FileResponse:
    """The copy, with what the user said until now, which may have to be written first."""
    try:
        file = doubts.up_to_date(work_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return FileResponse(file, media_type="application/pdf", content_disposition_type="inline", filename=file.name)


# --------------------------------------------------------------------------- checking it

Point = Annotated[float, Field(allow_inf_nan=False)]


class Said(BaseModel):
    page: int = Field(ge=1)
    boxes: List[Annotated[List[Point], Field(min_length=4, max_length=4)]] = Field(min_length=1, max_length=200)
    text: str = Field(max_length=2000)
    note: Optional[int] = Field(default=None, ge=0, le=9999)


def _asked(work: Callable[[sqlite3.Connection], Dict[str, Any]]) -> Dict[str, Any]:
    with db_session() as conn:
        try:
            return work(conn)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))


@router.get("/works/{work_id}/ocr/check")
def check(work_id: int) -> Dict[str, Any]:
    return _asked(lambda conn: doubts.overview(conn, work_id))


@router.get("/works/{work_id}/ocr/pages/{num}")
def words_of_page(work_id: int, num: int) -> Dict[str, Any]:
    return _asked(lambda conn: doubts.page(conn, work_id, num))


@router.get("/works/{work_id}/ocr/words")
def selected_words(work_id: int, page: int = Query(ge=1), start: int = Query(ge=0), end: int = Query(ge=1)) -> Dict[str, Any]:
    """Those of the copy that are where a stretch of the text of the work is."""
    return _asked(lambda conn: doubts.selected(conn, work_id, page, start, end))


@router.get("/works/{work_id}/ocr/fixes")
def waiting(work_id: int) -> Dict[str, Any]:
    """What was corrected and is not in the file of the work yet."""
    return _asked(lambda conn: doubts.waiting(conn, work_id))


@router.get("/works/{work_id}/ocr/marks")
def marks(work_id: int) -> Dict[str, Any]:
    try:
        return doubts.marks_of(work_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/works/{work_id}/ocr/fixes")
def say(work_id: int, req: Said) -> Dict[str, Any]:
    return _asked(lambda conn: doubts.say(conn, work_id, req.page, req.boxes, req.text, req.note))


@router.delete("/works/{work_id}/ocr/fixes/{fix_id}")
def take_back(work_id: int, fix_id: int) -> Dict[str, Any]:
    return _asked(lambda conn: doubts.take_back(conn, work_id, fix_id))


@router.post("/works/{work_id}/ocr/write")
def write(work_id: int) -> Dict[str, Any]:
    """Puts in the copy what the user said and it does not have yet."""
    try:
        doubts.up_to_date(work_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"behind": 0}


# --------------------------------------------------------------------------- in the place of the PDF of Zotero


@router.get("/works/{work_id}/ocr/exchange")
def look_at_exchange(work_id: int, back: bool = False) -> Dict[str, Any]:
    """What keeps the copy from taking the place of the PDF or, with `back`, the original from coming back, and what the user has to know before."""
    return _asked(lambda conn: exchange.check(conn, work_id, back))


def _exchange(work_id: int, back: bool) -> Dict[str, Any]:
    try:
        exchange.start(work_id, back)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    return status()


@router.post("/works/{work_id}/ocr/exchange")
def do_exchange(work_id: int) -> Dict[str, Any]:
    return _exchange(work_id, False)


@router.delete("/works/{work_id}/ocr/exchange")
def undo_exchange(work_id: int) -> Dict[str, Any]:
    return _exchange(work_id, True)


@router.get("/originals")
def originals() -> Dict[str, Any]:
    with db_session() as conn:
        return exchange.originals(conn)


@router.delete("/originals/{exchange_id}")
def delete_original(exchange_id: int) -> Dict[str, Any]:
    _asked(lambda conn: exchange.delete_original(conn, exchange_id) or {})
    return originals()
