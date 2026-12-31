"""The works in groups, by Zotero collection or by the current of their authors, for the maps that compare or colour them.

Both are trees, and the groups are one level of it: the first or, inside one that was chosen, those right under it. Each has also
the works of those under it. A work may be in many groups; one that is in none is in the last, so that nothing is left out unsaid.
"""

import sqlite3
from collections import Counter, defaultdict
from typing import Any, Dict, List, Literal, Optional, Set, Tuple

from app.language import say
from app.services.codebook import order

By = Literal["collection", "current"]
NONE = {"collection": "Sem coleção", "current": "Sem corrente"}


def groups(conn: sqlite3.Connection, by: By, inside: str = "", only: Optional[Set[int]] = None) -> List[Dict[str, Any]]:
    """The groups that have some of these works. `more` is whether there are others inside one."""
    direct: Dict[str, Set[int]] = defaultdict(set)
    if by == "collection":
        rows = conn.execute("SELECT key, name, parent_key AS parent FROM collections").fetchall()
        belongs = conn.execute("SELECT collection_key, work_id FROM collection_works")
    else:
        rows = conn.execute("SELECT CAST(id AS TEXT) AS key, name, CAST(parent_id AS TEXT) AS parent FROM schools").fetchall()
        belongs = conn.execute("SELECT CAST(sm.school_id AS TEXT), wa.work_id FROM school_members sm JOIN work_authors wa ON wa.thinker_id = sm.thinker_id")
    for key, work in belongs:
        direct[key].add(work)
    names = {r["key"]: r["name"] for r in rows}
    children: Dict[str, List[str]] = defaultdict(list)
    for r in rows:
        children[r["parent"] if r["parent"] in names else ""].append(r["key"])

    def works_of(key: str) -> Set[int]:
        found, seen, queue = set(), set(), [key]
        while queue:
            at = queue.pop()
            if at not in seen:
                seen.add(at)
                found |= direct[at]
                queue += children[at]
        return found

    inside = inside if inside in names else ""
    every = only if only is not None else {r[0] for r in conn.execute("SELECT id FROM works")}
    found = [{"key": k, "label": names[k], "works": sorted(works), "more": bool(children[k])} for k in sorted(children[inside], key=lambda k: order(names[k])) if (works := works_of(k) & every)]
    if left := every - {w for g in found for w in g["works"]}:
        found.append({"key": "", "label": say("Só em {}", names[inside]) if inside else say(NONE[by]), "works": sorted(left), "more": False})
    return found


def divisions(conn: sqlite3.Connection, works: Set[int], inside: str = "") -> Tuple[List[Dict[str, Any]], str]:
    """
    The collections that have others inside, and the one that divides these works best: with most of them in a single one of those.
    With `inside`, only that one and those under it are tried, and it is the answer when none divides them.
    """
    rows = conn.execute("SELECT key, name, parent_key FROM collections").fetchall()
    names, above = {r["key"]: r["name"] for r in rows}, {r["key"]: r["parent_key"] for r in rows}

    def under(key: str) -> bool:
        seen: Set[str] = set()
        while key in names and key not in seen:
            if key == inside:
                return True
            seen.add(key)
            key = above[key]
        return False

    parents = {parent for parent in above.values() if parent in names}
    options = [{"key": k, "name": names[k]} for k in sorted(names, key=lambda k: k != inside) if k in parents and (not inside or under(k))]
    if not inside:
        options.insert(0, {"key": "", "name": say("Todas as coleções")})
    best, most = inside, 0
    for option in options:
        found = [g for g in groups(conn, "collection", option["key"], works) if g["key"]]
        once = Counter(w for g in found for w in g["works"])
        alone = sum(n == 1 for n in once.values())
        if len(found) > 1 and alone > most:
            best, most = option["key"], alone
    return options, best
