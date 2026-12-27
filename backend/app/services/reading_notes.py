"""The notes of a work that are kept in Zotero, and the reading note, which is written here beside the book.

All of them are read in Zotero when they are to be shown. Only the reading note can be changed here, and it is known by its key, in
`reading_notes`; the others are only seen. So the table must never have the key of a note the user made in Zotero.

The reading note may also be begun in the tablet. In Zotero it has the tag `TAG`, which the ones made here take with them and those of before
the tag get by themselves (`to_send`), once: if the user takes it off there, it goes back only with the next change of the text. A note that
arrives with it is taken in (`_look`). Two may turn up, one of each device, or of two items that became one: the first made counts, the other
is only seen, and the page says so (`reading`). `src/notes.ts` of the tablet has the same rules, and a change to one goes to both.

A change waits in the row, `waiting`, until `zotero_write.py` sends it, some time after the user stops writing (`PAUSE`), as each one sent
is a version for Zotero to synchronise. `base` is the note as Zotero last had it, and `mine` as it is here. `meet` compares both with what
Zotero has now: what only one side changed is taken, and when both did, nothing is sent until the user chooses, as a text cannot be joined
by itself. Notes are compared by what they say (`note_html.same`), because the editor of Zotero writes each one again in its own way.

`revision` changes whenever `mine` does. Who saves says which one was being written over, so that two windows, or a change that came from
Zotero while the user was writing, never cover each other.

A note that Zotero no longer has is `gone`: its row stays, and it can be changed here again if the user takes it out of the trash.
"""

import json
import sqlite3
import time
from typing import Any, Dict, List, Optional

from app.db import insert_row
from app.services import highlights, note_html, zotero

TAG = "_cotejo-nota"
PAUSE = 8.0  # seconds without writing before a note is sent
LONGEST = 240_000  # letters: zotero.org does not synchronise a note of more than 250 thousand


class NoteError(ValueError):
    """The note cannot be changed; the message is for the user."""


class Stale(NoteError):
    """It is not as it was when who is saving began to write."""


# --------------------------------------------------------------------------- what is shown


def _shown(row: sqlite3.Row) -> Dict[str, Any]:
    """The reading note as the page takes it. `locked`, it has something that would be lost if it were changed here; `there`, Zotero already has it."""
    now = note_html.clean(row["mine"])
    clash = None
    if row["theirs_json"]:
        theirs = json.loads(row["theirs_json"])
        clash = {"gone": theirs is None, "html": note_html.clean(theirs or "", show=True).html}
    return {
        "key": row["zotero_key"], "html": now.html if now.whole else note_html.clean(row["mine"], show=True).html, "locked": not now.whole,
        "revision": row["revision"], "there": row["base"] is not None, "waiting": bool(row["waiting"]), "clash": clash, "problem": row["problem"],
    }


def _get(conn: sqlite3.Connection, key: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM reading_notes WHERE zotero_key = ?", (key,)).fetchone()


def _of_item(conn: sqlite3.Connection, item_key: str) -> Optional[sqlite3.Row]:
    """The reading note of a work: what was written here and waits, or the first made of those that Zotero has."""
    return conn.execute("SELECT * FROM reading_notes WHERE item_key = ? AND gone = 0 ORDER BY waiting DESC, added = '', added, zotero_key LIMIT 1", (item_key,)).fetchone()


def _item_key(conn: sqlite3.Connection, work_id: int) -> str:
    row = conn.execute("SELECT zotero_key FROM works WHERE id = ?", (work_id,)).fetchone()
    if not row:
        raise NoteError("Obra não encontrada.")
    return row[0] or ""


def of_work(conn: sqlite3.Connection, work_id: int, settings: Dict[str, str]) -> Dict[str, Any]:
    """The notes of a work, just read in Zotero, with the reading note apart. Call it holding `highlights.mirror_lock`."""
    item_key = _item_key(conn, work_id)
    error, others = "", []
    if item_key:
        try:
            library = zotero.open_library(settings, fresh=True)
        except zotero.ZoteroError as e:
            error = str(e)
        else:
            if item := library.by_key.get(item_key):
                _begin(conn)
                here = [r[0] for r in conn.execute("SELECT zotero_key FROM reading_notes WHERE item_key = ?", (item_key,))]
                found = library.notes(item, here)
                _look(conn, item_key, found)
                mine = _of_item(conn, item_key)
                others = [
                    {**{k: n[k] for k in ("key", "title", "modified")}, "html": note_html.clean(n["html"], show=True).html, "reading": TAG in n["tags"]}
                    for n in found if n["item"] == item_key and (not mine or n["key"] != mine["zotero_key"])
                ]
    row = _of_item(conn, item_key) if item_key else None
    return {"in_zotero": bool(item_key), "error": error, "mine": _shown(row) if row else None, "others": others}


def _look(conn: sqlite3.Connection, item_key: str, found: List[Dict[str, Any]]) -> None:
    """Takes what the notes made here have become in Zotero, where one may also have been put under another item, and those begun in the tablet."""
    conn.executemany(
        "INSERT OR IGNORE INTO reading_notes (zotero_key, item_key, base, mine, revision) VALUES (?, ?, ?, ?, 1)",
        [(n["key"], item_key, n["html"], n["html"]) for n in found if n["item"] == item_key and TAG in n["tags"]],
    )
    there = {n["key"]: n["html"] for n in found}
    keys = json.dumps(list(there))
    for row in conn.execute("SELECT * FROM reading_notes WHERE item_key = ? OR zotero_key IN (SELECT value FROM json_each(?))", (item_key, keys)).fetchall():
        meet(conn, row, there.get(row["zotero_key"]))
    conn.executemany("UPDATE reading_notes SET item_key = ? WHERE zotero_key = ?", [(n["item"], n["key"]) for n in found if n["item"]])
    conn.executemany("UPDATE reading_notes SET added = ?, tagged = MAX(tagged, ?) WHERE zotero_key = ?", [(n["added"], TAG in n["tags"], n["key"]) for n in found])


# --------------------------------------------------------------------------- what the user does


def _begin(conn: sqlite3.Connection) -> None:
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")


def _set(conn: sqlite3.Connection, key: str, **values: Any) -> None:
    conn.execute(f"UPDATE reading_notes SET {', '.join(f'{c} = ?' for c in values)} WHERE zotero_key = ?", [*values.values(), key])


def save(conn: sqlite3.Connection, work_id: int, key: str, html: str, revision: int) -> Dict[str, Any]:
    """Keeps what was written. Without a key it is the first time, and the note is made."""
    _begin(conn)
    item_key = _item_key(conn, work_id)
    if not item_key:
        raise NoteError("As notas ficam guardadas no Zotero, e esta obra não veio de lá.")
    written = note_html.clean(html)
    if not written.whole:
        raise NoteError("O texto tem algo que o editor daqui não conhece. Recarregue a página e tente de novo.")
    if len(written.html) > LONGEST:
        raise NoteError("A nota passou do tamanho que o Zotero sincroniza, de uns 240 mil caracteres. Divida-a em duas, no Zotero.")
    row = _get(conn, key) if key else None
    if key and not row:
        raise NoteError("Esta nota não existe mais. Recarregue a página.")
    if row and row["revision"] != revision or not row and _of_item(conn, item_key):
        raise Stale("A nota mudou em outra janela ou no Zotero enquanto você escrevia.")
    if not row:
        key = highlights.new_key()
        insert_row(conn, "reading_notes", {"zotero_key": key, "item_key": item_key, "mine": written.html, "revision": 1, "waiting": 1, "changed_at": time.time()})
    elif not note_html.clean(row["mine"]).whole:
        raise NoteError("Esta nota tem partes feitas no Zotero que o editor daqui não conhece. Continue a escrevê-la lá.")
    elif not note_html.same(row["mine"], written.html):
        waiting = row["base"] is None or not note_html.same(row["base"], written.html) or bool(row["sent"] or row["theirs_json"])
        _set(conn, key, mine=written.html, revision=revision + 1, waiting=waiting, problem="", changed_at=time.time(), gone=0)
    return _shown(_get(conn, key))


def choose(conn: sqlite3.Connection, key: str, side: str) -> None:
    """Settles a note that both sides changed, or a change Zotero refused: the one of here, which is sent, or the one of there."""
    _begin(conn)
    row = _get(conn, key)
    if not row or not (row["theirs_json"] or row["problem"]):
        raise NoteError("Esta nota já foi resolvida.")
    theirs = json.loads(row["theirs_json"]) if row["theirs_json"] else row["base"]
    settled = {"theirs_json": "", "problem": "", "sent": "", "revision": row["revision"] + 1}
    if side == "mine":
        if theirs is None and row["base"] is not None:
            # What is in the trash of Zotero stays there, and this one begins again with another key.
            _set(conn, key, gone=1, waiting=0, mine=row["base"], **settled)
            insert_row(conn, "reading_notes", {"zotero_key": highlights.new_key(), "item_key": row["item_key"], "mine": row["mine"], "revision": 1, "waiting": 1})
        else:
            _set(conn, key, base=theirs, waiting=1, changed_at=0, **settled)
    elif theirs is not None:
        _set(conn, key, base=theirs, mine=theirs, waiting=0, **settled)
    elif row["base"] is not None:
        _set(conn, key, gone=1, waiting=0, mine=row["base"], **settled)
    else:  # it never got there
        conn.execute("DELETE FROM reading_notes WHERE zotero_key = ?", (key,))


# --------------------------------------------------------------------------- between here and Zotero


def meet(conn: sqlite3.Connection, row: sqlite3.Row, theirs: Optional[str]) -> bool:
    """Compares a note with how Zotero has it now, None when it does not or has it in the trash. True when the one of here is to be sent."""
    key = row["zotero_key"]
    if theirs is None:
        if row["base"] is None:
            return bool(row["waiting"])
        if row["waiting"]:
            _set(conn, key, theirs_json="null")
        else:
            _set(conn, key, gone=1)
        return False
    if not row["waiting"]:
        if note_html.same(theirs, row["base"]):
            _set(conn, key, gone=0)
        else:
            _set(conn, key, gone=0, base=theirs, mine=theirs, revision=row["revision"] + 1)
        return False
    if note_html.same(theirs, row["mine"]):
        _set(conn, key, base=theirs, waiting=0, sent="", theirs_json="", problem="")
        return False
    # What was sent and had no answer may have arrived.
    if note_html.same(theirs, row["base"]) or row["sent"] and note_html.same(theirs, row["sent"]):
        _set(conn, key, base=theirs, theirs_json="")
        return True
    _set(conn, key, theirs_json=json.dumps(theirs, ensure_ascii=False))
    return False


WAITS = "waiting = 1 AND theirs_json = '' AND problem = ''"
UNTAGGED = "waiting = 0 AND tagged = 0 AND gone = 0 AND base IS NOT NULL"


def waiting(conn: sqlite3.Connection, now: bool = True) -> List[sqlite3.Row]:
    """What is to be sent, the notes that only lack the tag too: with `now`, only those in which nobody has written for a while."""
    until = time.time() - PAUSE if now else float("inf")
    return conn.execute(f"SELECT * FROM reading_notes WHERE ({WAITS} OR {UNTAGGED}) AND changed_at <= ? ORDER BY waiting DESC, rowid LIMIT 50", (until,)).fetchall()


def to_send(conn: sqlite3.Connection, key: str, there: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """What to ask of Zotero for a note, over what it has now; None when there is nothing to ask."""
    _begin(conn)
    row = _get(conn, key)
    if not row:
        return None
    tags = (there or {}).get("tags", [])
    has = any(t["tag"] == TAG for t in tags)
    tagged = {} if has else {"tags": [*tags, {"tag": TAG}]}
    goes = meet(conn, row, None if not there or there.get("deleted") else there.get("note") or "")
    if has:
        _set(conn, key, tagged=1)
    if goes:
        _set(conn, key, sent=row["mine"])
        new = {} if there else {"itemType": "note", "parentItem": row["item_key"]}
        return {"key": key, "version": there["version"] if there else 0, "note": note_html.wrapped(row["mine"]), **tagged, **new}
    # Of a note with nothing to send, only the tag, and the text is left alone.
    now = _get(conn, key)
    if there and not there.get("deleted") and tagged and not now["waiting"] and not now["tagged"]:
        return {"key": key, "version": there["version"], **tagged}
    return None


def arrived(conn: sqlite3.Connection, body: Dict[str, Any]) -> None:
    """Zotero has what was sent. The user may have gone on writing meanwhile."""
    _begin(conn)
    if row := _get(conn, body["key"]):
        _set(conn, body["key"], tagged=1, **({"base": row["sent"], "sent": "", "waiting": row["mine"] != row["sent"]} if "note" in body else {}))


def refused(conn: sqlite3.Connection, body: Dict[str, Any], problem: str) -> None:
    _set(conn, body["key"], **({"problem": problem, "sent": ""} if "note" in body else {"tagged": -1}))  # the tag alone is not a matter for the user


def try_again(conn: sqlite3.Connection) -> None:
    conn.execute("UPDATE reading_notes SET problem = '', tagged = MAX(tagged, 0)")


def queue(conn: sqlite3.Connection) -> Dict[str, Any]:
    """How many wait to be sent, and those that need the user."""
    stuck = conn.execute(
        """SELECT n.zotero_key AS key, n.problem, w.id AS work_id, COALESCE(w.title, '') AS title FROM reading_notes n LEFT JOIN works w ON w.zotero_key = n.item_key AND w.zotero_key != ''
           WHERE n.waiting = 1 AND (n.theirs_json != '' OR n.problem != '') ORDER BY title COLLATE NOCASE"""
    ).fetchall()
    return {"waiting": sum(n["waiting"] for n in waiting(conn, now=False)), "stuck": [dict(r) for r in stuck]}
