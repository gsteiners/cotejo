"""Sets a book as a printer would: justified lines, running heads, the numbers of the pages, notes at the foot or at the end, and a picture with its caption.

It knows nothing of Cotejo. In a text, `*words*` are in italics and `^12^` calls a note. The same text always gives the same bytes.
"""

import re
from dataclasses import dataclass, field
from typing import Dict, List, Sequence, Tuple, Union

import pymupdf

WIDTH, HEIGHT, LEFT, RIGHT, BOTTOM = 330, 500, 38, 292, 446
TEXT, NOTE = (10.2, 13.8), (7.6, 9.4)  # the size of the type, and from one line to the next
ROMAN, ITALIC, BOLD = (pymupdf.Font(name) for name in ("tiro", "tiit", "tibo"))

Piece = Tuple[pymupdf.Font, str, float, float]  # the font, the letters, their size, and how much they are raised
Word = List[Piece]


@dataclass
class Figure:
    picture: bytes
    caption: str
    height: float = 135


@dataclass
class Paragraph:
    text: str
    notes: Dict[int, str] = field(default_factory=dict)  # those it calls, for the foot of the page
    small: bool = False  # a note or a reference, in a page of them


Chapter = Tuple[str, Sequence[Union[Paragraph, Figure]]]


def _words(text: str, size: float) -> List[Word]:
    """Each with its pieces together, so that the number of a note stays with the word that calls it."""
    found: List[Word] = [[]]
    for part in re.split(r"(\*[^*]+\*|\^\d+\^)", text):
        if re.fullmatch(r"\^\d+\^", part):
            found[-1].append((ROMAN, part[1:-1], size * 0.62, size * 0.36))
            continue
        italic = len(part) > 2 and part[0] == part[-1] == "*"
        for n, letters in enumerate(part.strip("*").split(" ") if italic else part.split(" ")):
            if n:
                found.append([])
            if letters:
                found[-1].append((ITALIC if italic else ROMAN, letters, size, 0))
    return [w for w in found if w]


def _wide(word: Word) -> float:
    return sum(font.text_length(letters, size) for font, letters, size, _ in word)


def _lines(text: str, size: float, indent: float) -> List[List[Word]]:
    space, lines, line, used = ROMAN.text_length(" ", size), [], [], indent
    for word in _words(text, size):
        wide = _wide(word)
        if line and used + wide > RIGHT - LEFT:
            lines.append(line)
            line, used = [], 0
        line.append(word)
        used += wide + space
    return [*lines, line]


class _Press:
    def __init__(self, title: str, first: int):
        self.title, self.number, self.head = title, first, ""
        self.doc, self.toc = pymupdf.open(), []
        self.page = self.ink = None
        self.y, self.foot = 0.0, []

    def line(self, x: float, y: float, text: str, size: float, font: pymupdf.Font = ROMAN, right: bool = False) -> None:
        self.ink.append((x - font.text_length(text, size) if right else x, y), text, font=font, fontsize=size)

    def set(self, lines: List[List[Word]], y: float, size: float, pitch: float, indent: float) -> float:
        for n, line in enumerate(lines):
            x = LEFT + (0 if n else indent)
            last = n == len(lines) - 1 or len(line) < 2
            gap = ROMAN.text_length(" ", size) if last else (RIGHT - x - sum(map(_wide, line))) / (len(line) - 1)
            for word in line:
                for font, letters, letter_size, rise in word:
                    self.ink.append((x, y - rise), letters, font=font, fontsize=letter_size)
                    x += font.text_length(letters, letter_size)
                x += gap
            y += pitch
        return y

    def close(self) -> None:
        if self.page is None:
            return
        size, pitch = NOTE
        y = HEIGHT - 38 - sum(map(len, self.foot)) * pitch
        if self.foot:
            self.page.draw_line((LEFT, y - 10), (LEFT + 70, y - 10), width=0.4)
        for lines in self.foot:
            y = self.set(lines, y, size, pitch, 8)
        self.ink.write_text(self.page)
        self.foot, self.page = [], None

    def open(self, heading: str = "") -> None:
        self.close()
        self.page = self.doc.new_page(width=WIDTH, height=HEIGHT)
        self.ink = pymupdf.TextWriter(self.page.rect)
        if heading:
            self.head, self.y = heading, 118
            self.toc.append([1, heading, len(self.doc)])
            self.line(LEFT, 82, heading, 15, BOLD)
            if len(self.doc) > 1:  # below the notes, as where a chapter begins there is no running head
                self.line((LEFT + RIGHT + ROMAN.text_length(str(self.number), 8.5)) / 2, HEIGHT - 20, str(self.number), 8.5, right=True)
        elif self.number % 2:
            self.line(RIGHT, 34, str(self.number), 8.5, right=True)
            self.line(RIGHT - 28, 34, self.head, 8.5, ITALIC, right=True)
            self.y = 62
        else:
            self.line(LEFT, 34, str(self.number), 8.5)
            self.line(LEFT + 28, 34, self.title, 8.5, ITALIC)
            self.y = 62
        self.number += 1

    def room(self, height: float) -> bool:
        return self.y + height + sum(map(len, self.foot)) * NOTE[1] <= BOTTOM

    def paragraph(self, p: Paragraph) -> None:
        size, pitch = NOTE if p.small else TEXT
        indent = 8 if p.small else 14
        lines = _lines(p.text, size, indent)
        notes = [_lines(f"{n}. {text}", NOTE[0], 8) for n, text in p.notes.items()]
        if not self.room(len(lines) * pitch + sum(map(len, notes)) * NOTE[1]):
            self.open()
        self.foot += notes
        self.y = self.set(lines, self.y, size, pitch, indent) + (2 if p.small else 1)

    def figure(self, f: Figure) -> None:
        caption = _lines(f.caption, NOTE[0] + 0.8, 0)
        if not self.room(f.height + 24 + len(caption) * NOTE[1]):
            self.open()
        self.page.insert_image(pymupdf.Rect(LEFT + 8, self.y, RIGHT - 8, self.y + f.height), stream=f.picture)
        for xref, name in [(image[0], image[7]) for image in self.page.get_images()]:  # PyMuPDF gives it a name by chance, and no two books would be equal
            for stream in self.page.get_contents():
                self.doc.update_stream(stream, self.doc.xref_stream(stream).replace(name.encode(), b"Figure"))
            kind, where = self.doc.xref_get_key(self.page.xref, "Resources")
            at, key = (int(where.split()[0]), "XObject") if kind == "xref" else (self.page.xref, "Resources/XObject")
            self.doc.xref_set_key(at, key, f"<</Figure {xref} 0 R>>")
        self.y = self.set(caption, self.y + f.height + 14, NOTE[0] + 0.8, 11, 0) + 12


def printed(title: str, front: Sequence[str], chapters: Sequence[Chapter], first: int = 12) -> bytes:
    """A book. `front` is what its first page says: the title, the author, the publisher and the rest. The first chapter begins at page `first`, which the page itself does not say."""
    press = _Press(title, first - 1)
    press.open(front[0])
    press.toc.clear()
    for n, text in enumerate(front[1:]):
        press.y = press.set(_lines(text, *((13, 0) if n == 0 else (9.5, 0))), press.y, 13 if n == 0 else 9.5, 14, 0) + 10
    for heading, content in chapters:
        press.open(heading)
        for c in content:
            press.figure(c) if isinstance(c, Figure) else press.paragraph(c)
    press.close()
    press.doc.set_toc(press.toc)
    press.doc.set_page_labels([{"startpage": 0, "prefix": "", "style": "D", "firstpagenum": first - 1}])
    press.doc.set_metadata({"title": front[0], "author": front[1]})
    press.doc.subset_fonts()
    return press.doc.tobytes(garbage=3, deflate=True, deflate_fonts=True, no_new_id=True)


def stage_plan() -> bytes:
    """The plan of a stage, as it would be in a book of then: the curtain, the wings, the boxes of the prompter and of the lamps."""
    doc = pymupdf.open()
    page = doc.new_page(width=264, height=150)
    page.draw_rect(page.rect, color=None, fill=(0.95, 0.92, 0.84))
    for box in ((30, 16, 234, 96), (116, 96, 148, 108), (196, 22, 228, 40)):
        page.draw_rect(pymupdf.Rect(box), color=(0.25, 0.2, 0.15), width=1.2)
    for n in range(4):  # the painted cloths, one behind the other
        for x in (36, 176):
            page.draw_line((x, 32 + n * 15), (x + (18 if x < 100 else 14), 36 + n * 15), color=(0.45, 0.35, 0.25), width=2)
    page.draw_bezier((30, 96), (90, 112), (174, 112), (234, 96), color=(0.25, 0.2, 0.15), width=1.2)
    for n in range(5):  # the benches
        page.draw_line((62 - n * 4, 118 + n * 6), (202 + n * 4, 118 + n * 6), color=(0.6, 0.55, 0.45), width=0.8)
    for x, y, letter in ((129, 105, "A"), (208, 34, "B"), (128, 60, "C")):
        page.insert_text((x, y), letter, fontsize=8, color=(0.25, 0.2, 0.15))
    return page.get_pixmap(matrix=pymupdf.Matrix(3, 3)).tobytes("png")
