"""Through whom a word or a place comes into the dissertation: the people, the works and the sources that are in the same paragraphs as it.

A paragraph is one of the text together with the notes it calls (`dissertation.homes`), so who is cited in a note is with the word that the paragraph has. The
option of counting the notes says only where the word is looked for. Headings are no paragraphs: how many times the word is in them is told apart (`outside`).

Somebody who is everywhere goes with any word, so each one also has in how many paragraphs they are in the whole dissertation (`total`), also when a single
chapter was asked for.
"""

import sqlite3
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from app.services import people, support
from app.services.dissertation import Whole, _hits, homes, patterns_of, read
from app.services.docx import Paragraph

LEAST = 5  # paragraphs with the word, for somebody to be the main one

Spot = Tuple[int, int, int, int]  # chapter, paragraph, start, end
Home = Tuple[int, int]  # chapter, paragraph of the text


class _Word:
    """Where the word is. `homes` has the paragraph that each one counts with, by chapter."""

    def __init__(self, conn: sqlite3.Connection, whole: Whole, entry_id: int, chapter: str, notes: bool):
        patterns = patterns_of(conn, entry_id)
        self.homes = [homes(c) for c in whole.chapters]
        self.spots: Dict[Home, List[Spot]] = defaultdict(list)
        self.chapters: Set[int] = set()  # those that have it, also if only in a heading
        self.outside = 0
        for n, c in enumerate(whole.chapters):
            for i, start, end in _hits(c, patterns, notes) if not chapter or c.key == chapter else ():
                self.chapters.add(n)
                if i in self.homes[n]:
                    self.spots[n, self.homes[n][i]].append((n, i, start, end))
                else:
                    self.outside += 1

    def home(self, spot: Spot) -> Optional[Home]:
        at = self.homes[spot[0]].get(spot[1])
        return None if at is None else (spot[0], at)


def _bearers(conn: sqlite3.Connection, whole: Whole) -> Tuple[List[Dict[str, Any]], List[Spot]]:
    """All the people, works and sources, with their places, and the places of the sources that have no name."""
    works, sources, nameless = support.everywhere(conn, whole)
    blank = {"author": "", "year": 0, "detail": ""}
    return [
        *({**blank, **p, "kind": "person"} for p in people.everywhere(conn, whole)),
        *({**blank, **w, "name": w["title"], "kind": "work"} for w in works),
        *({**blank, **s, "name": s["title"], "detail": s["kind"], "kind": "source"} for s in sources),
    ], nameless


def _key(bearer: Dict[str, Any]) -> str:
    return f"{bearer['kind']}:{bearer['key']}"


def table(conn: sqlite3.Connection, entry_id: int, chapter: str = "", notes: bool = False) -> Dict[str, Any]:
    """
    Who is in the paragraphs with the word, those in more of them first. `counts` has how many paragraphs they share in each chapter, `all` in how many they are,
    with the word or without it, and `shared` and `total` are their sums. `alone` are the paragraphs with nobody.

    `main` is who is in most, and there is none with fewer than `LEAST` paragraphs, nor when nobody is in two. `tied` are the others in as many. `without` are
    the chapters that have the word and not them with it, and `neither`, those with none of the two: both only when the whole dissertation was asked for.
    """
    whole, _ = read(conn)
    word = _Word(conn, whole, entry_id, chapter, notes)
    bearers, nameless = _bearers(conn, whole)

    def by_chapter(at: Iterable[Home]) -> Dict[str, int]:
        found = Counter(n for n, _ in at)
        return {c.key: found[n] for n, c in enumerate(whole.chapters) if found[n]}

    def homes_of(spots: Sequence[Spot]) -> Set[Home]:
        return {at for spot in spots if (at := word.home(spot))}

    rows, accompanied = [], set()
    for b in bearers:
        everywhere = homes_of(b["places"])
        if shared := everywhere & word.spots.keys():
            accompanied |= shared
            rows.append({
                "key": _key(b), **{k: b[k] for k in ("kind", "name", "author", "year", "detail")},
                "counts": by_chapter(shared), "shared": len(shared), "all": by_chapter(everywhere), "total": len(everywhere),
            })
    # Among equals, a person comes before their work, and who is less in the rest of the text before who is everywhere.
    rows.sort(key=lambda r: (-r["shared"], -len(r["counts"]), ("person", "work", "source").index(r["kind"]), r["total"], r["name"]))
    unnamed = homes_of(nameless) & word.spots.keys()
    main = None
    if len(word.spots) >= LEAST and rows and rows[0]["shared"] > 1:
        first = rows[0]
        main = {
            "key": first["key"], "tied": [r["key"] for r in rows[1:] if r["shared"] == first["shared"]],
            "without": [] if chapter else [c.key for n, c in enumerate(whole.chapters) if n in word.chapters and c.key not in first["counts"]],
            "neither": [] if chapter else [c.key for n, c in enumerate(whole.chapters) if n not in word.chapters and c.key not in first["all"]],
        }
    return {
        "paragraphs": len(word.spots), "counts": by_chapter(word.spots), "of": sum(len(set(h.values())) for h in word.homes), "outside": word.outside,
        "alone": len(word.spots.keys() - accompanied - unnamed), "nameless": len(unnamed), "least": LEAST, "main": main, "rows": rows,
    }


def paragraphs(conn: sqlite3.Connection, entry_id: int, by: str, chapter: str = "", notes: bool = False) -> List[Dict[str, Any]]:
    """The paragraphs that one of them shares with the word, whole, with the notes where either is. The text comes in pieces: `mark` is `word`, `who` or nothing."""
    whole, _ = read(conn)
    word = _Word(conn, whole, entry_id, chapter, notes)
    bearer = next((b for b in _bearers(conn, whole)[0] if _key(b) == by), None)
    theirs: Dict[Home, List[Spot]] = defaultdict(list)
    for spot in bearer["places"] if bearer else ():
        if (at := word.home(spot)) in word.spots:
            theirs[at].append(spot)
    if not theirs:
        raise LookupError("Não encontrei mais isto nos mesmos parágrafos.")
    out = []
    for at in sorted(theirs):
        c = whole.chapters[at[0]]
        marked = {i: ([s for s in word.spots[at] if s[1] == i], [s for s in theirs[at] if s[1] == i]) for i in {at[1], *(s[1] for s in (*word.spots[at], *theirs[at]))}}
        pieces = {i: _pieces(c.paragraphs[i], *marked[i]) for i in sorted(marked)}
        out.append({
            "chapter": c.key, "section": c.paragraphs[at[1]].section, "pieces": pieces[at[1]],
            "notes": [{"note": c.paragraphs[i].note, "pieces": found} for i, found in pieces.items() if i != at[1]],
        })
    return out


def _pieces(p: Paragraph, words: Sequence[Spot], who: Sequence[Spot]) -> List[Dict[str, str]]:
    """The text cut where each mark begins and ends. The word wins inside a citation."""
    cuts = sorted({0, len(p.text), *(x for s in (*words, *who) for x in s[2:])})
    out: List[Dict[str, str]] = []
    for a, b in zip(cuts, cuts[1:]):
        mark = next((name for name, spots in (("word", words), ("who", who)) if any(s[2] <= a and b <= s[3] for s in spots)), "")
        out.append({"text": p.text[a:b], "mark": mark})
    return out
