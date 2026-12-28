"""Takes what the user did over the old text of a PDF to the new one, when only the text changed and the picture of the pages is the same.

A scan whose text was done again says other letters in the same places. Where the old text was bad nothing in it is like the new one, so a passage cannot be
found again by its words, but the word that was there and the one that is there now have the same box. A place goes from one text to the other like this:
the lines that it has in the old page, the words of the new page that are under them, and the stretch of the new text that has the most of these and the
least of others (`Over.place`). The file is not opened: the boxes are those that `pages` keeps.

`Before` is what there was, taken before the new pages are saved, and `Over` the two readings of one document. There is none when the pages are not the
same: another number of them, other sizes, or words with other edges, as in another edition (`_alike`). Then everything is looked for by its words, as
always; and so is what is in a page that alone is not the same.

What is taken, each by the module that knows it, from `ingestor.store_reading`:

  citations, and the rows that the corrections keep   `corrections.reapply`, with `Carried`
  the figures the user adjusted, by their captions    `figures.carry`
  the notes that are only comments, and what was      `checking.carry` and `ai_review.carry`, by the pairs of `Carried.renamed`
  dismissed of the suggestions of the AI
  the closed works                                    `checking.after_reading`

An extracted citation is the same as one that the user dealt with when both references are in the same place of the page (`Carried.likeness`), whatever
the number of the note and the letters of each.

What finds no place is kept as it was, and `checking.lost` says it to the user. The text of the highlights is in Zotero and does not change here, but this
is the last moment in which what the old file said under them is known: `note_texts` keeps it, with whether the user had changed it by hand.
"""

import json
import re
import sqlite3
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from statistics import median
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Sequence, Set, Tuple

from app.services import corrections
from app.services.corrections import Searchable, fold
from app.services.pages import Page, Position, Word, flow, flow_of, load_pages, passage_text

Row = Dict[str, Any]
Span = Tuple[Position, Position]
Box = Tuple[float, float, float, float]

SAME_PICTURE = 0.35  # of the words of a page, how many have the same edges in both texts. In 296 pages of a very bad scan half had more than 0.68, and with the page beside them almost none more than 0.1
SAME_PAGE = 0.25  # the same of a single page, when the document is the same
ENOUGH = 8  # words: a page with less does not say whether it is the same
LOOKED_AT = 60  # pages, spread through the document
COVERED = 0.35  # of the old lines of a passage, how much must have some new word. The spaces between words have none
SAME_REFERENCE = 0.5  # of the shorter of two references, how much must be common


# --------------------------------------------------------------------------- two readings of one document


def _high(a: Sequence[float], b: Sequence[float]) -> bool:
    """Whether two boxes are in the same line."""
    return min(a[3], b[3]) - max(a[1], b[1]) > 0.5 * min(a[3] - a[1], b[3] - b[1])


def _wide(a: Sequence[float], b: Sequence[float]) -> float:
    return min(a[2], b[2]) - max(a[0], b[0])


def _box(w: Word) -> Box:
    return w.x0, w.y0, w.x1, w.y1


def _alike(old: Page, new: Page) -> Optional[float]:
    """How many of the words of a page begin and end where one of the other does; None when there are too few to say."""
    words = [w for w in old.words if w.end - w.start >= 3]
    if len(words) < ENOUGH:
        return None
    near = max(2.0, 0.35 * median(w.y1 - w.y0 for w in words))
    begins: Dict[int, List[Word]] = defaultdict(list)
    for w in new.words:
        begins[int(w.x0 // near)].append(w)
    same = 0
    for w in words:
        at = int(w.x0 // near)
        same += any(abs(v.x0 - w.x0) < near and abs(v.x1 - w.x1) < near and _high(_box(v), _box(w)) for n in (at - 1, at, at + 1) for v in begins.get(n, ()))
    return same / len(words)


def _same_sizes(old: Sequence[Page], new: Sequence[Page]) -> bool:
    return len(old) == len(new) and all(
        a.num == b.num and abs(a.width - b.width) < 0.5 and abs(a.height - b.height) < 0.5
        and (not a.matrix or not b.matrix or all(abs(x - y) < 0.5 for x, y in zip(a.matrix, b.matrix)) and all(abs(x - y) < 0.01 for x, y in zip(a.matrix[:4], b.matrix[:4])))
        for a, b in zip(old, new)
    )


class Over:
    """The pages of a document before and after its text changed. Make one with `over`."""

    def __init__(self, old: Sequence[Page], new: Sequence[Page]):
        self.old, self.new = list(old), list(new)
        self._trusted: Dict[int, bool] = {}

    def unchanged(self, num: int) -> bool:
        return self.old[num - 1].text == self.new[num - 1].text

    def _is_same(self, num: int) -> bool:
        """Whether a page has the same picture. One with too few words is as the rest of the document."""
        if num not in self._trusted:
            alike = None if self.unchanged(num) else _alike(self.old[num - 1], self.new[num - 1])
            self._trusted[num] = alike is None or alike >= SAME_PAGE
        return self._trusted[num]

    def place(self, start: Position, end: Position) -> Optional[Span]:
        """Where a passage of the old text is in the new one; None when there is nothing there, or the page is another."""
        if not (1 <= start[0] <= end[0] <= len(self.old) and start < end):
            return None
        nums = range(start[0], end[0] + 1)
        if all(map(self.unchanged, nums)):
            return start, end
        if not all(map(self._is_same, nums)):
            return None
        # Without the numbers of the notes, unless the passage is one of them.
        asked = self.old[start[0] - 1:end[0]]
        pieces = list(flow(asked, start, end, markers=False).pieces()) or list(flow(asked, start, end).pieces())
        first: Optional[Tuple[Word, int]] = None  # the word in which the passage begins, and where in the page; and the one in which it ends
        last: Optional[Tuple[Word, int]] = None
        lines: Dict[int, List[Box]] = {n: [] for n in nums}
        ends: List[Tuple[int, Box]] = []  # the first word and the last, or what the passage has of them
        for num, a, b in pieces:
            for w in self.old[num - 1].words:
                if w.end <= a or w.start >= b:
                    continue
                first, last = first or (w, max(a, w.start)), (w, min(b, w.end))
                letter = (w.x1 - w.x0) / (w.end - w.start)
                box = w.x0 + letter * max(0, a - w.start), w.y0, w.x0 + letter * (min(b, w.end) - w.start), w.y1
                _add(lines[num], box)
                ends[1:] = [(num, box)]
        if not first or not last:
            return None

        words: List[Tuple[int, Word, int]] = []  # in the order of the new text: page, word, and what it is worth
        for num in nums:
            page = self.new[num - 1]
            holes, numbers = page.holes, set(page.markers)
            for w in page.words:
                length = w.end - w.start
                under = any(_high(_box(w), line) and _wide(_box(w), line) > 0.5 * (w.x1 - w.x0) for line in lines[num])
                if under or any(n == num and _high(_box(w), piece) and _wide(_box(w), piece) > 0.5 * (piece[2] - piece[0]) for n, piece in ends):
                    words.append((num, w, 0 if (w.start, w.end) in numbers else length))
                elif page.body_start <= w.start < page.body_end and not any(x <= w.start < y for x, y in holes) and (w.start, w.end) not in numbers:
                    words.append((num, w, -length))  # what the running text goes around counts for nothing
        a, b = _best([worth for _, _, worth in words])
        if a >= b:
            return None
        run = words[a:b]
        width = sum(line[2] - line[0] for some in lines.values() for line in some)
        found = sum(max((_wide(_box(w), line) for line in lines[num] if _high(_box(w), line)), default=0) for num, w, worth in run if worth > 0)
        if found < COVERED * width:
            return None
        (num, w, _), (to, v, _) = run[0], run[-1]
        begin = w.start + (_edge(self.old[start[0] - 1].text, *first, self.new[num - 1].text, w) if num == pieces[0][0] else 0)
        finish = v.start + (_edge(self.old[end[0] - 1].text, *last, self.new[to - 1].text, v, at_end=True) if to == pieces[-1][0] else v.end - v.start)
        return ((num, begin), (to, finish)) if (num, begin) < (to, finish) else None

    def point(self, at: Position) -> Position:
        """Where the word of a single place begins now; the same place when there is nothing there."""
        num, offset = at
        if not 1 <= num <= len(self.old):
            return at
        if self.unchanged(num):
            return self.word(at)
        w = next((w for w in self.old[num - 1].words if w.end > offset), None)
        under = [v for v in self.new[num - 1].words if w and _high(_box(v), _box(w)) and _wide(_box(v), _box(w)) > 0]
        return (num, max(under, key=lambda v: _wide(_box(v), _box(w))).start) if w and under else (num, min(offset, len(self.new[num - 1].text)))

    def word(self, at: Position) -> Position:
        """Where the word of a place of the new text begins."""
        return at[0], next((w.start for w in self.new[at[0] - 1].words if w.end > at[1]), at[1])


def _add(lines: List[Box], box: Box) -> None:
    """Adds a word to the lines of a passage, joining it to the one before when it goes on in the same line."""
    if lines and _high(lines[-1], box) and -2 <= box[0] - lines[-1][2] < 3 * (box[3] - box[1]):
        x0, y0, x1, y1 = lines[-1]
        lines[-1] = x0, min(y0, box[1]), max(x1, box[2]), max(y1, box[3])
    else:
        lines.append(box)


def _best(worth: Sequence[int]) -> Tuple[int, int]:
    """The stretch with the greatest sum, without what is worth nothing at its ends."""
    best, found, total, begin = 0, (0, 0), 0, 0
    for n, value in enumerate(worth):
        if total <= 0:
            total, begin = 0, n
        total += value
        if total > best:
            best, found = total, (begin, n + 1)
    return found


def _edge(old: str, word: Word, at: int, new: str, now: Word, at_end: bool = False) -> int:
    """How far into the new word a passage begins or ends, which in the old one was at `at`: whole words, but for the signs and the words that were left out."""
    before, after = old[word.start:word.end], new[now.start:now.end]
    whole = len(after) if at_end else 0
    left_out = old[at:word.end] if at_end else old[word.start:at]
    if not left_out or min(word.x1, now.x1) <= max(word.x0, now.x0) or not _high(_box(word), _box(now)):
        return whole
    if before == after:
        return at - word.start
    if not any(c.isalnum() for c in left_out):
        # As many of its signs as the passage had: the full stop of “home.^”, and nothing of the comma of “home,”.
        if at_end:
            signs = min(_signs(old[word.start:at][::-1]), _signs(after[::-1]))
            return len(after) - _signs(after[::-1]) + signs if signs < len(after) else whole
        return _signs(after) - min(_signs(old[at:word.end]), _signs(after)) if _signs(after) < len(after) else whole
    # Inside a word: where the new one has a sign between two words, if it is about there, as in “rights—can”, or in “home.12”, whose full stop is of the passage.
    x = word.x0 + (word.x1 - word.x0) * (at - word.start) / (word.end - word.start)
    guess = (x - now.x0) * len(after) / max(now.x1 - now.x0, 0.1)
    with_sign = not old[at - 1 if at_end else at].isalnum()
    breaks = [m.end() if at_end == with_sign else m.start() for m in re.finditer(r"(?<=\w)[^\w]+(?=\w)", after)]
    near = min(breaks, key=lambda b: abs(b - guess), default=None)
    return near if near is not None and abs(near - guess) <= 2 else whole


def _signs(text: str) -> int:
    """How many signs a word begins with."""
    return next((n for n, c in enumerate(text) if c.isalnum()), len(text))


def over(old: Sequence[Page], new: Sequence[Page]) -> Optional[Over]:
    """What takes places from one reading to the other; None when the text is the same, or the pages are not."""
    if not old or not new or old[0].is_flow or new[0].is_flow or not _same_sizes(old, new):
        return None
    changed = [(a, b) for a, b in zip(old, new) if a.text != b.text]
    some = changed[::max(1, len(changed) // LOOKED_AT)]
    alike = [share for a, b in some if (share := _alike(a, b)) is not None]
    return Over(old, new) if alike and median(alike) >= SAME_PICTURE else None


# --------------------------------------------------------------------------- what there was


def _notes(conn: sqlite3.Connection, work_id: int) -> Dict[int, List[Row]]:
    found: Dict[int, List[Row]] = defaultdict(list)
    for r in conn.execute("SELECT n.* FROM notes n JOIN documents d ON d.id = n.document_id WHERE d.work_id = ? ORDER BY n.id", (work_id,)):
        found[r["document_id"]].append(dict(r))
    return found


class Before:
    """The pages and the notes of a work, taken before a new reading replaces them."""

    def __init__(self, conn: sqlite3.Connection, work_id: int, document_id: int, pages: Sequence[Page]):
        self.document_id, self.new = document_id, pages
        self.notes = _notes(conn, work_id)
        self.note_of = {r["id"]: r["note_id"] for r in conn.execute("SELECT id, note_id FROM citation_events WHERE citing_work_id = ? AND note_id IS NOT NULL", (work_id,))}
        # The references that gave two citations, a source and the work it is quoted in. When there was only one, it was of whatever comes first.
        self.quoted = {corrections._key(o, r)[0] for r in conn.execute("SELECT origins_json, via_source_id FROM citation_events WHERE citing_work_id = ? AND via_source_id IS NOT NULL", (work_id,)) for o in json.loads(r["origins_json"])}
        self._old = {document_id: load_pages(conn, document_id)}
        self._over: Dict[int, Optional[Over]] = {}

    def pages(self, conn: sqlite3.Connection, document_id: int) -> List[Page]:
        """Those of another file of the work are still there: its citations may come from it, and now be read from this one."""
        if document_id not in self._old:
            self._old[document_id] = load_pages(conn, document_id)
        return self._old[document_id]

    def over(self, conn: sqlite3.Connection, document_id: Optional[int]) -> Optional[Over]:
        if not document_id:
            return None
        if document_id not in self._over:
            self._over[document_id] = over(self.pages(conn, document_id), self.new)
        return self._over[document_id]


# --------------------------------------------------------------------------- references and notes


def note_said(note: Row) -> str:
    """A note as `citation_events.note_text` has it."""
    return f"[{note['number']}] {note['text']}"[:4000]


def _parts(note: Row) -> List[Span]:
    first = (note["start_page"], note["start_pos"]), (note["end_page"], note["end_pos"])
    return [first, *(((page, a), (page, b)) for page, a, b in json.loads(note["more_json"] or "[]"))]


def _reference(pages: Sequence[Page], origin: Row, note: Optional[Row]) -> Optional[Span]:
    """Where in the text is the reference that an extracted citation comes from."""
    if not origin["raw"]:
        return None
    if note:
        return Searchable(text=flow_of(pages, _parts(note))).find(origin["raw"], least=3) if note["start_page"] else None
    page = origin["page"]
    return Searchable(pages[max(0, page - 2):page + 1]).find(origin["raw"], (page, origin["pos"]), least=6) if page else None


def _length(pages: Sequence[Page], start: Position, end: Position) -> int:
    if start >= end:
        return 0
    if start[0] == end[0]:
        return end[1] - start[1]
    return len(pages[start[0] - 1].text) - start[1] + sum(len(pages[n - 1].text) for n in range(start[0] + 1, end[0])) + end[1]


def common(pages: Sequence[Page], a: Span, b: Span) -> Tuple[float, float]:
    """How much two passages have in common: of the shorter, and of both together."""
    both = _length(pages, max(a[0], b[0]), min(a[1], b[1]))
    lengths = _length(pages, *a), _length(pages, *b)
    return both / max(min(lengths), 1), both / max(sum(lengths) - both, 1)


class Claim(NamedTuple):
    """A citation that the user dealt with, by one of its origins: what it is now."""

    origin: Row
    row: Row
    reference: Optional[Span] = None  # in the new text
    note: Optional[Row] = None  # of the new reading
    seen: bool = True  # whether the old text has what the origin says


class Carried:
    """The citations and the notes of a document, from its old reading to the one that was just saved."""

    def __init__(self, conn: sqlite3.Connection, work_id: int, before: Before, document_id: int, where: Over):
        self.where, self.pages, self.document_id = where, where.new, before.document_id
        self._before = before.notes.get(document_id, [])
        self._now = _notes(conn, work_id).get(before.document_id, [])
        self._by_id = {n["id"]: n for n in self._now}
        self._on_page: Dict[int, List[Tuple[Span, Row]]] = defaultdict(list)
        for n in self._now:
            for span in _parts(n) if n["start_page"] else ():
                for num in range(span[0][0], span[1][0] + 1):
                    self._on_page[num].append((span, n))
        self._finder = corrections._Finder(conn, where.old, document_id)
        self._note_of_row = before.note_of
        # The notes with a single citation: it needs no letters to be known.
        self._single = {r[0] for r in conn.execute("SELECT note_id FROM citation_events WHERE citing_work_id = ? AND review = '' AND note_id IS NOT NULL GROUP BY note_id HAVING COUNT(*) = 1", (work_id,))}
        self._pairs: Dict[int, Optional[Row]] = {}
        self._fresh: Dict[int, Optional[Span]] = {}

    # ----- notes

    def _note_over(self, span: Span) -> Optional[Row]:
        """The note that is now in a place of the page. Where the numbers were not seen, the old one may have been many: then it is the one that begins where it did."""
        near = [(s, n) for num in range(span[0][0], span[1][0] + 1) for s, n in self._on_page[num] if common(self.pages, s, span)[0] >= 0.5]
        return min(near, key=lambda x: (abs(x[0][0][0] - span[0][0]), abs(x[0][0][1] - span[0][1])))[1] if near else None

    def note(self, old: Row) -> Optional[Row]:
        """What a note of the old reading is in the new one."""
        if old["id"] not in self._pairs:
            place = self.where.place(*_parts(old)[0]) if old["start_page"] else None
            found = self._note_over(place) if place else None
            if not found and not place:
                alike = [n for n in self._now if n["number"] == old["number"] and fold(n["text"])[:40] == fold(old["text"])[:40]]
                found = min(alike, key=lambda n: abs(n["start_page"] - old["start_page"]), default=None)
            self._pairs[old["id"]] = found
        return self._pairs[old["id"]]

    def renamed(self) -> Iterable[Tuple[Row, Row]]:
        """The notes of before, each with what it is now, for what goes by the number and the first words of a note."""
        return ((n, now) for n in self._before if (now := self.note(n)))

    def _notes_of(self, row: Row) -> List[Tuple[str, Optional[Row]]]:
        """The notes of a citation, as it has them written, each with the one it was. Two that were joined have the notes of both."""
        found, known = [], row["note_id"] or self._note_of_row.get(row["id"])
        for part in re.split(r"\n(?=\[)", row["note_text"]) if row["note_text"] else ():
            number, _, text = part.partition("] ")
            same = [n for n in self._before if n["number"] == number.lstrip("[")]
            exact = [n for n in same if note_said(n) == part] or [n for n in same if n["text"][:40] == text[:40]]
            its_own = next((n for n in exact or same if n["id"] == known), None)
            found.append((part, its_own or min(exact, key=lambda n: abs((n["marker_page"] or n["start_page"]) - row["page_num"]), default=None)))
        return found

    def _note_of(self, origin: Row, row: Row) -> Optional[Row]:
        """The note, of the old reading, that an origin names."""
        same = [n for n in self._before if n["number"] == origin["note"]] if origin["note"] else []
        at = origin["page"], origin["pos"]
        exact = [n for n in same if at in ((n["marker_page"], n["marker_start"]), (n["start_page"], n["start_pos"]))]
        written = [n for _, n in self._notes_of(row) if n and n["number"] == origin["note"]]
        near = [n for n in same if min(abs(n["marker_page"] - at[0]), abs(n["start_page"] - at[0])) <= 1 and _reference(self.where.old, origin, n)]
        return next(iter([*exact, *written, *near]), None)

    # ----- citations

    def row(self, row: Row) -> Row:
        """A citation with its passage and its notes as they are in the new text. What has no place there stays as it was, to be looked for by its words."""
        old, now = self._finder.placed(row, row["document_id"]), dict(row)
        place = self.where.place((old["start_page"], old["start_pos"]), (old["end_page"], old["end_pos"])) if old["start_page"] else None
        if place and passage_text(self.pages, *place):
            now.update(corrections.columns_of(self.pages[place[0][0] - 1:place[1][0]], self.document_id, *place))
        elif not row["start_page"] and 1 <= row["page_num"] <= len(self.pages):  # the note is all there is to show
            before, after = self.where.old[row["page_num"] - 1].printed, self.pages[row["page_num"] - 1].printed
            now.update(document_id=self.document_id, printed_page=after if row["printed_page"] == before and after else row["printed_page"])
        notes = [(part, note and self.note(note)) for part, note in self._notes_of(row)]
        now["note_text"] = "\n".join(note_said(n) if n else part for part, n in notes)
        now["note_id"] = next((n["id"] for _, n in notes if n), None)
        return now

    def claim(self, origin: Row, row: Row, now: Row) -> Claim:
        note, point = self._note_of(origin, row), self.where.point((origin["page"], origin["pos"]))
        there = _reference(self.where.old, origin, note) if note or not origin["note"] else None
        reference = self.where.place(*there) if there else None
        # The note where the reference is now, as the old one may have had many in it.
        return Claim({**origin, "page": point[0], "pos": point[1]}, now, reference, reference and self._note_over(reference) or note and self.note(note), bool(there or not origin["raw"]))

    def likeness(self, claim: Claim, new: Row, event: Row) -> Tuple[int, float]:
        """How surely an extracted citation is the one of a claim, as `corrections.how_alike`, with 4 when both references are in the same place; and how much of them is."""
        if event["id"] not in self._fresh:
            self._fresh[event["id"]] = _reference(self.pages, new, self._by_id.get(event["note_id"]))
        reference, origin, now = self._fresh[event["id"]], claim.origin, claim.row
        if claim.reference and reference:
            shorter, both = common(self.pages, claim.reference, reference) if claim.reference[0] < reference[1] and reference[0] < claim.reference[1] else (0, 0)
            return (4, both) if shorter >= SAME_REFERENCE else (0, 0)
        in_note = bool(claim.note) and claim.note["id"] == event["note_id"]
        if not origin["raw"]:  # one that the user made of a passage: the number of its note may not have been seen in the old text
            surname = fold((now["cited_author_name"].split() or [""])[-1])
            here = bool(now["start_page"]) and (now["start_page"], now["start_pos"]) <= (new["page"], new["pos"]) <= (now["end_page"], now["end_pos"] + 3)
            return int(len(surname) > 2 and surname in fold(new["raw"]) and (in_note or here)), 0
        if claim.note:
            return (corrections.how_alike({**origin, "note": new["note"]}, new, now) or int(not claim.seen and event["note_id"] in self._single) if in_note else 0), 0
        if not claim.seen and not new["note"] and (origin["page"], origin["pos"]) == self.where.word((new["page"], new["pos"])):
            return 3, SequenceMatcher(None, origin["raw"], new["raw"]).ratio()  # in the text, `raw` is not always written as it is kept: `Prado, Lima, 1990`
        return (corrections.how_alike(origin, new, now) if abs(origin["page"] - new["page"]) <= 1 else 0), 0

    def origin(self, claim: Claim) -> Row:
        """The origin of a citation that the program does not find any more, as it would be in the new text."""
        origin, note = claim.origin, claim.note
        page, pos = origin["page"], origin["pos"]
        if note:
            page, pos = (note["marker_page"], note["marker_start"]) if note["marker_page"] else (note["start_page"], note["start_pos"])
        raw = passage_text(self.pages, *claim.reference)[:200] if claim.reference and origin["raw"] else ""
        return {"page": page, "pos": pos, "note": note["number"] if note else origin["note"], "raw": raw or origin["raw"]}


def carried(conn: sqlite3.Connection, work_id: int, before: Optional[Before], document_id: Optional[int]) -> Optional[Carried]:
    """What takes the citations read in a file to its new reading, or None when they are to be found by their words."""
    where = before.over(conn, document_id) if before else None
    return Carried(conn, work_id, before, document_id, where) if where else None


def take(conn: sqlite3.Connection, work_id: int, before: Before) -> None:
    """What is not a citation: the figures, the notes that are only comments and what was dismissed of the suggestions of the AI."""
    from app.services import ai_review, checking, figures  # which import this module, through `documents`

    for document_id in {before.document_id, *before.notes}:
        if same := carried(conn, work_id, before, document_id):
            pairs = list(same.renamed())
            checking.carry(conn, work_id, pairs)
            ai_review.carry(conn, work_id, pairs)
    if where := before.over(conn, before.document_id):
        figures.carry(conn, before.document_id, where.old, where.new, where.place)


# --------------------------------------------------------------------------- what the old file said under the highlights


def _letters(text: str) -> Counter:
    """In any order: Zotero sometimes mixes up the letters of two words that touch each other."""
    return Counter(fold(text))


def note_texts(conn: sqlite3.Connection, before: Before) -> None:
    """
    Keeps, of each highlight whose text in Zotero is not that of the new file, what the old one said there. When the highlight already said something else,
    it was the user who changed it: Phase 39, which offers to bring those texts up to date, is not to touch it by itself. A highlight that stayed with the
    text of an older file is still known by what was noted then.
    """
    from app.services import highlights  # which imports this module, through `documents`

    old, new = before.pages(conn, before.document_id), before.new
    changed: Set[int] = {a.num for a, b in zip(old, new) if a.text != b.text} | set(range(len(new) + 1, len(old) + 1))
    if not changed or old[0].is_flow or new[0].is_flow:
        return

    def under(mark: sqlite3.Row, pages: Sequence[Page]) -> str:
        some = pages[mark["page_num"] - 1:mark["page_num"] + 1]
        places = [(p.num, at) for p in some if (at := highlights.place_on(mark, p, None)) and "start" in at]
        return passage_text(some, (places[0][0], places[0][1]["start"]), (places[-1][0], places[-1][1]["end"])) if places else ""

    known = {r["zotero_key"]: r["said"] for r in conn.execute("SELECT zotero_key, said FROM highlight_texts")}
    for m in conn.execute(
        "SELECT * FROM highlights WHERE document_id = ? AND kind IN ('highlight', 'underline') AND embedded = 0 AND page_num > 0", (before.document_id,)
    ).fetchall():
        if not {m["page_num"], m["page_num"] + 1} & changed:
            continue
        key, said = m["zotero_key"], _letters(m["text"])
        if said == _letters(under(m, new)):
            conn.execute("DELETE FROM highlight_texts WHERE zotero_key = ?", (key,))
        elif known.get(key) != m["text"]:
            there = under(m, old)
            conn.execute("INSERT OR REPLACE INTO highlight_texts (zotero_key, said, file_text, edited) VALUES (?, ?, ?, ?)", (key, m["text"], there, int(said != _letters(there))))
