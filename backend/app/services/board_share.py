"""What the computer and the devices tell each other of a board, so that all end with the same one whatever the order in which they hear it.

It has no database, no files of the user, no clock and no network, and is written again in TypeScript for the reader (`src/boards.ts`): a change
to one goes to the other, and `tests/boards.test.ts` there compares them.

A version says of each device how many changes made there are in it (`clock`). So, of two versions, either one comes from the other, and is the
newer, or both changed apart: then they are joined by `board_merge.py`, from the last version that both come from, and what comes out has the
changes of both. Whoever joins the same two gets the same, and says so without counting it as a change of their own.

  - Joining three in another order may write the same drawing in another way, with the same clock: all then choose the same of them (`_order`).
  - A clock may never stand for two drawings of who made them: a version is kept before it is sent, and each change counts one more.
  - The last common version is what tells what was deleted. A file has, beside the newest version, those that may still be that for somebody
    (`pruned`), with each different element written once (`packed`).
  - A board that was deleted is a version too, `gone`, with the drawing it had. One changed by who did not know of it comes back.

The pictures are files of their own, named by what is in them (`picture_name`), as they are large and never change; a version only names them.
"""

import gzip
import hashlib
import json
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from app.services import board_merge
from app.services.board_merge import Scene, _text

Clock = Dict[str, int]
Version = Dict[str, Any]  # clock, at, name, gone and scene

FORMAT = 1
STATE = ("viewBackgroundColor", "gridSize", "gridStep", "gridModeEnabled")  # what is of the drawing; the rest is of who sees it
FILE_RE = re.compile(r"quadro-([0-9a-f]{32})-([0-9a-f]{8})\.stacks")
PICTURE_RE = re.compile(r"imagem-[0-9a-f]{32}\.stacks")


def file_name(key: str, who: str) -> str:
    """Koofr refuses to give files with some endings, and is known to give those with this one."""
    return f"quadro-{key}-{who}.stacks"


# --------------------------------------------------------------------------- the drawing


def picture_name(picture: Dict[str, Any]) -> str:
    said = hashlib.sha256(f"{picture['mimeType']}\n{picture['dataURL']}".encode("utf-8")).hexdigest()
    return f"imagem-{said[:32]}.stacks"


def lean(scene: Scene, before: Optional[Scene] = None) -> Tuple[Scene, Dict[str, Dict[str, str]]]:
    """
    A drawing as it is told, and its pictures by their names. One that is not in the drawing, as it did not come yet, goes on with the name it
    had `before`.
    """
    there = [e for e in scene["elements"] if not e.get("isDeleted")]
    files, named, pictures = scene.get("files") or {}, (before or {}).get("files") or {}, {}
    out: Dict[str, str] = {}
    for i in sorted({str(e["fileId"]) for e in there if e.get("fileId")}):
        f = files.get(i)
        if isinstance(f, dict) and isinstance(f.get("dataURL"), str) and isinstance(f.get("mimeType"), str):
            picture = {"mimeType": f["mimeType"], "dataURL": f["dataURL"]}
            out[i] = picture_name(picture)
            pictures[out[i]] = picture
        elif i in named:
            out[i] = named[i]
    state = scene.get("appState") or {}
    return {"elements": there, "appState": {k: state[k] for k in STATE if state.get(k) is not None}, "files": out}, pictures


# --------------------------------------------------------------------------- versions


def _within(a: Clock, b: Clock) -> bool:
    return all(b.get(k, 0) >= n for k, n in a.items())


def _order(v: Version) -> str:
    return _text(v)


def said(v: Version) -> str:
    """Tells one version from another."""
    return board_merge._copy_id("", _order(v))


def same(a: Version, b: Version) -> bool:
    """Whether nobody drew anything from one to the other, although another Excalidraw may have written it in its own way."""
    x, y = (board_merge.elements(v["scene"]) for v in (a, b))
    return (
        a["name"] == b["name"] and a["gone"] == b["gone"] and x.keys() == y.keys() and not any(board_merge.changed(x[i], y[i]) for i in x)
        and all(a["scene"][k] == b["scene"][k] for k in ("appState", "files"))
    )


def drawn(head: Optional[Version], who: str, at: str, name: str, scene: Scene, gone: bool = False, least: int = 0) -> Version:
    """What `who` made of the newest version. `least` is the highest count of theirs that anybody ever heard."""
    clock = (head or {}).get("clock", {})
    return {"clock": {**clock, who: max(clock.get(who, 0), least) + 1}, "at": at, "name": name, "gone": gone, "scene": scene}


def _common(a: Clock, b: Clock, known: Iterable[Version]) -> List[Version]:
    """The last versions that both come from: one, but for who heard the same news in another order."""
    found = {_order(v): v for v in known if _within(v["clock"], a) and _within(v["clock"], b)}
    return [found[k] for k in sorted(found) if not any(
        o != k and _within(found[k]["clock"], v["clock"]) and (found[k]["clock"] != v["clock"] or o > k) for o, v in found.items())]


def join(a: Version, b: Version, known: Sequence[Version]) -> Version:
    """Two versions as one. The order does not count."""
    if a["clock"] == b["clock"]:
        return max(a, b, key=_order)
    if _within(a["clock"], b["clock"]):
        return b
    if _within(b["clock"], a["clock"]):
        return a
    base: Optional[Version] = None
    for v in _common(a["clock"], b["clock"], known):
        base = join(base, v, known) if base else v
    name = board_merge._keys({"name": base["name"]} if base else None, {"name": a["name"]}, {"name": b["name"]})["name"]
    return {
        "clock": {k: max(a["clock"].get(k, 0), b["clock"].get(k, 0)) for k in a["clock"].keys() | b["clock"].keys()},
        "at": max(a["at"], b["at"]), "name": name, "gone": a["gone"] and b["gone"],
        "scene": board_merge.merge(base and base["scene"], a["scene"], b["scene"]).scene,
    }


def heard(head: Optional[Version], known: Sequence[Version], heads: Iterable[Version]) -> Version:
    """The newest version, with those of the others in it. `known` is all that anybody said, `heads` too."""
    for v in sorted(heads, key=_order):
        head = join(head, v, known) if head else v
    assert head
    return head


def pruned(head: Version, known: Iterable[Version], clocks: Iterable[Clock]) -> List[Version]:
    """The newest version, and then those from which somebody whose last known clock is one of `clocks` may have gone on."""
    known = list(known)
    kept = {_order(head): head}
    for clock in clocks:
        kept.update((_order(v), v) for v in _common(head["clock"], clock, known))
    return list(kept.values())


# --------------------------------------------------------------------------- files


def packed(key: str, who: str, versions: Sequence[Version]) -> Dict[str, Any]:
    """The newest is the first."""
    pool: Dict[str, int] = {}
    elements, out = [], []
    for v in versions:
        of = []
        for e in v["scene"]["elements"]:
            text = _text(e)
            if text not in pool:
                pool[text] = len(elements)
                elements.append(e)
            of.append(pool[text])
        out.append({**{k: v[k] for k in ("clock", "at", "name", "gone")}, "of": of, **{k: v["scene"][k] for k in ("appState", "files")}})
    return {"format": FORMAT, "board": key, "by": who, "elements": elements, "versions": out}


def unpacked(data: Any) -> List[Version]:
    """`ValueError` when it is not a board, or is of a later program."""
    try:
        if data["format"] != FORMAT or not data["versions"]:
            raise ValueError
        out = []
        for v in data["versions"]:
            files = {str(i): name for i, name in v["files"].items() if PICTURE_RE.fullmatch(name)}
            scene = {"elements": [data["elements"][n] for n in v["of"]], "appState": dict(v["appState"]), "files": files}
            if not all(isinstance(e, dict) for e in scene["elements"]) or not all(isinstance(n, int) and n > 0 for n in v["clock"].values()) or not v["clock"]:
                raise ValueError
            out.append({"clock": dict(v["clock"]), "at": str(v["at"]), "name": str(v["name"]), "gone": bool(v["gone"]), "scene": scene})
        return out
    except (KeyError, IndexError, TypeError, AttributeError) as e:
        raise ValueError from e


def to_file(data: Any) -> bytes:
    """All in ASCII, as half of a letter that a drawing may have cannot be written otherwise."""
    return gzip.compress(json.dumps(data, separators=(",", ":")).encode("ascii"), mtime=0)


def from_file(data: bytes) -> Any:
    try:
        return json.loads(gzip.decompress(data))
    except (OSError, EOFError, ValueError) as e:  # it was being written
        raise ValueError from e
