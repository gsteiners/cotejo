"""Reads the picture of a page with Tesseract, which the user installs, with its languages: nothing is downloaded here.

It runs in a process of its own for each page, with one thread and less priority than the rest of the computer. The picture goes and the words come through
its pipes, and nothing is written on the disk. `read` gives the words, to compare them with a text, and `read_lines` also how each line lies on the page, to
write them there again.
"""

import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import FrozenSet, Iterator, List, NamedTuple, Sequence, Set, Tuple

log = logging.getLogger(__name__)
SECONDS = 180  # a page takes from 2 to 15
MISSING = "Não encontrei o Tesseract neste computador."
NO_LANGUAGES = "O Tesseract está instalado, mas sem nenhum idioma. Indique a pasta deles nas Configurações."
SCOOP = Path.home() / "scoop" / "apps"
SHARES = () if sys.platform == "win32" else (Path("/usr/share"), Path("/usr/local/share"))
CODES = {"PT": "por", "EN": "eng", "ES": "spa", "FR": "fra", "DE": "deu", "IT": "ita"}

_lock = threading.Lock()
_children: Set[subprocess.Popen] = set()


class TesseractError(ValueError):
    """The page was not read; the message is for the user."""


class Seen(NamedTuple):
    """A word in the picture."""

    text: str
    sure: float  # from 0 to 100
    x0: float  # in points of the picture
    y0: float
    x1: float
    y1: float
    line: str  # the same for the words of one line


class Line(NamedTuple):
    """A line in the picture, with its words. Its baseline is `y = y1 + offset + slope * (x - x0)`."""

    box: Tuple[int, int, int, int]
    slope: float
    offset: float
    size: float  # the height of its letters, from the lowest to the highest
    angle: int  # 90 when it is read upwards, and 270 downwards: then the baseline is not given
    words: List[Seen]


@dataclass(frozen=True)
class Tool:
    program: str = ""  # empty when it is not installed
    folder: str = ""  # of its languages
    languages: FrozenSet[str] = frozenset()  # `por`, `eng`…

    @property
    def problem(self) -> str:
        return MISSING if not self.program else "" if self.languages else NO_LANGUAGES


def _program() -> str:
    """Where it is: in the PATH, or where its installers put it, as the PATH of the server may be older than them. `COTEJO_TESSERACT` says another place, or none."""
    if told := os.environ.get("COTEJO_TESSERACT"):
        return told if Path(told).is_file() else ""
    usual = [SCOOP / "tesseract" / "current" / "tesseract.exe", *(Path(os.environ[v], *more, "Tesseract-OCR", "tesseract.exe") for v, more in (("ProgramFiles", ()), ("LOCALAPPDATA", ("Programs",))) if os.environ.get(v))]
    found = shutil.which("tesseract")
    if found and "shims" not in Path(found).parts:  # that of Scoop would be ended in the place of the program
        return found
    return next((str(p) for p in usual if p.is_file()), found or "")


def languages_in(folder: Path) -> FrozenSet[str]:
    return frozenset(f.stem for f in folder.glob("*.traineddata")) - {"osd"}  # which only knows how a page is turned


@lru_cache(maxsize=4)
def _asked(program: str, when: float) -> str:
    """The folder of its languages as it says it, from version 5 on. `when` is the date of the program, so that one installed again is asked again."""
    try:
        said = subprocess.run(
            [program, "--list-langs"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    found = re.search(r'in "([^"\n]+)"', said.decode("utf-8", "replace"))
    return found[1] if found else ""


def _usual(program: str) -> Iterator[Path]:
    """Where the languages may be, the surest first."""
    if told := os.environ.get("TESSDATA_PREFIX"):
        yield Path(told)
    yield Path(program).parent / "tessdata"
    yield SCOOP / "tesseract-languages" / "current"  # `scoop install tesseract-languages` says it in a variable that a server already open does not know
    try:
        asked = _asked(program, Path(program).stat().st_mtime)
    except OSError:
        asked = ""
    if asked:
        yield Path(asked)
    for share in SHARES:  # version 4 does not say it: Debian and Ubuntu, Arch, Fedora
        yield from (*sorted((share / "tesseract-ocr").glob("*/tessdata"), reverse=True), share / "tessdata", share / "tesseract" / "tessdata")


def find(chosen: str = "") -> Tool:
    """What there is to read with; `chosen` is the folder of the languages in the settings."""
    program = _program()
    if not program:
        return Tool()
    folder = Path(chosen) if chosen else next((f for f in _usual(program) if languages_in(f)), next(_usual(program)))
    return Tool(program, str(folder), languages_in(folder))


def read(tool: Tool, picture: bytes, languages: Sequence[str], dpi: int) -> List[Seen]:
    """The words of a page, in the order in which Tesseract reads them. `picture` is a PNG."""
    return _words(_run(tool, picture, languages, dpi, "tsv"))


def read_lines(tool: Tool, picture: bytes, languages: Sequence[str], dpi: int) -> List[Line]:
    """The same, line by line."""
    return _lines(_run(tool, picture, languages, dpi, "hocr"))


def _run(tool: Tool, picture: bytes, languages: Sequence[str], dpi: int, answer: str) -> str:
    how = [tool.program, "stdin", "stdout", "--tessdata-dir", tool.folder, "-l", "+".join(languages), "--dpi", str(max(70, min(2400, dpi))), "--psm", "3",
           "-c", f"tessedit_create_{answer}=1"]  # and not `tsv` or `hocr`, which are files that a folder with only the languages does not have
    flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS if sys.platform == "win32" else 0
    try:
        child = subprocess.Popen(
            how, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={**os.environ, "OMP_THREAD_LIMIT": "1"}, creationflags=flags,
        )
    except OSError as e:
        raise TesseractError("O Tesseract não abriu.") from e
    with child:
        with _lock:
            _children.add(child)
        try:
            said, problems = child.communicate(picture, SECONDS)
        except subprocess.TimeoutExpired as e:
            child.kill()
            raise TesseractError("O Tesseract demorou demais em uma página e foi interrompido.") from e
        finally:
            with _lock:
                _children.discard(child)
    if child.returncode:
        log.error("tesseract ended with %s: %s", child.returncode, problems.decode("utf-8", "replace")[-1000:])
        raise TesseractError("O Tesseract não conseguiu ler uma página.")
    return said.decode("utf-8", "replace")


def _words(tsv: str) -> List[Seen]:
    rows = [line.split("\t") for line in tsv.splitlines()]
    if not rows or rows[0][0] != "level":
        raise TesseractError("O Tesseract não conseguiu ler uma página.")
    words = []
    for r in rows[1:]:
        if len(r) == 12 and r[0] == "5" and r[11].strip():  # 5 is a word; the others are the page, its blocks, paragraphs and lines
            x, y, w, h = map(int, r[6:10])
            words.append(Seen(r[11], float(r[10]), x, y, x + w, y + h, ".".join(r[2:5])))
    return words


def _lines(hocr: str) -> List[Line]:
    """hOCR is XHTML in which the measures of each thing are in its title."""
    try:
        root = ET.fromstring(re.sub(r"<!DOCTYPE.*?>", "", hocr, count=1, flags=re.S))
    except ET.ParseError as e:
        raise TesseractError("O Tesseract não conseguiu ler uma página.") from e

    def measure(node: ET.Element, name: str, usual: Sequence[float] = ()) -> List[float]:
        found = re.search(rf"\b{name} ([-\d. ]+)", node.get("title", ""))
        return [float(v) for v in found[1].split()] if found else list(usual)

    lines = []
    for paragraph in (n for n in root.iter() if n.get("class") == "ocr_par"):
        for node in paragraph:  # `ocr_line`, `ocr_header`, `ocr_caption`, `ocr_textfloat`
            words = []
            for w in node:
                if text := "".join(w.itertext()).strip():
                    words.append(Seen(text, *measure(w, "x_wconf", [0]), *map(int, measure(w, "bbox")), str(len(lines))))
            if words:
                box = tuple(map(int, measure(node, "bbox")))
                slope, offset = measure(node, "baseline", (0, 0))
                lines.append(Line(box, slope, offset, *measure(node, "x_size", [box[3] - box[1]]), int(*measure(node, "textangle", [0])), words))
    return lines


def stop() -> None:
    """When the program closes, or what was being read is not wanted any more."""
    with _lock:
        for child in _children:
            if child.poll() is None:
                child.kill()
