"""Boards: the drawings of Excalidraw made here, one `.excalidraw` each in the folder of the notes, which the plugin of Obsidian opens too.

Only those made here are opened. The file cannot say that it is one of ours, as the plugin writes again, in its own way, all that is around the
elements; so the table `boards` has where each one is. One that got another name or folder, inside the folder of the notes, is known by its
elements, whose ids nobody else gives (`_where`).

  every   those there are, the last changed first
  make    a new one, empty or, when the file of another changed on both sides, with what was drawn here (`copy`)
  read    what is in the file, and its `revision`, the digest of it
  born    one that was made in a device, or that comes back (`board_sync.py`)
  save    writes it, to the letter. If the file is not the one that was read, as it was changed in Obsidian, the two are joined (`board_merge.py`)

What is drawn is of the page (`frontend/src/board`): here it is a text that must be a drawing.

To join two versions one has to know the last that both had. `board_versions` keeps the last ones of each board by their revision, and the page
says which it began with, as two windows may have begun with different ones. One that is not known any more is no base, and then all stays.

The plugin of Obsidian saves by itself, and one that was saving when we wrote may write what it had from before over ours. What we had put in
the drawing is then not in the file, and would be taken for deleted there. So a file that has nothing of what our last version brought is of
who never saw it, and the base is the version before that (`_base`).
"""

import hashlib
import json
import re
import sqlite3
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from app import language
from app.services import board_merge, obsidian
from app.services.obsidian import ObsidianError

SUFFIX = ".excalidraw"
EMPTY = {"type": "excalidraw", "version": 2, "source": "cotejo", "elements": [], "appState": {"viewBackgroundColor": "#ffffff"}, "files": {}}
LONGEST_NAME = 100
VERSIONS = 20  # of each board


class BoardGone(LookupError):
    """It is not in the folder any more; the message is for the user."""


def _scene(text: str) -> Dict[str, Any]:
    """A drawing. `ValueError` when it is not one."""
    scene = json.loads(text.removeprefix("\ufeff"))
    if not isinstance(scene, dict) or scene.get("type") != "excalidraw" or not isinstance(scene.get("elements"), list) or not all(isinstance(e, dict) for e in scene["elements"]):
        raise ValueError
    return scene


def _ids(scene: Dict[str, Any]) -> List[str]:
    """Of what was not deleted."""
    return [str(e["id"]) for e in scene["elements"] if e.get("id") and not e.get("isDeleted")]


def _bytes(file: Path) -> bytes:
    try:
        return file.read_bytes()
    except OSError as e:
        raise ObsidianError(f"Não consegui ler o quadro “{file.stem}”.") from e


def _revision(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _keep(conn: sqlite3.Connection, board_id: int, file: Path, ids: List[str]) -> None:
    conn.execute("UPDATE boards SET file = ?, elements_json = ? WHERE id = ?", (str(file), json.dumps(ids), board_id))


def _remember(conn: sqlite3.Connection, board_id: int, revision: str, scene: Dict[str, Any], parent: str = "") -> None:
    """Keeps a version, and forgets the oldest. One that is there goes on with its parent."""
    lean = zlib.compress(json.dumps({**scene, "files": {}}, ensure_ascii=False).encode("utf-8", "surrogatepass"))
    old = conn.execute("SELECT parent FROM board_versions WHERE board_id = ? AND revision = ?", (board_id, revision)).fetchone()
    conn.execute("INSERT OR REPLACE INTO board_versions (board_id, revision, parent, scene) VALUES (?, ?, ?, ?)", (board_id, revision, old["parent"] or parent if old else parent, lean))
    conn.execute("DELETE FROM board_versions WHERE board_id = ?1 AND id NOT IN (SELECT id FROM board_versions WHERE board_id = ?1 ORDER BY id DESC LIMIT ?2)", (board_id, VERSIONS))


def _version(conn: sqlite3.Connection, board_id: int, revision: str) -> Optional[Tuple[Dict[str, Any], str]]:
    row = conn.execute("SELECT scene, parent FROM board_versions WHERE board_id = ? AND revision = ?", (board_id, revision)).fetchone()
    return (json.loads(zlib.decompress(row["scene"]).decode("utf-8", "surrogatepass")), row["parent"]) if row else None


def _saw(before: Dict[str, Any], ours: Dict[str, Any], there: Dict[str, Any]) -> bool:
    """
    Whether who wrote `there` had `ours`, which was written over `before`: there is in it something of what changed then. What was new says it
    best. Of what was only changed, another change may be of who never saw ours, but then its version is seldom higher in all of them.
    """
    was, now, theirs = (board_merge.elements(s) for s in (before, ours, there))
    if new := now.keys() - was.keys():
        return not new.isdisjoint(theirs)
    if put := [i for i in now if i in theirs and board_merge.changed(was[i], now[i])]:
        version = [(theirs[i].get("version") or 0) - (now[i].get("version") or 0) for i in put]
        return any(not board_merge.changed(now[i], theirs[i]) for i in put) or min(version) > 0
    gone = was.keys() - now.keys()
    return not gone or not gone <= theirs.keys()


def _base(conn: sqlite3.Connection, board_id: int, revision: str, there: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], str]:
    """The last version that the one of `revision` and what is in the file both come from, and its revision."""
    version, seen = _version(conn, board_id, revision), {revision}
    while version and version[1] and version[1] not in seen:
        before = _version(conn, board_id, version[1])
        if not before or _saw(before[0], version[0], there):
            break
        revision, version = version[1], before
        seen.add(revision)
    return (version[0] if version else None), revision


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
                same = len(mine & set(_ids(_scene(_bytes(other).decode("utf-8")))))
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


def _named(name: str) -> str:
    return " ".join(re.sub(r'[\\/:*?"<>|#^\[\]\x00-\x1f]', " ", name).split())[:LONGEST_NAME].strip(" .")


def born(conn: sqlite3.Connection, name: str, text: str, key: str) -> Path:
    """The file of a board that has its key already. If the vault has a drawing with its name, it gets a number."""
    folder, vault = obsidian._folder(conn)
    taken, name = _taken(vault), _named(name) or language.of("Quadro", "Board")
    name = next(n for n in (name, *(f"{name} ({i})" for i in range(2, 10000))) if f"{n}{SUFFIX}".lower() not in taken)
    file, drawn = folder / f"{name}{SUFFIX}", _checked(text)
    obsidian._put(file, text.encode("utf-8"), None)
    conn.execute("DELETE FROM boards WHERE file = ? COLLATE NOCASE AND key != ?", (str(file), key))
    conn.execute("INSERT INTO boards (file, key) VALUES (?1, ?2) ON CONFLICT (key) DO UPDATE SET file = ?1", (str(file), key))
    board_id = conn.execute("SELECT id FROM boards WHERE key = ?", (key,)).fetchone()[0]
    _keep(conn, board_id, file, _ids(drawn))
    _remember(conn, board_id, _revision(text.encode("utf-8")), drawn)
    return file


def replace(conn: sqlite3.Connection, board_id: int, file: Path, before: bytes, data: bytes, parent: Optional[str] = None) -> str:
    """Writes a drawing over the file as it was read, and gives its revision."""
    if data != before:
        obsidian._put(file, data, before)
    now, there = _revision(data), _revision(before)
    scene = _scene(data.decode("utf-8"))
    _keep(conn, board_id, file, _ids(scene))
    if now != there:
        _remember(conn, board_id, now, scene, parent=there if parent is None else parent)
    return now


def make(conn: sqlite3.Connection, name: str, copy: Optional[int] = None, scene: Optional[str] = None) -> Dict[str, Any]:
    """A new board, with the name given or, if it is a copy, with that of the other and what tells them apart."""
    folder, vault = obsidian._folder(conn)
    taken = _taken(vault)
    if copy is not None:
        first = f"{Path(_board(conn, copy)['file']).stem} ({language.of('cópia', 'copy')}"
        name = next(n for n in (f"{first})", *(f"{first} {i})" for i in range(2, 10000))) if f"{n}{SUFFIX}".lower() not in taken)
    else:
        name = _named(name)
        if not name:
            raise ObsidianError("Dê um nome ao quadro.")
        if f"{name}{SUFFIX}".lower() in taken:
            raise ObsidianError(f"Já existe no cofre um desenho com o nome “{name}”. Escolha outro.")
    text = json.dumps(EMPTY, indent=2) if scene is None else scene
    drawn = _checked(text)
    file = folder / f"{name}{SUFFIX}"
    obsidian._put(file, text.encode("utf-8"), None)
    conn.execute("DELETE FROM boards WHERE file = ? COLLATE NOCASE", (str(file),))  # one that had this name, and is not there any more
    board_id = int(conn.execute("INSERT INTO boards (file, elements_json, key) VALUES (?, ?, lower(hex(randomblob(16))))", (str(file), json.dumps(_ids(drawn)))).lastrowid)
    revision = _revision(text.encode("utf-8"))
    _remember(conn, board_id, revision, drawn)
    return {"id": board_id, **obsidian._shown(file, vault), "revision": revision, "scene": text, "behind": False}


def _checked(scene: str) -> Dict[str, Any]:
    try:
        scene.encode("utf-8")
        return _scene(scene)
    except ValueError as e:
        raise ObsidianError("O que chegou para salvar não é um desenho do Excalidraw. Nada foi gravado.") from e


def read(conn: sqlite3.Connection, board_id: int, seen: str = "") -> Dict[str, Any]:
    """
    The board as it is in the vault. `scene` is None when it is still the one that was `seen`, and `behind` says that who wrote it did not have
    that one, so that what is there is not all that was saved here.
    """
    folder, vault = obsidian._folder(conn)
    file = _where(conn, _board(conn, board_id), folder)
    if not file:
        raise BoardGone("Este quadro não está mais na pasta das notas do Obsidian.")
    data = _bytes(file)
    shown = {"id": board_id, **obsidian._shown(file, vault), "revision": _revision(data)}
    if shown["revision"] == seen:
        return {**shown, "scene": None, "behind": False}
    try:
        text = data.decode("utf-8-sig")
        scene = _scene(text)
    except ValueError as e:
        raise ObsidianError(f"O arquivo do quadro “{file.stem}” está incompleto ou não é um desenho do Excalidraw. Veja no Obsidian o que há nele.") from e
    _keep(conn, board_id, file, _ids(scene))
    _remember(conn, board_id, shown["revision"], scene)
    return {**shown, "scene": text, "behind": bool(seen) and _base(conn, board_id, seen, scene)[1] != seen}


def save(conn: sqlite3.Connection, board_id: int, scene: str, revision: str, back: bool = False) -> Dict[str, Any]:
    """
    Writes the board over the file that was read, whose digest is `revision`. When the file is another, what is written is the two joined, and
    `joined` has it, with what was there and what to tell the user. `ask` is why nothing was written: `gone`, or `broken` if what is there is
    not a drawing.

    With `back`, joining is undone: `scene` is what was in the file, and is only written if nobody changed it since. If not, `ask` is `changed`.
    """
    mine = _checked(scene)
    folder, _ = obsidian._folder(conn)
    file = _where(conn, _board(conn, board_id), folder)
    if not file:
        return {"revision": revision, "ask": "gone", "joined": None}
    before, data, joined = _bytes(file), scene.encode("utf-8"), None
    there = _revision(before)
    if there != revision:
        if back:
            return {"revision": revision, "ask": "changed", "joined": None}
        try:
            text = before.decode("utf-8")
            theirs = _scene(text)
        except ValueError:
            return {"revision": revision, "ask": "broken", "joined": None}
        _remember(conn, board_id, there, theirs)
        done = board_merge.merge(_base(conn, board_id, revision, theirs)[0], mine, theirs)
        told = board_merge.brought(mine, done)
        mine = done.scene
        scene = json.dumps(mine, indent=2, ensure_ascii=False)
        data = scene.encode("utf-8")
        joined = {"scene": scene, "theirs": text, **told}
    now = replace(conn, board_id, file, before, data, parent="" if back else None)
    return {"revision": now, "ask": "", "joined": joined}
