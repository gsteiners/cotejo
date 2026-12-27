"""The pictures of an EPUB: where each one comes in the text of its page, how large it is, and its bytes.

`epub.py` keeps the text of a book without its HTML, so this reads the HTML of a chapter again, with the same reader, when the chapter is about to
be shown. Nothing is stored. A page whose text is not the one that was read has none, as their places would be wrong. A picture is

  at      the offset, in the text of the page, of the paragraph it comes before, or the length of the text when it is after all of it
  inline  whether it is in the middle of a line, as a letter or a formula is: then `at` is its place in the line
  width, height  in pixels, 16 to an `em`, as the book asks for or as the picture is
  alt     what the book says that it is, if it says
  name    its file inside the book
  caption where its caption begins and ends in the text of the page, or None (`_captions`)

Of the style sheets only `width` counts, which most books use to say how large a picture is. Drawings made in the HTML itself (`<svg>` without a
picture inside) are left out, and so are the ones of a point or two, which only make space.

The reader of the tablet has the same rules, in `pack/pictures.py` and `pack/looks.py`: a change to one goes to both. Only there a
width also follows how large the book has its letters, which here are always of one size, and only here there are captions.
"""

import posixpath
import re
import zipfile
import zlib
from bisect import bisect_left
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional, Sequence, Set, Tuple
from urllib.parse import unquote
from xml.etree import ElementTree

from app.services import epub
from app.services.pages import Page

LETTER = 100  # pixels: a picture in the middle of a line is part of it only up to this height
SPACE = 4
WIDE = 36  # em: about how wide the text is, for a width said as a part of it
HEAD = 1 << 16  # what is read of a picture to know its size, before all of it
ORNAMENT = 50  # pixels: what is smaller has no caption
LONGEST = 2500  # characters of a caption
LABELLED = 600  # and of one that is known only by how it begins
CAPTION_RE = re.compile(r"caption|legend|pie-?(?:de-?)?foto|(?:^|[-_])(?:f|fig|img|photo|t|tab|map)-?cap(?![a-z])", re.I)  # in the name of a class
LABEL_RE = re.compile(
    r"\W*(?:fig(?:ura|ure)?s?|abb(?:ildung)?|imagem|imagen|image|ilustra(?:ção|ción)|illustration|gravura|grabado|foto(?:grafia|grafía)?|photo(?:graph)?|mapa?|carte|karte|plate|prancha|planche|lámina"
    r"|quadro|cuadro|tab(?:ela|la|le|leau)?|gr[áa]fico|graph|chart)\b\.?\s*(?:[A-Z]{1,2}[.-]?)?\d[\d.\-–]*", re.I)
TYPES = {"png": "image/png", "gif": "image/gif", "jpg": "image/jpeg", "webp": "image/webp", "svg": "image/svg+xml"}
UNREADABLE = (zipfile.BadZipFile, zlib.error, KeyError, StopIteration, ElementTree.ParseError, OSError, ValueError, RuntimeError, NotImplementedError)


# ---------------------------------------------------------------------------- the size of a picture

def size_of(data: bytes) -> Optional[Tuple[str, int, int]]:
    """The type of a picture and its size, from how its bytes begin; None when they do not say."""
    def number(at: int, length: int, order: Any = "big") -> int:
        return int.from_bytes(data[at:at + length], order)

    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png", number(16, 4), number(20, 4)
    if data[:4] == b"GIF8":
        return "gif", number(6, 2, "little"), number(8, 2, "little")
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        if data[12:16] == b"VP8X":
            return "webp", number(24, 3, "little") + 1, number(27, 3, "little") + 1
        if data[12:16] == b"VP8L":
            bits = number(21, 4, "little")
            return "webp", (bits & 0x3FFF) + 1, (bits >> 14 & 0x3FFF) + 1
        return "webp", number(26, 2, "little") & 0x3FFF, number(28, 2, "little") & 0x3FFF
    if data[:2] == b"\xff\xd8":
        at = 2
        while at + 9 <= len(data):
            kind = data[at + 1]
            if data[at] != 0xFF or kind == 0xFF:
                at += 1
            elif kind == 1 or 0xD0 <= kind <= 0xD8:
                at += 2
            elif 0xC0 <= kind <= 0xCF and kind not in (0xC4, 0xC8, 0xCC):
                return "jpg", number(at + 7, 2), number(at + 5, 2)
            else:
                at += 2 + number(at + 2, 2)
        return None
    first = re.search(rb"<([A-Za-z][\w:-]*)[^>]*>", re.sub(rb"<!--.*?-->", b"", data, flags=re.S))
    if first and first[1] in (b"svg", b"svg:svg"):  # and not a chapter that has a drawing
        tag = first[0].decode("utf-8", "replace")
        sides = [_pixels((re.search(rf"""\s{side}\s*=\s*["']([^"']*)""", tag) or ["", ""])[1]) for side in ("width", "height")]
        box = re.search(r"""\sviewBox\s*=\s*["']\s*[-\d.e]+[\s,]+[-\d.e]+[\s,]+(\d+\.?\d*)[\s,]+(\d+\.?\d*)""", tag)
        width, height = sides if all(sides) else (float(box[1]), float(box[2])) if box else (600, 400)
        return "svg", round(width), round(height)
    return None


def _pixels(said: str) -> float:
    """What an attribute asks for, or 0 when it is not in pixels."""
    found = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(?:px)?\s*", said)
    return float(found[1]) if found else 0


def _length(said: str) -> float:
    """What a style sheet asks for, in pixels, or 0 when it is not a length."""
    m = re.fullmatch(r"(\d+\.?\d*|\.\d+)(em|rem|ex|ch|px|pt|pc|in|cm|mm|%)", said)
    return 16 * float(m[1]) * {"em": 1, "rem": 1, "ex": 1 / 2, "ch": 1 / 2, "px": 1 / 16, "pt": 1 / 12, "pc": 1, "in": 6, "cm": 2.36, "mm": 0.236, "%": WIDE / 100}[m[2]] if m else 0


# ---------------------------------------------------------------------------- the style sheets

class _Element(NamedTuple):
    tag: str
    classes: frozenset
    id: str
    style: str
    parent: Optional["_Element"]


class _Part(NamedTuple):
    tag: str
    classes: frozenset
    id: str


class _Rule(NamedTuple):
    chain: List[Tuple[str, _Part]]  # from the element outwards, each with how it is joined to the next: " " or ">"
    weight: Tuple[int, int, int]
    width: str
    strong: bool


def _part(text: str) -> Optional[_Part]:
    if not re.fullmatch(r"(?:\*|[\w-]+)?(?:[.#][\w-]+)*", text) or not text:
        return None  # of a state, of an attribute or of what comes before it: rare, and left out
    ids = re.findall(r"#([\w-]+)", text)
    return _Part(re.match(r"[\w-]*", text)[0].lower(), frozenset(re.findall(r"\.([\w-]+)", text)), ids[0] if ids else "")


def _width_in(body: str) -> Tuple[str, bool]:
    """The width that a list of properties asks for, and whether it says that it is important."""
    found = ("", False)
    for one in body.split(";"):
        name, _, value = one.partition(":")
        value = value.strip().lower()
        if name.strip().lower() == "width" and value:
            strong = value.endswith("!important")
            if strong or not found[1]:
                found = (value.removesuffix("!important").strip(), strong)
    return found


def _rules(css: str) -> List[_Rule]:
    """Those that say a width."""
    rules: List[_Rule] = []
    css = re.sub(r"/\*.*?\*/|<!--|-->", " ", css, flags=re.S)
    start, begin, depth, head = 0, 0, 0, ""
    for m in re.finditer(r"[{}]", css):
        if m[0] == "{":
            if not depth:
                head, begin = css[start:m.start()].rpartition(";")[2].strip(), m.end()
            depth += 1
            continue
        if not depth:
            continue
        depth -= 1
        if depth:
            continue
        body, start = css[begin:m.start()], m.end()
        if head.startswith("@"):
            if re.fullmatch(r"@media\s+(?:only\s+)?(?:all|screen)", head, re.I):
                rules += _rules(body)
            continue
        width, strong = _width_in(body)
        for one in head.split(",") if width else ():
            words = re.sub(r"\s*>\s*", " > ", one.strip()).split()
            parts = [_part(w) for w in reversed(words) if w != ">"]
            if not parts or not all(parts):
                continue
            joins = [" "] * len(parts)
            seen = 0
            for word in reversed(words):
                if word == ">":
                    joins[seen - 1] = ">"
                else:
                    seen += 1
            rules.append(_Rule(list(zip(joins, parts)), (sum(bool(p.id) for p in parts), sum(len(p.classes) for p in parts), sum(bool(p.tag) for p in parts)), width, strong))
    return rules


def _fits(chain: Sequence[Tuple[str, _Part]], el: Optional[_Element]) -> bool:
    join, part = chain[0]
    if not el or (part.tag and part.tag != el.tag) or not part.classes <= el.classes or (part.id and part.id != el.id):
        return False
    if len(chain) == 1:
        return True
    up = el.parent
    while up:
        if _fits(chain[1:], up):
            return True
        up = up.parent if join == " " else None
    return False


def _width_of(el: _Element, rules: Sequence[_Rule]) -> str:
    width, strong = _width_in(el.style)
    found = [(r.strong, r.weight, n, r.width) for n, r in enumerate(rules) if (r.strong and not strong or not width) and _fits(r.chain, el)]
    return max(found)[3] if found else width


# ---------------------------------------------------------------------------- the pages

class _Reader(epub._Reader):
    """The one of `epub.py`, that also keeps the pictures it goes past."""

    def __init__(self, num: int, name: str):
        super().__init__(num, name)
        self.images: List[Dict[str, Any]] = []
        self._path: List[_Element] = []  # those of `_open`, one by one
        self._alone: List[Dict[str, Any]] = []  # those of this paragraph, while no text comes after them
        self.said: List[Tuple[int, Optional[_Element]]] = []  # where each piece of text begins, and what it is in

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        a = {k: v or "" for k, v in attrs}
        if tag in epub.BLOCKS or tag == "br":
            self._alone = []
        depth = len(self._open)
        super().handle_starttag(tag, attrs)
        el = _Element(tag, frozenset(a.get("class", "").split()), a.get("id", ""), a.get("style", ""), self._path[-1] if self._path else None)
        source = a.get("xlink:href") or a.get("href") if tag == "image" else a.get("src") if tag == "img" and not self._skip else ""
        if source:
            at = len(self.text.rstrip(" "))
            picture = {"at": at, "alone": not at or self.text[at - 1] == "\n", "source": source, "element": el, **{k: a.get(k, "") for k in ("width", "height", "alt")}}
            self.images.append(picture)
            if picture["alone"]:
                self._alone.append(picture)
        if len(self._open) > depth:
            self._path.append(el)

    def handle_endtag(self, tag: str) -> None:
        if tag in epub.BLOCKS:
            self._alone = []
        super().handle_endtag(tag)
        del self._path[len(self._open):]

    def handle_data(self, data: str) -> None:
        before = len(self.text)
        super().handle_data(data)
        if self.text[before:].strip():
            self.said.append((before, self._path[-1] if self._path else None))
            for picture in self._alone:
                picture["alone"] = False
            self._alone = []


def _beside(name: str, address: str) -> str:
    """The file that an address written in another one leads to."""
    return posixpath.normpath(posixpath.join(posixpath.dirname(name), unquote(address.partition("#")[0])))


def _sheets(z: zipfile.ZipFile, name: str, html: str) -> List[_Rule]:
    """What the style sheets of a page say, in their order."""
    names = set(z.namelist())

    def of(file: str, inside: int = 0) -> List[_Rule]:
        if file not in names or inside > 3:
            return []
        css = epub.text_of(z, file)
        imported = [r for m in re.finditer(r"""@import\s+(?:url\(\s*)?["']?([^"')\s;]+)""", css) for r in of(_beside(file, m[1]), inside + 1)]
        return imported + _rules(css)

    body = re.search(r"<body\b", html, re.I)
    rules: List[_Rule] = []
    for m in re.finditer(r"<link\b[^>]*>|<style\b[^>]*>(.*?)</style>", html[:body.start()] if body else html, re.I | re.S):
        if m[1] is not None:
            rules += _rules(m[1])
        elif re.search(r"""rel\s*=\s*["']?stylesheet""", m[0], re.I) and (href := re.search(r"""href\s*=\s*["']([^"']+)""", m[0], re.I)):
            rules += of(_beside(name, href[1]))
    return rules


def _look(z: zipfile.ZipFile, name: str) -> Optional[Tuple[str, int, int]]:
    try:
        with z.open(name) as f:
            start = f.read(HEAD)
            return size_of(start) or size_of(start + f.read(epub.MAX_FILE))
    except UNREADABLE:
        return None  # it is not there, or cannot be read


def _around(el: Optional[_Element]) -> List[_Element]:
    """An element and those it is in, from the inside out."""
    found = []
    while el:
        found.append(el)
        el = el.parent
    return found


def _captions(text: str, said: Sequence[Tuple[int, Optional[_Element]]], found: Sequence[Tuple[Dict[str, Any], _Element]]) -> None:
    """
    Gives each picture its caption: the paragraph beside it that the book marks as one, by its tag or by the name of its class, or that begins as one
    (`Figura 3`). Most come after the picture. Where there is one on each side, it is that in the same box as the picture and, when both are as close,
    the one before, unless it is already of another picture. Pictures one after the other share theirs. A book that marks its captions in no way has none.
    """
    begins = [at for at, _ in said]

    def boxes(at: int) -> List[_Element]:
        n = bisect_left(begins, at)
        return _around(said[n][1]) if n < len(said) else []

    def holder(at: int, end: int, outside: Sequence[_Element]) -> Optional[Tuple[Optional[_Element], int]]:
        """What says that this paragraph is a caption, None if only its words do, and how many boxes it shares with the picture."""
        inside = [el for el in boxes(at) if not any(el is o for o in outside)]
        shared = len(boxes(at)) - len(inside)
        by_name = [el for el in inside if el.tag in ("figcaption", "caption") or any(CAPTION_RE.search(c) for c in el.classes)]
        if by_name:
            return by_name[-1], shared
        return (None, shared) if end - at <= LABELLED and LABEL_RE.match(text, at, end) else None

    places = {p["at"] for p, _ in found}
    taken: Set[int] = set()
    last: Tuple[int, Any] = (-1, None)
    for p, el in found:
        if p["inline"] or min(p["width"], p["height"]) < ORNAMENT:
            continue
        at = p["at"]
        if at == last[0]:
            p["caption"] = last[1]
            continue
        outside, options = _around(el), []
        end = text.find("\n", at)
        end = len(text) if end < 0 else end
        if at < end and (after := holder(at, end, outside)):
            while end + 1 < len(text) and end + 1 not in places:  # its other paragraphs, as the one that says whose the picture is
                stop = text.find("\n", end + 1)
                stop = len(text) if stop < 0 else stop
                more = holder(end + 1, stop, outside)
                if not more or not more[0] or stop - at > LONGEST:
                    break
                end = stop
            options.append((after[1], 0, at, end))
        end = len(text[:at].rstrip())
        start = text.rfind("\n", 0, end) + 1
        if start < end and start not in taken and (before := holder(start, end, outside)):
            while start and before[0]:
                up = text.rfind("\n", 0, start - 1) + 1
                if up in taken or start in places or end - up > LONGEST or not any(el is before[0] for el in boxes(up)):
                    break
                start = up
            options.append((before[1], 1, start, end))
        if options:
            _, _, start, end = max(options)
            p["caption"] = [start, end]
            taken.update(start + m.start() for m in re.finditer(r"(?m)^", text[start:end]))
        last = at, p["caption"]


def _find(z: zipfile.ZipFile, num: int, text: str) -> List[Dict[str, Any]]:
    name = epub.spine_of(z)[num - 1]
    html = epub.text_of(z, name)
    if not re.search(r"<im(?:g|age)\b", html, re.I):
        return []  # most chapters, and reading a long one takes a second
    page = _Reader(num, name)
    page.feed(html)
    page.close()
    if page.text != text or not page.images:
        return []
    rules = _sheets(z, name, html)
    found: List[Dict[str, Any]] = []
    of: List[_Element] = []
    for p in page.images:
        source = _beside(name, p["source"])
        kind, own_width, own_height = _look(z, source) or ("", 0, 0)
        if min(own_width, own_height) < SPACE:
            continue
        said = _width_of(p["element"], rules)
        box = p["element"].parent
        if said == "100%" and box and box.tag != "body":  # of a box, which may have a width of its own
            said = _width_of(box, rules) or said
        width, height = _pixels(p["width"]), _pixels(p["height"])
        if asked := _length(said):  # what the style sheet says of the width counts more
            width, height = asked, 0
        if width and not height:
            height = own_height * width / own_width
        elif height and not width:
            width = own_width * height / own_height
        if min(width, height) < SPACE:
            width, height = own_width, own_height
        inline = not p["alone"] and height <= LETTER
        at = min(p["at"], len(text))
        if not inline and 0 < at < len(text) and text[at - 1] != "\n":  # a large one in a paragraph comes after it
            at = text.find("\n", at) + 1 or len(text)
        alt = p["alt"].strip()
        found.append({"at": at, "inline": inline, "width": round(width), "height": round(height), "alt": "" if alt.lower() in ("image", "img") else alt, "name": source, "caption": None})
        of.append(p["element"])
    both = sorted(zip(found, of), key=lambda b: b[0]["at"])  # those moved to after their paragraph; the others keep their order
    _captions(text, page.said, both)
    return [p for p, _ in both]


@lru_cache(maxsize=64)
def _pictures(file: Path, _changed: int, num: int, text: str) -> List[Dict[str, Any]]:
    with zipfile.ZipFile(file) as z:
        return _find(z, num, text)


def pictures(file: Path, num: int, text: str) -> List[Dict[str, Any]]:
    """Those of page `num`, whose text is `text`. A book that can no longer be read has none: its text is enough to read it."""
    try:
        return _pictures(file, file.stat().st_mtime_ns, num, text)
    except (*UNREADABLE, IndexError):
        return []


def captions(file: Path, page: Page) -> List[Tuple[int, int]]:
    """Where the captions of its pictures are in the text of a page."""
    return sorted({(p["caption"][0], p["caption"][1]) for p in pictures(file, page.num, page.text) if p["caption"]})


def picture(file: Path, name: str) -> Tuple[bytes, str]:
    """The bytes of a picture and its type. Nothing else of the book is given."""
    try:
        with zipfile.ZipFile(file) as z:
            data = z.read(name) if z.getinfo(name).file_size <= epub.MAX_FILE else b""
    except UNREADABLE as e:
        raise ValueError("Não consegui ler esta figura do EPUB.") from e
    if not (known := size_of(data)):
        raise ValueError("Não consegui ler esta figura do EPUB.")
    return data, TYPES[known[0]]
