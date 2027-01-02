"""The program itself: whose library it has, where it is, and closing it from the screen.

Only `desktop.py`, which has no window of its own, can be closed from here (`arrange`): who opened the program in a terminal closes it there.
"""

import hashlib
import os
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app import system
from app.db import DATA_DIR, DB_PATH
from app.language import say
from app.services import maxqda, tablet
from app.services.ocr import exchange
from app.version import VERSION

router = APIRouter(prefix="/api/program", tags=["program"])

_end: Optional[Callable[[], None]] = None
_lost: Optional[int] = None  # the usual port, when another program has it


def arrange(end: Optional[Callable[[], None]], lost: Optional[int]) -> None:
    global _end, _lost
    _end, _lost = end, lost


def library() -> str:
    """A mark of the database that is open, by its place: two programs with the same one must never be open."""
    return hashlib.sha256(os.path.normcase(DB_PATH.resolve()).encode()).hexdigest()[:16]


def home(origin: str) -> str:
    """The address that goes in what is kept outside the program: with the usual port, even if today it is another."""
    return f"http://{urlsplit(origin).hostname}:{_lost}" if _lost else origin


def doing() -> List[str]:
    """What closing now would leave halfway. Reading and the OCR are not here: they go on from where they were."""
    return [say(text) for on, text in (
        (exchange.running(), "Um PDF está sendo trocado no Zotero. Se você encerrar agora, a troca será terminada ou desfeita quando o Cotejo abrir de novo."),
        (maxqda.progress()["running"], "A exportação para o MAXQDA vai parar no meio, e será preciso fazê-la de novo."),
        (tablet.progress()["running"], "O envio de livros ao tablet vai parar no meio, e será preciso pedi-lo de novo."),
    ) if on]


class Stop(BaseModel):
    force: bool = False


@router.get("")
def program() -> Dict[str, Any]:
    return {"name": "Cotejo", "version": VERSION, "library": library(), "folder": str(DATA_DIR.resolve()), "closable": _end is not None, "lost_port": _lost}


@router.post("/stop")
def stop(req: Stop) -> Dict[str, Any]:
    """Ends the program once this is answered. When something would stop halfway, it only says what, unless `force`."""
    if not _end:
        raise HTTPException(status_code=409, detail="O Cotejo foi aberto em um terminal, e é lá que se encerra: aperte Ctrl+C.")
    left = doing()
    if left and not req.force:
        return {"stopping": False, "doing": left}
    _end()
    return {"stopping": True, "doing": []}


@router.post("/folder")
def show_folder() -> Dict[str, bool]:
    system.open_folder(DATA_DIR)
    return {"opened": True}
