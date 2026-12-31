"""The primary sources against the works that cite them, or against groups of those works (`groups.py`).

The rows are what `primary_sources.places` has of the tree: archives, newspapers and bodies, each followed by the funds and series
inside it. They have the keys of the tree, and count what it counts: the citations of an archive are also those of its funds, so only
the rows of depth 0 add up. A row goes only where the reference has a name. What is under a vague label, with nothing named inside it,
is in no row, and `vague` says how many citations those are.

Every cell carries the ids of its citations, and `share`, what part they are of all the primary sources that its column cites, also the
vague ones: a book with a thousand of them can so be compared with an article.
"""

import sqlite3
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Set

from app.language import say
from app.services import maps, primary_sources
from app.services.groups import divisions, groups
from app.services.matrix import By

MOST = 300  # rows of depth 0
OUTSIDE = "fora"  # the works that are not in the collection whose parts are the columns


def _columns(conn: sqlite3.Connection, by: By, inside: str, name: str, works: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if by == "work":
        return [{"key": str(w["id"]), "label": w["title"], "works": [w["id"]], "more": False} for w in works]
    here = {w["id"] for w in works}
    if by == "current" or not inside:
        return groups(conn, by, inside, here)
    within = here & (maps.scope(conn, collection=inside) or set())
    found = groups(conn, by, inside, within)
    if out := here - within:
        found.append({"key": OUTSIDE, "label": say("Fora de {}", name), "works": sorted(out), "more": False})
    return found


def across(conn: sqlite3.Connection, by: By = "work", single: bool = False, only: Optional[Set[int]] = None, events: Optional[Set[int]] = None, inside: str = "", most: Optional[int] = MOST) -> Dict[str, Any]:
    """
    The sources that at least two works cite or, with `single`, all of them. By collection, the columns are those inside the one that
    divides these works best, which is `inside` or another in it: `level` is its name. A work without primary sources has no column.
    """
    drawn = maps.sources(conn, only, events)
    works = drawn["works"]
    if by == "collection":
        inside = divisions(conn, {w["id"] for w in works}, inside)[1]
    chosen = conn.execute("SELECT name FROM collections WHERE key = ?", (inside,)).fetchone() if by == "collection" else None
    level = chosen["name"] if chosen else ""
    of_work: Counter = Counter()
    for kind in drawn["tree"]:
        of_work.update(dict(kind["works"]))
    columns = [{**c, "count": sum(of_work[w] for w in c["works"])} for c in _columns(conn, by, inside, level, works)]
    places = [(node, kind, depth, primary_sources.ids_under(node)) for node, kind, depth in primary_sources.places(drawn["tree"], vague=False)]
    citing = dict(conn.execute("SELECT id, citing_work_id FROM citation_events WHERE cited_kind != 'work'").fetchall())

    rows: List[Dict[str, Any]] = []
    shown = 0
    for node, kind, depth, ids in places:
        if not single and len(node["works"]) < 2:
            continue
        shown += not depth
        if most is not None and shown > most:
            break
        here: Dict[int, List[int]] = defaultdict(list)
        for i in ids:
            here[citing[i]].append(i)
        cells = [{"column": n, "ids": found, "share": round(len(found) / c["count"], 4)} for n, c in enumerate(columns) if (found := [i for w in c["works"] for i in here.get(w, ())])]
        rows.append({"key": node["key"], "label": node["label"], "kind": kind, "level": node["level"], "depth": depth, "works": len(node["works"]), "count": node["count"], "cells": cells})
    read = conn.execute(f"SELECT COUNT(DISTINCT ce.citing_work_id) FROM citation_events ce WHERE {maps.IN_SCOPE}", maps.limits(only)).fetchone()[0]
    top = [node for node, _, depth, _ in places if not depth]
    return {
        "works": works, "read": read,
        "citations": drawn["total"], "vague": drawn["total"] - sum(n["count"] for n in top),
        "level": level, "columns": columns,
        "total": len(top), "shared": sum(len(n["works"]) > 1 for n in top), "rows": rows,
    }
