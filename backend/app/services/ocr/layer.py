"""The invisible text of a scanned PDF: taking out the one it has and writing another, in a copy. What is seen must not change by one point.

Scanners hide the text in two ways: written in a mode that paints nothing, or painted first, with the picture over it. The second looks like any other
text to who reads the file, so nothing here depends on how it was hidden: a page is drawn with its text and without it, and if the two are not the same,
some of it is seen, and the file is refused (`look`) or, when the user chose the pages, only that one is left out. A page with no picture and its text in sight,
as the cover that a library adds, is left as it is.

`make` writes the copy, `rewrite` puts in it what the user said of some words (`fixes.py`), and `differences` compares it with the original, object by object: nothing may have changed but the text of the pages done again.

The text goes word by word, each stretched over its place in the picture, in Times, which no program needs to have inside the file. Its letters are those of
Windows-1252, enough for the languages the program reads; of another letter goes the one without its accent.

It opens and saves files of hundreds of megabytes, so it is only called in another process, by `queue.py`.
"""

import hashlib
import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Container, Dict, Iterator, List, Mapping, NamedTuple, Optional, Sequence, Set, Tuple

import pymupdf

from app.services import pdf
from app.services.ocr import fixes, readers, vote

WIDTH, SPREAD_WIDTH = 2400, 3200  # points: two pages of a book in one picture need more
SEEN_WIDTH = 700  # to compare what is seen
FONT = "CotejoText"
TEXT = frozenset(b"BT ET Tj TJ ' \" Td TD Tm T* Tf Tc Tw Tz TL Ts Tr".split())
SHOWN = frozenset(b"Tj TJ ' \"".split())
TOKEN_RE = re.compile(rb"[\0\t\n\f\r ]+|%[^\r\n]*|<<|>>|<[^<>]*>|[\[\]{})]|/[^\0\t\n\f\r ()<>\[\]{}/%]*|(?P<string>\()|(?P<word>[^\0\t\n\f\r ()<>\[\]{}/%]+)")
STRING_RE = re.compile(rb"\\.|[()]", re.S)
OPERAND_RE = re.compile(rb"[-+.\d]|(?:true|false|null)$")
INLINE_END_RE = re.compile(rb"[\0\t\n\f\r ]EI(?=[\0\t\n\f\r ]|$)")

VISIBLE = "Este PDF tem texto que se vê sobre a imagem, na página {}. Tirar o texto antigo apagaria uma parte da página."
NO_PICTURE = "A página {} não é uma imagem: o texto dela não veio de um OCR."
STRANGE = "O texto da página {} está guardado de um modo que ainda não sei refazer."


class Refused(ValueError):
    """No copy of this file is to be made, or offered; the message is for the user."""


class Look(NamedTuple):
    pages: int
    todo: List[int]  # the pages whose text is to be done again; the others stay as they are
    left: Dict[int, str] = {}  # of those that were asked for, the ones that cannot be done, and why


# --------------------------------------------------------------------------- the text a page has


def _operators(stream: bytes) -> Iterator[Tuple[bytes, int, int]]:
    """Each operator of a page, with where it begins, operands included, and where it ends."""
    at, begins, size = 0, None, len(stream)
    while at < size:
        token = TOKEN_RE.match(stream, at)
        if not token:  # a lost sign
            at += 1
            continue
        start, at = at, token.end()
        if token["string"]:
            depth = 1
            while depth and (found := STRING_RE.search(stream, at)):
                at = found.end()
                depth += {b"(": 1, b")": -1}.get(found[0], 0)
            if depth:
                at = size
        elif token[0][:1] in b"\0\t\n\f\r %":
            continue
        begins = start if begins is None else begins
        word = token["word"]
        if not word or OPERAND_RE.match(word):
            continue
        if word == b"ID" and (end := INLINE_END_RE.search(stream, at)):  # the points of a small image, among the operators
            word, at = b"EI", end.end()
        yield word, begins, at
        begins = None


def without_text(stream: bytes) -> bytes:
    """The same page with no text, closed in itself, so that what is written after it begins from nothing."""
    kept, depth = [], 0
    for word, start, end in _operators(stream):
        if word in TEXT:
            continue
        if word == b"Q":
            if not depth:  # one too many, which readers ignore
                continue
            depth -= 1
        elif word == b"q":
            depth += 1
        kept.append(stream[start:end])
    return b"q\n" + b"\n".join(kept) + b"\nQ" * (depth + 1) + b"\n"


def _shows_text(stream: bytes) -> bool:
    return b"BT" in stream and any(word in SHOWN for word, _, _ in _operators(stream))


def _seen(page: Any) -> bytes:
    zoom = SEEN_WIDTH / page.rect.width
    return page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False, annots=False).samples


def _covered(page: Any) -> bool:
    """Whether the text of a page is not seen: without it the page is the same."""
    doc = page.parent
    pdf._lighten(doc, page, SEEN_WIDTH / page.rect.width)
    before = _seen(page)
    _put(doc, page, without_text(page.read_contents()))
    return before == _seen(doc[page.number])


def _hidden(page: Any) -> bool:
    """Whether all of it is in the mode that paints nothing."""
    modes = {t["type"] for t in page.get_texttrace()}
    return bool(modes) and modes <= {3}


def _cannot(page: Any) -> str:
    """Why the text of a page cannot be done again."""
    doc, stream, num = page.parent, page.read_contents(), page.number + 1
    if not _is_picture(page) and not (_shows_text(stream) and _hidden(page)):
        return NO_PICTURE.format(num)
    if any(_shows_text(doc.xref_stream(x[0]) or b"") for x in page.get_xobjects()):
        return STRANGE.format(num)
    if _shows_text(stream) and not _hidden(page) and not _covered(page):
        return VISIBLE.format(num)
    return ""


def look(file: Path, asked: Optional[Sequence[int]] = None) -> Look:
    """
    Which pages can be done again: of the whole book or, with `asked`, of these alone. Raises `Refused` when the file cannot. In a whole book one page is enough
    for that, but for those that are no picture, which stay as they are; of the pages that were chosen, only it is left out.
    """
    with pdf._open(file) as doc, pdf._lock:
        if doc.metadata.get("encryption"):
            raise Refused("Este PDF está protegido, e uma cópia dele perderia a proteção.")
        if doc.get_sigflags() > 0:
            raise Refused("Este PDF tem uma assinatura digital, que qualquer mudança invalida.")
        todo, left = [], {}
        for num in range(1, doc.page_count + 1) if asked is None else sorted(n for n in set(asked) if 1 <= n <= doc.page_count):
            why = _cannot(doc[num - 1])
            if not why:
                todo.append(num)
            elif asked is not None:
                left[num] = why
            elif why != NO_PICTURE.format(num):
                raise Refused(why)
        if asked is not None:
            return Look(doc.page_count, todo, left)
        if not todo:
            raise Refused("As páginas deste PDF não são imagens: o texto dele não veio de um OCR.")
        return Look(doc.page_count, todo)


def _is_picture(page: Any) -> bool:
    return pdf.covered_by_images(page) > pdf.SCANNED


def picture(file: Path, num: int) -> Tuple[bytes, int, int]:
    """A page to be read, how many of its points make an inch, and its width in points."""
    with pdf._open(file) as doc, pdf._lock:
        box = doc[num - 1].rect
    width = SPREAD_WIDTH if box.width > box.height else WIDTH
    return *pdf.picture_to_read(file, num, width), width


# --------------------------------------------------------------------------- the text it gets


def writable(text: str) -> str:
    """With only the letters that the font has."""
    def close(c: str) -> str:
        try:
            c.encode("cp1252")
            return c
        except UnicodeEncodeError:
            plain = "".join(p for p in unicodedata.normalize("NFKD", c) if not unicodedata.combining(p))
            return plain.encode("cp1252", "ignore").decode("cp1252")

    return "".join(map(close, unicodedata.normalize("NFC", text)))


def _written(page: Any, rows: Sequence[vote.Row], width: float) -> bytes:
    """The operators that write these words over the picture, invisible. `width` is that of the page in the measure of their boxes."""
    font, scale = pymupdf.Font("tiro"), page.rect.width / width
    back = ~(pdf._upright(page) * page.rotation_matrix)  # from the page as it is seen to the coordinates of the file
    out: List[str] = []

    def run(text: str, x: float, y: float, long: float, size: float, right: Tuple[int, int]) -> None:
        """Text that begins at a point and goes that far, to the right or, in a line that is turned, up, down or to the left."""
        text = writable(text)
        if not text.strip():
            return
        natural = font.text_length(text.rstrip(), size) or 1
        stretch = max(20, min(400, 100 * long / natural))
        (rx, ry), (ux, uy) = right, (right[1], -right[0])
        at = pymupdf.Point(x, y) * back
        a, b, c, d = (rx * back.a + ry * back.c, rx * back.b + ry * back.d, ux * back.a + uy * back.c, ux * back.b + uy * back.d)
        out.append(f"/{FONT} {size:.2f} Tf {stretch:.1f} Tz {a:.4f} {b:.4f} {c:.4f} {d:.4f} {at.x:.2f} {at.y:.2f} Tm <{text.encode('cp1252').hex()}> Tj")

    for row in rows:
        size = max(row.size * scale / 0.9, 1)  # from the lowest to the highest letter there are nine tenths of the size of Times
        right = {90: (0, -1), 180: (-1, 0), 270: (0, 1)}.get(row.angle, (1, 0))
        for w in row.words:
            x0, y0, x1, y1 = (v * scale for v in w.box)
            if row.angle in (90, 180, 270):
                low = 0.22 * size
                x, y = {90: (x1 - low, y1), 180: (x1, y0 + low), 270: (x0 + low, y0)}[row.angle]
                run(w.text + (str(w.note) if w.note else "") + w.after + " ", x, y, x1 - x0 if row.angle == 180 else y1 - y0, size, right)
                continue
            y = (row.box[3] + row.offset + row.slope * ((w.box[0] + w.box[2]) / 2 - row.box[0])) * scale
            if not w.note:
                run(w.text + " ", x0, y, x1 - x0, size, right)
                continue
            small, tail = 0.6 * size, font.text_length(writable(w.after), size)
            number = min(font.text_length(str(w.note), small), 0.8 * (x1 - x0))
            if w.text:
                run(w.text, x0, y, x1 - x0 - number - tail, size, right)
            else:
                number = x1 - x0 - tail
            run(str(w.note) + ("" if w.after else " "), x1 - tail - number, y - 0.33 * size, number, small, right)
            if w.after:
                run(w.after + " ", x1 - tail, y, tail, size, right)
    return ("q BT 3 Tr\n" + "\n".join(out) + "\nET Q\n").encode("ascii") if out else b""


def _put(doc: Any, page: Any, stream: bytes) -> None:
    """Gives a page operators of its own, as those it has may be of other pages too."""
    xref = doc.get_new_xref()
    doc.update_object(xref, "<<>>")
    doc.update_stream(xref, stream, new=True)
    doc.xref_set_key(page.xref, "Contents", f"{xref} 0 R")


def _give_font(doc: Any, page: Any, font: int) -> None:
    kind, value, at = "null", "", page.xref
    while kind == "null" and at:  # what a page does not say is in those above it
        kind, value = doc.xref_get_key(at, "Resources")
        above = doc.xref_get_key(at, "Parent")
        at = int(above[1].split()[0]) if above[0] == "xref" else 0
    doc.xref_set_key(page.xref, "Resources", value if kind != "null" else "<<>>")
    at, path = page.xref, ""
    for part in ("Resources", "Font"):
        kind, value = doc.xref_get_key(at, path + part)
        at, path = (int(value.split()[0]), "") if kind == "xref" else (at, f"{path}{part}/")
    doc.xref_set_key(at, path + FONT, f"{font} 0 R")


# --------------------------------------------------------------------------- the copy


def kept(folder: Path, num: int) -> Tuple[Dict[str, Any], str]:
    """What the readers said of a page: see `queue.py`."""
    said = folder / f"m{num:04}.txt"
    return json.loads((folder / f"p{num:04}.json").read_text("utf-8")), said.read_text("utf-8") if said.is_file() else ""


def _doubts(settled: vote.Page, scale: float) -> List[Dict[str, Any]]:
    """The doubts as they are kept: where the words are, what is written there, and what would be written if another reader was right (`options`)."""
    told = []
    there = {id(w) for r in settled.rows for w in r.words}
    for d in settled.doubts:
        found = [(r, w) for r in settled.rows for w in r.words if any(w is one for one in d.words)] if any(id(w) in there for w in d.words) else []
        if not found:  # it went away after that, as dirt
            continue
        now = fixes.said(found)
        options = []
        for theirs in (d.model, d.windows):
            text = now.replace(d.text, vote.swap(d.text, theirs), 1) if d.text and d.text in now else vote.swap(now, theirs)
            if vote.letters(theirs) and vote.letters(theirs) != vote.letters(d.text) and text not in options:
                options.append(text)
        boxes = [[round(v * scale, 2) for v in w.box] for _, w in found]
        if same := next((t for t in told if t["boxes"] == boxes), None):  # another part of a word that has a dash
            same["options"] += [o for o in options if o not in same["options"]]
            same["alone"] = same["alone"] or d.alone
            continue
        told.append({"boxes": boxes, "text": now, "options": options, "model": d.model, "windows": d.windows, "alone": d.alone})
    return told


def make(source: Path, folder: Path, target: Path, todo: Sequence[int], fixed: Mapping[int, Sequence[fixes.Fix]] = {}, sha256: str = "", printed: Mapping[int, str] = {}) -> Dict[str, Any]:
    """Settles each word, puts over them what the user had said, and writes the copy. Says what was done, page by page. `printed` has the numbers of the pages
    that stay as they are."""
    pages: Dict[int, vote.Page] = {}
    widths: Dict[int, int] = {}
    told: Dict[str, Any] = {"pages": {}, "windows": 0, "model": 0}
    for num in todo:
        read, model = kept(folder, num)
        windows = read["windows"]
        pages[num] = vote.settle(readers.taken(read["lines"]), None if windows is None else [readers.Seen(*w) for w in windows], model)
        widths[num] = read["width"]
        told["windows"] += windows is not None
        told["model"] += bool(model)
    numbered: Dict[int, List[Tuple[str, str]]] = {}
    for num, was, now in vote.number_pages(pages, printed):
        numbered.setdefault(num, []).append((was, now))
    with pdf._open(source) as doc, pdf._lock:
        font = doc.get_new_xref()
        doc.update_object(font, "<</Type/Font/Subtype/Type1/BaseFont/Times-Roman/Encoding/WinAnsiEncoding>>")
        for num, settled in pages.items():
            page = doc[num - 1]
            scale = page.rect.width / widths[num]
            doubts = _doubts(settled, scale)
            fixes.keep_rows(folder, num, settled.rows, scale)
            rows, width = settled.rows, float(widths[num])
            if num in fixed:
                rows, width = fixes.rows_of(folder, num), page.rect.width
                fixes.over(rows, fixed[num], sha256)
            _put(doc, page, without_text(page.read_contents()) + _written(page, rows, width))
            _give_font(doc, page, font)
            lost = [w.text for r in settled.rows for w in r.words if len(writable(w.text)) != len(unicodedata.normalize("NFC", w.text)) or "?" in writable(w.text) and "?" not in w.text]
            told["pages"][num] = {
                "changes": settled.changes, "numbered": numbered.get(num, []), "dropped": settled.dropped, "notes": settled.notes, "called": sorted(settled.called), "lost": lost,
                "doubts": doubts,
            }
        doc.save(target, garbage=1)  # what nothing uses any more goes, and all the rest keeps its number
    return told


def rewrite(source: Path, copy: Path, target: Path, folder: Path, fixed: Mapping[int, Sequence[fixes.Fix]], sha256: str) -> None:
    """The copy with some of its pages written again, with what the user said of their words."""
    with pdf._open(source) as original, pdf._open(copy) as doc, pdf._lock:
        for num, said in fixed.items():
            page, rows = doc[num - 1], fixes.rows_of(folder, num)
            fixes.over(rows, said, sha256)
            _put(doc, page, without_text(original[num - 1].read_contents()) + _written(page, rows, page.rect.width))
        doc.save(target, garbage=1)


# --------------------------------------------------------------------------- whether only the text changed


def _digest(doc: Any, xref: int) -> bytes:
    return hashlib.blake2b(doc.xref_stream_raw(xref)).digest() if doc.xref_is_stream(xref) else b""


def _resources(doc: Any, page: Any) -> Tuple[Set[int], List[Any]]:
    """The objects that the font of the new text may have changed, and what the page uses besides fonts."""
    changed, at, path = {page.xref}, page.xref, ""
    kind, value = doc.xref_get_key(at, "Resources")
    if kind == "xref":
        at = int(value.split()[0])
        changed.add(at)
    else:
        path = "Resources/"
    kind, value = doc.xref_get_key(at, path + "Font")
    if kind == "xref":
        changed.add(int(value.split()[0]))
    return changed, [(n, doc.xref_get_key(at, path + n)) for n in ("XObject", "ExtGState", "ColorSpace", "Pattern", "Shading", "Properties")]


def differences(source: Path, copy: Path, todo: Sequence[int], drawn: Optional[Container[int]] = None) -> str:
    """
    What is not the same in the copy, besides the text of these pages: empty when nothing is. The message is for the user. Every page is drawn, or only
    those of `drawn`, when the others were before.
    """
    done = set(todo)
    with pdf._open(source) as a, pdf._open(copy) as b, pdf._lock:
        if a.page_count != b.page_count:
            return "O número de páginas mudou."
        if a.get_toc(simple=False) != b.get_toc(simple=False) or a.get_page_labels() != b.get_page_labels():
            return "O sumário mudou."
        ours: Set[int] = set()
        for p, q in zip(a, b):
            n = p.number + 1
            if p.xref != q.xref or any(getattr(p, k) != getattr(q, k) for k in ("mediabox", "cropbox", "rotation")):
                return f"As medidas da página {n} mudaram."
            left = {"Contents", "Resources"} if n in done else set()
            if any(a.xref_get_key(p.xref, k) != b.xref_get_key(p.xref, k) for k in {*a.xref_get_keys(p.xref), *b.xref_get_keys(p.xref)} - left):
                return f"Os links ou as anotações da página {n} mudaram."
            if n in done:
                changed, used = _resources(b, q)
                ours |= changed
                if [i[:9] for i in p.get_images(full=True)] != [i[:9] for i in q.get_images(full=True)]:
                    return f"As imagens da página {n} mudaram."
        for x in range(1, a.xref_length()):
            one, other = a.xref_object(x, compressed=True), b.xref_object(x, compressed=True) if x < b.xref_length() else "null"
            if other == "null" or x in ours:  # what is gone was used by nothing, or the pages below would not be the same
                continue
            if one != other or _digest(a, x) != _digest(b, x):
                return "Uma parte do arquivo que não é texto mudou."
        for p in a:
            if drawn is not None and p.number + 1 not in drawn:
                continue
            zoom = SEEN_WIDTH / p.rect.width
            q = b[p.number]
            pdf._lighten(a, p, zoom)
            pdf._lighten(b, q, zoom)
            if _seen(p) != _seen(q):
                return f"A página {p.number + 1} não ficou igual à do original."
    return ""
