"""Who cites the currents, and which works bring two of them together.

The citations of a member of a current are found by the name, as most of what is cited has no other link to its author: every
spelling that is surely the same person counts (`names.same_person`), and a bare surname does not. The names that the user joined are
of one person (`same_people.py`), who comes under the one to show.

  detail       a current, its members and the works that cite them
  people       the cited authors to choose from
  alike        those whose name is near another, and who may be the same person
  signed       what there is under a name, for the user to see whose it is
  suggestions  who is cited by the works that cite a current
  cross        two currents, and which works cite both
  cites_back   of the people an author cites, who cites the author back
  between      the citations of one person in the works of another
"""

import sqlite3
from collections import Counter, defaultdict
from math import sqrt
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from app.services import maps
from app.services.currents import FIELDS, key_of, members, named
from app.services.names import name_tokens
from app.services.same_people import People


Authors = List[Tuple[Optional[int], str]]


def _wrote(conn: sqlite3.Connection) -> Dict[int, Authors]:
    """The authors of each work here."""
    wrote: Dict[int, Authors] = defaultdict(list)
    for r in conn.execute("SELECT work_id, thinker_id, author_name FROM work_authors ORDER BY work_id, author_order, id"):
        wrote[r["work_id"]].append((r["thinker_id"], r["author_name"]))
    return wrote


def _is_by(people: People, authors: Iterable[Tuple[Optional[int], str]], member: Dict[str, Any]) -> bool:
    return any((member["id"] and people.main(i) == people.main(member["id"])) or people.same(n, member["name"]) for i, n in authors)


class _Cited:
    """
    The citations of works, by who wrote what they cite. An author who cites their own work is not cited by it. With `listed`, also the
    works that are only in the final bibliography.
    """

    def __init__(self, conn: sqlite3.Connection, only: Optional[Set[int]] = None, events: Optional[Set[int]] = None, listed: bool = False):
        self.wrote, self.who = _wrote(conn), People(conn)
        # `IN_SCOPE` reads the whole table, as its limits may be none: said alone, the works are found by their index.
        few = "ce.citing_work_id IN (SELECT value FROM json_each(:only)) AND " if only is not None else ""
        self.rows = conn.execute(
            f"""SELECT ce.id, ce.citing_work_id AS work, ce.cited_work_id, ce.cited_thinker_id, ce.cited_author_name AS author, ce.cited_title AS title, ce.cited_year AS year,
                       ce.note_id, ce.document_id, ce.page_num, ce.printed_page, ce.where_loc, {maps.CITED} AS cited, COALESCE(d.format, 'pdf') AS format
                FROM citation_events ce LEFT JOIN documents d ON d.id = ce.document_id
                WHERE {few}ce.cited_kind = 'work' AND (:listed OR ce.where_loc != 'reference_list') AND {maps.IN_SCOPE} ORDER BY ce.id""",
            {**maps.limits(only, events), "listed": listed},
        ).fetchall()
        self.by_id: Dict[int, List[sqlite3.Row]] = defaultdict(list)  # the record that stands for the author
        self.by_name: Dict[str, Dict[str, List[sqlite3.Row]]] = defaultdict(lambda: defaultdict(list))  # surname -> spelling -> citations
        surnames: Dict[str, str] = {}
        for r in self.rows:
            # The citation names one author, and a work that is here may have more.
            for thinker_id in {self.who.main(i) for i in (r["cited_thinker_id"], *(i for i, _ in self.wrote.get(r["cited_work_id"], ())))} - {None}:
                self.by_id[thinker_id].append(r)
            name = r["author"]
            if name not in surnames:
                surnames[name] = self.who.surname(name)
            self.by_name[surnames[name]][name].append(r)

    def is_by(self, work_id: int, member: Dict[str, Any]) -> bool:
        return _is_by(self.who, self.wrote.get(work_id, ()), member)

    def of(self, member: Dict[str, Any]) -> List[sqlite3.Row]:
        """The citations of an author, by other people."""
        found = {r["id"]: r for r in self.by_id.get(self.who.main(member["id"]), ())} if member["id"] else {}
        for name, rows in self.by_name.get(self.who.surname(member["name"]), {}).items():
            if name == member["name"] or self.who.same(name, member["name"]):
                found.update((r["id"], r) for r in rows)
        own = {w for w in {r["work"] for r in found.values()} if self.is_by(w, member)}
        return [found[i] for i in sorted(found) if found[i]["work"] not in own]

    def authors(self, surnames: Optional[Iterable[str]] = None) -> List[Tuple[str, List[sqlite3.Row]]]:
        """The authors cited, each under the name most works use, with the citations by other people."""
        found = []
        for surname in self.by_name if surnames is None else surnames:
            if not surname:
                continue
            groups: List[Tuple[str, List[sqlite3.Row]]] = []
            for name, rows in sorted(self.by_name[surname].items(), key=lambda n: (-len({r["work"] for r in n[1]}), -len(n[1]), n[0])):
                same = next((g for g in groups if self.who.same(g[0], name)), None)
                if same:
                    same[1].extend(rows)
                else:
                    groups.append((name, list(rows)))
            for name, rows in groups:
                own = {w for w in {r["work"] for r in rows} if self.is_by(w, {"id": None, "name": name})}
                found.append((self.who.shown(name), [r for r in rows if r["work"] not in own]))
        return found

    def people(self, surnames: Optional[Iterable[str]] = None) -> List[Dict[str, Any]]:
        return [{"name": name, "works": {r["work"] for r in rows}, "citations": len(rows)} for name, rows in self.authors(surnames)]


def detail(conn: sqlite3.Connection, school_id: int) -> Dict[str, Any]:
    row = named(conn, school_id)
    found, cited = members(conn, school_id), _Cited(conn)
    by_work: Counter = Counter()
    seen: Set[int] = set()
    for m in found:
        citations = cited.of(m)
        m["works"], m["citations"] = len({c["work"] for c in citations}), len(citations)
        by_work.update(c["work"] for c in citations if c["id"] not in seen)
        seen.update(c["id"] for c in citations)
    works = {w["id"]: w for w in maps._works(conn, by_work)}
    citing = [{"work_id": w, "title": works[w]["title"], "year": works[w]["year"], "citations": n} for w, n in by_work.most_common(50)]
    return {**{k: row[k] for k in ("id", *FIELDS)}, "members": found, "citing_works": citing}


def people(conn: sqlite3.Connection, q: str, most: int = 12) -> List[Dict[str, Any]]:
    """The authors with a name like this, cited or with a work here, the most cited first."""
    words = name_tokens(q)
    if not words:
        return []

    cited = _Cited(conn)

    def fits(name: str) -> bool:
        who = cited.who.named(name)
        return any(all(any(t.startswith(w) for t in name_tokens(n)) for w in words) for n in (who.names if who else (name,)))

    surnames = [s for s, names in cited.by_name.items() if any(fits(n) for n in names)]
    found = [{**p, "works": len(p["works"])} for p in cited.people(surnames) if fits(p["name"])]
    for r in conn.execute("SELECT name FROM thinkers ORDER BY name"):
        if fits(r["name"]) and not any(cited.who.same(p["name"], r["name"]) for p in found):
            found.append({"name": cited.who.shown(r["name"]), "works": 0, "citations": 0})
    return sorted(found, key=lambda p: (-p["works"], -p["citations"], p["name"]))[:most]


def alike(conn: sqlite3.Connection, name: str, most: int = 8) -> List[Dict[str, Any]]:
    """
    The authors, cited or with a work here, whose name does not exclude that they are this one: `Tito Lauro Lopes` and `Tito Lopes`. It says
    nothing of whether they are, and only the user can. Only the initials of the given names, as `T. Lopes`, would be near too many.
    """
    cited = _Cited(conn)
    there = {p["name"]: {**p, "works": len(p["works"])} for p in cited.people([cited.who.surname(name)])}
    for r in conn.execute("SELECT name FROM thinkers ORDER BY name"):
        there.setdefault(cited.who.shown(r["name"]), {"name": cited.who.shown(r["name"]), "works": 0, "citations": 0})
    found = [p for n, p in there.items() if any(len(t) > 1 for t in name_tokens(n)[:-1]) and cited.who.may_be(n, name) and not cited.who.same(n, name)]
    return sorted(found, key=lambda p: (-p["works"], -p["citations"], p["name"]))[:most]


def signed(conn: sqlite3.Connection, name: str, most: int = 12) -> Dict[str, Any]:
    """The works here by who has this name, and those of theirs that are cited, the ones most works cite first: two people of one name write about different things."""
    cited = _Cited(conn)
    member = {"id": None, "name": name}
    who = cited.who.named(name)
    titles: Dict[str, Counter] = defaultdict(Counter)
    citing: Dict[str, Set[int]] = defaultdict(set)
    rows = cited.of(member)
    for r in rows:
        titles[r["cited"]][r["title"], r["year"]] += 1
        citing[r["cited"]].add(r["work"])
    order = sorted(titles, key=lambda k: (-len(citing[k]), -sum(titles[k].values()), k))
    named = {k: titles[k].most_common(1)[0][0] for k in order}
    return {
        "name": cited.who.shown(name), "names": list(who.names) if who else [name],
        "here": maps._works(conn, [w for w in cited.wrote if cited.is_by(w, member)]),
        "cited": [{"title": named[k][0], "year": named[k][1], "works": len(citing[k]), "citations": sum(titles[k].values())} for k in order[:most]],
        "all_cited": len(order), "works": len({r["work"] for r in rows}), "citations": len(rows),
    }


def suggestions(conn: sqlite3.Connection, school_id: int, most: int = 12) -> List[Dict[str, Any]]:
    """
    Authors cited by the works that cite this current. An author that every work cites says little of it, so what counts is how
    alike the two sets of works are, where a work that cites many members weighs more. `with_it` is how many of the works that
    cite the author also cite the current.
    """
    named(conn, school_id)
    cited, inside = _Cited(conn), members(conn, school_id)
    weight: Counter = Counter()
    for m in {key_of(m): m for m in inside}.values():
        weight.update({r["work"] for r in cited.of(m)})
    size = sqrt(sum(n * n for n in weight.values()))
    found = []
    for p in cited.people() if weight else ():
        shared = p["works"] & weight.keys()
        # A single word is seldom a person: `Mrs`, or the name of a newspaper.
        if len(shared) > 1 and len(name_tokens(p["name"])) > 1 and not any(cited.who.same(p["name"], m["name"]) for m in inside):
            found.append((sum(weight[w] for w in shared) / (size * sqrt(len(p["works"]))), {"name": p["name"], "works": len(p["works"]), "with_it": len(shared), "citations": p["citations"]}))
    return [p for _, p in sorted(found, key=lambda f: (-f[0], f[1]["name"]))[:most]]


# --------------------------------------------------------------------------- two currents


def cross(conn: sqlite3.Connection, a: int, b: int, only: Optional[Set[int]] = None, events: Optional[Set[int]] = None) -> Dict[str, Any]:
    """
    Which works cite authors of two currents, the ones that read most of both first, and those that cite a single one. `sides` has
    whom each work cites of the first and of the second, and `wrote` whether its own author is in them. `near` are the places
    where a work brings the two together: the same page or, in an EPUB, where a "page" is a chapter, the same note. Many authors go on
    from one to the other in notes that follow, so a page counts, and `same_note` says in how many of them one note has both.
    An author who is in both currents would make every work cite both, and stays out.
    """
    names = [named(conn, i)["name"] for i in (a, b)]
    groups = [{key_of(m): m for m in members(conn, i)} for i in (a, b)]
    both = groups[0].keys() & groups[1].keys()
    in_both = sorted(groups[0][k]["name"] for k in both)
    groups = [{k: m for k, m in g.items() if k not in both} for g in groups]
    cited = _Cited(conn, only, events)

    sides: Dict[int, Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]] = defaultdict(lambda: ([], []))
    places: Dict[int, Dict[int, Tuple[Set[int], Set[int]]]] = defaultdict(lambda: defaultdict(lambda: (set(), set())))
    uncited: List[List[str]] = [[], []]
    notes = {r["id"]: r["note_id"] for r in cited.rows if r["note_id"]}
    for side, group in enumerate(groups):
        for m in group.values():
            by_work: Dict[int, Dict[str, Dict[str, Any]]] = defaultdict(dict)
            for r in cited.of(m):
                source = by_work[r["work"]].setdefault(r["cited"], {"key": r["cited"], "title": r["title"], "year": r["year"], "ids": []})
                source["ids"].append(r["id"])
                if place := r["page_num"] if r["format"] == "pdf" else r["note_id"]:
                    places[r["work"]][place][side].add(r["id"])
            for work, sources in by_work.items():
                sides[work][side].append({"name": m["name"], "sources": sorted(sources.values(), key=lambda s: (-len(s["ids"]), s["title"]))})
            if not by_work:
                uncited[side].append(m["name"])

    works = []
    for w in maps._works(conn, sides):
        for people_cited in sides[w["id"]]:
            people_cited.sort(key=lambda p: (-sum(len(s["ids"]) for s in p["sources"]), p["name"]))
        meet = [(x, y) for x, y in places[w["id"]].values() if x and y]
        works.append({
            **w, "sides": list(sides[w["id"]]), "wrote": [any(cited.is_by(w["id"], m) for m in g.values()) for g in groups],
            "near": {
                "places": len(meet), "same_note": sum(bool({notes.get(i) for i in x} & {notes[i] for i in y if i in notes}) for x, y in meet),
                "ids": sorted({i for x, y in meet for i in x | y}),
            },
        })

    def order(w: Dict[str, Any]) -> Tuple[int, ...]:
        n = [len(s) for s in w["sides"]]
        return -min(n), -w["near"]["places"], -sum(n), -sum(len(s["ids"]) for side in w["sides"] for p in side for s in p["sources"])

    return {
        "currents": [{"id": i, "name": n, "authors": len(g), "uncited": sorted(u)} for i, n, g, u in zip((a, b), names, groups, uncited)],
        "in_both": in_both, "read": len({r["work"] for r in cited.rows}), "works": sorted(works, key=order),
    }


# --------------------------------------------------------------------------- who cites back


def _read(conn: sqlite3.Connection) -> Set[int]:
    """The works whose citations were read, whatever they cite."""
    return {r[0] for r in conn.execute("SELECT DISTINCT citing_work_id FROM citation_events")}


def _writer(people: People, person: Dict[str, Any], writers: Dict[int, str]) -> Optional[Dict[str, Any]]:
    """
    Which author with a work here a cited person is: by the link or, as most citations have none, by the name. None if nobody, or if two
    people may have that name: `Tito L. Lopes` is the one who has as many names, `Tito Lauro Lopes`, and not `Tito Lopes`.
    """
    if (known := people.main(person["id"])) in writers:
        return {"id": known, "name": writers[known]}
    size = len(name_tokens(person["name"]))

    def far(name: str) -> int:
        who = people.named(name)
        return min(abs(len(name_tokens(n)) - size) for n in (who.names if who else (name,)))

    found = sorted((far(n), i) for i, n in writers.items() if people.same(n, person["name"]))
    nearest = [i for away, i in found if away == found[0][0]]
    if not nearest or not all(people.same(writers[nearest[0]], writers[i]) for i in nearest):
        return None
    return {"id": nearest[0], "name": writers[nearest[0]]}


def cites_back(
    conn: sqlite3.Connection, author: Dict[str, Any], people: Sequence[Dict[str, Any]], only: Optional[Set[int]] = None, events: Optional[Set[int]] = None
) -> List[Optional[Dict[str, Any]]]:
    """
    Of each of these people, whom an author cites, whether they cite the author back. None when it is not known: no work of theirs was
    read, or none within the limits and nothing is known outside them. A work the two wrote together is no answer of one to the other.

      thinker_id  the record of the person, which `between` and the ledger of the other way take
      events      their citations of the author, within the limits
      listed      the works of the author that are only in their final bibliographies, and that their text never cites
      works       their works that were read, within the limits
      earlier     how many of these are older than all of the author's that are here, and so could not cite them
      outside     whether the author is cited or listed by them, but only beyond the limits: not to cite is another thing
    """
    wrote, known = _wrote(conn), People(conn)
    own = {w for w, authors in wrote.items() if _is_by(known, authors, author)}
    read = _read(conn) - own
    writers = {known.main(i): known.shown(n) for w in read for i, n in wrote.get(w, ()) if i}
    who = [_writer(known, p, writers) for p in people]
    theirs = {m["id"]: {w for w in read if _is_by(known, wrote.get(w, ()), m)} for m in who if m}
    answers: Dict[int, List[sqlite3.Row]] = defaultdict(list)
    for r in _Cited(conn, set().union(*theirs.values()), listed=True).of(author):
        answers[r["work"]].append(r)
    years = dict(conn.execute("SELECT id, year FROM works").fetchall())
    first = min((years[w] for w in own), default=0)  # 0, an unknown year, says nothing of what came before

    def told(works: Set[int]) -> Optional[Dict[str, Any]]:
        inside = works if only is None else works & only
        rows = [r for w in works for r in answers[w]]
        counted = [r for r in rows if r["work"] in inside and (events is None or r["id"] in events)]
        if not inside and not rows:
            return None
        cited = [r for r in counted if r["where_loc"] != "reference_list"]
        return {
            "events": len(cited), "listed": len(counted) - len(cited), "works": len(inside), "earlier": sum(0 < years[w] < first for w in inside),
            "outside": bool(rows) and not counted,
        }

    by_id = {i: told(works) for i, works in theirs.items()}
    return [{"thinker_id": m["id"], **by_id[m["id"]]} if m and by_id[m["id"]] else None for m in who]


def between(conn: sqlite3.Connection, source: Dict[str, Any], target: Dict[str, Any], only: Optional[Set[int]] = None, events: Optional[Set[int]] = None) -> Tuple[Set[int], List[int]]:
    """The works of one person that were read, without those the two wrote together, and the citations of the other in them, also those of the bibliography."""
    wrote, people = _wrote(conn), People(conn)
    works = {w for w in (_read(conn) if only is None else _read(conn) & only) if _is_by(people, wrote.get(w, ()), source) and not _is_by(people, wrote.get(w, ()), target)}
    return works, [r["id"] for r in _Cited(conn, works, events, listed=True).of(target)]
