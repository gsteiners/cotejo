"""The figures of a PDF, by their captions: where on the page is what `Figura 3. …` is about.

An EPUB says where its pictures are and often which paragraph is a caption (`epub_pictures.py`). A PDF says neither, so only a caption that begins as
one is known (`epub_pictures.LABEL_RE`), and its figure is looked for beside it:

  - an image of the file next to the caption, with those that are together with it. This is exact. One that lies behind the caption is the picture
    of the whole page, as in a scan, and says nothing;
  - without any, as in a scan or in a chart drawn with lines, the place above or below the caption that has no lines of text, made smaller to what
    is printed there. This is a guess, and its edges may be somewhat off. Tables are left out of it, as they are text.

A figure that lies on its side, with its caption, is looked for in the page turned so that the caption can be read. Nothing is stored. Boxes are in
points of the page as it is seen, as those of its words.
"""

import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterator, List, NamedTuple, Optional, Sequence, Set, Tuple

import numpy as np

from app.services import pdf
from app.services.epub_pictures import LABEL_RE, LABELLED
from app.services.pages import Page

Box = Tuple[float, float, float, float]

TALL = 900  # points: the pages of some scans have thousands, and are made smaller for the measures below
NEAR = 60  # between a caption and its image
SMALL, LONG = 28, 60  # a figure is at least this much on its shorter side, and this on the other
TOGETHER = 30  # between images of one figure
STRIPS = 2  # between the pieces in which a file may keep one image
FEW = 12  # lines: a page with less is all figure
ALONE = 3  # lines of text: with less there is none, and they are of the chart
MANY = 4  # captions in a page: with more it is a list of them
SPECK = 5  # what is thinner than this, at the very edge of the place of a figure, was left there by a line of text
CUT = 20  # a word at the edge of a figure goes past it by no more than this, or the reading of the scan is wrong
PAPER = 24  # within so much of any letter or line there is some paper to compare it with
TABLE_RE = re.compile(r"\W*(?:quadro|cuadro|tab)", re.I)
SOURCE_RE = re.compile(r"\W*(?:fontes?|sources?|fuentes?|notas?|notes?|obs)\b\.?\s*:", re.I)
LISTED_RE = re.compile(r"(?:[.·…_]\s?){4,}\W*\d*\W*$|[^\W\d]\W*\s\d{1,3}$")  # in a list of figures, the page of each


class _Line(NamedTuple):
    start: int
    end: int
    box: Box
    size: float
    gap: float  # the widest between two of its words
    turn: int  # 0, or 1 when it is read upwards and -1 downwards


class _Caption(NamedTuple):
    start: int
    end: int
    box: Box
    lines: Tuple[int, ...]


def _is_large(b: Box) -> bool:
    sides = sorted((b[2] - b[0], b[3] - b[1]))
    return sides[0] >= SMALL and sides[1] >= LONG


def _joined(boxes: Sequence[Box]) -> Box:
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


def _scaled(b: Box, scale: float) -> Box:
    return b[0] * scale, b[1] * scale, b[2] * scale, b[3] * scale


def _lines(page: Page, scale: float) -> List[_Line]:
    found, words, n = [], page.words, 0
    for m in re.finditer(r"[^\n]+", page.text):
        here = []
        while n < len(words) and words[n].start < m.end():
            if words[n].start >= m.start():
                here.append(words[n])
            n += 1
        if here:
            sizes = sorted(w.size for w in here)
            long = [w for w in here if w.end - w.start > 3]
            turn = 0
            if long and sum(w.y1 - w.y0 > 1.5 * (w.x1 - w.x0) for w in long) > 0.6 * len(long):
                turn = 1 if here[0].y0 >= here[-1].y0 else -1
            gap = max((b.x0 - a.x1 if not turn else max(b.y0 - a.y1, a.y0 - b.y1) for a, b in zip(here, here[1:])), default=0)
            found.append(_Line(m.start(), m.end(), _scaled(_joined([w[2:6] for w in here]), scale), sizes[len(sizes) // 2] * scale, gap * scale, turn))
    return found


def _turned(b: Box, turn: int, width: float, height: float) -> Box:
    """A box in the page turned so that a line read upwards (1) or downwards (-1) can be read as any other."""
    return (height - b[3], b[0], height - b[1], b[2]) if turn > 0 else (b[1], width - b[2], b[3], width - b[0]) if turn < 0 else b


def _back(b: Box, turn: int, width: float, height: float) -> Box:
    return (b[1], height - b[2], b[3], height - b[0]) if turn > 0 else (width - b[3], b[0], width - b[1], b[2]) if turn < 0 else b


def _across(a: Box, b: Box) -> float:
    """How much of the narrower is above or below the other."""
    return (min(a[2], b[2]) - max(a[0], b[0])) / max(min(a[2] - a[0], b[2] - b[0]), 1)


def _level(a: Box, b: Box) -> float:
    return (min(a[3], b[3]) - max(a[1], b[1])) / max(min(a[3] - a[1], b[3] - b[1]), 1)


def _column(lines: Sequence[_Line], width: float) -> float:
    """How wide the lines of text are. In a page with little text, as one that is all a chart, those of the chart do not say."""
    wide = sorted(li.box[2] - li.box[0] for li in lines if li.end - li.start >= 25 and not li.turn)
    return max(wide[int(0.8 * (len(wide) - 1))] if wide else 0, 0.3 * width if len(wide) >= FEW else 0.65 * width)


def _is_edge(page: Page, line: _Line, height: float) -> bool:
    """Whether it is a running head or foot, or a note. In a page that is all a chart, some of its words and numbers were taken for one."""
    if line.turn:
        return False
    if any(a <= line.start < b for a, b in page.holes):
        return sum(c.isalpha() for c in page.text[line.start:line.end]) >= 5
    return not page.body_start <= line.start < page.body_end and (line.box[3] < 0.13 * height or line.box[1] > 0.87 * height)


def _bodies(page: Page, every: Sequence[_Line], lines: Sequence[_Line], size: Tuple[float, float], height: float) -> List[bool]:
    """Which lines are not of a figure. `every` has them as they are in the page, and `lines` in the page turned, whose size is `size`."""
    column = _column(lines, size[0])
    text = [_is_body(page, li, column) for li in lines]
    if sum(text) < ALONE:
        text = [bool(SOURCE_RE.match(page.text, li.start, li.end)) for li in lines]
    for n in range(1, len(lines)):  # the short line in which a paragraph ends
        before, line = lines[n - 1], lines[n]
        tall = line.box[3] - line.box[1]
        if text[n - 1] and not line.turn and line.gap < 2.5 * line.size and -0.5 * tall < line.box[1] - before.box[3] < 0.5 * tall and abs(line.box[0] - before.box[0]) < 2 * line.size and abs(line.size - before.size) < 0.08 * line.size:
            text[n] = text[n] or not LABEL_RE.match(page.text, line.start, line.end)
    return [t or _is_edge(page, li, height) for t, li in zip(text, every)]


def _is_body(page: Page, line: _Line, column: float) -> bool:
    """Whether it is a line of text, and not a word in a chart."""
    text = page.text[line.start:line.end]
    if SOURCE_RE.match(text):
        return True
    letters = sum(c.isalpha() for c in text)
    return not line.turn and letters >= 20 and letters > 0.6 * len(text) and line.gap < 2.5 * line.size and line.box[2] - line.box[0] >= 0.45 * column


def _captions(page: Page, lines: Sequence[_Line], body: Sequence[bool]) -> List[_Caption]:
    found: List[_Caption] = []
    for n, line in enumerate(lines):
        label = LABEL_RE.match(page.text, line.start, line.end)
        if line.turn or not label or found and n in found[-1].lines:
            continue
        height = line.box[3] - line.box[1]
        if n and body[n - 1] and _across(lines[n - 1].box, line.box) > 0:
            gap = line.box[1] - lines[n - 1].box[3]
            if -height < gap < 0.6 * height and abs(lines[n - 1].size - line.size) < 0.08 * line.size:
                continue  # `Figura 3 mostra…`, in a paragraph
        last = n
        while last + 1 < len(lines):
            after = lines[last + 1]
            title = last == n and line.end - label.end() < 4  # the number is alone, and what comes next says what it is
            if (
                after.turn or after.end - line.start > LABELLED or not -0.5 * height < after.box[1] - lines[last].box[3] < (2 if title else 0.7) * height
                or not title and abs(after.size - line.size) > 0.15 * line.size or _across(after.box, line.box) < 0.3
                or LABEL_RE.match(page.text, after.start, after.end) or SOURCE_RE.match(page.text, after.start, after.end)
            ):
                break
            last += 1
        found.append(_Caption(line.start, lines[last].end, _joined([li.box for li in lines[n:last + 1]]), tuple(range(n, last + 1))))
    return found


def _away(a: Box, b: Box) -> float:
    """How far an image is from a caption, or from another image, that is above, below or beside it."""
    if _across(a, b) > 0.2:
        return max(a[1] - b[3], b[1] - a[3], 0)
    if _level(a, b) > 0.5:
        return max(a[0] - b[2], b[0] - a[2], 0)
    return float("inf")


def _over(image: Box, caption: Box) -> bool:
    return _across(image, caption) > 0.5 and _level(image, caption) > 0.5


def _whole(images: Sequence[Box]) -> List[Box]:
    """The images, each in one piece: a file may keep one in many strips."""
    found: List[Box] = []
    for image in sorted(images, key=lambda i: (i[1], i[0])):
        while True:
            touching = next((f for f in found if _away(f, image) <= STRIPS and (abs(f[0] - image[0]) + abs(f[2] - image[2]) < 6 or abs(f[1] - image[1]) + abs(f[3] - image[3]) < 6)), None)
            if not touching:
                break
            found.remove(touching)
            image = _joined([touching, image])
        found.append(image)
    return found


def _of_file(caption: _Caption, captions: Sequence[_Caption], images: Sequence[Box]) -> Optional[Box]:
    """The image next to a caption, and those that go with it."""
    mine = [i for i in images if _away(i, caption.box) <= min(_away(i, c.box) for c in captions)]
    near = [i for i in mine if _away(i, caption.box) <= NEAR]
    if not near:
        return None
    figure = min(near, key=lambda i: _away(i, caption.box))
    more = True
    while more:
        more = False
        for i in mine:
            whole = _joined([figure, i])
            if whole != figure and _away(i, figure) <= TOGETHER and not any(_over(whole, c.box) for c in captions):
                figure, more = whole, True
    return figure if _is_large(figure) else None


def _marks(ink: np.ndarray) -> np.ndarray:
    """Where something is printed: what is darker than the paper near it, which in a scan is grey, and not the same everywhere."""
    height, width = ink.shape
    down, along = -(-height // PAPER), -(-width // PAPER)
    padded = np.pad(ink, ((0, down * PAPER - height), (0, along * PAPER - width)), mode="edge")
    paper = np.percentile(padded.reshape(down, PAPER, along, PAPER), 5, axis=(1, 3))
    paper = np.pad(paper, 1, mode="edge")
    paper = np.min([paper[y:y + down, x:x + along] for y in range(3) for x in range(3)], axis=0)
    return ink > np.kron(paper, np.ones((PAPER, PAPER)))[:height, :width] + 0.12


def _span(filled: np.ndarray) -> Optional[Tuple[int, int]]:
    """From the first to the last row with something in it, without what the lines of text above and below left at the ends."""
    at = np.flatnonzero(filled)
    if not len(at):
        return None
    runs = np.split(at, np.flatnonzero(np.diff(at) > 2) + 1)
    if len(runs) > 1 and runs[0][0] < 2 and len(runs[0]) < SPECK:
        runs = runs[1:]
    if len(runs) > 1 and runs[-1][-1] > len(filled) - 3 and len(runs[-1]) < SPECK:
        runs = runs[:-1]
    return int(runs[0][0]), int(runs[-1][-1]) + 1


def _printed(marks: np.ndarray, room: Box) -> Optional[Box]:
    """What there is in that part of the page, without the white around it, and with what goes on past its sides."""
    x0, y0, x1, y1 = (max(0, round(v)) for v in room)
    part = marks[y0:y1, x0:x1]
    if min(part.shape) < SMALL or part.mean() < 0.01:
        return None
    columns = np.flatnonzero(part.mean(axis=0) > 0.01)
    if not len(columns):
        return None
    left, right = x0 + int(columns[0]), x0 + int(columns[-1]) + 1
    full = marks[y0:y1].mean(axis=0) > 0.05
    edge = round(0.01 * marks.shape[1])
    if left == x0:
        while left > edge and full[left - 1]:
            left -= 1
    if right == x1:
        while right < marks.shape[1] - edge and full[right]:
            right += 1
    rows = _span(marks[y0:y1, left:right].mean(axis=1) > 0.01)
    if not rows:
        return None
    top, bottom = y0 + rows[0], y0 + rows[1]
    box = left, top, right, bottom
    return box if _is_large(box) else None


def _words(page: Page, lines: Sequence[_Line]) -> List[Box]:
    starts = {n for li in lines for n in range(li.start, li.end)}
    return [w[2:6] for w in page.words if w.start in starts]


def _with_words(box: Box, words: Sequence[Box], captions: Sequence[Box]) -> Box:
    """The place of a figure with the whole of the words at its edges, as the numbers of an axis have too little ink to count."""
    for w in words:
        wide, tall = min(box[2], w[2]) - max(box[0], w[0]), min(box[3], w[3]) - max(box[1], w[1])
        if wide > 0 and tall > 0:
            whole = _joined([box, w])
            if max(abs(a - b) for a, b in zip(whole, box)) <= CUT and not any(min(whole[2], c[2]) > max(whole[0], c[0]) and min(whole[3], c[3]) > max(whole[1], c[1]) + 1 for c in captions):
                box = whole
    return box


def _room(size: Tuple[float, float], lines: Sequence[_Line], body: Sequence[bool], caption: _Caption, taken: Set[int], above: bool) -> Box:
    """The place above or below a caption up to the next line of text, and as wide as the text of the page."""
    width, height = size
    x0, y0, x1, y1 = caption.box
    if min(x1 - x0, y1 - y0) < 3:  # the text of some scans does not say where a line on its side is
        return (0.03 * width, 0.03 * height, 0.97 * width, 0.97 * height) if above and not any(body) else (0, 0, 0, 0)
    stops = [li.box for n, li in enumerate(lines) if n not in caption.lines and (body[n] or n in taken)]
    over = [b for b in stops if _across(b, caption.box) > 0]
    top = max((b[3] for b in over if b[3] <= y0 + 2), default=0.03 * height) if above else y1
    bottom = y0 if above else min((b[1] for b in over if b[1] >= y1 - 2), default=0.97 * height)
    text = [li.box for n, li in enumerate(lines) if body[n] and not li.turn]
    left, right = 0.03 * width, 0.97 * width
    if len(text) >= FEW:  # past them a scan may have the edge of the paper, or of the next page
        edges = _joined([caption.box, *text])
        left, right = max(left, edges[0] - 0.06 * width), min(right, edges[2] + 0.06 * width)
    for b in stops:  # the text of another column
        if b[1] < bottom - 2 and b[3] > top + 2 and _across(b, caption.box) <= 0:
            left, right = (max(left, b[2]), right) if b[2] <= x0 else (left, min(right, b[0]))
    return left, top + 1, right, bottom - 1


def _read(page: Page, scale: float) -> Iterator[Tuple[int, List[_Line], List[_Line], List[bool], List[_Caption]]]:
    """The captions of a page, by how they are read: its lines as they are and in the page turned, which of them are text, and the captions."""
    seen = (page.width * scale, page.height * scale)
    every = _lines(page, scale)
    for turn in sorted({li.turn for li in every if LABEL_RE.match(page.text, li.start, li.end)}):
        lines = [li._replace(box=_turned(li.box, turn, *seen), turn=0 if li.turn == turn else li.turn or 9) for li in every]
        body = _bodies(page, every, lines, seen[::-1] if turn else seen, seen[1])
        found = _captions(page, lines, body)
        if len(found) <= MANY or sum(bool(LISTED_RE.search(page.text[c.start:c.end])) for c in found) <= 0.5 * len(found):
            yield turn, every, lines, body, found


def _scale(page: Page) -> float:
    return min(1.0, TALL / max(page.width, page.height, 1))


def captions(page: Page) -> List[Tuple[int, int]]:
    """Where the captions of figures are in the text of a page, without looking at the file: those of `pictures`, and of figures that it does not find."""
    if not labels(page):
        return []
    return [(c.start, c.end) for *_, some in _read(page, _scale(page)) for c in some if not TABLE_RE.match(page.text, c.start)]


def _find(file: Path, page: Page) -> List[Dict[str, Any]]:
    scale = _scale(page)
    seen = (page.width * scale, page.height * scale)
    found: List[Dict[str, Any]] = []
    images: Optional[List[Box]] = None
    marks: Optional[np.ndarray] = None
    for turn, every, lines, body, captions in _read(page, scale):
        size = seen[::-1] if turn else seen
        if images is None:
            images = [_scaled(i, scale) for i in pdf.images_on(file, page.num)]
        here = _whole([b for b in (_turned(i, turn, *seen) for i in images) if not any(_over(b, c.box) for c in captions)])
        boxes = [_of_file(c, captions, here) for c in captions]
        left = [n for n, c in enumerate(captions) if not boxes[n] and not TABLE_RE.match(page.text, c.start)]
        if left and len(captions) <= MANY:
            if marks is None:
                marks = _marks(pdf.ink_of(file, page.num, scale))
            view = np.rot90(marks, -turn)
            taken = {n for c in captions for n in c.lines}
            # All the captions of a page are on the same side of their figures.
            sides = [[_printed(view, _room(size, lines, body, captions[n], taken, above)) for n in left] for above in (True, False)]
            best = max(sides, key=lambda side: (sum(b is not None for b in side), sum((b[2] - b[0]) * (b[3] - b[1]) for b in side if b)))
            words = [_turned(_scaled(w, scale), turn, *seen) for w in _words(page, [li for n, li in enumerate(every) if not body[n] and n not in taken])]
            for n, box in zip(left, best):
                boxes[n] = _with_words(box, words, [c.box for c in captions]) if box else None
        for c, box in zip(captions, boxes):
            if box:
                found.append({"caption": [c.start, c.end], "box": [round(v, 1) for v in _scaled(_back(box, turn, *seen), 1 / scale)], "turn": turn})
    return found


class _Same:
    """A page, at which the cache does not look: its text and its file say whether it is the same."""

    def __init__(self, page: Page):
        self.page = page

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _Same)

    def __hash__(self) -> int:
        return 0


@lru_cache(maxsize=512)
def _pictures(file: Path, _changed: int, _num: int, _text: str, same: _Same) -> List[Dict[str, Any]]:
    return _find(file, same.page)


def turn_of(page: Page, start: int, end: int) -> int:
    """How a passage is read: 1 when upwards, -1 when downwards, and 0 as most."""
    turns = [li.turn for li in _lines(page, 1) if li.start < end and li.end > start]
    return max(turns, key=turns.count) if turns else 0


def labels(page: Page) -> List[int]:
    """Where a caption may begin in the text of a page. Most have none, and to look for a figure takes a while."""
    return [m.start() for m in re.finditer(r"(?m)^", page.text) if LABEL_RE.match(page.text, m.start())]


def pictures(file: Path, page: Page) -> List[Dict[str, Any]]:
    """
    The figures of a page that have a caption: where this is in its text (`caption`), where the figure is in the page (`box`), and whether both are
    read upwards (`turn` 1) or downwards (-1).
    """
    if not labels(page):
        return []
    try:
        return _pictures(file, file.stat().st_mtime_ns, page.num, page.text, _Same(page))
    except (OSError, ValueError):
        return []
