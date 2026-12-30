"""The user's corrections of a note itself: one that was cut in two, or has another one inside it, or whose number or text was read wrong.

A wish is one of three, and gives the same whenever it is asked over the same notes:

  join   `before` or `after`: the note and its neighbour are one, which is the first of the two and keeps what calls it
  span   the note is what the user marked on the page, or what is between its ends when one of them was dragged. The notes that begin there are
         one now, and one that only had it inside is cut. In the tablet its number may be typed too, and then it is that one
  typed  its number and its text, as the user wrote them

`corrections.py` makes the change, records it and undoes it, and takes the citations along: this only says what the rows of `notes` become (`Renoted`) and
to which of them each citation goes (`follow`). A citation that nobody reviewed goes on so, as the user looked at the note and not at the work: that is why
the correction is asked again after each reading (`again`), over the notes that were just read, and not kept as it was. If the program reads the note
right by then, there is nothing to change. Where the notes it is about are not found, the edit waits for another reading.
"""

import json
import re
import sqlite3
from typing import TYPE_CHECKING, Any, Dict, List, NamedTuple, Optional, Sequence, Tuple

from app.services.pages import Page, Position, flow_of

if TYPE_CHECKING:
    from app.services import carry  # which imports `corrections`, and that this module

Row = Dict[str, Any]
Span = Tuple[Position, Position]
MAX_NOTE = 20000  # characters; the longest that was read has 4300
NUMBER_RE = re.compile(r"[\s(\[]*(\d{1,4})(?!\d)(\s*[.):\]\-–—])?[\s.):\]]*")


class Renoted(NamedTuple):
    """The notes that change, as they were and as they are. One of `after` without an id is new, and one that is not there any more was joined to `chosen`."""

    before: List[Row]
    after: List[Row]
    chosen: int = 0  # which of `after` is the note the user spoke of
    note: Optional[int] = None  # the one of `before` that the citation had, by its id


def said(note: Row) -> str:
    """A note as `citation_events.note_text` has it."""
    return f"[{note['number']}] {note['text']}"[:4000]


def parts_of(note: Row) -> List[Span]:
    first = (note["start_page"], note["start_pos"]), (note["end_page"], note["end_pos"])
    return [first, *(((page, a), (page, b)) for page, a, b in json.loads(note["more_json"] or "[]"))] if note["start_page"] else []


def notes_of(conn: sqlite3.Connection, document_id: int) -> List[Row]:
    """In the order of the text. Those without a place, which only a very old reading has, are where they were read."""
    rows = [dict(r) for r in conn.execute("SELECT * FROM notes WHERE document_id = ? ORDER BY id", (document_id,))]
    return sorted(rows, key=lambda n: (n["start_page"], n["start_pos"])) if all(n["start_page"] for n in rows) else rows


# --------------------------------------------------------------------------- text and places


def _text(pages: Sequence[Page], parts: Sequence[Span]) -> str:
    from app.services.citations.notes import clean_note

    return clean_note(flow_of(pages, parts).text)


def words(pages: Sequence[Page], start: Position, end: Position) -> str:
    """What a stretch marked by the user says, by which it is seen that it is still there."""
    return _text(pages, _by_page(pages, start, end))


def _blank(page: Page, a: int, b: int) -> bool:
    return not re.search(r"\w", page.text[a:b])


def _joined(pages: Sequence[Page], parts: Sequence[Span]) -> List[Span]:
    """Without what is empty, and with the stretches that follow each other in a page as one."""
    found: List[Span] = []
    for (page, a), (_, b) in parts:
        if _blank(pages[page - 1], a, b):
            continue
        if found and found[-1][1][0] == page and found[-1][1][1] <= a and _blank(pages[page - 1], found[-1][1][1], a):
            found[-1] = found[-1][0], (page, b)
        else:
            found.append(((page, a), (page, b)))
    return found


def _placed(note: Row, pages: Sequence[Page], parts: Sequence[Span]) -> Row:
    """A note with its text in these stretches, each in a single page."""
    (start, end), *more = parts
    return {
        **note, "text": _text(pages, parts), "start_page": start[0], "start_pos": start[1], "end_page": end[0], "end_pos": end[1],
        "more_json": json.dumps([[a[0], a[1], b[1]] for a, b in more]),
    }


def _by_page(pages: Sequence[Page], start: Position, end: Position) -> List[Span]:
    """What was marked, page by page. When it is in the notes at the foot of a page and goes on in the next one, the running text between them is not of it."""
    if start[0] == end[0]:
        return [(start, end)]
    at_foot = any(a <= start[1] < b for a, b in pages[start[0] - 1].holes)
    found: List[Span] = []
    for page in pages[start[0] - 1:end[0]]:
        lo, hi = start[1] if page.num == start[0] else page.body_start, end[1] if page.num == end[0] else page.body_end
        for a, b in page.holes if at_foot else [(lo, hi)]:
            if max(a, lo) < min(b, hi):
                found.append(((page.num, max(a, lo)), (page.num, min(b, hi))))
    return found


def _between(pages: Sequence[Page], note: Optional[Row], start: Position, end: Position) -> List[Span]:
    """What is marked, page by page. When only one of the ends of the note was moved, what it has as far as the other stays as it was read."""
    parts = parts_of(note) if note else []
    if not parts or start >= end or start != parts[0][0] and end != parts[-1][1]:
        return _by_page(pages, start, end)
    kept = [(max(a, start), min(b, end)) for a, b in parts if a < end and b > start]
    if not kept:
        return _by_page(pages, start, end)
    if start < kept[0][0]:
        kept[:1] = _by_page(pages, start, kept[0][1])
    if end > kept[-1][1]:
        kept[-1:] = _by_page(pages, kept[-1][0], end)
    return kept


def _called(conn: sqlite3.Connection, note: Row, pages: Sequence[Page]) -> Row:
    """A note whose marker was not found, with the only one that has its number between those of the notes beside it."""
    if note["marker_page"] or not note["start_page"]:
        return note
    others = [n for n in notes_of(conn, note["document_id"]) if n["marker_page"] and n["id"] != note.get("id")]
    here = note["start_page"], note["start_pos"]
    before = max((n for n in others if (n["start_page"], n["start_pos"]) < here), key=lambda n: (n["start_page"], n["start_pos"]), default=None)
    after = min((n for n in others if (n["start_page"], n["start_pos"]) > here), key=lambda n: (n["start_page"], n["start_pos"]), default=None)
    if not before or not after:
        return note
    lo, hi = (before["marker_page"], before["marker_end"]), (after["marker_page"], after["marker_start"])
    found = [
        (page.num, a, b) for page in pages[lo[0] - 1:hi[0]] for a, b in page.markers
        if lo <= (page.num, a) < hi and page.text[a:b].strip("[]() ") == note["number"]
    ]
    return {**note, "marker_page": found[0][0], "marker_start": found[0][1], "marker_end": found[0][2]} if len(found) == 1 else note


# --------------------------------------------------------------------------- the three wishes


def typed(conn: sqlite3.Connection, pages: Sequence[Page], note: Row, number: str, text: str) -> Renoted:
    return Renoted([note], [_called(conn, {**note, "number": number, "text": text}, pages)], note=note["id"])


def join(pages: Sequence[Page], first: Row, second: Row) -> Renoted:
    """Two notes that are one. What was taken for the number of the second is of the text."""
    ours, theirs = parts_of(first), parts_of(second)
    read = [bool(parts) and _text(pages, parts) == n["text"] for n, parts in ((first, ours), (second, theirs))]
    between = second["number"] if second["number"] != "?" else ""
    if theirs:
        (page, a), end = theirs[0]
        begins = re.search(rf"(?<!\w){re.escape(second['number'])}[\s.):\]]*$", pages[page - 1].text[max(0, a - 12):a])
        if begins:
            between, a = begins[0].strip(), max(0, a - 12) + begins.start()
        theirs[0] = (page, a), end
    parts = _joined(pages, [*ours, *theirs])
    if not parts:
        return Renoted([first, second], [{**first, "text": f"{first['text']} {between} {second['text']}"}])
    whole = _placed(first, pages, parts)
    if not all(read):  # one of the two was typed by the user, which counts more than what is on the page
        whole["text"] = " ".join(filter(None, (first["text"], between, second["text"])))
    return Renoted([first, second], [whole])


def span(conn: sqlite3.Connection, pages: Sequence[Page], document_id: int, note: Optional[Row], start: Position, end: Position, typed_number: str = "") -> Optional[Renoted]:
    """
    The note is what is between two places. `note` is the one that the citation has now, if it has any. None when nothing is there.
    `typed_number` is the one it gets, whatever is on the page, which still tells which of the notes that are there it is.
    """
    notes = [n for n in notes_of(conn, document_id) if n["start_page"]]
    inside = [n for n in notes if start <= parts_of(n)[0][0] < end]
    cut = [n for n in notes if n not in inside and any(a < end and b > start for a, b in parts_of(n))]
    before = [n for n in notes if parts_of(n)[0][0] < start]
    page = pages[start[0] - 1]
    # Its number: what is marked may begin after it.
    # Where a note begins already, its number is known, and a year or a sum that its text begins with is not one.
    there = next((n for n in inside if parts_of(n)[0][0] == start), None)
    begins = None if there else NUMBER_RE.match(page.text, start[1])
    number = there["number"] if there else ""
    expected = {n["number"] for n in (*inside, *cut)} | {str(int(n["number"]) + 1) for n in before[-1:] if n["number"].isdigit()}
    if begins and (begins[2] or begins[1] in expected):
        number, start = begins[1], (start[0], begins.end())
    parts = _joined(pages, _between(pages, note, start, end)) if start < end else []
    if not parts:
        return None

    same = [there] if there else [n for n in inside if n["number"] == number]
    ours = [n for n in (*inside, *cut) if note and n["id"] == note["id"]]
    another = bool(number) and any(n["number"] != number for n in cut)  # there is a note inside another
    chosen = next(iter([*same, *([] if another else ours), *inside]), None) or (None if another or cut and not ours else note)
    if chosen:
        whole = _placed({**chosen, "number": number or chosen["number"]}, pages, parts)
    else:
        beside = (cut or before or notes or [{"kind": "endnote", "section": ""}])[-1]
        whole = _placed({
            "document_id": document_id, "number": number or "?", "section": beside["section"], "kind": beside["kind"], "ai_read": 0, "marker_page": 0, "marker_start": 0, "marker_end": 0,
        }, pages, parts)
    if typed_number:
        whole["number"] = typed_number
    whole = _called(conn, whole, pages) if number or typed_number else whole
    was, now = [chosen] if chosen else [], [whole]
    for n in inside:
        if n is not chosen:
            was.append(n)
    for n in cut:
        if n is chosen:
            continue
        stop = _number_before(page, start)
        left = _joined(pages, [piece for a, b in parts_of(n) for piece in ((a, min(b, stop)), (max(a, end), b)) if piece[0] < piece[1]])
        was.append(n)
        if left:  # what is left of the one it was cut from
            now.append(_placed(n, pages, left))
    return Renoted(was, now, note=note["id"] if note else None)


def as_marked(conn: sqlite3.Connection, pages: Sequence[Page], note: Row, start: Position, end: Position, number: str, text: str) -> Optional[Span]:
    """
    What to mark here for a note to be the one that somebody marked over another copy of the text, which begins after its number: None if it would
    not say the same here.
    """
    if not 1 <= start[0] <= end[0] <= len(pages) or start >= end:
        return None
    # A number that is not the one it had may have been read on the page, and it tells which note this is.
    for a in ([_number_before(pages[start[0] - 1], start)] if number != note["number"] else []) + [start]:
        change = span(conn, pages, note["document_id"], note, a, end, number)
        if change and change.after[change.chosen]["text"].split() == text.split():
            return a, end
    return None


def _number_before(page: Page, start: Position) -> Position:
    """Where the number of a note begins, whose text begins at `start`."""
    m = re.search(r"[(\[]?\d{1,4}[\s.):\]\-–—]*$", page.text[max(0, start[1] - 12):start[1]])
    return (start[0], max(0, start[1] - 12) + m.start()) if m else start


# --------------------------------------------------------------------------- the citations


def follow(change: Renoted, row: Row, chosen: Optional[Row] = None) -> Row:
    """A citation of one of the notes that changed, with its note as it is now. The notes of `after` have their ids here, and `chosen` is that of this citation, when it is known."""
    from app.services.corrections import fold

    old = next((n for n in change.before if n["id"] == row["note_id"]), None)
    new = chosen or next((n for n in change.after if n["id"] == row["note_id"]), None) or change.after[change.chosen]
    if not chosen and old and new["id"] == old["id"] and len(change.after) > 1:  # it was cut: the reference tells in which of the two it is
        raws = [fold(o["raw"]) for o in json.loads(row["origins_json"]) if o["raw"]]
        if raws and not any(r in fold(new["text"]) for r in raws):
            new = next((n for n in change.after if n is not new and any(r in fold(n["text"]) for r in raws)), new)
    texts = re.split(r"\n(?=\[)", row["note_text"]) if row["note_text"] else []  # two citations that were joined have the notes of both
    known = {said(n) for n in change.before}
    at = next((n for n, text in enumerate(texts) if old and text == said(old)), 0)
    texts[at:at + 1] = [said(new)]
    texts = [text for n, text in enumerate(texts) if n == at or text not in known]
    return {**row, "note_id": new["id"], "note_text": "\n".join(dict.fromkeys(texts))}


# --------------------------------------------------------------------------- after a new reading


def again(conn: sqlite3.Connection, edit: Row, document_id: int, pages: Sequence[Page], before: "Optional[carry.Before]") -> Optional[Renoted]:
    """What a correction changes in the notes that were just read: nothing when they are right now, and None when what it is about is not found."""
    from app.services import carry
    from app.services.corrections import fold

    wish, was = edit["notes"]["wish"], edit["notes"]["before"]
    now = notes_of(conn, document_id)
    over = before.over(conn, was[0]["document_id"] if was else document_id) if before else None

    def found(old: Row) -> Optional[Row]:
        for start, end in parts_of(old)[:1]:
            if over and (place := over.place(start, end)):
                near = [(share, n) for n in now for part in parts_of(n)[:1] if (share := carry.common(pages, part, place)[1]) >= 0.5]
                return max(near, key=lambda x: x[0])[1] if near else None
        alike = [n for n in now if n["number"] == old["number"] and fold(n["text"])[:40] == fold(old["text"])[:40]]
        return min(alike, key=lambda n: (abs(n["start_page"] - old["start_page"]), abs(n["start_pos"] - old["start_pos"])), default=None)

    if "span" in wish:
        start, end = map(tuple, wish["span"])
        if over:
            start, end = over.place(start, end) or ((0, 0), (0, 0))
        elif not (1 <= start[0] <= end[0] <= len(pages)) or words(pages, start, end) != wish["says"]:
            start = (0, 0)
        note = next((found(n) for n in was if n["id"] == edit["notes"]["note"]), None)
        change = span(conn, pages, document_id, note, start, end, wish.get("number", "")) if start[0] else None
    else:
        there = [found(n) for n in was]
        if not all(there) or len({n["id"] for n in there}) < len(there):
            return None
        change = join(pages, *there) if "join" in wish else typed(conn, pages, there[0], wish["number"], wish["text"])
    return change._replace(before=[], after=[]) if change and change.before == change.after else change
