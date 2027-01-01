"""Everything that touches PyMuPDF: reading the text of a PDF with its positions, and drawing its pages.

PyMuPDF must not be used by two threads at once, so each page is read or drawn under a lock. A file is
opened only while it is needed: on Windows an open file cannot be moved, and these are in the user's Zotero.
While it draws, nothing else of Python runs in the same process, so what the screen asks for is drawn by `drawing.py` in others.
"""

import io
import math
import re
import threading
import time
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterator, List, Mapping, Sequence, Tuple

import numpy as np
import pymupdf
from PIL.Jpeg2KImagePlugin import Jpeg2KImageFile
from PIL.Image import fromarray, frombuffer

from app.services import digits
from app.services.pages import HARD_HYPHEN, SOFT_HYPHEN, Page, Word, number_pages, pack_words

pymupdf.TOOLS.mupdf_display_errors(False)  # it reports every oddity of a file on the console
pymupdf.TOOLS.mupdf_display_warnings(False)

_lock = threading.RLock()
TEXT_FLAGS = pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP
INVISIBLE = {"\u200b", "\u200c", "\u200d", "\u2060", "\ufeff"}
MAX_WIDTH = 3200  # pixels
LARGE = 4_000_000  # points of an image: a smaller one takes no time to read
SCANNED = 0.6  # of a page covered by images
BLANK = 40  # of 255, between the paper and the darkest of what is on it: in empty pages of real scans it is up to 13, and in one with a few lines over 100
LOOK_SECONDS = 240  # for a whole book: some have pictures of 100 megapixels
DIGIT_FONTS = ("times.ttf", "georgia.ttf", "GARA.TTF", "cambria.ttc", "pala.ttf", "CENTURY.TTF", "CENSCBK.TTF", "BASKVILL.TTF", "sylfaen.ttf")


@contextmanager
def _open(file: Path) -> Iterator[Any]:
    doc = None
    with _lock:
        try:
            doc = pymupdf.open(file, filetype="pdf")
            pages = 0 if doc.needs_pass else doc.page_count
        except Exception:
            pass
    if doc is None:  # raised out here, as the exception of PyMuPDF would keep the file open
        raise ValueError("Não consegui ler este PDF: está danificado.")
    try:
        if doc.needs_pass:
            raise ValueError("Não consegui ler este PDF: está protegido por senha.")
        if not pages:
            raise ValueError("Não consegui ler este PDF: está danificado.")
        yield doc
    finally:
        with _lock:
            doc.close()


def read_pdf(file: Path) -> Dict[str, Any]:
    """The pages, the outline (level, title, page number) and nothing else: no citation is looked for here."""
    with _open(file) as doc:
        with _lock:
            count = doc.page_count
            outline = [(level, re.sub(r"\s+", " ", title).strip(), page) for level, title, page in _toc(doc) if page > 0 and title.strip()]
        pages, labels = [], []
        for i in range(count):
            with _lock:
                page = doc[i]
                pages.append(_read_page(page, i + 1))
                labels.append(page.get_label() or "")
    number_pages(pages, labels)
    return {"pages": pages, "outline": outline}


def _toc(doc: Any) -> List[Any]:
    try:
        return doc.get_toc(simple=True)
    except Exception:  # a broken outline is no reason to refuse the book
        return []


def read_one_page(file: Path, num: int) -> Page:
    with _open(file) as doc, _lock:
        if not 1 <= num <= doc.page_count:
            raise ValueError("O PDF não tem essa página.")
        return _read_page(doc[num - 1], num)


def read_pages(file: Path, nums: Sequence[int]) -> Dict[int, Page]:
    """Some pages, with the file opened only once. Those that it does not have are left out."""
    with _open(file) as doc:
        pages = {}
        for num in nums:
            with _lock:
                if 1 <= num <= doc.page_count:
                    pages[num] = _read_page(doc[num - 1], num)
        return pages


def page_sizes(file: Path) -> Dict[str, Any]:
    """Enough to lay out a file that was not read: the size of each page, and the outline."""
    with _open(file) as doc, _lock:
        return {
            "pages": [Page(i + 1, "", printed=page.get_label() or "", width=page.rect.width, height=page.rect.height) for i, page in enumerate(doc)],
            "outline": [(level, title.strip(), page) for level, title, page in _toc(doc) if page > 0],
        }


def draw_page(file: Path, num: int, width: int) -> bytes:
    """A page as a JPEG of that many pixels across: a scanned page as a PNG would be ten times larger."""
    with _open(file) as doc, _lock:
        if not 1 <= num <= doc.page_count:
            raise ValueError("O PDF não tem essa página.")
        page = doc[num - 1]
        zoom = min(width, MAX_WIDTH) / page.rect.width
        _lighten(doc, page, zoom)
        return _jpeg(page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False), 88)


def texts_of(file: Path) -> List[str]:
    """The text of each page as it is in the file, much faster than `read_pdf`: with no places, and no head or foot told apart."""
    with _open(file) as doc:
        texts = []
        for i in range(doc.page_count):
            with _lock:
                texts.append(doc[i].get_text("text", flags=TEXT_FLAGS))
        return texts


def marked_pages(file: Path) -> Iterator[Tuple[Page, List[Tuple[str, List[List[float]], str, str]]]]:
    """The pages with highlights kept inside the file, and these: the kind, the boxes in the coordinates of the file, the comment and the colour."""
    kinds = {pymupdf.PDF_ANNOT_HIGHLIGHT: "highlight", pymupdf.PDF_ANNOT_UNDERLINE: "underline"}
    with _open(file) as doc:
        for i in range(doc.page_count):
            with _lock:
                page = doc[i]
                marks = []
                for xref, kind, _ in page.annot_xrefs():
                    if kind not in kinds:
                        continue
                    points = [float(v) for v in re.findall(r"-?\d*\.?\d+", doc.xref_get_key(xref, "QuadPoints")[1])]
                    quads = [points[n:n + 8] for n in range(0, len(points) - 7, 8)]
                    rects = [[round(v, 3) for v in (min(q[::2]), min(q[1::2]), max(q[::2]), max(q[1::2]))] for q in quads]
                    rects = [r for r in rects if r[2] > r[0] and r[3] > r[1]]
                    annot = page.load_annot(xref)
                    if rects and not annot.flags & (pymupdf.PDF_ANNOT_IS_HIDDEN | pymupdf.PDF_ANNOT_IS_NO_VIEW):
                        marks.append((kinds[kind], rects, (annot.info["content"] or "").strip(), _hex(annot.colors["stroke"] or ())))
                read = _read_page(page, i + 1) if marks else None
            if read:
                yield read, marks


def _hex(color: Sequence[float]) -> str:
    """A colour of an annotation, which may be a grey, three colours or four inks; empty when it has none."""
    if len(color) == 4:
        c, m, y, k = color
        color = [(1 - v) * (1 - k) for v in (c, m, y)]
    elif len(color) == 1:
        color = [*color] * 3
    return "#" + "".join(f"{round(255 * min(1, max(0, v))):02x}" for v in color) if len(color) == 3 else ""


def covered_by_images(page: Any) -> float:
    """How much of a page its images, together, cover."""
    cells = np.zeros((50, 50), bool)
    across, down = 50 / page.rect.width, 50 / page.rect.height
    for i in page.get_image_info():
        box = (pymupdf.Rect(i["bbox"]) * page.rotation_matrix).normalize() & page.rect
        if not box.is_empty:
            cells[round(box.y0 * down):round(box.y1 * down), round(box.x0 * across):round(box.x1 * across)] = True
    return float(cells.mean())


def is_scanned(file: Path, num: int) -> bool:
    """Whether a page is a picture: its images, together, cover most of it."""
    with _open(file) as doc, _lock:
        return covered_by_images(doc[num - 1]) > SCANNED


def is_blank(file: Path, num: int) -> bool:
    """Whether nothing is printed in a page: its darkest points are almost as light as the paper, as the other side seen through it. The edges, often dark, do not count."""
    with _open(file) as doc, _lock:
        page = doc[num - 1]
        zoom = 800 / page.rect.width
        _lighten(doc, page, zoom)
        picture = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False, annots=False)
        points = np.frombuffer(picture.samples, np.uint8).reshape(picture.h, picture.stride)[:, :picture.w * 3].reshape(picture.h, picture.w, 3).max(axis=2)
        inside = points[picture.h // 16:-(picture.h // 16), picture.w // 12:-(picture.w // 12)]
        return float(np.median(inside) - np.percentile(inside, 0.5)) < BLANK


def picture_to_read(file: Path, num: int, width: int = 2000) -> Tuple[bytes, int]:
    """
    A page as a program that reads pictures wants it, a grey PNG, and how many points it has in an inch. Of each point goes the lightest of its three colours,
    which leaves the ink and takes away marker pens of any colour: in the red of the picture alone, green goes dark. What was marked inside the file is not drawn.
    """
    with _open(file) as doc, _lock:
        page = doc[num - 1]
        zoom = width / page.rect.width
        _lighten(doc, page, zoom)
        picture = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False, annots=False)
        points = np.frombuffer(picture.samples, np.uint8).reshape(picture.h, picture.stride)[:, :picture.w * 3].reshape(picture.h, picture.w, 3)
        out = io.BytesIO()
        fromarray(points.max(axis=2)).save(out, "PNG", compress_level=1)
        return out.getvalue(), round(zoom * 72)


def _jpeg(picture: Any, quality: int) -> bytes:
    """The same that PyMuPDF writes, in a fraction of the time."""
    out = io.BytesIO()
    frombuffer("RGB", (picture.w, picture.h), picture.samples_mv, "raw", "RGB", picture.stride).save(out, "JPEG", quality=quality)
    return out.getvalue()


def _lighten(doc: Any, page: Any, zoom: float) -> None:
    """
    Puts in the place of the large JPEG 2000 images of a page, only in memory, the same ones read at half their size, a quarter or less, but never
    with fewer points than what is drawn. MuPDF reads them whole: 3 seconds a page in a scan of 98 megapixels, against 0.2.
    """
    across, down = sorted((page.mediabox.width * zoom, page.mediabox.height * zoom))
    for xref, _, width, height, bits, space, _, _, how, *_ in page.get_images(full=True):
        mode = {"DeviceGray": "L", "DeviceRGB": "RGB"}.get(space)
        if how != "JPXDecode" or not mode or bits != 8 or width * height < LARGE:
            continue
        # As if it filled the page: one that has only a piece of it keeps more than it needs.
        halves = int(math.log2(max(1, min(min(width, height) / across, max(width, height) / down))))
        # Colours that are not to be seen have to be the ones of the file, and a mask inside the image would be lost.
        if not halves or doc.xref_get_key(xref, "Mask")[0] == "array" or doc.xref_get_key(xref, "SMaskInData")[1] not in ("null", "0"):
            continue
        try:
            image = _smaller(doc.xref_stream_raw(xref), halves)
        except Exception:  # it has not so many sizes, or is odd in some other way: MuPDF reads it as it always did
            continue
        if image.mode != mode:
            continue
        doc.update_stream(xref, image.tobytes(), compress=False)
        for key, value in (("Width", image.width), ("Height", image.height), ("Filter", "null"), ("DecodeParms", "null")):
            doc.xref_set_key(xref, key, str(value))


def _smaller(data: bytes, halves: int) -> Any:
    """A JPEG 2000 read at half its size, that many times. Its `reduce` does it too, but fails in the sizes that it rounds down."""
    image = Jpeg2KImageFile(io.BytesIO(data))
    size = tuple(math.ceil(v / 2**halves) for v in image.size)
    tile = image.tile[0]
    image._size = size
    image.tile = [tile._replace(extents=(0, 0, *size), args=(tile.args[0], halves, 0, -1, len(data)))]
    image.load()
    return image


def picture_of(file: Path, num: int, box: Sequence[float], width: int = 1200, as_jpeg: bool = False, turn: int = 0) -> bytes:
    """A piece of a page, turned when it is read upwards (`turn` 1) or downwards (-1): a PNG for a model that reads pictures, or a JPEG, much smaller in a scan, for the screen and the cards."""
    with _open(file) as doc, _lock:
        if not 1 <= num <= doc.page_count:
            raise ValueError("O PDF não tem essa página.")
        page = doc[num - 1]
        clip = pymupdf.Rect(*box) & page.rect
        if clip.is_empty:
            raise ValueError("O PDF não tem essa página.")
        zoom = min(width / max(clip.height if turn else clip.width, 1), 6)
        _lighten(doc, page, zoom)
        image = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom).prerotate(90 * turn), clip=clip, alpha=False)
        return _jpeg(image, 85) if as_jpeg else image.tobytes("png")


def _upright(page: Any) -> Any:
    """From the coordinates of the file to those of the page before it is turned: PyMuPDF forgets what is cut from a page when it is turned."""
    turned = page.rotation
    if not turned:
        return page.transformation_matrix
    page.set_rotation(0)  # only in memory
    try:
        return pymupdf.Matrix(page.transformation_matrix)
    finally:
        page.set_rotation(turned)


def _read_page(page: Any, num: int) -> Page:
    rows: List[Dict[str, Any]] = []
    for block in page.get_text("rawdict", flags=TEXT_FLAGS)["blocks"]:
        for line in block.get("lines", ()):
            chars = _close_numbers([
                (c["c"], *c["bbox"], span["size"], span["flags"] & 1, c.get("synthetic"))
                for span in line["spans"]
                for c in span["chars"]
            ])
            if not any(c[0].strip() for c in chars):
                continue
            row = {"chars": chars, "box": line["bbox"], "level": abs(line["dir"][1]) < 0.01 and line["dir"][0] > 0}
            if rows and _continues(rows[-1], row):
                before = rows[-1]
                gap = row["box"][0] - before["box"][2]
                if gap > 0.15 * chars[0][5]:
                    before["chars"].append((" ", *before["chars"][-1][1:]))
                before["chars"] += chars
                a, b = before["box"], row["box"]
                before["box"] = (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))
            else:
                rows.append(row)

    text, words = "", []
    for row in rows:
        line, found = _row_words(row["chars"], len(text) + 1 if text else 0)
        if line:
            text += ("\n" if text else "") + line
            words += found
    if page.rotation:
        turn = page.rotation_matrix
        words = [w._replace(**dict(zip(("x0", "y0", "x1", "y1"), (pymupdf.Rect(w[2:6]) * turn).normalize()))) for w in words]
    matrix = _upright(page) * page.rotation_matrix
    return Page(num, text, width=page.rect.width, height=page.rect.height, matrix=[round(v, 4) for v in matrix], layout=pack_words(words))


def _close_numbers(chars: List[Tuple]) -> List[Tuple]:
    """MuPDF sees a space where a narrow 1 leaves a gap, as in `1 780`; the last field tells that it was not in the file."""
    return [
        c[:7]
        for n, c in enumerate(chars)
        if not (
            c[0] == " " and c[7] and 0 < n < len(chars) - 1 and chars[n - 1][0].isdigit() and (chars[n + 1][0].isdigit() or chars[n + 1][0] in ".,")
            and chars[n + 1][1] - chars[n - 1][3] < 0.22 * c[5]
        )
    ]


def _continues(before: Dict[str, Any], row: Dict[str, Any]) -> bool:
    """MuPDF breaks a line at wide gaps: between a note and its number, or a running head and the page number."""
    if not before["level"] or not row["level"]:
        return False
    (_, y0, x1, y1), (n0, m0, _, m1) = before["box"], row["box"]
    overlap = min(y1, m1) - max(y0, m0)
    return overlap > 0.5 * min(y1 - y0, m1 - m0) and n0 >= x1 - 1


def _ink(page: Any, zoom: float) -> np.ndarray:
    """The page as numbers from 0, white, to 1."""
    picture = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csGRAY, alpha=False)
    return 1 - np.frombuffer(picture.samples, np.uint8).reshape(picture.h, picture.stride)[:, :picture.w].astype(np.float32) / 255


def images_on(file: Path, num: int) -> List[Tuple[float, float, float, float]]:
    """Where the images of a page are on it, as it is seen."""
    with _open(file) as doc, _lock:
        if not 1 <= num <= doc.page_count:
            raise ValueError("O PDF não tem essa página.")
        page = doc[num - 1]
        boxes = [(pymupdf.Rect(i["bbox"]) * page.rotation_matrix).normalize() & page.rect for i in page.get_image_info()]
        return [tuple(b) for b in boxes if not b.is_empty]


def ink_of(file: Path, num: int, zoom: float) -> np.ndarray:
    """What is printed on a page, as numbers from 0, white, to 1."""
    with _open(file) as doc, _lock:
        if not 1 <= num <= doc.page_count:
            raise ValueError("O PDF não tem essa página.")
        return _ink(doc[num - 1], zoom)


class Eyes:
    """Looks at the pictures of the pages for what their text does not have. It is slow: a quarter of a second a page."""

    def __init__(self, file: Path):
        self.file = file
        self._seen: Dict[int, List[digits.Raised]] = {}
        self._spent = 0.0

    def reader(self) -> digits.Reader:
        return digits.Reader(_digit_models())

    def raised(self, lines: Mapping[int, Sequence[digits.Box]]) -> Dict[int, List[digits.Raised]]:
        """What is small and raised on the pages asked for, given the lines of text on each."""
        with _open(self.file) as doc:
            for num, boxes in lines.items():
                heights = sorted(b[3] - b[1] for b in boxes if b[3] > b[1])
                if num in self._seen or not heights or self._spent > LOOK_SECONDS:
                    continue
                started = time.monotonic()
                with _lock:
                    page = doc[num - 1]
                    zoom = min(digits.LINE / heights[len(heights) // 2], MAX_WIDTH / page.rect.width)
                    ink = _ink(page, zoom)
                self._seen[num] = digits.find_raised(ink, zoom, boxes)
                self._spent += time.monotonic() - started
        return {num: self._seen.get(num, []) for num in lines}


@lru_cache(maxsize=1)
def _digit_models() -> Tuple[Tuple[int, digits.Glyph], ...]:
    """The ten digits in the fonts books are most often printed in: those of PyMuPDF, and those this computer has."""
    models = []
    folder = Path("C:/Windows/Fonts")
    with _lock:
        fonts = [pymupdf.Font(name) for name in ("tiro", "tibo", "helv")] + [pymupdf.Font(fontfile=str(folder / f)) for f in DIGIT_FONTS if (folder / f).is_file()]
        for font in fonts:
            with pymupdf.open() as doc:
                page = doc.new_page(width=600, height=100)
                writer = pymupdf.TextWriter(page.rect)
                for d in range(10):
                    writer.append((20 + 55 * d, 70), str(d), font=font, fontsize=50)
                writer.write_text(page)
                ink = _ink(page, 1.4)
            for d in range(10):
                models.append((d, digits.glyph(digits.trimmed(ink[:, int((10 + 55 * d) * 1.4):int((60 + 55 * d) * 1.4)], 0.4))))
    return tuple(models)


def _row_words(chars: List[Tuple], offset: int) -> Tuple[str, List[Word]]:
    """The text of a line, with single spaces, and its words; `offset` is where it begins in the page."""
    while chars and (not chars[-1][0].strip() or chars[-1][0] in INVISIBLE):
        if chars[-1][0] == "\u200b" and len(chars) > 1 and chars[-2][0] == "-":
            chars[-2] = (HARD_HYPHEN, *chars[-2][1:])  # typesetters mark this way a hyphen that is not a word break
        chars.pop()
    text: List[str] = []
    words: List[Word] = []
    current: List[Any] = []
    for n, (c, x0, y0, x1, y1, size, sup) in enumerate(chars):
        if c in INVISIBLE:
            continue
        if c == SOFT_HYPHEN and n < len(chars) - 1:
            if x1 - x0 < 0.1:
                continue
            c = "-"
        if not c.strip():
            if current:
                words.append(Word(*current))
                current = []
            if text and text[-1] != " ":
                text.append(" ")
            continue
        at = offset + len(text)
        if current and (current[7] != sup or abs(current[6] - size) > 0.3):
            words.append(Word(*current))
            current = []
        if current:
            current[1] = at + len(c)
            current[2:6] = min(current[2], x0), min(current[3], y0), max(current[4], x1), max(current[5], y1)
        else:
            current = [at, at + len(c), x0, y0, x1, y1, size, sup]
        text.extend(c)
    if current:
        words.append(Word(*current))
    return "".join(text), words
