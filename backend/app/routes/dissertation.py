"""The dissertation as a whole: see services/dissertation.py, people.py, support.py, through.py and snapshots.py."""

import sqlite3
from typing import Any, Callable, Dict, List, Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.db import db_session
from app.routes._scope import Coded
from app.services import dissertation, maps, people, snapshots, support, through

router = APIRouter(prefix="/api/dissertation", tags=["dissertation"])


class Bring(BaseModel):
    folder: str = Field(min_length=1, max_length=1000)
    on: bool


class Choice(BaseModel):
    folder: Optional[str] = Field(default=None, max_length=1000)
    order: Optional[List[str]] = Field(default=None, max_length=500)
    off: Optional[List[str]] = Field(default=None, max_length=500)
    divide: Optional[str] = Field(default=None, max_length=50)


class Say(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    what: Literal["hidden", "known", "twice", "added"]
    on: bool = True


class Named(BaseModel):
    label: str = Field(default="", max_length=100)


def _answer(work: Callable[[sqlite3.Connection], Any]) -> Any:
    with db_session() as conn:
        try:
            return work(conn)
        except LookupError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))


def _told(conn: sqlite3.Connection) -> Dict[str, Any]:
    return {**dissertation.told(conn), "left": snapshots.left(conn)}


@router.get("")
def told() -> Dict[str, Any]:
    return _answer(_told)


@router.put("")
def choose(req: Choice) -> Dict[str, Any]:
    """The folder, which of its files are chapters and in what order, and the collection that divides the works cited."""
    def work(conn: sqlite3.Connection) -> Dict[str, Any]:
        dissertation.choose(conn, **req.model_dump(exclude_none=True))
        return _told(conn)

    return _answer(work)


@router.get("/people")
def who(against: int = 0) -> Dict[str, Any]:
    """`against` is a snapshot to compare with."""
    return _answer(lambda conn: snapshots.beside(conn, against, "people", people.table(conn)))


@router.get("/people/places")
def where(key: str) -> List[Dict[str, Any]]:
    return _answer(lambda conn: people.places(conn, key))


@router.post("/people")
def say(req: Say) -> Dict[str, bool]:
    _answer(lambda conn: people.say(conn, req.name, req.what, req.on))
    return {"ok": True}


@router.get("/words")
def words(kind: Literal["term", "place"] = "term", notes: bool = False, against: int = 0) -> Dict[str, Any]:
    return _answer(lambda conn: snapshots.beside(conn, against, kind, dissertation.words(conn, kind, notes), notes))


@router.get("/words/{entry_id}")
def word_places(entry_id: int, chapter: str = "", notes: bool = False) -> List[Dict[str, Any]]:
    return _answer(lambda conn: dissertation.word_places(conn, entry_id, chapter, notes))


@router.get("/words/{entry_id}/through")
def through_whom(entry_id: int, chapter: str = "", notes: bool = False) -> Dict[str, Any]:
    return _answer(lambda conn: through.table(conn, entry_id, chapter, notes))


@router.get("/words/{entry_id}/through/paragraphs")
def through_one(entry_id: int, by: str, chapter: str = "", notes: bool = False) -> List[Dict[str, Any]]:
    """`by` is the `key` of one of those in the table."""
    return _answer(lambda conn: through.paragraphs(conn, entry_id, by, chapter, notes))


@router.post("/snapshots/weekly")
def weekly() -> List[Dict[str, Any]]:
    """The snapshots of this folder, after keeping the one of the week, if it is time. Each screen asks for it when it opens."""
    return _answer(snapshots.weekly)


@router.post("/snapshots")
def keep(req: Named) -> List[Dict[str, Any]]:
    return _answer(lambda conn: snapshots.keep(conn, req.label))


@router.post("/snapshots/bring")
def bring(req: Bring) -> Dict[str, Any]:
    """Brings the snapshots of a folder that is gone to that of now or, with `on` false, stops offering them."""
    def work(conn: sqlite3.Connection) -> Dict[str, Any]:
        snapshots.bring(conn, req.folder, req.on)
        return _told(conn)

    return _answer(work)


@router.put("/snapshots/{snapshot_id}")
def rename(snapshot_id: int, req: Named) -> List[Dict[str, Any]]:
    return _answer(lambda conn: snapshots.rename(conn, snapshot_id, req.label))


@router.delete("/snapshots/{snapshot_id}")
def delete(snapshot_id: int) -> List[Dict[str, Any]]:
    return _answer(lambda conn: snapshots.delete(conn, snapshot_id))


@router.get("/support")
def rests_on() -> Dict[str, Any]:
    return _answer(support.support)


@router.get("/support/balance")
def balance() -> Dict[str, Any]:
    return _answer(support.balance)


@router.get("/support/sources")
def sources(chapter: str = "", whole: bool = False) -> Dict[str, Any]:
    """`whole` also brings the sources that a single work cites."""
    def work(conn: sqlite3.Connection) -> Dict[str, Any]:
        drawn = support.sources(conn, chapter, None if whole else support.SHARED)
        return {**drawn, "reviewed": maps.checked(conn, drawn)}

    return _answer(work)


@router.get("/support/codes")
def coded(codes: Coded, chapter: str = "") -> Dict[str, Any]:
    return _answer(lambda conn: support.unused_codes(conn, codes.code, codes.every, chapter))
