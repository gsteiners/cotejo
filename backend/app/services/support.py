"""What each chapter of the dissertation rests on: how much it cites each work, from which collections those are, which sections lean
on a single work or on none, how sources, years and direct quotations are balanced in it (`balance`), and what the user coded on a theme
and has not cited yet.

A citation is of a work here (`w12`), of an item that is only in Zotero (`zKEY`), of an entry of the list of references (`r…`) or of
nothing more than an author and a year (`n…`). Sources of archives and newspapers are apart (`p…`), by the institution. Of an *apud*,
what counts is the work that was read.
"""

import hashlib
import json
import re
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from statistics import median
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from app.language import exact, say
from app.services import coded, maps, primary_sources
from app.services.codebook import listed
from app.services.dissertation import Chapter, Whole, choices, of_chapters, place, read, span
from app.services.groups import divisions, groups
from app.services.manuscript import SHORT, UNSOURCED, Quotation, Reference, Use, _named, _Shelf
from app.services.names import strip_accents
from app.services.pages import pages_of, place_of, printed_pages
from app.services.quotes import WORD_RE
from app.services.same_people import People

LEAN = 5  # citations a section must have for its weight on one work to say something
MUCH = 25  # per cent: a section with more words than this in direct quotations is pointed out
ROW = 3  # citations of one author, with no other between them, that are pointed out
ARCHIVES = "fontes"  # the group of what is cited straight from an archive or a newspaper
OFFICIAL_RE = re.compile(r"(?:brasil|imperio do brasil|united states|estados unidos|u s|ministerio|secretaria|department|congresso|congress|camara|senado|senate)\b")
NO_ARCHIVE, OFFICIAL = "Fonte sem arquivo", "Documentos oficiais"
OUTSIDE = "fora"  # and of the works that are not here, whose collection nobody knows


def _of(shelf: _Shelf, use: Use, references: Sequence[Reference]) -> Dict[str, Any]:
    """The work a citation is of. That of a source is as it is stored, with the `kind` by which `_told` says it in the language of the user."""
    row = {"author": _named(use), "title": use.title, "year": use.year, "place": "missing", "work_id": None, "zotero_key": "", "kind": ""}
    if use.primary:
        path = primary_sources.path_of("archive", _named(use), use.raw, use.year)
        name = primary_sources.institution(path) or _named(use) or NO_ARCHIVE
        return {**row, "key": f"p{_plain(name)}", "title": name, "author": "", "year": 0, "place": "source", "kind": path[0].label}
    if known := shelf.of_use(use):
        author = known.authors[0] if known.authors else row["author"]
        if known.work_id:
            return {**row, "key": f"w{known.work_id}", "author": author, "title": known.title, "year": known.year, "place": "here", "work_id": known.work_id, "zotero_key": known.zotero_key}
        return {**row, "key": f"z{known.zotero_key}", "author": author, "title": known.title, "year": known.year, "place": "zotero", "zotero_key": known.zotero_key}
    if OFFICIAL_RE.match(_plain(_named(use))):
        return {**row, "key": "poficial", "title": OFFICIAL, "author": "", "year": 0, "place": "source"}
    if r := use.reference:
        c = r.citation if r.citation and r.citation.kind == "full" else None
        return {**row, "key": f"r{references.index(r)}", "author": "; ".join(c.authors) if c else row["author"], "title": c.title if c else r.text[:160], "year": r.year}
    return {**row, "key": f"n{_plain(_named(use))}|{_plain(use.title)[:60] or f'{use.year}{use.letter}'}"}


def _told(row: Dict[str, Any]) -> Dict[str, Any]:
    kind, title = row["kind"], row["title"]
    if row["place"] == "source":
        title = exact(title) if title in (NO_ARCHIVE, OFFICIAL) else primary_sources.shown(kind, title)
    return {**{k: v for k, v in row.items() if k != "kind"}, "title": title}


def _plain(text: str) -> str:
    return re.sub(r"\W+", " ", strip_accents(text)).lower().strip()


def _read_uses(chapter: Chapter) -> List[Use]:
    return [u for u in chapter.uses if not u.via and (u.authors or u.primary)]


def _shown(chapter: Chapter, use: Use) -> Dict[str, Any]:
    p = chapter.paragraphs[use.paragraph]
    return {"chapter": chapter.key, "page": use.page, **vars(place(p, *span(p, use)))}


# --------------------------------------------------------------------------- what is asked


def support(conn: sqlite3.Connection) -> Dict[str, Any]:
    """
    The works each chapter cites, with every place, and the `group` of each: the collections inside the one the user chose to divide them.
    A work in two collections is in a group of the two, so that the parts add up to the whole.
    """
    whole, _ = read(conn)
    shelf = _Shelf(conn)
    rows: Dict[str, Dict[str, Any]] = {}
    sections: List[Dict[str, Any]] = []
    for c in whole.chapters:
        quoted = {id(q.use.via or q.use) for q in c.quotations if q.use}
        here: Dict[str, Counter] = defaultdict(Counter)
        for use in _read_uses(c):
            found = _of(shelf, use, whole.references)
            row = rows.setdefault(found["key"], {**_told(found), "counts": Counter(), "quotes": 0, "places": []})
            row["counts"][c.key] += 1
            row["quotes"] += id(use) in quoted
            row["places"].append(_shown(c, use))
            here[c.paragraphs[use.paragraph].section][found["key"]] += 1
        sections += _sections(c, here)
    for use_row in rows.values():
        use_row["citations"] = sum(use_row["counts"].values())
        printed = printed_pages(conn, use_row["work_id"]) if use_row["work_id"] else {}
        for p in use_row["places"]:
            p["page_num"] = place_of(printed, p["page"])

    works = {r["work_id"] for r in rows.values() if r["work_id"]}
    options, best = divisions(conn, works)
    chosen = choices(conn)["divide"] or best
    chosen = chosen if any(o["key"] == chosen for o in options) else best
    of_work: Dict[int, List[str]] = defaultdict(list)
    whole_groups = groups(conn, "collection", chosen)
    for g in whole_groups:
        for w in g["works"]:
            of_work[w].append(g["key"])
    names = {g["key"]: g["label"] for g in whole_groups}
    found_groups: Dict[str, Dict[str, Any]] = {}
    for row in rows.values():
        keys = of_work.get(row["work_id"], [""]) if row["work_id"] else [ARCHIVES if row["place"] == "source" else OUTSIDE]
        row["group"] = "+".join(keys)
        found_groups.setdefault(row["group"], {"key": row["group"], "label": {ARCHIVES: say("Arquivos e jornais"), OUTSIDE: say("Fora do Cotejo")}.get(row["group"]) or say(" e ").join(names.get(k, say("Sem coleção")) for k in keys)})
    place_in = {g["key"]: n for n, g in enumerate(whole_groups)}
    listed_groups = sorted(found_groups.values(), key=lambda g: ({OUTSIDE: 2, ARCHIVES: 1}.get(g["key"], 0), place_in.get(g["key"].split("+")[0], 99), "+" in g["key"], g["key"]))
    unused = [
        {"key": g["key"], "label": g["label"], "total": len(g["works"]), "works": [w for w in maps._works(conn, set(g["works"]) - works)]}
        for g in whole_groups if g["key"] and any(g["key"] in x["key"].split("+") for x in listed_groups)
    ]
    return {
        "chapters": of_chapters(whole), "works": sorted(rows.values(), key=lambda r: (-r["citations"], r["title"])), "sections": sections, "groups": listed_groups, "unused": unused,
        "divide": chosen, "options": options, "zotero": shelf.zotero is not None, "lean": LEAN,
    }


def cited(conn: sqlite3.Connection, whole: Whole) -> Tuple[List[Dict[str, Any]], Dict[str, str]]:
    """
    How many times each chapter cites each work and source, in the words that are stored. And a mark of what each chapter cites, made only of what
    is written in it: which work a citation is of depends also on what is here and on Zotero being open, and may change with the text being the same.
    """
    shelf = _Shelf(conn)
    rows: Dict[str, Dict[str, Any]] = {}
    marks: Dict[str, str] = {}
    for c in whole.chapters:
        written = []
        for use in _read_uses(c):
            found = _of(shelf, use, whole.references)
            row = rows.setdefault(found["key"], {**{k: found[k] for k in ("author", "title", "year", "place", "work_id", "zotero_key")}, "counts": Counter()})
            row["counts"][c.key] += 1
            written.append(found["key"] if use.primary else f"{_named(use)}|{use.year}{use.letter}|{use.title}")
        marks[c.key] = hashlib.sha1("\n".join(sorted(written)).encode()).hexdigest()[:12]
    return [*rows.values()], marks


def _sections(c: Chapter, here: Dict[str, Counter]) -> List[Dict[str, Any]]:
    """Each part of a chapter under a heading: how many words and citations, and the work it cites most."""
    words: Dict[str, int] = {}
    for i in c.text:
        p = c.paragraphs[i]
        words[p.section] = words.get(p.section, 0) + (len(WORD_RE.findall(p.text)) if p.kind != "heading" else 0)
    found = []
    for name, n in words.items():
        cited = here.get(name, Counter())
        if n >= 20 or cited:
            top, most = cited.most_common(1)[0] if cited else ("", 0)
            found.append({"chapter": c.key, "name": name or c.name, "words": n, "citations": sum(cited.values()), "works": len(cited), "top": top, "most": most})
    return found


# --------------------------------------------------------------------------- the balance of each chapter


def balance(conn: sqlite3.Connection) -> Dict[str, Any]:
    """
    For each chapter and each section of it: sources against works, of when are the works, and how much of the text is direct quotation.

    The words are those of the text, without headings and notes, so the sections add up to the chapter; a quotation in a note is left out of
    both sides too. A citation in a note is in the section that calls it. Two sections with the same heading are two.
    """
    whole, _ = read(conn)
    shelf, people = _Shelf(conn), People(conn)
    printed: Dict[int, Dict[str, int]] = {}

    def opens(use: Use, row: Dict[str, Any]) -> Dict[str, Any]:
        """Where the page cited is, when the work is here."""
        if work := row["work_id"]:
            if work not in printed:
                printed[work] = printed_pages(conn, work)
            return {"work_id": work, "page_num": place_of(printed[work], use.page)}
        return {"work_id": None, "page_num": 0}

    def quote(c: Chapter, q: Quotation) -> Dict[str, Any]:
        use = q.use.via or q.use if q.use else None
        there = opens(use, _of(shelf, use, whole.references)) if use else {"work_id": None, "page_num": 0}
        return {"chapter": c.key, **vars(place(c.paragraphs[q.paragraph], q.start, q.end)), **there, "words": _words(q.text), "is_block": q.is_block}

    chapters = []
    for c in whole.chapters:
        rows = {id(u): _of(shelf, u, whole.references) for u in _read_uses(c)}
        parts = _parts(c)
        sections = []
        for part in parts:
            row = _measure(c, [part], rows)
            if row["words"] or row["citations"]:
                runs = [
                    {"author": "; ".join(names), "places": [{**_shown(c, u), **opens(u, rows[id(u)])} for u in part.uses[a:b]]}
                    for names, a, b in _runs(people, [_authors(shelf, u, rows.get(id(u))) for u in part.uses])
                ]
                sections.append({"name": part.name or c.name, **row, "much": 100 * row["quoted"] > MUCH * row["words"], "quotes": [quote(c, q) for q in part.quotations], "runs": runs})
        chapters.append({"key": c.key, "name": c.name, **_measure(c, parts, rows), "sections": sections})
    return {"chapters": chapters, "lean": LEAN, "much": MUCH, "row": ROW, "short": SHORT, "short_block": UNSOURCED}


def _words(text: str) -> int:
    return len(WORD_RE.findall(text))


@dataclass
class _Part:
    """A section: its paragraphs without the heading, and its citations and quotations in the order of reading."""

    name: str
    at: List[int] = field(default_factory=list)
    uses: List[Use] = field(default_factory=list)
    quotations: List[Quotation] = field(default_factory=list)


def _parts(c: Chapter) -> List[_Part]:
    """The sections of a chapter. Of an apud only the work that was read is there."""
    parts = [_Part("")]
    part_of: Dict[int, _Part] = {}
    called: Dict[int, Tuple[int, int]] = {}
    for i in c.text:
        p = c.paragraphs[i]
        if p.kind == "heading":
            parts.append(_Part(re.sub(r"\s+", " ", p.text).strip()))
        else:
            parts[-1].at.append(i)
        part_of[i] = parts[-1]
        for offset, number in p.calls:
            called.setdefault(number, (i, offset))

    def where(use: Use) -> Tuple[int, ...]:
        """A citation in a note is read where the note is called."""
        note = c.paragraphs[use.paragraph].note
        return (*called[note], use.paragraph, use.start) if note else (use.paragraph, use.start)

    for use in sorted((u for u in c.uses if not u.via), key=where):
        part_of[where(use)[0]].uses.append(use)
    for q in c.quotations:
        if not c.paragraphs[q.paragraph].note:
            part_of[q.paragraph].quotations.append(q)
    return parts


def _measure(c: Chapter, parts: Sequence[_Part], rows: Dict[int, Dict[str, Any]]) -> Dict[str, Any]:
    """`rows` has the work of each citation (`_of`), by the `id` of it. One that has no author is in none."""
    cited = [(u, rows[id(u)]) for part in parts for u in part.uses if id(u) in rows]
    quotations = [q for part in parts for q in part.quotations]
    counts: Counter = Counter(row["key"] for _, row in cited)
    sources = {row["key"] for _, row in cited if row["place"] == "source"}
    years: Dict[str, Counter] = defaultdict(Counter)
    for use, row in cited:
        if row["key"] not in sources:
            years[row["key"]][_edition(use, row)] += 1
    # Each work counts once, by the edition that is cited most.
    dated = {key: max((y for y in found if y), key=lambda y: found[y], default=0) for key, found in years.items()}
    decades: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for key, year in sorted(dated.items(), key=lambda x: x[1]):
        decades[year // 10 * 10].append({"key": key, "year": year})
    undated = [w["key"] for w in decades.pop(0, [])]
    known = [y for y in dated.values() if y]
    return {
        "words": sum(_words(c.paragraphs[i].text) for part in parts for i in part.at),
        "citations": len(cited), "sources": sum(counts[key] for key in sources), "cited": [{"key": key, "citations": n, "source": key in sources} for key, n in counts.most_common()],
        "decades": [{"decade": d, "works": works} for d, works in decades.items()], "median": median(known) if known else 0, "dated": len(known), "undated": undated,
        "quoted": sum(_words(q.text) for q in quotations), "passages": len(quotations), "blocks": _blocks(c, quotations),
    }


def _edition(use: Use, row: Dict[str, Any]) -> int:
    """The year of the edition cited, which the record of the work may not have: what the text says, then the list of references, then the record."""
    return use.year or (use.reference.year if use.reference else 0) or row["year"]


def _blocks(c: Chapter, quotations: Sequence[Quotation]) -> int:
    """Long quotations apart from the text. Paragraphs that follow each other are one, until one of them ends with its citation or the call of a note."""
    blocks, last, ended = 0, -2, True
    for q in quotations:
        if q.is_block:
            p = c.paragraphs[q.paragraph]
            blocks += ended or q.paragraph != last + 1
            last, ended = q.paragraph, q.end < len(p.text) or any(offset >= len(p.text.rstrip()) - 2 for offset, _ in p.calls)
    return blocks


def _authors(shelf: _Shelf, use: Use, row: Optional[Dict[str, Any]]) -> List[str]:
    """Who wrote what is cited, by the fullest names there are. Nobody for a source, and for what has no author."""
    if not row or row["place"] == "source":
        return []
    known = shelf.of_use(use)
    listed_as = use.reference.citation if use.reference else None
    return (known.authors if known else None) or (listed_as.authors if listed_as and listed_as.kind == "full" else None) or use.authors


def _runs(people: People, cited: Sequence[Sequence[str]]) -> List[Tuple[List[str], int, int]]:
    """
    The authors cited `ROW` times or more with nothing else cited between: names, first citation, and the one after the last.
    All the names in a run may be of one person, each with all the others: a `Silva` between `Ana Silva` and `José Silva` does not join them.
    """
    found: List[Tuple[List[str], int, int]] = []
    for start, names in enumerate(cited):
        for name in names:
            said = [name]
            for later in cited[start + 1:]:
                if not (also := next((n for n in later if all(people.may_be(n, s) for s in said)), "")):
                    break
                said.append(also)
            end, full = start + len(said), people.shown(max(said, key=len))
            if len(said) < ROW or any(a <= start and end <= b and any(people.may_be(full, n) for n in others) for others, a, b in found):
                continue
            together = next((others for others, a, b in found if (a, b) == (start, end)), None)
            if together is None:
                found.append(([full], start, end))
            else:
                together.append(full)
    return found


# --------------------------------------------------------------------------- coded and not used


def unused_codes(conn: sqlite3.Connection, code: Sequence[str], every: bool = False, chapter: str = "") -> Dict[str, Any]:
    """
    The highlights with these codes, by work, and which of them a chapter already used: it cites the page the highlight is on, or quotes it.
    `cited` is whether it cites the work at all.
    """
    codes = listed(code)
    marks = coded._marks(conn, codes, None, every) if codes else {}
    whole, _ = read(conn)
    shelf = _Shelf(conn)
    pages: Dict[int, Set[str]] = defaultdict(set)
    said: Dict[int, List[str]] = defaultdict(list)
    cited: Counter = Counter()
    for c in whole.chapters:
        if chapter and c.key != chapter:
            continue
        for use in _read_uses(c):
            if not use.primary and (known := shelf.of_use(use)) and known.work_id:
                cited[known.work_id] += 1
                pages[known.work_id].update(pages_of(use.page))
        for q in c.quotations:
            if q.use and not q.use.primary and (known := shelf.of_use(q.use.via or q.use)) and known.work_id:
                said[known.work_id].append(_plain(q.text))
    by_work: Dict[int, Dict[str, List[int]]] = defaultdict(lambda: {"used": [], "left": []})
    for r in conn.execute(
        """SELECT h.id, h.text, h.page_label, h.page_num, d.id AS document_id, d.work_id FROM highlights h JOIN documents d ON d.id = h.document_id
           WHERE h.id IN (SELECT value FROM json_each(?)) ORDER BY h.page_num, h.id""", (json.dumps([*marks]),)
    ).fetchall():
        printed = conn.execute("SELECT printed_page FROM pages WHERE document_id = ? AND page_num = ?", (r["document_id"], r["page_num"])).fetchone()
        numbers = {n for n in ((printed and printed[0]) or "", r["page_label"] or "") if n} if cited[r["work_id"]] else set()
        text = _plain(r["text"] or "")
        used = bool(numbers & pages[r["work_id"]]) or len(text) > 20 and any(q in text or text in q for q in said[r["work_id"]] if len(q) > 20)
        by_work[r["work_id"]]["used" if used else "left"].append(r["id"])
    works = [{**w, **by_work[w["id"]], "cited": cited[w["id"]]} for w in maps._works(conn, by_work)]
    works.sort(key=lambda w: (not w["left"], w["cited"] > 0, -len(w["left"]), w["title"]))
    return {"total": len(marks), "used": sum(len(w["used"]) for w in works), "works": works}
