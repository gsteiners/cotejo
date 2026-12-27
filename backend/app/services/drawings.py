"""In which drawings and notes of the user's vault each highlight is. It only reads there.

Whatever points to a highlight has its key in Zotero: the links of a card, `[[note#^KEY]]`, the picture `KEY.jpg` of a crop. So it is enough
to look for the keys, and it does not matter who wrote them. There are two kinds of file:

  drawing   `.excalidraw`, or a `.md` whose properties say it is one. In the `.md` the drawing itself may be compressed, but the plugin
            writes the links and the texts above it, and only of what was not deleted
  note      any other `.md`, also those made here (`obsidian.py`)

`scan` keeps in memory what each file has and reads again only those that changed, so the first time takes about a second in a vault of
thousands of notes, and the next ones hundredths. With each key goes what to put after `#^` in the link, to open the file at that place: the
passage of a note, or the element of a drawing. It is empty when there is none, and the file opens where it was left.
"""

import json
import os
import re
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, Iterable, List, NamedTuple, Tuple

from app.services import highlights, obsidian

KEY = re.compile(rb"(?:(?<![A-Za-z0-9])|(?<=%[0-9A-F]{2}))[A-Z0-9]{8}(?![A-Za-z0-9])")  # after `%5E`, in an address
PASSAGE = re.compile(rb"(?:^|[ \t])\^([A-Z0-9]{8})[ \t\r]*$", re.M)
PROPERTIES = re.compile(rb"\A(?:\xef\xbb\xbf)?---\r?\n(.*?)^---", re.S | re.M)
IS_DRAWING = re.compile(rb"^excalidraw-plugin[ \t]*:", re.M)
SCENE = re.compile(rb"^##? Drawing[ \t\r]*\n```", re.M)
ELEMENT = re.compile(rb"^(\S{8}): |[ \t]\^(\S{8})[ \t\r]*$")  # of a link, and of a text


class Seen(NamedTuple):
    """What a file has."""

    stamp: Tuple[int, int]  # its date and size when it was read
    drawing: bool
    places: Dict[str, str]  # the keys, and what goes after `#^` for each


_lock = threading.Lock()
_vault = Path()
_seen: Dict[Path, Seen] = {}


def _first(found: Iterable[Tuple[bytes, bytes]]) -> Dict[str, str]:
    """One place for each key: the first that can be pointed to."""
    places: Dict[str, str] = {}
    for key, at in found:
        if not places.get(name := key.decode()):
            places[name] = at.decode("utf-8", "replace")
    return places


def _of_scene(data: bytes) -> Dict[str, str]:
    """Of a drawing that is only JSON, where the pictures are too, and maybe what was deleted."""
    try:
        elements = [e for e in json.loads(data)["elements"] if not e.get("isDeleted")]
        return _first((key, str(e.get("id", "")).encode()) for e in elements for key in KEY.findall(json.dumps(e).encode()))
    except (ValueError, KeyError, TypeError, AttributeError):  # another program is writing it, or it is not one
        return {}


def _of_drawing(data: bytes) -> Dict[str, str]:
    scene = None
    for scene in SCENE.finditer(data):
        pass
    lines = data[:scene.start() if scene else len(data)].split(b"\n")
    return _first((key, (m[1] or m[2]) if (m := ELEMENT.search(line)) else b"") for line in lines for key in KEY.findall(line))


def _read(file: Path, stamp: Tuple[int, int]) -> Seen:
    data = file.read_bytes()
    if file.suffix.lower() == ".excalidraw":
        return Seen(stamp, True, _of_scene(data))
    properties = PROPERTIES.match(data)
    if properties and IS_DRAWING.search(properties[1]):
        return Seen(stamp, True, _of_drawing(data))
    passages = set(PASSAGE.findall(data))
    return Seen(stamp, False, _first((key, key if key in passages else b"") for key in KEY.findall(data)))


def scan(vault: Path) -> Dict[Path, Seen]:
    """The drawings and notes of the vault, as they are now. One that cannot be read at the moment stays as it was."""
    global _vault, _seen
    with _lock:
        before = _seen if vault == _vault else {}
        now: Dict[Path, Seen] = {}
        for at, _, names in obsidian._walk(vault):
            for name in names:
                if not name.lower().endswith((".md", ".excalidraw")):
                    continue
                file = Path(at) / name
                old = before.get(file)
                try:
                    stat = os.stat(file)
                    stamp = (stat.st_mtime_ns, stat.st_size)
                    now[file] = old if old and old.stamp == stamp else _read(file, stamp)
                except OSError:
                    if old:
                        now[file] = old
        _vault, _seen = vault, now
        return now


def of_work(conn: sqlite3.Connection, work_id: int, vault: Path, seen: Dict[Path, Seen]) -> Dict[str, Any]:
    """
    The files where the highlights of a work are, drawings first, and for each highlight, by its key, which of them and at what place.
    One that was joined to another counts as that other, as its links open it.
    """
    ids = {r["id"]: r["zotero_key"] for r in conn.execute("SELECT h.id, h.zotero_key FROM highlights h JOIN documents d ON d.id = h.document_id WHERE d.work_id = ?", (work_id,))}
    now = {key: key for key in ids.values() if key}
    joined = conn.execute(
        """SELECT DISTINCT j.key FROM highlight_edits e, json_each(e.changes_json) j
           WHERE e.work_id = ? AND e.action = 'join' AND e.undone = 0 AND json_extract(j.value, '$.after') IS NULL""",
        (work_id,),
    ).fetchall()
    for (key,) in joined:
        if key not in now and any(key in s.places for s in seen.values()):
            if other := ids.get((highlights.find(conn, key, "") or {}).get("highlight")):
                now[key] = other
    files: List[Dict[str, Any]] = []
    marks: Dict[str, List[Tuple[int, str]]] = {}
    for file, s in sorted(seen.items(), key=lambda f: (not f[1].drawing, f[0].name.lower(), str(f[0]))):
        here: Dict[str, str] = {}
        for key, at in s.places.items():
            if key in now and not here.get(now[key]):
                here[now[key]] = at
        if here:
            shown = obsidian._shown(file, vault)
            files.append({**shown, "name": shown["name"].removesuffix(".excalidraw"), "drawing": s.drawing})
            for key, at in here.items():
                marks.setdefault(key, []).append((len(files) - 1, at))
    return {"files": files, "marks": marks}
