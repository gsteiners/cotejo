"""Who is cited together: the pairs of authors, or of works, that the works here put side by side.

Together is in the same note or, for what is cited in the body of the text, on the same page: that of the file in a PDF and, in an
EPUB, where a "page" is a whole chapter, the printed page or the paragraph. What counts first is in how many works a pair is, and only
then in how many places, as a book that repeats a note is no debate. Nothing is said of the stance, which is of each citation.

The authors are those of `crossing`: every spelling that is surely one person is one author, and a bare surname is nobody. Whoever
wrote a work is not cited by it. Inside one work, two names that may be one person are taken for one, as `names.compatible` allows.
"""

import sqlite3
from collections import Counter, defaultdict
from itertools import combinations
from typing import Any, Dict, List, Literal, Optional, Set, Tuple

from app.services import maps
from app.services.crossing import _Cited
from app.services.names import name_tokens

By = Literal["author", "work"]
Place = Tuple[Any, ...]
Source = Tuple[Dict[str, Any], List[sqlite3.Row]]  # who or what is cited, and the citations of it
MOST = 300


def _place(r: sqlite3.Row) -> Place:
    if r["note_id"]:
        return ("note", r["note_id"])
    return (r["work"], r["document_id"], r["page_num"], "" if r["format"] == "pdf" else r["printed_page"])


def _authors(cited: _Cited) -> List[Source]:
    # A single word may be anybody of that surname, and is seldom a person: `Mrs`, or the name of a newspaper.
    return [({"key": " ".join(name_tokens(name)), "author": name, "title": "", "year": 0}, rows) for name, rows in cited.authors() if len(name_tokens(name)) > 1]


def _works(cited: _Cited) -> List[Source]:
    by_work: Dict[str, List[sqlite3.Row]] = defaultdict(list)
    for r in cited.rows:
        by_work[r["cited"]].append(r)
    found = []
    for key, rows in by_work.items():
        (author, title, year), _ = Counter((r["author"], r["title"], r["year"]) for r in rows).most_common(1)[0]
        found.append(({"key": key, "author": author, "title": title, "year": year}, rows))
    return found


def _by_others(cited: _Cited, rows: List[sqlite3.Row], name: str) -> List[sqlite3.Row]:
    own = {w for w in {r["work"] for r in rows} if any(cited.who.may_be(name, n) for _, n in cited.wrote.get(w, ()))}
    return [r for r in rows if r["work"] not in own]


def together(conn: sqlite3.Connection, by: By = "author", only: Optional[Set[int]] = None, events: Optional[Set[int]] = None, most: Optional[int] = MOST) -> Dict[str, Any]:
    """
    The pairs, those in most works first. `a` and `b` are places in `cited`, which has only who is in the pairs that are given, with how
    many works cite each at all. `citing` are the works that have the pair, and `ids` the citations of the two in the places they share.
    `shared` is how many pairs are in two works or more, `joining` how many works have any, and `read` how many were read.
    """
    cited = _Cited(conn, only, events)
    sources = [(s, others) for s, rows in (_authors(cited) if by == "author" else _works(cited)) if (others := _by_others(cited, rows, s["author"]))]
    sources.sort(key=lambda s: ((name_tokens(s[0]["author"]) or [""])[-1], s[0]["author"], s[0]["title"], s[0]["key"]))
    places: Dict[Place, Dict[int, List[int]]] = defaultdict(lambda: defaultdict(list))
    work_of: Dict[Place, int] = {}
    for n, (_, rows) in enumerate(sources):
        for r in rows:
            place = _place(r)
            places[place][n].append(r["id"])
            work_of[place] = r["work"]

    surnames = [cited.who.surname(s["author"]) for s, _ in sources]

    def one_person(a: int, b: int) -> bool:
        return by == "author" and surnames[a] == surnames[b] and cited.who.may_be(sources[a][0]["author"], sources[b][0]["author"])

    pairs: Dict[Tuple[int, int], List[Place]] = defaultdict(list)
    for place, here in places.items():
        for a, b in combinations(sorted(here), 2):
            if not one_person(a, b):
                pairs[a, b].append(place)
    found = [(pair, {work_of[p] for p in shared}, shared) for pair, shared in pairs.items()]
    found.sort(key=lambda f: (-len(f[1]), -len(f[2]), f[0]))

    given = found[:most]
    index = {n: i for i, n in enumerate(sorted({n for pair, _, _ in given for n in pair}))}
    return {
        "read": maps.read(conn, only), "joining": len({w for _, works, _ in found for w in works}),
        "total": len(found), "shared": sum(len(works) > 1 for _, works, _ in found),
        "cited": [{**sources[n][0], "works": len({r["work"] for r in sources[n][1]})} for n in index],
        "pairs": [
            {"a": index[a], "b": index[b], "citing": sorted(works), "places": len(shared), "ids": sorted(i for p in shared for n in (a, b) for i in places[p][n])}
            for (a, b), works, shared in given
        ],
        # `person` is who signed a work under another name, as two works of one person are not two opinions.
        "works": [{**w, "person": who.name} if (who := cited.who.named(w["author"])) else w for w in maps._works(conn, {w for _, works, _ in given for w in works})],
    }
