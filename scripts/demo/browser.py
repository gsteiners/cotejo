"""Cotejo inside a browser: all that is different there, and nowhere else. It is imported by `frontend/demo/public/worker.js`, and `answer` is what it calls.

The program is the same one, over the library of `make.py`, in the memory of the page: nothing is kept, and nothing goes out. A browser has no threads, no other
processes and no PyMuPDF. So each route runs where it is asked, no queue ever begins, and the pages come drawn (`publish.py`). What needs the computer of who uses
Cotejo is refused before it reaches the program (`REFUSED`), in words that say so.
"""

import importlib.abc
import importlib.machinery
import io
import json
import os
import re
import sys
import threading
import types
from pathlib import Path
from typing import Any, Awaitable, Dict, List, Optional, Tuple
from unittest.mock import MagicMock

DATA = Path(os.environ.get("COTEJO_DATA_DIR") or "/acervo")
WIDTHS = (900, 1800)  # those that the pages were drawn with
NOBODY = "http://127.0.0.1:9"

for _name in ("ZOTERO", "KOOFR", "DEEPL", "AI", "OPENALEX", "UPDATES"):
    os.environ[f"COTEJO_{_name}_URL"] = NOBODY
os.environ.update(COTEJO_DATA_DIR=str(DATA), COTEJO_OBSIDIAN_DIR="", COTEJO_ZOTERO_DIR=str(DATA / "no-zotero"), COTEJO_TABLET_DIR="none", COTEJO_TESSERACT="none")
os.environ.pop("COTEJO_DB_PATH", None)

ONLY = "Isto só funciona no programa instalado. Esta é uma demonstração, no navegador."
NO_ZOTERO = "Esta é uma demonstração, sem Zotero. No programa instalado, as notas e os destaques vão e vêm dele."
ENGLISH = {
    ONLY: "This only works in the installed program. This is a demonstration, in the browser.",
    NO_ZOTERO: "This is a demonstration, without Zotero. In the installed program, notes and highlights go to it and come from it.",
}

# What reads files, or needs another program or the network. The answers of the rest are those of the program.
REFUSED = [(method, re.compile(path)) for method, path in (
    ("*", r"/api/(zotero|ingest|ai|maxqda|boards|originals|reading)(/.*)?"),
    ("POST", r"/api/(tablet(/.*)?|ask/stream|universe/memos/stream|opinions/.*|program/.*)"),
    ("*", r"/api/works/\d+/(ocr/exchange|ocr/copy|obsidian)"),
    ("POST", r"/api/works/\d+/ocr(/.*)?"),
    ("DELETE", r"/api/works/\d+/ocr(/.*)?"),
    ("POST", r"/api/works/(\d+/(reextract|text-quality(/.*)?)|reread)"),
    ("PATCH", r"/api/works/\d+/text-quality/pages"),
    ("POST", r"/api/documents/\d+/translate"),
    ("POST", r"/api/dissertation/through-lines/\d+/suggest"),
    ("PUT", r"/api/dissertation"),
    ("POST", r"/api/highlight-queue/.*"),
    ("GET", r"/api/highlight-links/.*"),
)]
# These only say how things are, and the screens ask for them by themselves.
ASKED_ALWAYS = re.compile(r"/api/(ai|ai/models|reading|originals|maxqda|boards|zotero/text-quality)")


class _Nothing(types.ModuleType):
    """In the place of a library that is not here: it can be imported, and what is done with it fails."""
    __path__: List[str] = []

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__"):
            raise AttributeError(name)
        return MagicMock(name=name) if name.isupper() else type(name, (), {})


class _Missing(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(self, name: str, path: Any, target: Any = None) -> Any:
        return importlib.machinery.ModuleSpec(name, self, is_package=True) if name.split(".")[0] in ("pymupdf", "numpy") else None

    def create_module(self, spec: Any) -> types.ModuleType:
        return _Nothing(spec.name)

    def exec_module(self, module: types.ModuleType) -> None:
        pass


async def _here(work: Any, *args: Any, **_: Any) -> Any:
    return work(*args)


sys.meta_path.insert(0, _Missing())
import anyio.to_thread  # noqa: E402

anyio.to_thread.run_sync = _here  # where FastAPI runs each route
threading.Thread.start = lambda self: None  # type: ignore[method-assign]  # the queues: nothing here waits in one

from app import english, language  # noqa: E402

english.ENGLISH.update(ENGLISH)

from app.db import db_session, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services import drawing, reading_notes, zotero, zotero_write  # noqa: E402

# --------------------------------------------------------------------------- the pages

_drawn: Dict[str, bytes] = {}  # those that were brought before the program asked for them


def address(file: Path, num: int, width: int) -> str:
    """Where a drawn page is, beside the worker. The file begins with the moment at which the work arrived: see `ingestor.py`."""
    return f"pages/{file.stem.split('_')[-1]}/{num}-{next((w for w in WIDTHS if w >= width), WIDTHS[-1])}.webp"


def _bring(at: str) -> bytes:
    """Waits for it, with everything else: only for the crops, which are few and small."""
    if at in _drawn:
        return _drawn.pop(at)
    import js  # type: ignore[import-not-found]
    asked = js.XMLHttpRequest.new()
    asked.open("GET", js.URL.new(at, js.location.href).href, False)
    asked.responseType = "arraybuffer"
    asked.send()
    if asked.status != 200:
        raise ValueError("O arquivo não está no caminho indicado.")
    return asked.response.to_bytes()


async def _bring_before(path: str, query: str) -> None:
    """The page that is going to be asked for, without stopping the rest while it comes."""
    if not (m := re.fullmatch(r"/api/documents/(\d+)/pages/(\d+)/(image|figure)", path)):
        return
    import js  # type: ignore[import-not-found]
    with db_session() as conn:
        row = conn.execute("SELECT path FROM documents WHERE id = ?", (int(m[1]),)).fetchone()
    width = re.search(r"(?:^|&)width=(\d+)", query)
    if row:
        at = address(Path(row[0]), int(m[2]), int(width[1]) if width and m[3] == "image" else WIDTHS[-1])
        said = await js.fetch(js.URL.new(at, js.location.href).href)
        if said.ok:
            _drawn[at] = (await said.arrayBuffer()).to_bytes()


def _apart(work: Any, file: Path, num: int, *args: Any, **_: Any) -> bytes:
    """In the place of `drawing.apart`: a page that is drawn, or a piece of it."""
    if work.__name__ == "draw_page":
        return _bring(address(file, num, args[0]))
    from PIL import Image
    box = args[0]
    with db_session() as conn:
        wide = conn.execute("SELECT p.width FROM pages p JOIN documents d ON d.id = p.document_id WHERE d.path LIKE ? AND p.page_num = ?", (f"%{file.name}", num)).fetchone()[0]
    page = Image.open(io.BytesIO(_bring(address(file, num, WIDTHS[-1]))))
    out = io.BytesIO()
    page.crop(tuple(round(v * page.width / wide) for v in box)).convert("RGB").save(out, "JPEG", quality=88)
    return out.getvalue()


drawing.apart = _apart

# --------------------------------------------------------------------------- what is of the computer


def _no_zotero(*_: Any, **__: Any) -> Any:
    raise zotero.ZoteroError(NO_ZOTERO)


zotero.open_library = _no_zotero
_progress = zotero_write.progress
# Nothing made here is counted as waiting for Zotero, which is as if it were closed.
zotero_write.progress = lambda conn: {**_progress(conn), "waiting": 0, "codes": False, "state": "closed", "message": "", "notes": {**_progress(conn)["notes"], "waiting": 0}}
_of_work = reading_notes.of_work
reading_notes.of_work = lambda *args: {**_of_work(*args), "error": ""}  # the notes that are here are all there is, and nothing went wrong


def _refused(method: str, path: str, body: bytes) -> Optional[str]:
    if path == "/api/settings" and method == "POST":
        said = json.loads(body or b"{}")
        return None if isinstance(said, dict) and set(said) <= {"language"} else ONLY  # a key typed here would be for nothing
    if method == "GET" and ASKED_ALWAYS.fullmatch(path):
        return None
    return ONLY if any(m in ("*", method) and p.fullmatch(path) for m, p in REFUSED) else None


def begin(language_of: str) -> None:
    """Opens the library, in the language of the page. It is what `lifespan` does in the program, without the queues."""
    init_db()
    with db_session() as conn:
        # With no Tesseract, the library would say that it is missing in this computer.
        conn.executemany("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", [("language", "en" if language_of == "en" else "pt"), ("text_quality", "0")])
        language.load(conn)


Answer = Tuple[int, Dict[str, str], bytes]


async def answer(method: str, path: str, query: str, headers: List[List[str]], body: bytes) -> Answer:
    """What the program answers to a request of the page."""
    if why := _refused(method, path, body):
        return 409, {"content-type": "application/json"}, json.dumps({"detail": language.say(why)}).encode()
    await _bring_before(path, query)
    status, heads, parts, told = 500, [], [], False

    async def receive() -> Dict[str, Any]:
        nonlocal told
        if told:
            return {"type": "http.disconnect"}
        told = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message: Dict[str, Any]) -> None:
        nonlocal status, heads
        if message["type"] == "http.response.start":
            status, heads = message["status"], message["headers"]
        else:
            parts.append(message.get("body", b""))

    asked = [(b"host", b"127.0.0.1"), (b"origin", b"http://127.0.0.1"), (b"content-length", str(len(body)).encode())]
    asked += [(k.encode(), v.encode()) for k, v in headers if k in ("content-type", "accept-language")]
    done: Awaitable[None] = app({
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "path": path, "raw_path": path.encode(), "root_path": "", "scheme": "http",
        "query_string": query.encode(), "headers": asked, "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 80),
    }, receive, send)
    await done
    return status, {k.decode(): v.decode() for k, v in heads if k != b"content-security-policy"}, b"".join(parts)
