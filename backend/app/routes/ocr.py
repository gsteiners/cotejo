"""Doing the text of a scanned PDF again, in a copy."""

import sqlite3
from typing import Any, Callable, Dict, List

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.db import db_session
from app.services.ocr import queue

router = APIRouter(prefix="/api", tags=["ocr"])


class Ask(BaseModel):
    with_model: bool = False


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
        return queue.progress(conn)


@router.post("/works/{work_id}/ocr")
def ask(work_id: int, req: Ask) -> Dict[str, Any]:
    return _change(lambda conn: queue.ask(conn, work_id, req.with_model))


@router.post("/works/{work_id}/ocr/pause")
def pause(work_id: int, req: Pause) -> Dict[str, Any]:
    return _change(lambda conn: queue.pause(conn, work_id, req.paused))


@router.delete("/works/{work_id}/ocr")
def throw_away(work_id: int) -> Dict[str, Any]:
    gone: List[int] = []
    _change(lambda conn: gone.append(queue.take_off(conn, work_id)))
    queue.forget(gone)
    return status()


@router.get("/works/{work_id}/ocr")
def offer(work_id: int) -> Dict[str, Any]:
    try:
        return queue.offer(work_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/works/{work_id}/ocr/copy")
def get_copy(work_id: int) -> FileResponse:
    with db_session() as conn:
        try:
            file = queue.copy_of(conn, work_id)
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))
    return FileResponse(file, media_type="application/pdf", content_disposition_type="inline", filename=file.name)
