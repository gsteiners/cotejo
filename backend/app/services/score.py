"""The dissertation as a score: its sections from left to right, and a line for each person, term, place, source or work, from where it first is to where it last is.

Nothing is marked by the user nor stored: the places are those that the other screens count, and only here they are also told by section.

  person        the text, by `people.py`, without who the user said is not a person, and with the names that they joined as one; with `notes`, also who is in
                the notes and in the citations
  term, place   the vocabulary, as in `dissertation.words`; with `notes`, also in the notes
  source, work  the citations, by `support.everywhere`, always with those of the notes, as that is where most are

A section begins at a heading of any level, and two with the same title are two. A heading with no text under it, as that of a chapter that goes straight to
its first section, is of the section that comes next, or there would be columns where nothing can be. What is in a note is in the section that calls it.

There are no codes, on purpose. A code is of a highlight, and a section only cites a work: all the codes of a book would go to every section that cites it,
and limiting them to the highlights of the page cited leaves out most of them, as many citations have no page. Neither says what the section is about.
"""

import sqlite3
from typing import Any, Dict, List, Literal, Tuple

from app.services import people, support
from app.services.dissertation import Chapter, Whole, _hits, patterns_of, place, read
from app.services.quotes import WORD_RE

Of = Literal["person", "term", "place", "source", "work"]
Spot = Tuple[int, int, int, int]  # chapter, paragraph, start, end


class _Sections:
    """The sections of a chapter, and where in the reading each of its paragraphs is."""

    def __init__(self, chapter: Chapter):
        self.names: List[str] = [""]
        self.words: List[int] = [0]
        self._of: Dict[int, int] = {}
        self._called: Dict[int, Tuple[int, int]] = {}
        self._notes = {i: chapter.paragraphs[i].note for i in chapter.at if chapter.paragraphs[i].note}
        for i in chapter.text:
            p = chapter.paragraphs[i]
            if p.kind == "heading":
                if self.words[-1]:
                    self.names.append("")
                    self.words.append(0)
                self.names[-1] = " ".join(p.text.split())
            else:
                self.words[-1] += len(WORD_RE.findall(p.text))
            self._of[i] = len(self.names) - 1
            for offset, number in p.calls:
                self._called.setdefault(number, (i, offset))
        if len(self.names) > 1 and not self.words[-1]:  # the chapter ends in a heading
            self.names.pop()
            self.words.pop()
            self._of = {i: min(n, len(self.names) - 1) for i, n in self._of.items()}

    def at(self, paragraph: int) -> int:
        note = self._notes.get(paragraph)
        return self._of[self._called[note][0] if note else paragraph]

    def order(self, paragraph: int, start: int) -> Tuple[int, ...]:
        """A note is read where it is called."""
        note = self._notes.get(paragraph)
        return (*self._called[note], paragraph, start) if note else (paragraph, start)


def _rows(conn: sqlite3.Connection, whole: Whole, of: Of, notes: bool) -> Tuple[List[Dict[str, Any]], int]:
    """Each one with its `places`, and how many citations are of a source that does not say where it is from."""
    blank = {"author": "", "year": 0, "detail": ""}
    if of == "person":
        return [{**blank, **p} for p in people.everywhere(conn, whole, notes)], 0
    if of in ("term", "place"):
        found = []
        for entry in conn.execute("SELECT id, name FROM vocabulary WHERE kind = ? ORDER BY name COLLATE NOCASE", (of,)).fetchall():
            patterns = patterns_of(conn, entry["id"])
            found.append({**blank, "key": str(entry["id"]), "name": entry["name"], "places": [(n, *hit) for n, c in enumerate(whole.chapters) for hit in _hits(c, patterns, notes)]})
        return found, 0
    works, sources, nameless = support.everywhere(conn, whole)
    if of == "work":
        return [{**blank, **w, "name": w["title"]} for w in works], 0
    return [{**blank, **s, "name": s["title"], "detail": s["kind"]} for s in sources], len(nameless)


def _key(whole: Whole, chapter: int, section: int) -> str:
    """The name of a section in the address: by its chapter, as the others may change."""
    return f"{section}|{whole.chapters[chapter].key}"


def table(conn: sqlite3.Connection, of: Of, notes: bool = False) -> Dict[str, Any]:
    """
    `counts` has how many times each one is in the sections where it is, in the order of reading, and `first` its place among all when they are put by where they
    first appear. Those of the vocabulary that are nowhere come too, with a `total` of 0. `nameless` are the citations of sources that are in no row.
    """
    whole, _ = read(conn)
    layout = [_Sections(c) for c in whole.chapters]
    found, nameless = _rows(conn, whole, of, notes)
    rows = []
    begins = {}
    for r in found:
        counts: Dict[Tuple[int, int], int] = {}
        for n, paragraph, _, _ in r["places"]:
            at = n, layout[n].at(paragraph)
            counts[at] = counts.get(at, 0) + 1
        begins[r["key"]] = min(((n, *layout[n].order(paragraph, start)) for n, paragraph, start, _ in r["places"]), default=(len(whole.chapters),))
        rows.append({
            **{k: r[k] for k in ("key", "name", "author", "year", "detail")}, "total": len(r["places"]), "chapters": len({n for n, _ in counts}),
            "counts": [{"section": _key(whole, *at), "count": counts[at]} for at in sorted(counts)],
        })
    for n, row in enumerate(sorted(rows, key=lambda r: (begins[r["key"]], r["name"]))):
        row["first"] = n
    rows.sort(key=lambda r: (-r["total"], -r["chapters"], r["first"]))
    return {
        "chapters": [
            {"key": c.key, "name": c.name, "sections": [{"key": _key(whole, n, i), "name": name or c.name, "words": words} for i, (name, words) in enumerate(zip(s.names, s.words))]}
            for n, (c, s) in enumerate(zip(whole.chapters, layout))
        ],
        "rows": rows, "nameless": nameless,
    }


def places(conn: sqlite3.Connection, of: Of, key: str, section: str = "", notes: bool = False) -> List[Dict[str, Any]]:
    """Where one of them is, in the order of reading: in a section, or in all."""
    whole, _ = read(conn)
    layout = [_Sections(c) for c in whole.chapters]
    row = next((r for r in _rows(conn, whole, of, notes)[0] if r["key"] == key), None)
    spots: List[Spot] = [s for s in row["places"] if not section or _key(whole, s[0], layout[s[0]].at(s[1])) == section] if row else []
    if not spots:
        raise LookupError("Não encontrei mais isto nos capítulos.")
    spots.sort(key=lambda s: (s[0], *layout[s[0]].order(s[1], s[2])))
    return [{"chapter": whole.chapters[n].key, **vars(place(whole.chapters[n].paragraphs[i], start, end))} for n, i, start, end in spots]
