"""What the user said of the words of a copy: that one is right as it is, or what it is. It draws nothing and opens no PDF.

A word is known by its place, the boxes of what it covers in points of the page, and not by its number, as a copy that is made again, with the model for one,
may have other words. The page is kept as the readers left it (`t0012.json`, see `queue.py`), and what was said goes over it in the order in which it was said
(`over`), so that taking one back is only not saying it. One that finds no word in its place any more is not put anywhere, and the screen says so.
"""

import hashlib
import json
import sqlite3
import threading
from collections import defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, NamedTuple, Sequence, Tuple

from app.services.ocr import vote

Box = Sequence[float]
Found = List[Tuple[vote.Row, vote.Word]]  # words and the rows they are in, in the order in which they are read

writing = threading.Lock()  # held by who writes a copy: the queue, or who puts in it what the user said


class Fix(NamedTuple):
    id: int
    page: int
    boxes: List[List[float]]
    was: str
    was_note: int
    text: str
    note: int  # the number of the note that is called after it; 0, none
    sha256: str  # of the original in which it was said

    @property
    def kept(self) -> bool:
        """Whether it only says that what was there is right."""
        return (self.text, self.note) == (self.was, self.was_note)


# --------------------------------------------------------------------------- the words of a page


def _page_file(folder: Path, num: int) -> Path:
    return folder / f"t{num:04}.json"


def keep_rows(folder: Path, num: int, rows: Sequence[vote.Row], scale: float) -> None:
    """Keeps the words of a page, in points of the page."""
    def scaled(box: Box) -> List[float]:
        return [round(v * scale, 2) for v in box]

    kept = [[scaled(r.box), r.slope, r.offset * scale, r.size * scale, r.angle, [[w.text, scaled(w.box), w.note, w.after, w.changed] for w in r.words]] for r in rows]
    _page_file(folder, num).write_text(json.dumps(kept, ensure_ascii=False), "utf-8")


def has_rows(folder: Path, num: int) -> bool:
    return _page_file(folder, num).is_file()


def forget_rows(folder: Path, nums: Iterable[int]) -> None:
    for num in nums:
        _page_file(folder, num).unlink(missing_ok=True)


def rows_of(folder: Path, num: int) -> List[vote.Row]:
    """The words of a page as the readers left them."""
    file = _page_file(folder, num)
    if not file.is_file():
        raise ValueError("O texto desta página não foi refeito.")
    return [
        vote.Row(tuple(box), slope, offset, size, angle, [vote.Word(text, tuple(at), 100, note, after, changed) for text, at, note, after, changed in words])
        for box, slope, offset, size, angle, words in json.loads(file.read_text("utf-8"))
    ]


def within(box: Box, others: Sequence[Box]) -> bool:
    """Whether most of a word is in one of these places."""
    area = max(box[2] - box[0], 0.1) * max(box[3] - box[1], 0.1)
    return any(max(0, min(box[2], o[2] + 0.1) - max(box[0], o[0] - 0.1)) * max(0, min(box[3], o[3] + 0.1) - max(box[1], o[1] - 0.1)) > 0.6 * area for o in others)


def find(rows: Sequence[vote.Row], boxes: Sequence[Box]) -> Found:
    """The words in a place; none when some of it has no word, or has one that goes out of it."""
    found = [(r, w) for r in rows for w in r.words if within(w.box, boxes)]
    return found if all(any(within(w.box, [b]) for _, w in found) for b in boxes) else []


def said(found: Found) -> str:
    """What these words say, without the numbers of the notes. One cut at the end of a line is whole."""
    text, last = "", None
    for row, w in found:
        now = w.text + w.after
        if last is not None and row is not last and vote.CUT_RE.search(text):
            text = text[:-1] + now
        else:
            text += (" " if text else "") + now
        last = row
    return text


def note_of(found: Found) -> int:
    """The number of the note called after these words."""
    return found[-1][1].note if found else 0


def _write(word: vote.Word, text: str) -> None:
    if text == word.text + word.after:
        return
    after = word.after if word.after and text.endswith(word.after) else ""
    word.text, word.after, word.changed = text[:len(text) - len(after)], after, True


def _join(words: Sequence[vote.Word], text: str) -> None:
    """Many words of a line become one, with its spaces inside, as `vote.py` does too."""
    first, *others = words
    first.box = (min(w.box[0] for w in words), min(w.box[1] for w in words), max(w.box[2] for w in words), max(w.box[3] for w in words))
    first.text, first.after, first.note, first.changed = text, "", 0, True
    for w in others:
        w.text, w.after, w.note = "", "", 0


def put(found: Found, text: str, note: int = 0) -> None:
    """Writes this in the place of these words; with nothing to write, they go."""
    words, tokens = [w for _, w in found], text.split()
    by_row: List[List[vote.Word]] = []
    for n, (row, w) in enumerate(found):
        if n and found[n - 1][0] is row:
            by_row[-1].append(w)
        else:
            by_row.append([w])
    sizes = [sum(len(vote.letters(w.text)) for w in some) for some in by_row]

    def far(some: Sequence[str], size: int) -> int:
        return abs(len(vote.letters("".join(some))) - size)

    if len(tokens) == len(words):
        for w, token in zip(words, tokens):
            _write(w, token)
    elif len(tokens) == 1 and len(by_row) == 2:  # it goes on in the next line
        for some, half in zip(by_row, vote.halves(tokens[0], sizes[0])):
            _join(some, half)
    else:
        for n, (some, size) in enumerate(zip(by_row, sizes)):
            here: List[str] = []  # as much as the line had letters for, and the last one takes the rest
            while tokens and (n == len(by_row) - 1 or not here or far([*here, tokens[0]], size) <= far(here, size)):
                here.append(tokens.pop(0))
            _join(some, " ".join(here))
    last = next((w for w in reversed(words) if w.text), words[0])
    last.changed = last.changed or last.note != note
    last.note = note


def over(rows: List[vote.Row], fixes: Sequence[Fix], sha256: str) -> List[int]:
    """
    Puts over the words of a page what was said of them, and gives the ids of what has no place there any more. If the file is not the one in which it
    was said, a place is not enough: the word has to be the same.
    """
    lost = []
    for fix in fixes:
        found = find(rows, fix.boxes)
        now = said(found)
        if not found or fix.sha256 != sha256 and vote.letters(now) not in (vote.letters(fix.was), vote.letters(fix.text)):
            lost.append(fix.id)
            continue
        if (now, note_of(found)) != (fix.text, fix.note):
            put(found, fix.text, fix.note)
        for row in rows:
            row.words = [w for w in row.words if w.text or w.note]
        rows[:] = [r for r in rows if r.words]
    return lost


# --------------------------------------------------------------------------- what is kept


def of_document(conn: sqlite3.Connection, document_id: int) -> Dict[int, List[Fix]]:
    """By page, in the order in which it was said."""
    pages: Dict[int, List[Fix]] = defaultdict(list)
    for r in conn.execute("SELECT * FROM ocr_fixes WHERE document_id = ? ORDER BY id", (document_id,)):
        pages[r["page_num"]].append(Fix(r["id"], r["page_num"], json.loads(r["boxes_json"]), r["was"], r["was_note"], r["text"], r["note"], r["sha256"]))
    return dict(pages)


def _written_file(folder: Path) -> Path:
    return folder / "escrito.json"


def signs(pages: Dict[int, List[Fix]]) -> Dict[str, str]:
    """What the copy has to have of the user in each page, in a few letters. That a word is right changes nothing there."""
    signed = {}
    for num, some in pages.items():
        if changes := [[f.boxes, f.text, f.note] for f in some if not f.kept]:
            signed[str(num)] = hashlib.blake2b(json.dumps(changes).encode(), digest_size=8).hexdigest()
    return signed


def note_written(folder: Path, signed: Dict[str, str]) -> None:
    _written_file(folder).write_text(json.dumps(signed), "utf-8")


def written(folder: Path) -> Dict[str, str]:
    """What the copy has of the user, as `signs` says it."""
    file = _written_file(folder)
    return json.loads(file.read_text("utf-8")) if file.is_file() else {}


def lacking(there: Dict[str, str], pages: Dict[int, List[Fix]]) -> List[int]:
    """The pages in which a copy that has this of the user does not have what they say now."""
    now = signs(pages)
    return sorted(int(n) for n in {*there, *now} if n.isdigit() and there.get(n) != now.get(n))


def behind(folder: Path, pages: Dict[int, List[Fix]]) -> List[int]:
    """The pages in which the copy does not have yet what the user said."""
    return lacking(written(folder), pages)
