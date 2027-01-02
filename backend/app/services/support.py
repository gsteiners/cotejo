"""What each chapter of the dissertation rests on: how much it cites each work, from which collections those are, which sections lean
on a single work or on none, how sources, years and direct quotations are balanced in it (`balance`), and what the user coded on a theme
and has not cited yet. And which of its sources the works that were read also use (`sources`).

A citation is of a work here (`w12`), of an item that is only in Zotero (`zKEY`), of an entry of the list of references (`r…`) or of
nothing more than an author and a year (`n…`). Sources are apart (`p…`), by the archive, the newspaper or the body, and have the paths that
`primary_sources.py` gives to those of the books. Of an *apud*, what counts is the work that was read.
"""

import hashlib
import json
import re
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from statistics import median
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from app.language import exact, say
from app.services import coded, maps, primary_sources
from app.services.codebook import listed
from app.services.citations.references import ARCHIVE_NAME_RE, NEWSPAPER_RE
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
HOUSE_RE = re.compile(r"\b(?:arquivo|biblioteca|museu|imprensa|t[iy]p(?:ogra(?:f|ph)ia)|instituto|conselho|funda[çc][ãa]o|universidade|university|academia|escola|editora|companhia|comiss[ãa]o|assembl[ée]ia|teatro|banco|sociedade|servi[çc]o)\b", re.I)  # `Imprensa Nacional` is no newspaper, as `O Nacional` is
NO_ARCHIVE = "Fonte sem arquivo"
MOST_ALIKE = 5  # names offered for one source
SHARED = 2  # works that cite a source that the dissertation does not, for it to be shown at first
OUTSIDE = "fora"  # and of the works that are not here, whose collection nobody knows


class _Cited:
    """What each citation of the chapters is of."""

    def __init__(self, conn: sqlite3.Connection, whole: Whole):
        self.shelf = _Shelf(conn)
        self.references = whole.references
        self.paths = _paths(whole)

    def of(self, use: Use) -> Dict[str, Any]:
        """
        The work or source. That of a source is as it is stored, and `said` has its name by parts, by which `_told` says it in the language of the user.
        What the user has in Zotero is a work, also when it is a document of the State.
        """
        row = {"author": _named(use), "title": use.title, "year": use.year, "place": "missing", "work_id": None, "zotero_key": "", "said": ()}
        known = None if use.primary else self.shelf.of_use(use)
        if not known and (path := self.paths.get(id(use))):
            said = primary_sources.said_alone(path) or (_named(use) or NO_ARCHIVE,)
            title = " › ".join(said)
            return {**row, "key": f"p{primary_sources._same(title)}", "title": title, "author": "", "year": 0, "place": "source", "said": (path[0].label, *said)}
        if known:
            author = known.authors[0] if known.authors else row["author"]
            if known.work_id:
                return {**row, "key": f"w{known.work_id}", "author": author, "title": known.title, "year": known.year, "place": "here", "work_id": known.work_id, "zotero_key": known.zotero_key}
            return {**row, "key": f"z{known.zotero_key}", "author": author, "title": known.title, "year": known.year, "place": "zotero", "zotero_key": known.zotero_key}
        if r := use.reference:
            c = r.citation if r.citation and r.citation.kind == "full" else None
            return {**row, "key": f"r{self.references.index(r)}", "author": "; ".join(c.authors) if c else row["author"], "title": c.title if c else r.text[:160], "year": r.year}
        return {**row, "key": f"n{_plain(_named(use))}|{_plain(use.title)[:60] or f'{use.year}{use.letter}'}"}


def _told(row: Dict[str, Any]) -> Dict[str, Any]:
    kind, *said = row["said"] or ("",)
    title = " › ".join(exact(s) if s == NO_ARCHIVE else primary_sources.shown(kind, s) for s in said) or row["title"]
    return {**{k: v for k, v in row.items() if k != "said"}, "title": title}


def _paths(whole: Whole) -> Dict[int, primary_sources.Path]:
    """
    Where each source is in the tree, by the `id` of its citation. The dissertation is one book: an archive that it names once is lent to the next times, as
    `primary_sources.paths` does with the others.
    """
    found: Dict[int, primary_sources.Path] = {}
    rows = []
    for c, use in ((c, u) for c in whole.chapters for u in c.uses):
        if use.primary:
            rows.append({
                "id": id(use), "citing_work_id": 0, "cited_kind": use.kind or "archive", "cited_author_name": use.authors[0] if use.authors else "", "cited_title": use.title,
                "cited_year": use.year, "review": "", "raw": _archive_before(c, use) + use.raw,
            })
        elif path := _not_a_book(use):
            found[id(use)] = path
    return {**found, **primary_sources.paths(rows)}


def _archive_before(chapter: Chapter, use: Use) -> str:
    """
    `Arquivo do Teatro. Ofícios do diretor, 1858`: the engine reads a letter from its first word, and the archive, a sentence by itself, is left out. Only when
    that sentence has nothing else: in `O Arquivo do Teatro tem outras.`, nobody says that the next one is from there.
    """
    if use.how != "note" or use.kind not in ("letter", "court case"):
        return ""
    said = re.split(r";\s", chapter.paragraphs[use.paragraph].text[:use.start])[-1].strip()
    name = re.split(r"[,(]", re.sub(r"^(?:cf\.|ver|vide)\s+", "", said, flags=re.I).rstrip(".,: "))[0].strip()
    alone = len(said) < 120 and not re.search(r"\.\s", said) and (ARCHIVE_NAME_RE.fullmatch(name) or any(pattern.fullmatch(name) for pattern, _ in primary_sources.ARCHIVES))
    return f"{said.rstrip('.,: ')}, " if alone else ""


def _not_a_book(use: Use) -> Optional[primary_sources.Path]:
    """A source that is cited as a work is: `BRASIL. Ministério da Guerra. Relatório…`, `(ARQUIVO NACIONAL, 1861)`, `(JORNAL DO COMMERCIO, 1866)`."""
    if not use.authors or use.reference and use.reference.is_person:  # `BRASIL, Assis.` too
        return None
    entry = use.reference.text if use.reference else ""
    if OFFICIAL_RE.match(_plain(_named(use))) or primary_sources.STATE_RE.search(entry or use.raw):
        return primary_sources.of_official(entry or f"{use.raw} | {use.title}", use.year)
    if use.title or len(use.authors) > 1:
        return None
    name = use.authors[0]
    if name.isupper():
        name = " ".join(w.lower() if n and w.lower() in primary_sources.SMALL else w.capitalize() for n, w in enumerate(name.split()))
    if any(pattern.fullmatch(name) for pattern, _ in primary_sources.ARCHIVES):
        path = primary_sources.path_of("archive", name, entry, use.year)
        return path if len(path) > 2 or not entry else None  # with no fund nor box in the list, it is a book that the archive published
    if " " in name and NEWSPAPER_RE.fullmatch(name) and not HOUSE_RE.search(name):
        return primary_sources.path_of("newspaper", name, entry or use.raw, use.year)
    return None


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
    works_of = _Cited(conn, whole)
    rows: Dict[str, Dict[str, Any]] = {}
    sections: List[Dict[str, Any]] = []
    for c in whole.chapters:
        quoted = {id(q.use.via or q.use) for q in c.quotations if q.use}
        here: Dict[str, Counter] = defaultdict(Counter)
        for use in _read_uses(c):
            found = works_of.of(use)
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
        "divide": chosen, "options": options, "zotero": works_of.shelf.zotero is not None, "lean": LEAN,
    }


def cited(conn: sqlite3.Connection, whole: Whole) -> Tuple[List[Dict[str, Any]], Dict[str, str]]:
    """
    How many times each chapter cites each work and source, in the words that are stored. And a mark of what each chapter cites, made only of what
    is written in it: which work a citation is of depends also on what is here and on Zotero being open, and may change with the text being the same.
    """
    works_of = _Cited(conn, whole)
    rows: Dict[str, Dict[str, Any]] = {}
    marks: Dict[str, str] = {}
    for c in whole.chapters:
        written = []
        for use in _read_uses(c):
            found = works_of.of(use)
            row = rows.setdefault(found["key"], {**{k: found[k] for k in ("author", "title", "year", "place", "work_id", "zotero_key")}, "counts": Counter()})
            row["counts"][c.key] += 1
            written.append(_mark(use))
        marks[c.key] = hashlib.sha1("\n".join(sorted(written)).encode()).hexdigest()[:12]
    return [*rows.values()], marks


def everywhere(conn: sqlite3.Connection, whole: Whole) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Tuple[int, int, int, int]]]:
    """
    The works and the sources, each with all its `places`: chapter, paragraph, start and end. A source goes by its archive, newspaper or body, as in `sources`.
    The places of those that do not say from where they are come apart, as they are of many.
    """
    works_of = _Cited(conn, whole)
    works: Dict[str, Dict[str, Any]] = {}
    found: List[Tuple[Tuple[int, int, int, int], primary_sources.Path]] = []
    for n, c in enumerate(whole.chapters):
        for use in _read_uses(c):
            at, row = (n, use.paragraph, *span(c.paragraphs[use.paragraph], use)), works_of.of(use)
            if row["place"] == "source":
                found.append((at, works_of.paths[id(use)]))
            else:
                works.setdefault(row["key"], {**{k: row[k] for k in ("key", "author", "title", "year")}, "places": []})["places"].append(at)
    tops = _tops(primary_sources.tree([{"id": i, "citing_work_id": at[0]} for i, (at, _) in enumerate(found)], {i: path for i, (_, path) in enumerate(found)}))
    ids = {key: primary_sources.ids_under(node) for key, node in tops.items()}
    named = {i for under in ids.values() for i in under}
    sources = []
    for key, node in tops.items():
        kind = _kind(node)
        inside = KIND_OF[primary_sources.kind_key(node)] in primary_sources.GATHERED  # `Fazenda` alone says little
        sources.append({"key": key, "title": f"{kind} › {node['label']}" if inside else node["label"], "kind": "" if inside else kind, "places": [found[i][0] for i in ids[key]]})
    return [*works.values()], sources, [at for i, (at, _) in enumerate(found) if i not in named]


def _mark(use: Use) -> str:
    """What is written in a citation. That of a source is made as in the first snapshots: with a better rule, all of them would seem to have changed."""
    if use.primary:
        name = primary_sources.institution(primary_sources.path_of("archive", _named(use), use.raw, use.year))
        return f"p{_plain(name or _named(use) or NO_ARCHIVE)}"
    return f"{_named(use)}|{use.year}{use.letter}|{use.title}"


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
    works_of, people = _Cited(conn, whole), People(conn)
    shelf = works_of.shelf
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
        there = opens(use, works_of.of(use)) if use else {"work_id": None, "page_num": 0}
        return {"chapter": c.key, **vars(place(c.paragraphs[q.paragraph], q.start, q.end)), **there, "words": _words(q.text), "is_block": q.is_block}

    chapters = []
    for c in whole.chapters:
        rows = {id(u): works_of.of(u) for u in _read_uses(c)}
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
    """`rows` has the work of each citation (`_Cited.of`), by the `id` of it. One that has no author is in none."""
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


# --------------------------------------------------------------------------- the sources of the dissertation and those of the library

Node = Mapping[str, Any]


def sources(conn: sqlite3.Connection, chapter: str = "", least: Optional[int] = SHARED) -> Dict[str, Any]:
    """
    The sources that the dissertation cites, or one chapter of it, against those of the works that were read: `own` are the ones that none of these cites, `both`
    what they share, and `others` what only they use, those in more works first. Of the last, only what `least` works or more cite, or all with None.

    The two sides are trees of `primary_sources.py`, and a source is the same when its key is. Each of `both` says in `inside` which funds, series, boxes and
    years the dissertation cites there, with the citations of the works that have the same one, and in `meets` the deepest of those: to go to the same archive is
    less than to read the same series. `alike` are the names that may be the same source written in another way, and `may_be`, in `others`, those of the
    dissertation. To be in `own` proves nothing by itself: it depends on what was read and on how each one writes a name, so nothing is joined by likeness.
    """
    whole, _ = read(conn)
    paths = _paths(whole)
    uses = [(c, u) for c in whole.chapters for u in _read_uses(c) if id(u) in paths]
    rows = [{"id": n, "citing_work_id": c.key} for n, (c, _) in enumerate(uses)]
    placed = {n: paths[id(u)] for n, (_, u) in enumerate(uses)}
    every = _tops(primary_sources.tree(rows, placed))
    here = [r for r in rows if not chapter or r["citing_work_id"] == chapter]
    tops = _tops(primary_sources.tree(here, placed)) if chapter else every

    drawn = maps.sources(conn)
    library = _tops(drawn["tree"])
    below = [n for n, _, depth in primary_sources.places(drawn["tree"], vague=False) if depth]
    citing = dict(conn.execute("SELECT id, citing_work_id FROM citation_events").fetchall())
    above = {inside["key"]: " › ".join(way) for node in library.values() for inside, way in _all_inside(node)}
    above.update((key, say(primary_sources.UNPLACED)) for key, node in library.items() if node["level"] in ("fundo", "série"))
    books = _tops(primary_sources.tree(*_as_books(conn))) if any(not u.primary for _, u in uses) else {}
    names = primary_sources.Names([*library.values(), *below, *books.values()])

    def who(node: Node) -> List[Dict[str, Any]]:
        by_work: Dict[int, List[int]] = defaultdict(list)
        for i in primary_sources.ids_under(node):
            by_work[citing[i]].append(i)
        return [{"id": work, "ids": ids} for work, ids in sorted(by_work.items(), key=lambda w: (-len(w[1]), w[0]))]

    same = {key: _same_source(node, library) for key, node in every.items()}
    alike: Dict[str, List[Node]] = {}
    may_be: Dict[str, List[str]] = defaultdict(list)
    for key, node in every.items():
        alike[key] = [n for n in names.like(node) if n is not same[key]] + _without_archive(node, library, below)
        for other in alike[key]:
            may_be[other["key"]].append(node["label"])

    def told(node: Node) -> Dict[str, Any]:
        return {"key": node["key"], "label": node["label"], "kind": _kind(node), "level": node["level"]}

    def own(node: Node) -> Dict[str, Any]:
        suggested = [{**told(n), "inside": above.get(n["key"], ""), "as_book": n["key"] in books and books[n["key"]] is n, "cited_by": who(n)} for n in alike[node["key"]][:MOST_ALIKE]]
        return {**told(node), "count": node["count"], "counts": dict(node["works"]), "places": [_shown(*uses[i]) for i in sorted(primary_sources.ids_under(node))], "alike": suggested}

    def shared(node: Node, theirs: Node) -> Dict[str, Any]:
        order = {i: n for n, i in enumerate(sorted(primary_sources.ids_under(node)))}
        inside = [
            {"label": mine["label"], "level": mine["level"], "depth": depth, "at": sorted(order[i] for i in primary_sources.ids_under(mine)), "cited_by": who(there) if there else []}
            for mine, there, depth in _together(node, theirs)
        ]
        # The way down to the deepest one that somebody else cites, and among those the one in more works.
        ways, way = [], []
        for step in inside:
            way[step["depth"] - 1:] = [step]
            ways.append(list(way))
        met = [w for w in ways if w[-1]["cited_by"]]
        best = max(met, key=lambda w: (len(w), len(w[-1]["cited_by"])), default=[])
        return {
            **own(node), "tree": theirs["key"], "cited_by": who(theirs), "inside": inside,
            "meets": {"labels": [step["label"] for step in best], "level": best[-1]["level"] if best else theirs["level"], "works": len(best[-1]["cited_by"]) if best else len(theirs["works"])},
        }

    def most_used(nodes: Iterable[Node]) -> List[Node]:
        return sorted(nodes, key=lambda n: (-len(n["works"]), -n["count"], n["label"]))

    cited_keys = {n["key"] for n in same.values() if n}
    others = most_used(n for key, n in library.items() if key not in cited_keys)
    mine = sorted(tops.values(), key=lambda n: (-n["count"], n["label"]))
    named = {i for n in tops.values() for i in primary_sources.ids_under(n)}
    return {
        "chapters": of_chapters(whole), "works": drawn["works"], "read": maps.read(conn), "citations": len(here), "nameless": [_shown(*uses[r["id"]]) for r in here if r["id"] not in named],
        "own": [own(n) for n in mine if not same[n["key"]]],
        "both": sorted((shared(n, theirs) for n in mine if (theirs := same[n["key"]])), key=lambda r: -len(r["cited_by"])),
        "others": [{**told(n), "count": n["count"], "cited_by": who(n), "may_be": may_be[n["key"]]} for n in others if least is None or len(n["works"]) >= least],
        "total": len(others),
    }


def _tops(tree: Sequence[Node]) -> Dict[str, Node]:
    """The archives, newspapers and bodies that have a name."""
    return {n["key"]: n for n, _, depth in primary_sources.places(tree, vague=False) if not depth}


def _kind(node: Node) -> str:
    return say(KIND_OF[primary_sources.kind_key(node)])


KIND_OF = {primary_sources._same(k): k for k in (*primary_sources.KINDS.values(), primary_sources.OFFICIAL)}
PAPERS = {primary_sources._same(primary_sources.KINDS[k]) for k in ("archive", "newspaper")}


def _all_inside(node: Node, *way: str) -> Iterable[Tuple[Node, Tuple[str, ...]]]:
    """Each with the labels it is under."""
    way = (*way, node["label"])
    for child in node["children"]:
        yield child, way
        yield from _all_inside(child, *way)


def _same_source(node: Node, library: Mapping[str, Node]) -> Optional[Node]:
    """By its key or, when none has it, by its name: a newspaper whose date was not read is among the archives, and it is the same newspaper."""
    if node["key"] in library or primary_sources.kind_key(node) not in PAPERS:
        return library.get(node["key"])
    name = primary_sources.name_key(node)
    return max((n for n in library.values() if primary_sources.name_key(n) == name and primary_sources.kind_key(n) in PAPERS), key=lambda n: len(n["works"]), default=None)


def _together(mine: Node, theirs: Optional[Node], depth: int = 1) -> Iterable[Tuple[Node, Optional[Node], int]]:
    """What is inside a source of the dissertation, each with the same one of the library."""
    there = {primary_sources.name_key(n): n for n in theirs["children"]} if theirs else {}
    for child in mine["children"]:
        if not child["vague"]:
            same = there.get(primary_sources.name_key(child))
            again = depth > 1 and primary_sources.name_key(child) == primary_sources.name_key(mine)  # `IG1` is both a series and its box
            if not again:
                yield child, same, depth
            yield from _together(child, same, depth + (not again))


def _without_archive(node: Node, library: Mapping[str, Node], below: Sequence[Node]) -> List[Node]:
    """`Série Justiça` with no archive, in a book, may be that of the archive where the dissertation read it; and the other way."""
    if node["level"] == "série":
        return [n for n in below if n["level"] == "série" and primary_sources.name_key(n) == primary_sources.name_key(node)]
    series = {primary_sources.name_key(n) for n, _ in _all_inside(node) if n["level"] == "série"}
    return [n for n in library.values() if n["level"] == "série" and primary_sources.name_key(n) in series]


def _as_books(conn: sqlite3.Connection) -> Tuple[List[Dict[str, Any]], Dict[int, primary_sources.Path]]:
    """The documents of the State that the works cite as books are cited, and so are in no tree of sources."""
    rows = [
        r for r in conn.execute(f"SELECT ce.id, ce.citing_work_id, ce.cited_author_name, ce.cited_title, ce.cited_year, {maps.RAW} FROM citation_events ce WHERE ce.cited_kind = 'work'")
        if primary_sources.STATE_RE.search(r["raw"])
    ]
    return [dict(r) for r in rows], {r["id"]: primary_sources.of_official(f"{r['raw']} | {r['cited_title']}", r["cited_year"] or 0) for r in rows}


# --------------------------------------------------------------------------- coded and not used


Spot = Tuple[int, int, int, int]  # chapter, paragraph, start, end


def _passages(conn: sqlite3.Connection, highlights: Iterable[int]) -> List[sqlite3.Row]:
    """What `Used.of` has to know of some highlights."""
    return conn.execute(
        """SELECT h.id, COALESCE(h.text, '') AS text, COALESCE(h.page_label, '') AS page_label, COALESCE(p.printed_page, '') AS printed_page, d.work_id
           FROM highlights h JOIN documents d ON d.id = h.document_id LEFT JOIN pages p ON p.document_id = d.id AND p.page_num = h.page_num
           WHERE h.id IN (SELECT value FROM json_each(?)) ORDER BY h.page_num, h.id""", (json.dumps([*highlights]),)
    ).fetchall()


def using_code(conn: sqlite3.Connection, whole: Whole, path: str) -> List[Spot]:
    """Where the chapters cite the page of a highlight with this code, or with one under it, or quote it."""
    chapters = Used(conn, whole)
    return [at for r in _passages(conn, coded._marks(conn, listed([path]), None, False)) for at in chapters.of(r["work_id"], (r["printed_page"], r["page_label"]), r["text"])]


def using_evidence(conn: sqlite3.Connection, whole: Whole, evidence: Iterable[Mapping[str, Any]]) -> List[Spot]:
    """The same of the passages of a hypothesis, which have a copy of what they say."""
    chapters = Used(conn, whole)
    return [at for e in evidence for at in chapters.of(e.get("work_id") or 0, (str(e.get("printed_page") or ""),), e.get("quote") or "")]


class Used:
    """Where the chapters use what is in the works: by citing its page, or by quoting it."""

    def __init__(self, conn: sqlite3.Connection, whole: Whole, chapter: str = ""):
        shelf = _Shelf(conn)
        self._pages: Dict[int, Dict[str, List[Spot]]] = defaultdict(lambda: defaultdict(list))
        self._said: Dict[int, List[Tuple[str, Spot]]] = defaultdict(list)
        self.cited: Counter = Counter()  # how many times each work is
        for n, c in enumerate(whole.chapters):
            if chapter and c.key != chapter:
                continue
            for use in _read_uses(c):
                if not use.primary and (known := shelf.of_use(use)) and known.work_id:
                    self.cited[known.work_id] += 1
                    for page in pages_of(use.page):
                        self._pages[known.work_id][page].append((n, use.paragraph, *span(c.paragraphs[use.paragraph], use)))
            for q in c.quotations:
                if q.use and not q.use.primary and (known := shelf.of_use(q.use.via or q.use)) and known.work_id:
                    self._said[known.work_id].append((_plain(q.text), (n, q.paragraph, q.start, q.end)))

    def of(self, work_id: int, pages: Iterable[str], text: str) -> List[Spot]:
        """Of a passage of a work, by the numbers that its page may have and by what it says."""
        text = _plain(text)
        quoted = [at for said, at in self._said.get(work_id, ()) if len(said) > 20 and (said in text or text in said)] if len(text) > 20 else []
        return [*quoted, *(at for page in {*pages} - {""} for at in self._pages.get(work_id, {}).get(page, ()))]


def unused_codes(conn: sqlite3.Connection, code: Sequence[str], every: bool = False, chapter: str = "") -> Dict[str, Any]:
    """
    The highlights with these codes, by work, and which of them a chapter already used: it cites the page the highlight is on, or quotes it.
    `cited` is whether it cites the work at all.
    """
    codes = listed(code)
    marks = coded._marks(conn, codes, None, every) if codes else {}
    whole, _ = read(conn)
    chapters = Used(conn, whole, chapter)
    by_work: Dict[int, Dict[str, List[int]]] = defaultdict(lambda: {"used": [], "left": []})
    for r in _passages(conn, marks):
        by_work[r["work_id"]]["used" if chapters.of(r["work_id"], (r["printed_page"], r["page_label"]), r["text"]) else "left"].append(r["id"])
    works = [{**w, **by_work[w["id"]], "cited": chapters.cited[w["id"]]} for w in maps._works(conn, by_work)]
    works.sort(key=lambda w: (not w["left"], w["cited"] > 0, -len(w["left"]), w["title"]))
    return {"total": len(marks), "used": sum(len(w["used"]) for w in works), "works": works}
