"""Where a paragraph of the dissertation is now, after Word changed the text while nobody was looking: for what is tied to one, as the goals of the revision
(`goals.py`) and the passages of a through line (`through_lines.py`).

The number of a paragraph is worth nothing the next day. What is kept of one is its beginning (`OPENING` words), as it is written, to show, and without accents,
capitals nor punctuation, to look for it. `find` looks, in all the chapters, as a file may have another name and a paragraph another chapter:

  1. for the same beginning as when the user tied it
  2. for the same as when it was last seen, if it was already another (`now`)
  3. for a paragraph that grew or was cut after its first words
  4. for one that has much of it (`LIKE`), if no other has nearly as much

What came by 2 or 4 is `like`: the user is told that it was rewritten, and says whether it is the same. Until then the beginning they chose is still the
first that is looked for, so one mistake does not lead to others. `follow` notes where each one is now: months of small changes are followed one by one,
when the text of today has little of that of the first day.

With a file that cannot be read now nothing is noted, and nothing is said to have changed: the paragraph may be in it. Nothing here deletes a row.

A table of what may be tied has the columns `chapter`, `chapter_name` and `paragraph_json` (`Kept`, or empty for what is of a whole chapter).
"""

import json
import re
import sqlite3
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from difflib import SequenceMatcher
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from app.services import snapshots
from app.services.dissertation import Whole, choices, files, read
from app.services.docx import Paragraph
from app.services.names import strip_accents

OPENING = 60  # words kept of a paragraph
SURE = 12  # words in common from the first one, for a paragraph that grew or was cut to be the same
PIECE = 3  # words in a row that are not in common by chance
LIKE = 0.4  # of the beginning kept, how much a paragraph must have to be taken for it
FEWEST = 6  # words in common, for the same
APART = 0.15  # how much more than any other
HEADING_LIKE = 0.6  # of the words of two headings
MAYBE, MOST_MAYBE = 0.15, 3  # from what part, and how many, paragraphs are offered when none is taken
MOST_LISTED = 200
WORD_RE = re.compile(r"[^\W_]+")

Row = Dict[str, Any]
Kept = Dict[str, Any]  # opening, excerpt and section of a paragraph, whether it is a `heading`, and the same of when it was last seen in `now`, if it is another


# --------------------------------------------------------------------------- the paragraphs


@dataclass
class Part:
    """A paragraph of the text, or a heading. The notes are not here: what is in one is tied to the paragraph that calls it."""

    chapter: str
    name: str  # of the chapter
    at: int  # among those of the file
    paragraph: Paragraph
    words: List[str]

    @property
    def heading(self) -> bool:
        return self.paragraph.kind == "heading"

    @property
    def section(self) -> str:
        return self.paragraph.section


def _words(text: str) -> List[str]:
    """Without accents, capitals and punctuation, nor the number in front of a heading, which changes when another comes before it."""
    words = WORD_RE.findall(strip_accents(text).lower())
    first = next((i for i, w in enumerate(words) if not w.isdigit()), 0)
    return words[first:]


def _excerpt(text: str) -> str:
    """The beginning of a paragraph, as it is written."""
    text = re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip()
    ends = [m.end() for m in WORD_RE.finditer(text)]
    return text if len(ends) <= OPENING else f"{text[:ends[OPENING - 1]]}…"


_known: Optional[Tuple[Whole, List[Part]]] = None


def parts_of(whole: Whole) -> List[Part]:
    global _known
    if not _known or _known[0] is not whole:
        _known = whole, [Part(c.key, c.name, i, c.paragraphs[i], words) for c in whole.chapters for i in c.text if (words := _words(c.paragraphs[i].text))]
    return _known[1]


def keep(part: Part) -> Kept:
    return {"opening": " ".join(part.words[:OPENING]), "excerpt": _excerpt(part.paragraph.text), "section": part.section, "heading": part.heading}


def shown(part: Part) -> Row:
    return {"chapter": part.chapter, "at": part.at, "section": part.section, "heading": part.heading, "excerpt": _excerpt(part.paragraph.text)}


# --------------------------------------------------------------------------- finding one again


def _same(part: Part, opening: Sequence[str]) -> bool:
    return part.words[:OPENING] == opening


def _begins(part: Part, opening: Sequence[str]) -> bool:
    """It is the same up to where one of the two ends."""
    both = min(len(part.words), len(opening))
    return both >= SURE and part.words[:both] == opening[:both]


def _likeness(part: Part, opening: Sequence[str], least: float) -> float:
    """How much of the beginning kept is in the paragraph, in any part of it, as it may have been joined to another. Zero if it is less than `least`."""
    there = set(part.words)
    if sum(w in there for w in opening) < least * len(opening):  # what follows is slow, and nearly all stop here
        return 0
    pieces = [m.size for m in SequenceMatcher(None, opening, part.words, autojunk=False).get_matching_blocks() if m.size >= PIECE]
    found = sum(pieces)
    return found / len(opening) if found >= FEWEST and found >= least * len(opening) else 0


def _nearest(parts: Sequence[Part], kept: Kept, chapter: str) -> Part:
    """Of many with the same words, the one where it was: in the same chapter and section, or else the first."""
    return max(parts, key=lambda p: (p.heading == kept["heading"], p.chapter == chapter, p.section == kept["section"]))


def _openings(kept: Kept) -> List[Tuple[Kept, List[str]]]:
    return [(k, k["opening"].split()) for k in (kept, kept.get("now")) if k]


def find(parts: Sequence[Part], kept: Kept, chapter: str) -> Tuple[Optional[Part], str]:
    """The paragraph, and how it was found: `here`, or `like` when its beginning is another. `chapter` is the key that its chapter has now."""
    was = _openings(kept)
    for alike in (_same, _begins):
        for n, (k, opening) in enumerate(was):
            if found := [p for p in parts if alike(p, opening) and (alike is _same or not p.heading and not k["heading"])]:
                return _nearest(found, k, chapter), "like" if n else "here"
    if kept["heading"]:
        scored = [(SequenceMatcher(None, opening, p.words, autojunk=False).ratio(), p) for p in parts if p.heading and p.chapter == chapter for _, opening in was]
        scored = [s for s in scored if s[0] >= HEADING_LIKE]
    else:
        scored = [(score, p) for p in parts if not p.heading and (score := max(_likeness(p, opening, LIKE) for _, opening in was))]
    if not scored:
        return None, ""
    best = max(score for score, _ in scored)
    near = [p for score, p in scored if score > best - APART]
    if any(p.words != near[0].words for p in near):
        near = [p for p in near if (p.chapter, p.section) == (chapter, was[-1][0]["section"])]  # of two that could be, the one that is still in its place
    return (_nearest(near, was[-1][0], chapter), "like") if near and all(p.words == near[0].words for p in near) else (None, "")


def maybe(parts: Sequence[Part], kept: Kept) -> List[Row]:
    """Where it may have gone, for the user to say."""
    scored = [(max(_likeness(p, opening, MAYBE) for _, opening in _openings(kept)), p) for p in parts]
    return [shown(p) for score, p in sorted(scored, key=lambda s: -s[0])[:MOST_MAYBE] if score]

# --------------------------------------------------------------------------- what is tied


class Now:
    """The chapters as they are now, and what in them cannot be seen."""

    def __init__(self, conn: sqlite3.Connection):
        self.whole, told = read(conn)
        self.parts = parts_of(self.whole)
        self.chapters = [{"key": c.key, "name": c.name, "file": c.file} for c in self.whole.chapters]
        self.place = {c["key"]: n for n, c in enumerate(self.chapters)}
        self.names = {c["key"]: c["name"] for c in self.chapters}
        self.unread = any(f["error"] for f in told) or not files(choices(conn))
        self.off = {f["name"] for f in told if not f["on"]}

    def chapter(self, key: str, name: str) -> str:
        """The key that a chapter has now, or nothing: the file may have another name."""
        return snapshots._pair([{"key": key, "name": name, "file": key.split("|")[0]}], self.chapters).get(key, "") if key else ""

    def why(self, key: str) -> str:
        """Why something of a chapter is not seen: a file that cannot be read, one that the user took out of the chapters, or because it changed."""
        return "unread" if self.unread else "off" if key.split("|")[0] in self.off else "lost"


def here(conn: sqlite3.Connection) -> str:
    """The folder of the dissertation, as it is written in what is kept for it."""
    return snapshots._here(conn)


def seen(row: Mapping[str, Any], now: Now) -> Tuple[str, str, Optional[Part], Optional[Kept]]:
    """The chapter of something that is tied, now, how it and the paragraph were found (`here`, `like`, `lost`, `unread`, `off`), and the paragraph."""
    chapter = now.chapter(row["chapter"], row["chapter_name"])
    kept: Optional[Kept] = json.loads(row["paragraph_json"]) if row["paragraph_json"] else None
    if not kept:
        return chapter, "here" if chapter or not row["chapter"] else now.why(row["chapter"]), None, None
    part, how = find(now.parts, kept, chapter)
    why = now.why(row["chapter"])
    if part and (how == "here" or why == "lost"):  # one that only looks like it says nothing while the chapter itself cannot be seen
        return part.chapter, how, part, kept
    return chapter, why, None, kept


def told(now: Now, part: Optional[Part], how: str, kept: Kept, offer: bool = True) -> Row:
    """What a screen shows of the paragraph. With `offer`, of one that is lost come those that it may be (`maybe`)."""
    last = kept.get("now") or kept
    return {
        **(shown(part) if part else {"chapter": "", "at": -1, "section": last["section"], "heading": last["heading"], "excerpt": last["excerpt"]}),
        "how": how, "before": kept["excerpt"], "maybe": maybe(now.parts, kept) if offer and how == "lost" else [],
    }


def follow(conn: sqlite3.Connection, table: str, row: Mapping[str, Any], now: Now) -> None:
    """Notes where something is now, which is what it will be looked for by the next time. Done twice, the second changes nothing."""
    if now.unread:
        return
    chapter, how, part, kept = seen(row, now)
    text = row["paragraph_json"]
    if part and kept:
        last = keep(part)
        kept = {k: v for k, v in kept.items() if k != "now"}
        if how == "here":  # the beginning is the same, but the section may have another name, or be another
            kept["section"] = last["section"]
        text = written(kept if how == "here" else {**kept, "now": last})
    change = {"chapter": chapter or row["chapter"], "chapter_name": now.names.get(chapter) or row["chapter_name"], "paragraph_json": text}
    if any(row[k] != v for k, v in change.items()):  # not over what the user may have said in another window meanwhile
        conn.execute(
            f"UPDATE {table} SET {', '.join(f'{k} = ?' for k in change)} WHERE id = ? AND chapter = ? AND paragraph_json = ?",
            [*change.values(), row["id"], row["chapter"], row["paragraph_json"]],
        )


def tied(part: Part) -> Row:
    """What is stored of what is tied to a paragraph."""
    return {"chapter": part.chapter, "chapter_name": part.name, "paragraph_json": written(keep(part))}


def written(kept: Kept) -> str:
    return json.dumps(kept, ensure_ascii=False)


def stamp() -> str:
    return f"{datetime.now():%Y-%m-%d %H:%M:%S}"


# --------------------------------------------------------------------------- choosing a paragraph


def paragraphs(conn: sqlite3.Connection, chapter: str = "", q: str = "") -> Row:
    """Those of a chapter, or of all, that have all these words or parts of them."""
    wanted = WORD_RE.findall(strip_accents(q).lower())
    found = [p for p in parts_of(read(conn)[0]) if not chapter or p.chapter == chapter]
    if wanted:
        found = [p for p in found if (text := strip_accents(p.paragraph.text).lower()) and all(w in text for w in wanted)]
    return {"total": len(found), "items": [shown(p) for p in found[:MOST_LISTED]]}


def place(conn: sqlite3.Connection, chapter: str, at: int = -1, text: str = "", section: str = "") -> Row:
    """The paragraph that another screen speaks of: see `located`."""
    return shown(located(Now(conn), chapter, at, text, section))


def located(now: Now, chapter: str, at: int = -1, text: str = "", section: str = "") -> Part:
    """
    The paragraph of a chapter that has this text, which may be cut (`…`), or be that of a note: then it is the one that calls it. Without a text, the
    heading of the section, or what comes first in it. `at` decides between two that have it.
    """
    found = next((c for c in now.whole.chapters if c.key == chapter), None)
    if not found:
        raise LookupError("Não encontrei mais este capítulo.")
    parts = {p.at: p for p in now.parts if p.chapter == chapter}
    if words := WORD_RE.findall(strip_accents(text).lower()):
        wanted = f" {' '.join(words)} "
        having = [i for i in found.at if wanted in f" {' '.join(WORD_RE.findall(strip_accents(found.paragraphs[i].text).lower()))} "]
        calls = {number: i for i in reversed(found.text) for _, number in found.paragraphs[i].calls}
        homes = [home for i in having if (home := calls.get(found.paragraphs[i].note, -1) if found.paragraphs[i].note else i) in parts]
        if homes:
            return parts[at if at in homes else max(homes, key=lambda i: (not section or parts[i].section == section, -i))]
        raise LookupError("O capítulo mudou no Word desde que esta tela foi aberta. Escolha o trecho de novo.")
    inside = [p for p in parts.values() if p.section == section] or [p for p in parts.values() if section == found.name]  # what comes before the first heading
    if not inside:
        raise LookupError("Não encontrei mais esta seção.")
    return next((p for p in inside if p.heading), inside[0])
