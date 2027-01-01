"""Names of one person, joined and separated by the user: see services/same_people.py."""

import sqlite3
from typing import Annotated, Any, Callable, Dict

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.db import db_session
from app.services import crossing, same_people

router = APIRouter(prefix="/api/same-people", tags=["same people"])

Name = Annotated[str, Field(min_length=1, max_length=300, pattern=r"\w")]


class Joined(BaseModel):
    a: Name
    b: Name
    shown: Name


def _answer(work: Callable[[sqlite3.Connection], Dict[str, Any]]) -> Dict[str, Any]:
    with db_session() as conn:
        try:
            return work(conn)
        except LookupError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))


@router.get("")
def who_is(name: Annotated[Name, Query()]) -> Dict[str, Any]:
    """The names that are already of who has this one, and those near it, for the user to choose from."""
    def look(conn: sqlite3.Connection) -> Dict[str, Any]:
        who = same_people.People(conn).named(name)
        return {"name": who.name if who else name, "also": who.others if who else [], "near": crossing.alike(conn, same_people.whole(name))}

    return _answer(look)


@router.get("/compare")
def compare(a: Annotated[Name, Query()], b: Annotated[Name, Query()]) -> Dict[str, Any]:
    """What there is under each of two names, which the user sees before saying that they are of one person. It changes nothing."""
    return _answer(lambda conn: {"a": crossing.signed(conn, same_people.whole(a)), "b": crossing.signed(conn, same_people.whole(b))})


@router.post("")
def join(req: Joined) -> Dict[str, Any]:
    def work(conn: sqlite3.Connection) -> Dict[str, Any]:
        who = same_people.join(conn, req.a, req.b, req.shown)
        return {"name": who.name, "also": who.others}

    return _answer(work)


@router.delete("")
def separate(name: Annotated[Name, Query()]) -> Dict[str, Any]:
    def work(conn: sqlite3.Connection) -> Dict[str, Any]:
        same_people.separate(conn, name)
        return {"separated": name}

    return _answer(work)
