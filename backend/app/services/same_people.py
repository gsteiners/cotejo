"""Names that the user said are of one person, as `Tito Lopes` and `Tito Lauro Lopes`.

An equivalence, and not a fusion: no record of `thinkers` is changed, and nothing that writes (`ensure_thinker`, `store`, `identify`, `corrections`,
`zotero_sync`) knows of it. Who reads asks here which records and which names are of a person, and to separate them is to take the
names off the table: as nothing stored depended on it, everything is again as it was.

It goes by the name, and not by the record, as synchronising makes the records again, and most of who is cited has none. The key is the name as
`name_tokens` reads it. Each name is of one person only, so there are no chains: to join a name to one that is already with others is to join them all.

The names joined also bring their abbreviations, as `Tito L. Lopes`, when they can be of nobody else who has a record here (`People._brief`): in
the notes, most are written so. No other name comes by itself, however alike: that is a click of the user (`join`).
"""

import hashlib
import sqlite3
from dataclasses import dataclass, field
from itertools import product
from typing import Callable, Dict, List, Optional, Set, Tuple

from app.services.names import compatible, name_tokens, same_person


def key_of(name: str) -> str:
    return " ".join(name_tokens(name))


def _abbreviates(name: str, full: str) -> bool:
    """Whether a name is another with some of its given names only as initials: `T. L. Lopes` and `Tito L. Lopes`, of `Tito Lauro Lopes`."""
    x, y = name_tokens(name), name_tokens(full)
    return len(x) == len(y) and all(s == g or len(s) == 1 and s == g[0] for s, g in zip(x, y)) and same_person(name, full)


@dataclass(eq=False)
class Person:
    name: str  # the one to show
    names: Tuple[str, ...]  # those the user joined, the one to show first
    full: Tuple[str, ...] = ()  # of these, the ones that are not the abbreviation of another
    ids: Set[int] = field(default_factory=set)  # the records
    id: Optional[int] = None  # the record that stands for them all: that of the name to show, if it has one

    @property
    def others(self) -> List[str]:
        return list(self.names[1:])


class People:
    """Who is who, for one reading of the data. Without anybody joined, each name and each record is only itself."""

    def __init__(self, conn: sqlite3.Connection):
        groups: Dict[str, List[str]] = {}
        for r in conn.execute("SELECT name, shown FROM same_people ORDER BY shown, key != shown, name"):
            groups.setdefault(r["shown"], []).append(r["name"])
        self.persons = [Person(names[0], tuple(names), tuple(n for n in names if not any(_abbreviates(n, o) for o in names if o != n))) for names in groups.values()]
        self._keys = {key_of(n): p for p in self.persons for n in p.names}
        self._named: Dict[str, Optional[Person]] = {}
        self._records: Dict[int, Person] = {}
        self._surnames: Dict[str, str] = {}
        self._here: List[str] = []
        if not self.persons:
            return
        records = conn.execute("SELECT id, name FROM thinkers ORDER BY id").fetchall()
        self._here = [r["name"] for r in records]
        for r in records:
            if person := self.named(r["name"]):
                person.ids.add(r["id"])
                self._records[r["id"]] = person
        for person in self.persons:
            by_key = {key_of(r["name"]): r["id"] for r in reversed(records) if r["id"] in person.ids}
            person.id = next((by_key[k] for n in person.names if (k := key_of(n)) in by_key), min(person.ids, default=None))
            # Who has two surnames brings together all the names that have one or the other, or they would never be compared.
            last = {name_tokens(n)[-1] for n in person.names}
            last |= {self._surnames.get(s, s) for s in last}
            self._surnames = {s: min(last) if root in last else root for s, root in {**{s: s for s in last}, **self._surnames}.items()}

    def named(self, name: str) -> Optional[Person]:
        """Whose name this is, when it is of somebody with many."""
        if not self.persons:
            return None
        if name not in self._named:
            self._named[name] = self._keys.get(key_of(name)) or self._brief(name)
        return self._named[name]

    def _brief(self, name: str) -> Optional[Person]:
        """Who has this name as an abbreviation, when nobody else does, among those joined and the records here."""
        found = [p for p in self.persons if any(_abbreviates(name, n) for n in p.full)]
        if len(found) != 1:
            return None
        key = key_of(name)
        others = (n for n in self._here if _abbreviates(name, n) and key_of(n) != key and not any(key_of(n) == key_of(f) or _abbreviates(n, f) for f in found[0].names))
        return None if any(others) else found[0]

    def record(self, thinker_id: Optional[int]) -> Optional[Person]:
        return self._records.get(thinker_id) if thinker_id else None

    def of(self, thinker_id: Optional[int], name: str) -> Optional[Person]:
        """Who a citation is of: the record it points to or, as most point to none, the name."""
        return self.record(thinker_id) if thinker_id else self.named(name)

    def ids(self, thinker_id: int) -> Set[int]:
        """All the records of who this one is of."""
        person = self.record(thinker_id)
        return set(person.ids) if person else {thinker_id}

    def main(self, thinker_id: Optional[int]) -> Optional[int]:
        """The record that stands for this one."""
        person = self.record(thinker_id)
        return person.id if person else thinker_id

    def shown(self, name: str) -> str:
        person = self.named(name)
        return person.name if person else name

    def surname(self, name: str) -> str:
        """Names that may be of one person have the same. It is to look for them, and not to show."""
        last = (name_tokens(name) or [""])[-1]
        return self._surnames.get(last, last)

    def _either(self, alike: Callable[[str, str], bool], a: str, b: str) -> bool:
        p, q = self.named(a), self.named(b)
        if p and q:  # the user has said who each one is
            return p is q
        return any(alike(x, y) for x, y in product(p.full if p else (a,), q.full if q else (b,)))

    def same(self, a: str, b: str) -> bool:
        """`names.same_person`, with each name in the place of all those of the same person. Which one is shown changes nothing."""
        return self._either(same_person, a, b)

    def may_be(self, a: str, b: str) -> bool:
        """The same for `names.compatible`."""
        return self._either(compatible, a, b)


def stamp(conn: sqlite3.Connection) -> str:
    """Another when somebody is joined or separated, and empty with nobody joined."""
    rows = [tuple(r) for r in conn.execute("SELECT key, name, shown FROM same_people ORDER BY key")]
    return hashlib.sha256(repr(rows).encode()).hexdigest()[:12] if rows else ""


# --------------------------------------------------------------------------- what the user says


def whole(name: str) -> str:
    """The name without spaces that say nothing. One word is no name to join: it would be that of everybody with this surname."""
    name = " ".join(name.split())
    if len(name_tokens(name)) < 2:
        raise ValueError("Escreva o nome todo: só o sobrenome pode ser de várias pessoas.")
    return name


def join(conn: sqlite3.Connection, a: str, b: str, shown: str) -> Person:
    """Says that two names are of one person, with all those that already were of either, and which of them to show. With two that already are, it only changes that."""
    a, b = whole(a), whole(b)
    if key_of(a) == key_of(b):
        raise ValueError("É o mesmo nome, escrito de dois modos.")
    people = People(conn)
    names: Dict[str, str] = {}
    for name in (a, b):
        person = people.named(name)
        for n in (*(person.names if person else ()), name):
            names.setdefault(key_of(n), n)
    if key_of(shown) not in names:
        raise ValueError("O nome a mostrar tem de ser um dos que foram juntados.")
    conn.executemany("INSERT OR REPLACE INTO same_people (key, name, shown) VALUES (?, ?, ?)", [(k, n, key_of(shown)) for k, n in names.items()])
    found = People(conn).named(shown)
    assert found
    return found


def separate(conn: sqlite3.Connection, name: str) -> None:
    """Takes a name off who it was joined to. The others stay together and, if only one is left, it is by itself again."""
    row = conn.execute("SELECT key, shown FROM same_people WHERE key = ?", (key_of(name),)).fetchone()
    if not row:
        raise LookupError("Este nome não está junto com nenhum outro.")
    conn.execute("DELETE FROM same_people WHERE key = ?", (row["key"],))
    left = [r["key"] for r in conn.execute("SELECT key FROM same_people WHERE shown = ? ORDER BY key", (row["shown"],))]
    if len(left) == 1:
        conn.execute("DELETE FROM same_people WHERE key = ?", left)
    elif row["key"] == row["shown"]:
        conn.execute("UPDATE same_people SET shown = ? WHERE shown = ?", (max(left, key=lambda k: (len(k.split()), len(k))), row["shown"]))
