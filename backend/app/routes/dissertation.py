"""The dissertation as a whole: see services/dissertation.py, people.py, support.py, through.py, score.py, snapshots.py, goals.py and
through_lines.py."""

import sqlite3
from typing import Any, Callable, Dict, List, Literal, Optional

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from app.db import db_session
from app.routes._scope import Coded
from app.services import anchors, dissertation, docx, goals, maps, people, score, snapshots, support, through, through_lines
from app.services.line_roles import Role
from app.services.llm_provider import AIError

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


class Where(BaseModel):
    """A paragraph: see `anchors.located`."""
    chapter: str = Field(min_length=1, max_length=1000)
    at: int = -1
    text: str = Field(default="", max_length=5000)
    section: str = Field(default="", max_length=2000)


class GoalChange(BaseModel):
    """Only what is sent changes."""
    title: str = Field(default="", min_length=1, max_length=500, pattern=r"\S")
    note: str = Field(default="", max_length=20000)
    state: goals.State = "todo"
    chapter: str = Field(default="", max_length=1000)  # empty is the whole dissertation
    place: Optional[Where] = None
    code: str = Field(default="", max_length=250)
    hypothesis_id: Optional[int] = None


class NewGoal(GoalChange):
    title: str = Field(min_length=1, max_length=500, pattern=r"\S")


class About(BaseModel):
    """What a through line is about, by the `key` it has in the score of the dissertation, in the codebook or in the hypotheses."""
    kind: through_lines.Kind
    key: str = Field(min_length=1, max_length=500)


class LineChange(BaseModel):
    """Only what is sent changes."""
    name: str = Field(default="", min_length=1, max_length=200, pattern=r"\S")
    note: str = Field(default="", max_length=5000)
    anchor: Optional[About] = None


class NewLine(LineChange):
    name: str = Field(min_length=1, max_length=200, pattern=r"\S")


class NewMark(BaseModel):
    place: Where
    role: Role
    note: str = Field(default="", max_length=5000)


class MarkChange(BaseModel):
    """Only what is sent changes. A role, also the one it has, reviews a suggestion."""
    place: Optional[Where] = None
    role: Role = "planted"
    note: str = Field(default="", max_length=5000)


class Suggest(BaseModel):
    """`model` is the one that the user was told of, and `places`, all the passages that they agreed to send."""
    model: str = Field(min_length=1, max_length=300)
    places: List[Where] = Field(min_length=1, max_length=500)


class Chosen(BaseModel):
    ids: List[int] = Field(min_length=1, max_length=10000)
    title: str = Field(min_length=1, max_length=300, pattern=r"\S")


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


@router.get("/score")
def by_section(of: score.Of = "person", notes: bool = False) -> Dict[str, Any]:
    """`notes` also counts the people, terms and places of the notes; those of the sources and works always count."""
    return _answer(lambda conn: score.table(conn, of, notes))


@router.get("/score/places")
def in_section(of: score.Of, key: str, section: str = "", notes: bool = False) -> List[Dict[str, Any]]:
    return _answer(lambda conn: score.places(conn, of, key, section, notes))


@router.get("/snapshots/now")
def sums_of_now() -> Optional[Dict[str, Any]]:
    """What a snapshot kept now would have in the curve, or nothing when a file cannot be read."""
    return _answer(snapshots.now)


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


@router.post("/goals/follow")
def follow() -> List[Dict[str, Any]]:
    """The goals, after noting where the paragraphs they are tied to are now. The screen asks for it when it opens and when the user comes back from Word."""
    return _answer(goals.follow)


@router.get("/goals/paragraphs")
def paragraphs(chapter: str = "", q: str = "") -> Dict[str, Any]:
    return _answer(lambda conn: anchors.paragraphs(conn, chapter, q))


@router.post("/goals/place")
def goal_place(req: Where) -> Dict[str, Any]:
    """The paragraph that a goal would be tied to, before there is one."""
    return _answer(lambda conn: anchors.place(conn, **req.model_dump()))


@router.post("/goals/export")
def export_goals(req: Chosen) -> Response:
    return Response(_answer(lambda conn: goals.export(conn, req.ids, req.title.strip())), media_type=docx.MIME)


@router.post("/goals")
def create_goal(req: NewGoal) -> List[Dict[str, Any]]:
    def work(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
        goals.create(conn, req.model_dump(exclude_unset=True))
        return goals.listed(conn)

    return _answer(work)


@router.patch("/goals/{goal_id}")
def change_goal(goal_id: int, req: GoalChange) -> List[Dict[str, Any]]:
    def work(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
        goals.change(conn, goal_id, req.model_dump(exclude_unset=True))
        return goals.listed(conn)

    return _answer(work)


@router.delete("/goals/{goal_id}")
def delete_goal(goal_id: int) -> List[Dict[str, Any]]:
    def work(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
        goals.delete(conn, goal_id)
        return goals.listed(conn)

    return _answer(work)


# --------------------------------------------------------------------------- the through lines


def _lines(work: Callable[[sqlite3.Connection], Any]) -> List[Dict[str, Any]]:
    """Does something to them, and gives them all."""
    def done(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
        work(conn)
        return through_lines.listed(conn)

    return _answer(done)


@router.post("/through-lines/follow")
def follow_lines() -> List[Dict[str, Any]]:
    """The through lines, after noting where their passages are now: as `/goals/follow`."""
    return _answer(through_lines.follow)


@router.post("/through-lines")
def create_line(req: NewLine) -> List[Dict[str, Any]]:
    return _lines(lambda conn: through_lines.create(conn, req.model_dump(exclude_unset=True)))


@router.patch("/through-lines/marks/{mark_id}")
def change_mark(mark_id: int, req: MarkChange) -> List[Dict[str, Any]]:
    return _lines(lambda conn: through_lines.change_mark(conn, mark_id, req.model_dump(exclude_unset=True)))


@router.delete("/through-lines/marks/{mark_id}")
def unmark(mark_id: int) -> List[Dict[str, Any]]:
    return _lines(lambda conn: through_lines.unmark(conn, mark_id))


@router.patch("/through-lines/{line_id}")
def change_line(line_id: int, req: LineChange) -> List[Dict[str, Any]]:
    return _lines(lambda conn: through_lines.change(conn, line_id, req.model_dump(exclude_unset=True)))


@router.delete("/through-lines/{line_id}")
def delete_line(line_id: int) -> List[Dict[str, Any]]:
    return _lines(lambda conn: through_lines.delete(conn, line_id))


@router.get("/through-lines/{line_id}/passages")
def line_passages(line_id: int) -> Dict[str, Any]:
    """Where what a line is about is in the chapters, and the model that may be asked of the roles. Nothing is asked of it here."""
    return _answer(lambda conn: through_lines.passages(conn, line_id))


@router.post("/through-lines/{line_id}/marks")
def mark(line_id: int, req: NewMark) -> List[Dict[str, Any]]:
    return _lines(lambda conn: through_lines.mark(conn, line_id, req.model_dump()))


@router.post("/through-lines/{line_id}/suggest")
def suggest(line_id: int, req: Suggest) -> Dict[str, Any]:
    """Asks the model of the texts for the role of these passages, which go to it. The screen only calls this after the user agreed, seeing who it is and how many they are."""
    asked = _answer(lambda conn: through_lines.asking(conn, line_id, req.model, [p.model_dump() for p in req.places]))
    try:
        said = through_lines.ask(asked)
    except AIError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return _answer(lambda conn: {**through_lines.suggested(conn, asked, said), "lines": through_lines.listed(conn)})


@router.delete("/through-lines/{line_id}/suggestions")
def discard(line_id: int) -> List[Dict[str, Any]]:
    """Takes away the suggestions that were not reviewed."""
    return _lines(lambda conn: through_lines.discard(conn, line_id))
