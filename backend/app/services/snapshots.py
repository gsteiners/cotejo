"""Snapshots of the dissertation: how much there was of each thing in each chapter on a day, to see later what changed.

Only numbers are kept, with the names of what was counted, and never the text nor the files: a snapshot has some KB, and all of them stay.

  count   what is kept: the words of each chapter and, in each, how many times the people, the terms, the places, the works and the sources are
  weekly  the one that the program makes by itself: once a week, if the counts changed
  beside  the counts of now with those of a snapshot, for the tables
  totals  the sums of a snapshot, for the curve of all of them

Of the people, what counts is the text: who is only in the notes and citations (`cited`, in `people.table`) is not kept, and was there 0 times.

There are two kinds, told by `made_by` and not by the name, as the user may keep one without a name. To name one of the program makes it the user's.

Only those of the folder of now are seen. When another is chosen and the old one is gone, it may be the same dissertation in another place, and the screen
offers to bring them (`left`): only the user knows. What is compared may have changed its name since then:

- a chapter goes by its file and its title (`_pair`), and one that is not found is new, and not one that lost all it had;
- a person goes by all the ways the name is written (`_people`), as `people.table` does with what the user said of them;
- an entry of the vocabulary goes by its id. One made later has no number there (`None`), which is not the same as 0: nobody counted it.
"""

import json
import os
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from app.db import insert_row
from app.services import dissertation, people, support
from app.services.dissertation import Whole, choices, choose, entries, noted, read
from app.services.names import name_tokens, strip_accents

USER, PROGRAM = "user", "program"
KEPT = ("dissertation_snapshots", "revision_goals", "through_lines")  # the tables of what is kept for a folder: see goals.py and through_lines.py
DAYS = 7  # without a snapshot of any kind before the program makes one
DELETED = "snapshot_deleted"  # in `choices`: the day of the last one that the user deleted, or the program would make it again at once

Row = Dict[str, Any]


# --------------------------------------------------------------------------- what is kept


def count(conn: sqlite3.Connection, whole: Whole) -> Row:
    """`text` and `all` are the counts of an entry without the notes and with them, as the screen shows either. An entry with none is kept too: it was counted."""
    works, cited = support.cited(conn, whole)
    found, chosen = people.find(conn, whole)
    named = []
    for key, p in found.items():
        counts: Dict[str, int] = {}
        for s in p.said:
            chapter = whole.chapters[s.chapter].key
            counts[chapter] = counts.get(chapter, 0) + 1
        named.append({"key": key, "name": p.name, "forms": dict(p.forms), "counts": counts})

    def vocabulary(kind: Any) -> List[Row]:
        both = zip(entries(conn, whole, kind, False), entries(conn, whole, kind, True))
        return [{"id": e["id"], "name": e["name"], "variants": e["variants"], "text": e["counts"], "all": more["counts"]} for e, more in both]

    return {
        "chapters": [{"key": c.key, "name": c.name, "file": c.file, "words": c.words, "noted": noted(c), "cited": cited[c.key]} for c in whole.chapters],
        "people": named, "added": chosen["added"], "term": vocabulary("term"), "place": vocabulary("place"),
        "works": [{k: v for k, v in w.items() if k != "place"} for w in works if w["place"] != "source"],
        "sources": [{"name": w["title"], "counts": w["counts"]} for w in works if w["place"] == "source"],
    }


def totals(counts: Row) -> Row:
    """
    The sums of a day: the words without the notes, and the citations, of sources (`primary_citations`) and of works (`bib_citations`). Each citation is in one
    row of `works` or of `sources`, so the two add up to them all; `cited`, in the chapters, is a mark of what they cite, and not a number. What a snapshot did
    not count is None, and not 0. A document that is in Zotero counts as a work only while Zotero is open, so a few may go from one side to the other.
    """
    def cited(rows: Optional[Sequence[Row]]) -> Optional[int]:
        return None if rows is None else sum(n for r in rows for n in r["counts"].values())

    primary, bib = cited(counts.get("sources")), cited(counts.get("works"))
    return {"words": sum(c["words"] for c in counts["chapters"]), "citations": None if primary is None or bib is None else primary + bib, "primary_citations": primary, "bib_citations": bib}


def now(conn: sqlite3.Connection) -> Optional[Row]:
    """The same sums of the text of now. None when they would not be of all of it, as with a file that cannot be read."""
    whole, files = read(conn)
    if not whole.chapters or any(f["error"] for f in files):
        return None
    rows = support.cited(conn, whole)[0]
    return totals({
        "chapters": [{"words": c.words} for c in whole.chapters], "sources": [r for r in rows if r["place"] == "source"], "works": [r for r in rows if r["place"] != "source"],
    })


def _folder(folder: str) -> str:
    """One way of writing for each folder: Windows takes `C:\\Tese` and `c:\\tese\\` for the same."""
    return os.path.normcase(os.path.normpath(folder)) if folder else ""


def _here(conn: sqlite3.Connection) -> str:
    return _folder(choices(conn)["folder"])


def _insert(conn: sqlite3.Connection, folder: str, made_by: str, label: str, counts: Row) -> None:
    insert_row(conn, "dissertation_snapshots", {
        "folder": folder, "at": f"{datetime.now():%Y-%m-%d %H:%M:%S}", "made_by": made_by, "label": label, "counts_json": json.dumps(counts, ensure_ascii=False, separators=(",", ":")),
    })


def _name(label: str) -> str:
    return " ".join(label.split())


def _one(conn: sqlite3.Connection, snapshot_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM dissertation_snapshots WHERE id = ? AND folder = ?", (snapshot_id, _here(conn))).fetchone()
    if not row:
        raise LookupError("Este retrato não existe mais.")
    return row


def listed(conn: sqlite3.Connection) -> List[Row]:
    """Those of the folder of now, the newest first, each with its `totals`."""
    rows = conn.execute("SELECT id, at, made_by, label, counts_json FROM dissertation_snapshots WHERE folder = ? ORDER BY at DESC, id DESC", (_here(conn),))
    return [{**{k: r[k] for k in ("id", "at", "made_by", "label")}, **totals(json.loads(r["counts_json"]))} for r in rows]


def keep(conn: sqlite3.Connection, label: str = "") -> List[Row]:
    """The one that the user asks for. With a file that could not be read it would say that a chapter vanished."""
    whole, files = read(conn)
    if wrong := [f["name"] for f in files if f["error"]]:
        raise ValueError(f"Não guardei, porque não consegui ler {', '.join(wrong)}. Feche o arquivo no Word e tente de novo, ou desmarque-o em Pasta e capítulos.")
    if not whole.chapters:
        raise ValueError("Não há nenhum capítulo para guardar.")
    _insert(conn, _here(conn), USER, _name(label), count(conn, whole))
    return listed(conn)


def rename(conn: sqlite3.Connection, snapshot_id: int, label: str) -> List[Row]:
    """One of the program that is given a name is of the user from then on, with the day it had."""
    made_by, label = _one(conn, snapshot_id)["made_by"], _name(label)
    conn.execute("UPDATE dissertation_snapshots SET label = ?, made_by = ? WHERE id = ?", (label, USER if label else made_by, snapshot_id))
    return listed(conn)


def delete(conn: sqlite3.Connection, snapshot_id: int) -> List[Row]:
    row = _one(conn, snapshot_id)
    conn.execute("DELETE FROM dissertation_snapshots WHERE id = ?", (snapshot_id,))
    choose(conn, **{DELETED: {"folder": row["folder"], "at": max(row["at"], _deleted(conn, row["folder"]))}})
    return listed(conn)


# --------------------------------------------------------------------------- a folder in another place


def left(conn: sqlite3.Connection) -> Optional[Row]:
    """A folder that is gone and whose snapshots, goals and through lines may be of the dissertation of now. Never to the example, and not when it is back in its place."""
    chosen = choices(conn)
    if not chosen["folder"] or Path(chosen["folder"]) == dissertation.EXAMPLE:
        return None
    for folder in reversed(chosen["left"]):
        if _folder(folder) != _folder(chosen["folder"]) and not Path(folder).is_dir():
            count, goals, lines = (conn.execute(f"SELECT COUNT(*) FROM {table} WHERE folder = ?", (_folder(folder),)).fetchone()[0] for table in KEPT)
            if count or goals or lines:
                return {"folder": folder, "count": count, "goals": goals, "lines": lines}
    return None


def bring(conn: sqlite3.Connection, folder: str, on: bool) -> None:
    """The answer to what `left` offers. Those that are not brought stay as they are, and are seen again if their folder is chosen."""
    offered = left(conn)
    if not offered or offered["folder"] != folder:
        raise LookupError("Esta pasta não está mais à espera de uma resposta.")
    if on:
        here, gone = _here(conn), _folder(folder)
        for table in KEPT:
            conn.execute(f"UPDATE {table} SET folder = ? WHERE folder = ?", (here, gone))
        if at := _deleted(conn, gone):
            choose(conn, **{DELETED: {"folder": here, "at": max(at, _deleted(conn, here))}})
    choose(conn, left=[f for f in choices(conn)["left"] if f != folder])


# --------------------------------------------------------------------------- the one of the week


def _deleted(conn: sqlite3.Connection, folder: str) -> str:
    last = choices(conn).get(DELETED) or {}
    return last["at"] if last.get("folder") == folder else ""


def _last(conn: sqlite3.Connection, folder: str) -> Optional[sqlite3.Row]:
    """Also of the folder whose snapshots are offered: if they are brought, one made meanwhile would be the same as their last."""
    offered = left(conn)
    return conn.execute(
        "SELECT at, counts_json FROM dissertation_snapshots WHERE folder IN (?, ?) ORDER BY at DESC, id DESC LIMIT 1", (folder, _folder(offered["folder"]) if offered else folder)
    ).fetchone()


def _is_time(conn: sqlite3.Connection, folder: str) -> bool:
    """By the days of the calendar: from a Monday to the next, whatever the hour."""
    last = _last(conn, folder)
    at = max(last["at"] if last else "", _deleted(conn, folder))
    return not at or (datetime.now().date() - date.fromisoformat(at[:10])).days >= DAYS


def weekly(conn: sqlite3.Connection) -> List[Row]:
    """
    Keeps one if it is time and the counts are others, and lists them all. With a file that could not be read, or the folder away, it waits. Two windows may ask
    at once: the chapters are read before, as that takes long, and whether it is time is seen again with the database held, so that only one is kept.
    """
    folder = _here(conn)
    if folder and _is_time(conn, folder):
        whole, files = read(conn)
        if whole.chapters and not any(f["error"] for f in files):
            counts = count(conn, whole)
            conn.execute("BEGIN IMMEDIATE")
            last = _last(conn, folder)
            if _here(conn) == folder and _is_time(conn, folder) and not (last and _same_counts(json.loads(last["counts_json"]), counts)):
                _insert(conn, folder, PROGRAM, "", counts)
    return listed(conn)


def _same_counts(then: Row, now: Row) -> bool:
    """Whether no number changed. The version of the files does not serve, as it is another each time the program opens, nor do the names: a file that is renamed has the same numbers."""
    pair = _pair(then["chapters"], now["chapters"])
    if len(pair) != len({c["key"] for c in then["chapters"]}) or len(pair) != len({c["key"] for c in now["chapters"]}):
        return False

    def numbers(of: Row, key: Callable[[str], str]) -> List[Any]:
        def by_chapter(counts: Dict[str, int]) -> List[Tuple[str, int]]:
            return sorted((key(c), n) for c, n in counts.items())

        return [
            sorted((key(c["key"]), c["words"], c["noted"], c["cited"]) for c in of["chapters"]),
            sorted((p["key"], by_chapter(p["counts"])) for p in of["people"]),
            *(sorted((sorted(e["variants"]), by_chapter(e["text"]), by_chapter(e["all"])) for e in of[kind] if e["all"]) for kind in ("term", "place")),
        ]

    return numbers(then, lambda c: pair[c]) == numbers(now, lambda c: c)


# --------------------------------------------------------------------------- what is what, then and now


def _plain(name: str) -> str:
    return " ".join(strip_accents(name).lower().split())


def _pair(then: Sequence[Row], now: Sequence[Row]) -> Dict[str, str]:
    """
    The chapters of then that are here, by their keys. First what has the same file and title, then the same title in any file, and last the same file: when a
    chapter is put in the middle and the files are numbered again, `Capítulo 2.docx` is another chapter, and the title says which.
    """
    left, free = {c["key"]: c for c in then}, {c["key"]: c for c in now}
    found: Dict[str, str] = {}

    def title(a: Row, b: Row) -> bool:
        # A file that was one chapter and is now many has the title of its first one.
        return _plain(a["name"]) == _plain(b["name"]) and not (a["file"] == b["file"] and (a["key"] == a["file"]) != (b["key"] == b["file"]))

    def file(a: Row, b: Row) -> bool:
        return a["key"] == b["key"]

    for alike in (lambda a, b: file(a, b) and title(a, b), title, file):
        for key, a in [*left.items()]:
            same = [b["key"] for b in free.values() if alike(a, b)]
            if len(same) == 1 and sum(alike(x, free[same[0]]) for x in left.values()) == 1:
                found[key] = same[0]
                del left[key], free[same[0]]
    return found


def _keys(names: Iterable[str]) -> Set[str]:
    return {" ".join(name_tokens(n)) for n in names} - {""}


def _full(names: Set[str]) -> Set[str]:
    return {n for n in names if " " in n}


def _alike(a: Set[str], b: Set[str]) -> bool:
    """Whether two people may be one. By the full names when both have one, as `José Pinto` and `Francisco Pinto` are both also `Pinto`; else by the surname."""
    if _full(a) and _full(b):
        return any(people._same(x, y) for x in _full(a) for y in _full(b))
    return bool(a & b) or bool({n.split()[-1] for n in a} & {n.split()[-1] for n in b})


def _people(then: Sequence[Row], now: Sequence[Row]) -> Tuple[Dict[str, List[Row]], Set[str], List[Row]]:
    """
    Those of then that are each one of now: more than one, when two names turned out to be of one person. Then the ones of now of whom it cannot be said, as
    one name of then may be of any of them, and those of then that are not here.
    """
    names = {p["key"]: _keys([p["key"], p["name"], *(f["form"] for f in p["forms"])]) for p in now}
    found: Dict[str, List[Row]] = {}
    unsure: Set[str] = set()
    gone: List[Row] = []
    for p in then:
        mine = _keys([p["key"], p["name"], *p["forms"]])
        for alike in (lambda key, theirs: key == p["key"], lambda key, theirs: bool(_full(mine) & _full(theirs)), lambda key, theirs: _alike(mine, theirs)):
            same = [key for key, theirs in names.items() if alike(key, theirs)]
            if same:
                break
        if len(same) == 1:
            found.setdefault(same[0], []).append(p)
        elif same:
            unsure.update(same)
        else:
            gone.append(p)
    return found, unsure - set(found), gone


# --------------------------------------------------------------------------- the comparison


def beside(conn: sqlite3.Connection, snapshot_id: int, kind: str, table: Row, notes: bool = False) -> Row:
    """
    A table of people, terms or places (`kind`) with what the snapshot had: in each row, `before`, by the chapters of now, or None when nobody counted it then.
    `total` is of all the chapters there were, also those that are not here (`gone`), but not those whose file cannot be read now (`unread`), which did not lose
    what they have. A chapter with None is new.
    """
    if not snapshot_id:
        return table
    row = _one(conn, snapshot_id)
    then = json.loads(row["counts_json"])
    pair = _pair(then["chapters"], table["chapters"])
    files = read(conn)[1]
    wrong, had_files = {f["name"] for f in files if f["error"]}, {c["file"] for c in then["chapters"]}
    left = [c for c in then["chapters"] if c["key"] not in pair]
    # A file that cannot be read and has a new name may be any of those whose file is not here.
    lacking = had_files - {f["name"] for f in files} if wrong - had_files else set()
    unread = {c["key"] for c in left if c["file"] in wrong | lacking}
    size = {c["key"]: c["words"] + (c["noted"] if notes else 0) for c in then["chapters"]}
    back = {now: key for key, now in pair.items()}

    def before(*counted: Dict[str, int]) -> Row:
        counts: Dict[str, int] = {}
        for key, n in (item for c in counted for item in c.items() if item[1] and item[0] in pair):
            counts[pair[key]] = counts.get(pair[key], 0) + n
        return {"counts": counts, "total": sum(n for c in counted for key, n in c.items() if key not in unread)}

    against = {
        "id": row["id"], "chapters": {c["key"]: size[back[c["key"]]] if c["key"] in back else None for c in table["chapters"]}, "words": sum(n for key, n in size.items() if key not in unread),
        "gone": [{"name": c["name"], "words": size[c["key"]]} for c in left if c["key"] not in unread], "unread": [c["name"] for c in left if c["key"] in unread], "lost": [],
    }
    if kind == "people":
        found, unsure, gone = _people(then["people"], table["people"])
        said, was_added, is_added = choices(conn), _keys(then["added"]), _keys(table["added"])
        rows = []
        for p in table["people"]:
            mine = _keys([p["key"], p["name"], *(f["form"] for f in p["forms"])])
            uncounted = p["key"] in unsure or p["key"] not in found and bool(mine & is_added - was_added)
            rows.append({**p, "before": None if uncounted else before(*(x["counts"] for x in found.get(p["key"], ())))})
        left_text: Dict[str, Optional[Row]] = {}
        for p in gone:
            mine = _keys([p["key"], p["name"], *p["forms"]])
            had = before(p["counts"])
            # Of who was hidden since then, or is not looked for any more, it cannot be said that they left the text. Nor of who was also in a chapter that
            # cannot be read now: it may be there that the full name is, by which the surname alone is known in the others.
            lost = had["total"] and not mine & _keys(said["hidden"]) and not mine & was_added - is_added and not unread & set(p["counts"])
            # Who is now only in the notes and citations has a row there, and is not said to be gone. Only by the whole name: the surname may be somebody else's.
            key = next((c["key"] for c in table["cited"] if c["key"] == p["key"] or _full(mine) & _full(_keys([c["key"], *(f["form"] for f in c["forms"])]))), "")
            if key:
                left_text[key] = had if lost else None
            elif lost:
                against["lost"].append({"key": p["key"], "name": p["name"], "before": had})
        cited = [{**c, "before": left_text.get(c["key"], {"counts": {}, "total": 0})} for c in table["cited"]]
        return {**table, "people": rows, "cited": cited, "against": against}

    by_id, by_name = {e["id"]: e for e in then[kind]}, {_plain(e["name"]): e for e in then[kind]}
    rows = []
    for r in table["rows"]:
        e = by_id.get(r["id"]) or by_name.get(_plain(r["name"]))
        other = sorted(e["variants"]) != sorted(r["variants"]) if e else False
        rows.append({**r, "before": before(e["all" if notes else "text"]) if e else None, "sought": e["variants"] if e and other else []})
    return {**table, "rows": rows, "against": against}
