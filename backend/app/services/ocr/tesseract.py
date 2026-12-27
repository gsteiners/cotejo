"""Reads the picture of a page with Tesseract, which the user installs, with its languages: nothing is downloaded here.

It runs in a process of its own for each page, with one thread and less priority than the rest of the computer. The picture goes and the words come through
its pipes, and nothing is written on the disk.
"""

import logging
import os
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import FrozenSet, List, NamedTuple, Optional, Sequence

log = logging.getLogger(__name__)
SECONDS = 180  # a page takes from 2 to 15
MISSING = "Não encontrei o Tesseract neste computador."
NO_LANGUAGES = "O Tesseract está instalado, mas sem nenhum idioma. Indique a pasta deles nas Configurações."
SCOOP = Path.home() / "scoop" / "apps"
CODES = {"PT": "por", "EN": "eng", "ES": "spa", "FR": "fra", "DE": "deu", "IT": "ita"}

_lock = threading.Lock()
_child: Optional[subprocess.Popen] = None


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


def find(chosen: str = "") -> Tool:
    """What there is to read with; `chosen` is the folder of the languages in the settings."""
    program = _program()
    if not program:
        return Tool()
    # The last one is that of `scoop install tesseract-languages`, which says it in a variable that a server already open does not know.
    folders = [Path(chosen)] if chosen else [Path(f) for f in (os.environ.get("TESSDATA_PREFIX"), Path(program).parent / "tessdata", SCOOP / "tesseract-languages" / "current") if f]
    folder = next((f for f in folders if languages_in(f)), folders[0])
    return Tool(program, str(folder), languages_in(folder))


def read(tool: Tool, picture: bytes, languages: Sequence[str], dpi: int) -> List[Seen]:
    """The words of a page, in the order in which Tesseract reads them. `picture` is a PNG."""
    global _child
    how = [tool.program, "stdin", "stdout", "--tessdata-dir", tool.folder, "-l", "+".join(languages), "--dpi", str(max(70, min(2400, dpi))), "--psm", "3",
           "-c", "tessedit_create_tsv=1"]  # and not `tsv`, which is a file that a folder with only the languages does not have
    flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS if sys.platform == "win32" else 0
    try:
        child = subprocess.Popen(
            how, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={**os.environ, "OMP_THREAD_LIMIT": "1"}, creationflags=flags,
        )
    except OSError as e:
        raise TesseractError("O Tesseract não abriu.") from e
    with child:
        with _lock:
            _child = child
        try:
            said, problems = child.communicate(picture, SECONDS)
        except subprocess.TimeoutExpired as e:
            child.kill()
            raise TesseractError("O Tesseract demorou demais em uma página e foi interrompido.") from e
        finally:
            with _lock:
                _child = None
    if child.returncode:
        log.error("tesseract ended with %s: %s", child.returncode, problems.decode("utf-8", "replace")[-1000:])
        raise TesseractError("O Tesseract não conseguiu ler uma página.")
    return _words(said.decode("utf-8", "replace"))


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


def stop() -> None:
    """When the program closes."""
    with _lock:
        if _child and _child.poll() is None:
            _child.kill()
