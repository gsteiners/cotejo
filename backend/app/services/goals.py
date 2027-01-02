"""What the user wants to do in the dissertation: `ligar o regulamento de 1871 aos contratos dos atores`.

A goal is of a chapter or of the whole dissertation, and may be tied to a paragraph, a code and a hypothesis. It never vanishes because what it is tied to
did: it stays in the list, which says so, and the user chooses another place or unties it. Only they delete one. As the snapshots, those of a folder are
seen only with it, and `snapshots.left` offers to bring them when it is gone and another is chosen.

How a paragraph is found again when Word changed the text is in `anchors.py`.
"""

import sqlite3
from typing import Any, Dict, Iterable, List, Literal, Optional, Sequence, Tuple

from app.db import insert_row
from app.language import say
from app.services import anchors, codebook, codes, docx

State = Literal["todo", "done", "dropped"]
STATES: Dict[str, str] = {"todo": "A fazer", "done": "Feita", "dropped": "Deixada de lado"}

Row = Dict[str, Any]


# --------------------------------------------------------------------------- the list


def _rows(conn: sqlite3.Connection) -> List[sqlite3.Row]:
    return conn.execute("SELECT * FROM revision_goals WHERE folder = ? ORDER BY id", (anchors.here(conn),)).fetchall()


def known_codes(conn: sqlite3.Connection) -> Dict[str, str]:
    """The path of each code there is, by its key."""
    return {codebook.key_of(t): codebook.path_of(t) for t in codes.load(conn).all(codes.used(conn))}


def told_code(code: str, known: Dict[str, str]) -> Optional[Row]:
    """The code that something is tied to: one that was deleted goes on with its name."""
    return {"key": code.lower(), "path": known.get(code.lower(), code), "gone": code.lower() not in known} if code else None


def follow_hypotheses(conn: sqlite3.Connection, table: str) -> None:
    """Keeps the title that each hypothesis has now, which is all that is left of one when it is deleted."""
    conn.execute(f"UPDATE {table} SET hypothesis = h.title FROM hypotheses h WHERE h.id = hypothesis_id AND hypothesis != h.title")


def listed(conn: sqlite3.Connection, now: Optional[anchors.Now] = None) -> List[Row]:
    """The goals in the order of the text: those of the whole dissertation, and then of each chapter, by the place of the paragraph."""
    now = now or anchors.Now(conn)
    known = known_codes(conn)
    titles = dict(conn.execute("SELECT id, title FROM hypotheses").fetchall())
    out = []
    for r in _rows(conn):
        chapter, how, part, kept = anchors.seen(r, now)
        place = anchors.told(now, part, how, kept, offer=r["state"] == "todo") if kept else None
        out.append({
            **{k: r[k] for k in ("id", "title", "note", "state", "created_at", "updated_at", "closed_at")},
            "chapter": chapter, "chapter_name": now.names.get(chapter) or r["chapter_name"], "missing": how if not kept and how != "here" else "", "place": place,
            "code": told_code(r["code"], known),
            "hypothesis": {"id": r["hypothesis_id"], "title": titles.get(r["hypothesis_id"], r["hypothesis"]), "gone": r["hypothesis_id"] not in titles} if r["hypothesis_id"] else None,
        })
    last_of_all = len(now.chapters)
    return sorted(out, key=lambda g: (now.place.get(g["chapter"], last_of_all) if g["chapter_name"] else -1, g["place"]["at"] if g["place"] else -1, g["id"]))


def follow(conn: sqlite3.Connection) -> List[Row]:
    """The list, after noting where each goal is now: see `anchors.follow`."""
    now = anchors.Now(conn)
    for r in _rows(conn):
        anchors.follow(conn, "revision_goals", r, now)
    follow_hypotheses(conn, "revision_goals")
    return listed(conn, now)


# --------------------------------------------------------------------------- what the user does


def _one(conn: sqlite3.Connection, goal_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM revision_goals WHERE id = ? AND folder = ?", (goal_id, anchors.here(conn))).fetchone()
    if not row:
        raise LookupError("Esta meta não existe mais.")
    return row


_stamp = anchors.stamp


def _values(conn: sqlite3.Connection, said: Row) -> Row:
    """What is stored of what the user said. The chapter is that of the paragraph, when there is one: another chapter alone unties it."""
    values: Row = {k: v.strip() for k, v in said.items() if k in ("title", "note") and v is not None}
    if state := said.get("state"):
        values.update(state=state, closed_at="" if state == "todo" else _stamp())
    if said.get("place") or said.get("chapter"):
        now = anchors.Now(conn)
        if said.get("place"):
            values.update(anchors.tied(anchors.located(now, **said["place"])))
        elif said["chapter"] in now.names:
            values.update(chapter=said["chapter"], chapter_name=now.names[said["chapter"]], paragraph_json="")
        else:
            raise LookupError("Não encontrei mais este capítulo.")
    else:
        if "chapter" in said:
            values.update(chapter="", chapter_name="", paragraph_json="")
        if "place" in said:
            values["paragraph_json"] = ""
    if "code" in said:
        known = known_codes(conn) if said["code"] else {}
        if said["code"] and said["code"].lower() not in known:
            raise LookupError("Este código não existe mais. Recarregue a página.")
        values["code"] = known.get((said["code"] or "").lower(), "")
    if "hypothesis_id" in said:
        row = conn.execute("SELECT title FROM hypotheses WHERE id = ?", (said["hypothesis_id"],)).fetchone()
        if said["hypothesis_id"] and not row:
            raise LookupError("Hipótese não encontrada.")
        values.update(hypothesis_id=said["hypothesis_id"] or None, hypothesis=row["title"] if row else "")
    return values


def create(conn: sqlite3.Connection, said: Row) -> int:
    folder = anchors.here(conn)
    if not folder:
        raise ValueError("Escolha antes a pasta da dissertação, em Dissertação inteira.")
    return insert_row(conn, "revision_goals", {"folder": folder, **_values(conn, said), "created_at": _stamp(), "updated_at": _stamp()})


def change(conn: sqlite3.Connection, goal_id: int, said: Row) -> None:
    """Only what is in `said`: what a goal is tied to stays, also when it is not found, until the user says another thing of it."""
    row = _one(conn, goal_id)
    if said.get("state") == row["state"]:
        said = {k: v for k, v in said.items() if k != "state"}  # the day it was done stays
    if values := _values(conn, said):
        values["updated_at"] = _stamp()
        conn.execute(f"UPDATE revision_goals SET {', '.join(f'{k} = ?' for k in values)} WHERE id = ?", [*values.values(), goal_id])


def delete(conn: sqlite3.Connection, goal_id: int) -> None:
    conn.execute("DELETE FROM revision_goals WHERE id = ?", (_one(conn, goal_id)["id"],))

# --------------------------------------------------------------------------- taking them away


def export(conn: sqlite3.Connection, ids: Iterable[int], title: str) -> bytes:
    """These goals in a .docx, in the order of the text, each with its state and what it is tied to."""
    wanted = set(ids)
    goals = [g for g in listed(conn) if g["id"] in wanted]
    if not goals:
        raise LookupError("Estas metas não existem mais. Recarregue a página.")
    out: List[Tuple[str, Sequence[docx.Run]]] = [("title", [(title, "")])]
    chapter = None
    for g in goals:
        if g["chapter_name"] != chapter:
            chapter = g["chapter_name"]
            out.append(("heading", [(chapter or say("Dissertação inteira"), "")]))
        out.append(("reference", [({"todo": "☐ ", "done": "☑ ", "dropped": "– "}[g["state"]], ""), (g["title"], "b"), (f" ({say(STATES[g['state']])})", "")]))
        if place := g["place"]:
            warning = {"like": "o trecho foi reescrito", "lost": "o trecho mudou", "unread": "não consegui ler o capítulo", "off": "o arquivo está fora dos capítulos"}.get(place["how"])
            about = [x for x in (place["section"] if not place["heading"] else "", say(warning) if warning else "") if x]
            out.append(("quote", [(place["excerpt"], ""), (f" ({'; '.join(about)})" if about else "", "")]))
        if g["note"]:
            out += [("comment", [(line, "")]) for line in g["note"].splitlines() if line.strip()]
        for label, tie in ((say("Código: "), g["code"] and g["code"]["path"]), (say("Hipótese: "), g["hypothesis"] and g["hypothesis"]["title"])):
            if tie:
                out.append(("reference", [(label, "b"), (tie, "")]))
    return docx.write(out)
