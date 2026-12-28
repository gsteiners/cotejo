"""The highlights from before the readings of now, which the user goes over to say which of them still serve.

`old_highlights_since`, in `app_settings`, is the day the new readings began, and the user chooses it: what was made before it is old. Without
it nothing is told apart. The day is that of Zotero, which `highlight_reviews` keeps, as `highlights` is only a mirror.

Highlights inside a PDF are old whatever their day: they were made in another program, and Zotero dates them from when it first opened the
file, or does not know of them (`embedded.py`). They cannot be changed (`inside`). When the user has Zotero import them, each comes back as another
highlight, with another key and the day of the import. `note_imported` sees one take the place of the other, `embedded.note_taken_out` knows those of a
file that we had not seen, and `old` keeps them from passing for new ones.

An old highlight was gone over when it has a code, a comment or the mark of an essential one, or when the user said to keep it as it is
(`kept`). That is only known here, and stays when the work is removed and imported again. The user may also say it in the tablet, which sends it
through Koofr with its requests: `kept_at` is when it was last said, on either side, and of two that disagree the last one counts (`news`).

The essential ones have a tag in Zotero, `ESSENTIAL`, which is no code.
"""

import json
import re
import sqlite3
from datetime import date, datetime, timezone
from typing import Any, Collection, Dict, Iterable, List, Mapping, Set, Tuple

from app.services.codebook import is_code

ESSENTIAL = "essencial"
SETTING = "old_highlights_since"
# For a query over `highlights h`: what `standing` needs besides the columns of the highlight.
COLUMNS = "COALESCE(r.added_at, '') AS added_at, COALESCE(r.old, 0) AS old, COALESCE(r.kept, 0) AS kept"
JOIN = "LEFT JOIN highlight_reviews r ON r.zotero_key = h.zotero_key"


def is_essential(tag: str) -> bool:
    return tag.strip().lower() == ESSENTIAL


def since(conn: sqlite3.Connection) -> str:
    """The day the new readings began, as `2026-12-26`; empty when the user has not said it."""
    row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (SETTING,)).fetchone()
    return row[0] if row else ""


def limit(conn: sqlite3.Connection) -> str:
    """The first moment of that day here, as Zotero writes it, in UTC."""
    day = since(conn)
    return f"{datetime.fromisoformat(day).astimezone(timezone.utc):%Y-%m-%d %H:%M:%S}" if day else ""


def set_since(conn: sqlite3.Connection, day: str) -> None:
    if day and day > date.today().isoformat():
        raise ValueError("Escolha um dia que já tenha chegado.")
    conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", (SETTING, day))


def standing(row: Mapping[str, Any], before: str) -> str:
    """`new`, `todo` (old, still to go over), `done` or `inside`, for a row with `COLUMNS` and the `limit`; empty when nothing is told apart."""
    if not before:
        return ""
    if row["embedded"]:
        return "inside"
    if not row["old"] and not ("" < row["added_at"] < before):
        return "new"
    tags = json.loads(row["tags_json"])
    return "done" if row["kept"] or (row["comment"] or "").strip() or any(is_code(t) or is_essential(t) for t in tags) else "todo"


def counts(conn: sqlite3.Connection) -> Dict[int, Dict[str, int]]:
    """How many highlights of each work are still to go over, and how many are inside a PDF. A work with neither is left out."""
    before = limit(conn)
    found: Dict[int, Dict[str, int]] = {}
    for r in conn.execute(f"SELECT d.work_id, h.tags_json, h.comment, h.embedded, {COLUMNS} FROM highlights h JOIN documents d ON d.id = h.document_id {JOIN}") if before else ():
        if (what := standing(r, before)) in ("todo", "inside"):
            found.setdefault(r["work_id"], {"todo": 0, "inside": 0})[what] += 1
    return found


# --------------------------------------------------------------------------- what is kept of each highlight


def get(conn: sqlite3.Connection, key: str) -> Tuple[int, int]:
    """Whether it is `old` whatever its day, and `kept`."""
    row = conn.execute("SELECT old, kept FROM highlight_reviews WHERE zotero_key = ?", (key,)).fetchone()
    return (row["old"], row["kept"]) if row else (0, 0)


def put(conn: sqlite3.Connection, key: str, old: int, kept: int, at: str = "") -> None:
    """`at` is when the user said it, or empty if it was not they."""
    conn.execute(
        """INSERT INTO highlight_reviews (zotero_key, old, kept, kept_at) VALUES (?, ?, ?, ?)
           ON CONFLICT (zotero_key) DO UPDATE SET old = excluded.old, kept = excluded.kept, kept_at = MAX(kept_at, excluded.kept_at)""",
        (key, old, kept, at),
    )


def moment() -> str:
    """Now, as the tablet writes it."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def news(conn: sqlite3.Connection, said: Iterable[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    """Of what was said in the tablet, `{key, kept, at}`, what is later than what was said here."""
    known = dict(conn.execute("SELECT zotero_key, kept_at FROM highlight_reviews WHERE kept_at != ''").fetchall())
    return [s for s in said if s["at"] > known.get(s["key"], "")]


def kept(conn: sqlite3.Connection, keys: Collection[str]) -> Set[str]:
    return {r[0] for r in conn.execute("SELECT zotero_key FROM highlight_reviews WHERE kept = 1 AND zotero_key IN (SELECT value FROM json_each(?))", (json.dumps(list(keys)),))}


def note_days(conn: sqlite3.Connection, days: Mapping[str, str]) -> None:
    """When each highlight we have was made. The earliest counts: one made here with Zotero closed only gets there later."""
    known = conn.execute("SELECT h.zotero_key, COALESCE(r.added_at, '') FROM highlights h LEFT JOIN highlight_reviews r ON r.zotero_key = h.zotero_key").fetchall()
    conn.executemany(
        "INSERT INTO highlight_reviews (zotero_key, added_at) VALUES (?, ?) ON CONFLICT (zotero_key) DO UPDATE SET added_at = excluded.added_at",
        [(key, days[key]) for key, had in known if days.get(key) and (not had or days[key] < had)],
    )


def note_made(conn: sqlite3.Connection, key: str) -> None:
    """A highlight is being made here, now."""
    conn.execute("INSERT OR IGNORE INTO highlight_reviews (zotero_key, added_at) VALUES (?, ?)", (key, f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S}"))


def note_moved(conn: sqlite3.Connection, key: str, to: str) -> None:
    """A highlight goes on with another key."""
    conn.execute("INSERT OR REPLACE INTO highlight_reviews (zotero_key, added_at, old, kept, kept_at) SELECT ?, added_at, old, kept, kept_at FROM highlight_reviews WHERE zotero_key = ?", (to, key))
    conn.execute("INSERT OR REPLACE INTO highlight_texts (zotero_key, said, file_text, edited) SELECT ?, said, file_text, edited FROM highlight_texts WHERE zotero_key = ?", (to, key))


def same_place(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    """Whether two highlights, of the same file, are over the same words."""

    def rects(h: Mapping[str, Any]) -> List[List[float]]:
        return json.loads(h["position_json"] or "{}").get("rects", [])

    if a["page_num"] != b["page_num"] or not {a["kind"], b["kind"]} <= {"highlight", "underline"}:
        return False
    here, there = rects(a), rects(b)
    both = sum(max(0, min(p[2], q[2]) - max(p[0], q[0])) * max(0, min(p[3], q[3]) - max(p[1], q[1])) for p in here for q in there)
    return both > 0.6 * max(sum((r[2] - r[0]) * (r[3] - r[1]) for r in side) for side in (here, there))


def note_imported(conn: sqlite3.Connection, before: Mapping[str, Mapping[str, Any]], now: Mapping[str, Mapping[str, Any]]) -> None:
    """Of the highlights of a work, by key, as they were and as they are: those inside a PDF that Zotero has imported since are old."""

    def looks(h: Mapping[str, Any]) -> Iterable[Tuple[Any, ...]]:
        yield h["document_id"], "at", json.dumps(json.loads(h["position_json"] or "{}"), sort_keys=True)
        if letters := re.sub(r"\W", "", h["text"] or ""):
            yield h["document_id"], h["page_num"], letters

    gone = [h for key, h in before.items() if h["embedded"] and not (key in now and now[key]["embedded"])]
    left = {look for h in gone for look in looks(h)}
    for key, h in now.items() if left else ():
        if not h["embedded"] and (key not in before or before[key]["embedded"]) and (any(look in left for look in looks(h)) or any(h["document_id"] == g["document_id"] and same_place(g, h) for g in gone)):
            put(conn, key, 1, get(conn, key)[1])
