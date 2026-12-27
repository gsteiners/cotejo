"""Boards: the drawings of Excalidraw made here, one `.excalidraw` each in the folder of the notes, which the plugin of Obsidian opens too.

Only those made here are opened. The file cannot say that it is one of ours, as the plugin writes again, in its own way, all that is around the
elements; so the table `boards` has where each one is. One that got another name or folder, inside the folder of the notes, is known by its
elements, whose ids nobody else gives (`_where`).

  every   those there are, the last changed first
  make    a new one, empty or, when the file of another changed on both sides, with what was drawn here (`copy`)
  read    what is in the file, and its `revision`, the digest of it
  save    writes it, if the file is still the one that was read. If not, nothing is written, and the user chooses

What is drawn is of the page (`frontend/src/board`): here it is a text that must be a drawing, and is kept to the letter.
"""

import hashlib
import json
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from app import language
from app.services import obsidian
from app.services.obsidian import ObsidianError

SUFFIX = ".excalidraw"
EMPTY = {"type": "excalidraw", "version": 2, "source": "cotejo", "elements": [], "appState": {"viewBackgroundColor": "#ffffff"}, "files": {}}
LONGEST_NAME = 100


class BoardGone(LookupError):
    """It is not in the folder any more; the message is for the user."""


def _elements(text: str) -> List[Dict[str, Any]]:
    """The elements of a drawing that were not deleted. `ValueError` when it is not one."""
    scene = json.loads(text)
    if not isinstance(scene, dict) or scene.get("type") != "excalidraw" or not isinstance(scene.get("elements"), list) or not all(isinstance(e, dict) for e in scene["elements"]):
        raise ValueError
    return [e for e in scene["elements"] if not e.get("isDeleted")]


def _ids(text: str) -> List[str]:
    return [str(e["id"]) for e in _elements(text) if e.get("id")]


def _bytes(file: Path) -> bytes:
    try:
        return file.read_bytes()
    except OSError as e:
        raise ObsidianError(f"Não consegui ler o quadro “{file.stem}”.") from e


def _revision(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _keep(conn: sqlite3.Connection, board_id: int, file: Path, ids: List[str]) -> None:
    conn.execute("UPDATE boards SET file = ?, elements_json = ? WHERE id = ?", (str(file), json.dumps(ids), board_id))


def _where(conn: sqlite3.Connection, board: sqlite3.Row, folder: Path) -> Optional[Path]:
    """Its file, or None. Under another name, it is the one that has most of its elements."""
    file = Path(board["file"])
    if file.is_relative_to(folder) and file.is_file():
        return file
    mine: Set[str] = set(json.loads(board["elements_json"]))
    if not mine or file.is_file():
        return None
    known = {r[0].lower() for r in conn.execute("SELECT file FROM boards")}
    best, most = None, len(mine) / 2
    for at, _, names in obsidian._walk(folder):
        for other in (Path(at) / name for name in names if name.lower().endswith(SUFFIX)):
            if str(other).lower() in known:
                continue
            try:
                same = len(mine & set(_ids(_bytes(other).decode("utf-8-sig"))))
            except ValueError:  # `ObsidianError` too: one that cannot be read is not taken for it
                continue
            if same > most:
                best, most = other, same
    if best:
        conn.execute("UPDATE boards SET file = ? WHERE id = ?", (str(best), board["id"]))
    return best


def _board(conn: sqlite3.Connection, board_id: int) -> sqlite3.Row:
    board = conn.execute("SELECT * FROM boards WHERE id = ?", (board_id,)).fetchone()
    if not board:
        raise BoardGone("Este quadro não está mais na pasta das notas do Obsidian.")
    return board


def every(conn: sqlite3.Connection) -> Dict[str, Any]:
    folder, vault = obsidian._folder(conn)
    there = []
    for board in conn.execute("SELECT * FROM boards").fetchall():
        try:
            if file := _where(conn, board, folder):
                there.append((file.stat().st_mtime, {"id": board["id"], **obsidian._shown(file, vault)}))
        except OSError:  # it has just gone
            continue
    return {"folder": str(folder.relative_to(vault)) if folder != vault else vault.name, "boards": [b for _, b in sorted(there, key=lambda t: -t[0])]}


def _taken(vault: Path) -> Set[str]:
    """
    The names a new board may not have. `[[name.excalidraw]]` finds a drawing wherever it is, also one whose file is `name.excalidraw.md`, and a
    link the user made to theirs could begin to open ours.
    """
    return {name.lower().removesuffix(".md") for _, _, names in obsidian._walk(vault) for name in names}


def make(conn: sqlite3.Connection, name: str, copy: Optional[int] = None, scene: Optional[str] = None) -> Dict[str, Any]:
    """A new board, with the name given or, if it is a copy, with that of the other and what tells them apart."""
    folder, vault = obsidian._folder(conn)
    taken = _taken(vault)
    if copy is not None:
        first = f"{Path(_board(conn, copy)['file']).stem} ({language.of('cópia', 'copy')}"
        name = next(n for n in (f"{first})", *(f"{first} {i})" for i in range(2, 10000))) if f"{n}{SUFFIX}".lower() not in taken)
    else:
        name = " ".join(re.sub(r'[\\/:*?"<>|#^\[\]\x00-\x1f]', " ", name).split())[:LONGEST_NAME].strip(" .")
        if not name:
            raise ObsidianError("Dê um nome ao quadro.")
        if f"{name}{SUFFIX}".lower() in taken:
            raise ObsidianError(f"Já existe no cofre um desenho com o nome “{name}”. Escolha outro.")
    text = json.dumps(EMPTY, indent=2) if scene is None else scene
    ids = _checked(text)
    file = folder / f"{name}{SUFFIX}"
    obsidian._put(file, text.encode("utf-8"), None)
    conn.execute("DELETE FROM boards WHERE file = ? COLLATE NOCASE", (str(file),))  # one that had this name, and is not there any more
    board_id = conn.execute("INSERT INTO boards (file, elements_json) VALUES (?, ?)", (str(file), json.dumps(ids))).lastrowid
    return {"id": board_id, **obsidian._shown(file, vault), "revision": _revision(text.encode("utf-8")), "scene": text}


def _checked(scene: str) -> List[str]:
    try:
        scene.encode("utf-8")
        return _ids(scene)
    except ValueError as e:
        raise ObsidianError("O que chegou para salvar não é um desenho do Excalidraw. Nada foi gravado.") from e


def read(conn: sqlite3.Connection, board_id: int, seen: str = "") -> Dict[str, Any]:
    """The board as it is in the vault. `scene` is None when it is still the one that was `seen`."""
    folder, vault = obsidian._folder(conn)
    file = _where(conn, _board(conn, board_id), folder)
    if not file:
        raise BoardGone("Este quadro não está mais na pasta das notas do Obsidian.")
    data = _bytes(file)
    shown = {"id": board_id, **obsidian._shown(file, vault), "revision": _revision(data)}
    if shown["revision"] == seen:
        return {**shown, "scene": None}
    try:
        text = data.decode("utf-8-sig")
        ids = _ids(text)
    except ValueError as e:
        raise ObsidianError(f"O arquivo do quadro “{file.stem}” está incompleto ou não é um desenho do Excalidraw. Veja no Obsidian o que há nele.") from e
    _keep(conn, board_id, file, ids)
    return {**shown, "scene": text}


def save(conn: sqlite3.Connection, board_id: int, scene: str, revision: str) -> Dict[str, Any]:
    """
    Writes the board over the file that was read, whose digest is `revision`. When it is another, or is not there, nothing is written, and `ask`
    says which: `changed` or `gone`.
    """
    ids = _checked(scene)
    folder, _ = obsidian._folder(conn)
    file = _where(conn, _board(conn, board_id), folder)
    if not file:
        return {"revision": revision, "ask": "gone"}
    before, data = _bytes(file), scene.encode("utf-8")
    if _revision(before) != revision:
        return {"revision": revision, "ask": "changed"}
    if data != before:
        obsidian._put(file, data, before)
    _keep(conn, board_id, file, ids)
    return {"revision": _revision(data), "ask": ""}
