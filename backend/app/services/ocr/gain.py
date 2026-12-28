"""What the citation engine finds in the original and in the copy, to show whether the new text was worth it. Nothing is stored in the database: until the copy
is used, the citations of the work are those of before.

It also says which doubts are in a note that cites, or in a citation in the text, as those are to be checked first, and which notes are called nowhere: the
number was lost, and the user may write it in the word that it comes after.
"""

import json
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from app.services.citations import engine
from app.services.citations.notes import SourceNote
from app.services.citations.resolve import HIGH, Found
from app.services.ingestor import parse_document
from app.services.pages import Page, Position

Row = Dict[str, Any]
Box = Sequence[float]


def _sure(f: Found) -> bool:
    """As in `store.py`, without looking in the library: nobody knows which passage a note supports if nothing calls it."""
    return f.level == HIGH and (not f.note or bool(f.note.marker) and not f.note.guessed)


def _counts(found: Sequence[Found], notes: Sequence[SourceNote]) -> Row:
    return {"citations": len(found), "sure": sum(map(_sure, found)), "notes": len(notes), "called": sum(bool(n.marker) for n in notes)}


def _missing(notes: Sequence[SourceNote]) -> List[Row]:
    """The notes whose number is not in the text, and between which pages it should be."""
    ordered = sorted(notes, key=lambda n: n.start)
    markers = [n.marker and n.marker[0][0] for n in ordered]
    missing = []
    for i, n in enumerate(ordered):
        if n.marker or not n.number.isdigit():
            continue
        page = n.start[0]
        first = last = page
        if n.kind != "footnote":
            first = next((m for m in reversed(markers[:i]) if m), 0)
            last = next((m for m in markers[i + 1:] if m), 0)
            if not first <= last:  # those of another chapter
                last = first
        missing.append({"number": int(n.number), "page": page, "first": first or last, "last": last or first})
    return missing


def _places(found: Sequence[Found]) -> Dict[int, List[Tuple[int, int]]]:
    """By page, the stretches of the text in which something is cited: the notes that cite, and the citations in the text."""
    places: Dict[int, List[Tuple[int, int]]] = {}
    parts: List[Tuple[Position, Position]] = []
    for f in found:
        if f.note:
            parts += f.note.parts
        elif f.mention:
            page, at = f.mention.at
            parts.append(((page, at), (page, at + f.mention.end - f.mention.start)))
    for start, end in parts:
        for num in range(start[0], end[0] + 1):
            places.setdefault(num, []).append((start[1] if num == start[0] else 0, end[1] if num == end[0] else 1 << 30))
    return places


def _touched(page: Page, stretches: Sequence[Tuple[int, int]], boxes: Sequence[Box]) -> bool:
    """Whether a word that is under these boxes is in one of those stretches."""
    words = [w for w in page.words if any(b[0] - 1 <= (w.x0 + w.x1) / 2 <= b[2] + 1 and b[1] - 1 <= (w.y0 + w.y1) / 2 <= b[3] + 1 for b in boxes)]
    return any(w.start < b and w.end > a for w in words for a, b in stretches)


def _read(file: Path, said: Row) -> Tuple[List[Page], Sequence[Found], Sequence[SourceNote]]:
    parsed = parse_document(file)
    found, notes, _ = engine.choose(parsed["reading"], said)
    return parsed["pages"], found, notes


def count(file: Path, said: Row) -> Row:
    """How many citations a file has. `said` is what the user corrected in the profile of the work."""
    _, found, notes = _read(file, said)
    return _counts(found, notes)


def of_copy(copy: Path, said: Row, report: Path) -> Row:
    """The same of the copy, with the notes that are called nowhere. In the report goes which doubts are in a citation."""
    pages, found, notes = _read(copy, said)
    places, told = _places(found), json.loads(report.read_text("utf-8"))
    for num, page in told.items():
        for d in page["doubts"]:
            d["cited"] = _touched(pages[int(num) - 1], places.get(int(num), ()), d["boxes"])
    report.write_text(json.dumps(told, ensure_ascii=False), "utf-8")
    return {**_counts(found, notes), "missing": _missing(notes)}
