"""The note of a work in Obsidian, where its highlights are in the vault, and the boards drawn here: see `services/obsidian.py`, `drawings.py` and `boards.py`."""

import sqlite3
from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.db import db_session
from app.routes import program
from app.services import boards, drawings, highlights, obsidian, reading_notes, zotero_write
from app.services.llm_provider import get_settings

router = APIRouter(prefix="/api", tags=["obsidian"])


class Wanted(BaseModel):
    """The highlights to go in the note, by their keys, and whether the reading note goes too. `over` is what the user was shown and accepted to lose."""

    keys: List[str] = Field(default=[], max_length=20000)
    reading_note: bool = False
    over: str = Field(default="", max_length=40)


@router.get("/works/{work_id}/obsidian")
def look(work_id: int) -> Dict[str, Any]:
    with db_session() as conn:
        try:
            return obsidian.look(conn, work_id)
        except obsidian.ObsidianError as e:
            raise HTTPException(status_code=400, detail=str(e))


@router.post("/works/{work_id}/obsidian")
def write(work_id: int, req: Wanted, request: Request) -> Dict[str, Any]:
    note = None
    try:
        if req.reading_note:  # as Zotero has it now
            with highlights.mirror_lock, db_session() as conn:
                mine = reading_notes.of_work(conn, work_id, get_settings(conn))["mine"]
                note = mine["html"] if mine else ""
            zotero_write.start_sending()
        with db_session() as conn:
            # The same address whichever name the page was opened by, or each would write the note again.
            origin = program.home(str(request.base_url).rstrip("/").replace("//localhost", "//127.0.0.1"))
            return obsidian.write(conn, work_id, req.keys, note, origin, req.over)
    except (obsidian.ObsidianError, reading_notes.NoteError) as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/works/{work_id}/drawings")
def where(work_id: int) -> Dict[str, Any]:
    """In which drawings and notes of the vault the highlights of a work are."""
    try:
        with db_session() as conn:
            _, vault = obsidian._folder(conn)
        seen = drawings.scan(vault)  # the first time it reads the whole vault
        with db_session() as conn:
            return drawings.of_work(conn, work_id, vault, seen)
    except obsidian.ObsidianError as e:
        raise HTTPException(status_code=400, detail=str(e))


# --------------------------------------------------------------------------- the boards


class NewBoard(BaseModel):
    """With `copy_of`, the board it is a copy of, the name is made here."""

    name: str = Field(default="", max_length=400)
    copy_of: Optional[int] = None
    scene: Optional[str] = None


class Board(BaseModel):
    """`revision` is that of what was read, and `back` undoes a joining. The address has no id, as only a whole one may have a body this large (`security.UPLOADS`)."""

    id: int
    scene: str
    revision: str = Field(max_length=100)
    back: bool = False


def _of_boards(work: Callable[[sqlite3.Connection], Dict[str, Any]]) -> Dict[str, Any]:
    try:
        with db_session() as conn:
            return work(conn)
    except boards.BoardGone as e:
        raise HTTPException(status_code=404, detail=str(e))
    except obsidian.ObsidianError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/boards")
def every_board() -> Dict[str, Any]:
    return _of_boards(boards.every)


@router.get("/boards/{board_id}")
def read_board(board_id: int, seen: str = "") -> Dict[str, Any]:
    return _of_boards(lambda conn: boards.read(conn, board_id, seen))


@router.post("/boards")
def make_board(req: NewBoard) -> Dict[str, Any]:
    return _of_boards(lambda conn: boards.make(conn, req.name, req.copy_of, req.scene))


@router.put("/boards")
def save_board(req: Board) -> Dict[str, Any]:
    return _of_boards(lambda conn: boards.save(conn, req.id, req.scene, req.revision, req.back))
