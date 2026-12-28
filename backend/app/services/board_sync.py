"""The boards between the vault and the devices, on their way through Koofr.

`tablet.py` brings what is there to a folder (`data/quadros`, only a copy) and sends what is left in `enviar`, inside it. What the files say is of
`board_share.py`; here they meet the vault, which counts as one more copy: what changed there since the last time is a change of this computer.

  status   how each board is, and changes nothing in the vault
  sync     writes in the vault what the devices drew, and leaves for them what changed here; only on the user's click
  choose   what becomes of a board that was deleted in the vault and somebody changed after that, without knowing

Only the boards made here or in the reader go: those of the table `boards`. One made in a device is born in the folder of the notes, with
another name if there is one with its name in the vault.

`board_shares` keeps of each board, by its key, the last versions, the revision and the name of its file when they were told, and whether the
file was already missing then (`deleted`). Nothing is deleted in the vault: a board whose file is gone is told to be gone, and one whose file
is back comes back. A board that is only out of the folder of the notes, as that is another now, is left as it is.
"""

import json
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

from app.services import board_merge, board_share, boards, obsidian
from app.services.board_share import Version
from app.services.obsidian import ObsidianError

WHO = "boards_who"  # in `app_settings`: the number of this computer among the devices
OUT = "enviar"

Row = Dict[str, Any]
Sides = Dict[str, List[Version]]  # by who said them, the newest first


class Vault(NamedTuple):
    """The file of a board, as it was read."""

    file: Path
    data: bytes
    revision: str
    scene: board_merge.Scene


class Step(NamedTuple):
    """What there is to do with a board."""

    key: str
    head: Version
    known: List[Version]
    sides: Sides
    row: Optional[sqlite3.Row]
    vault: Optional[Vault]
    write: bool  # in the vault
    make: bool  # a new file there
    ask: bool
    send: bool
    problem: str = ""


def _who(conn: sqlite3.Connection) -> str:
    row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (WHO,)).fetchone()
    if row:
        return row[0]
    who = secrets.token_hex(4)
    conn.execute("INSERT INTO app_settings (key, value) VALUES (?, ?)", (WHO, who))
    return who


def _now() -> str:
    return f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}"


# --------------------------------------------------------------------------- what is in Koofr


def _there(folder: Path) -> Dict[str, Any]:
    try:
        return json.loads((folder / "indice.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _said(folder: Path) -> Tuple[Dict[str, Sides], List[str]]:
    """What each one says of each board, and the boards of which a later program said something."""
    said: Dict[str, Sides] = {}
    later = []
    for name in _there(folder):
        if not (m := board_share.FILE_RE.fullmatch(name)):
            continue
        said.setdefault(m[1], {})
        data = None
        try:
            data = board_share.from_file((folder / name).read_bytes())
            said[m[1]][m[2]] = board_share.unpacked(data)
        except (OSError, ValueError):  # one that was being written comes whole the next time
            if isinstance(data, dict) and data.get("format") not in (None, board_share.FORMAT):
                later.append(m[1])
    return said, later


def _picture(folder: Path, name: str) -> Optional[Row]:
    try:
        picture = board_share.from_file((folder / name).read_bytes())
        return picture if board_share.picture_name(picture) == name else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


# --------------------------------------------------------------------------- one board


def _read(file: Path) -> Vault:
    data = boards._bytes(file)
    try:
        return Vault(file, data, boards._revision(data), boards._scene(data.decode("utf-8")))
    except ValueError as e:
        raise ObsidianError(f"O arquivo do quadro “{file.stem}” está incompleto ou não é um desenho do Excalidraw. Veja no Obsidian o que há nele.") from e


def _mine(conn: sqlite3.Connection, share: Optional[sqlite3.Row], head: Optional[Version], row: sqlite3.Row, vault: Vault, who: str, least: int) -> Version:
    """The newest version of this computer, with what changed in the vault since the last time."""
    told = board_share.lean(vault.scene, head and head["scene"])[0]
    if not share or not head:
        return board_share.drawn(None, who, _now(), vault.file.stem, told, least=least)
    back = bool(share["deleted"])
    if vault.revision == share["revision"] and vault.file.stem == share["stem"] and not back:
        return head
    base, began = boards._base(conn, row["id"], share["revision"], vault.scene)
    if back or began != share["revision"]:  # it has not all that was told since, and did not delete it: see `boards._base`
        told = board_merge.merge(base and board_share.lean(base)[0], told, head["scene"]).scene
    name = vault.file.stem if back or vault.file.stem != share["stem"] else head["name"]
    now = board_share.drawn(head, who, _now(), name, told, least=least)
    return head if board_share.same(head, now) else now


def _step(conn: sqlite3.Connection, notes: Path, folder: Path, key: str, sides: Sides, who: str) -> Optional[Step]:
    row = conn.execute("SELECT * FROM boards WHERE key = ?", (key,)).fetchone()
    share = conn.execute("SELECT * FROM board_shares WHERE key = ?", (key,)).fetchone()
    known = board_share.unpacked(board_share.from_file(share["versions"])) if share else []
    head = known[0] if known else None
    known = known + [v for versions in sides.values() for v in versions]
    least = max((v["clock"].get(who, 0) for v in known), default=0)
    file = boards._where(conn, row, notes) if row else None
    vault = _read(file) if file else None
    if vault:
        assert row
        head = _mine(conn, share, head, row, vault, who, least)
    elif row and not Path(row["file"]).is_relative_to(notes):
        return None
    elif head and not share["deleted"] and not head["gone"]:
        head = board_share.drawn(head, who, _now(), head["name"], head["scene"], gone=True, least=least)
    heads = [versions[0] for versions in sides.values()]
    if not head and not heads:
        return None
    if head:
        known.append(head)
    head = board_share.heard(head, known, heads)
    write = False
    if vault and not head["gone"]:
        told, pictures = board_share.lean(vault.scene, head["scene"])
        came = [name for name in head["scene"]["files"].values() if name not in pictures and (folder / name).is_file()]
        write = bool(came) or not board_share.same({**head, "scene": told}, head)
    live = not vault and not head["gone"]
    return Step(key, head, known, sides, row, vault, write, live and not share, live and bool(share), board_share.said(head) not in map(board_share.said, heads))


def _text(head: Version, vault: Optional[Vault], folder: Path) -> str:
    """The drawing as it goes to the file, with what else the file had."""
    before = vault.scene if vault else boards.EMPTY
    here, files = before.get("files") or {}, {}
    names = board_share.lean(before)[0]["files"]
    for i, name in head["scene"]["files"].items():
        if names.get(i) == name:
            files[i] = here[i]
        elif picture := _picture(folder, name):
            files[i] = {"id": i, "created": 0, **picture}
    state = {**{k: v for k, v in (before.get("appState") or {}).items() if k not in board_share.STATE}, **head["scene"]["appState"]}
    return json.dumps({**before, "elements": head["scene"]["elements"], "appState": state, "files": files}, indent=2, ensure_ascii=False)


def _leave(folder: Path, name: str, data: Any) -> None:
    out = folder / OUT
    out.mkdir(parents=True, exist_ok=True)
    (out / name).write_bytes(board_share.to_file(data))


def _do(conn: sqlite3.Connection, step: Step, folder: Path, who: str) -> None:
    """Writes what there is to write in the vault, keeps how the board is and leaves what goes to the devices."""
    head, vault, known, send = step.head, step.vault, step.known, step.send
    board_id = step.row["id"] if step.row else 0
    if vault:
        boards._keep(conn, board_id, vault.file, boards._ids(vault.scene))
        boards._remember(conn, board_id, vault.revision, vault.scene)
    if step.write or step.make:
        try:
            text = _text(head, vault, folder)
            data = text.encode("utf-8")
        except ValueError as e:
            raise ObsidianError(f"O quadro “{head['name']}” tem um texto que não pode ser gravado em um arquivo.") from e
        if vault:
            boards.replace(conn, board_id, vault.file, vault.data, data)
            file = vault.file
        else:
            file = boards.born(conn, head["name"], text, step.key)
            if file.stem != head["name"]:
                head = board_share.drawn(head, who, _now(), file.stem, head["scene"])
                known, send = [*known, head], True
        vault = _read(file)
    versions = board_share.pruned(head, known, [v[0]["clock"] for v in step.sides.values()])
    data = board_share.packed(step.key, who, versions)
    conn.execute(
        "INSERT OR REPLACE INTO board_shares (key, versions, revision, stem, deleted) VALUES (?, ?, ?, ?, ?)",
        (step.key, board_share.to_file(data), *((vault.revision, vault.file.stem, 0) if vault else (_revision(conn, step.key), head["name"], 1))),
    )
    if send:
        _leave(folder, board_share.file_name(step.key, who), data)
    if vault and not head["gone"]:
        there = _there(folder)
        for name, picture in board_share.lean(vault.scene)[1].items():
            if name not in there:
                _leave(folder, name, picture)


def _revision(conn: sqlite3.Connection, key: str) -> str:
    """The last one its file had, for when it comes back."""
    row = conn.execute("SELECT revision FROM board_shares WHERE key = ?", (key,)).fetchone()
    return row["revision"] if row else ""


# --------------------------------------------------------------------------- all of them


def _keys(conn: sqlite3.Connection, said: Dict[str, Sides]) -> List[str]:
    return list(dict.fromkeys([*(r[0] for r in conn.execute("SELECT key FROM boards UNION SELECT key FROM board_shares ORDER BY key")), *said]))


LATER = "Um aparelho guardou este quadro com uma versão mais nova do leitor. Atualize o Cotejo."


def _shown(step: Step, later: List[str]) -> Row:
    state = "ask" if step.ask else "both" if (came := step.write or step.make) and step.send else "came" if came else "goes" if step.send else ""
    return {"key": step.key, "name": step.head["name"], "gone": step.head["gone"], "state": state, "problem": LATER if step.key in later else step.problem}


def status(conn: sqlite3.Connection, folder: Path) -> Row:
    """`state` is `came` (a device changed it), `goes` (it changed here), `both`, `ask` or empty. `ready` is false without a folder of the notes."""
    try:
        notes, _ = obsidian._folder(conn)
    except ObsidianError:
        return {"ready": False, "boards": []}
    said, later = _said(folder)
    who, out = _who(conn), []
    for key in _keys(conn, said):
        try:
            step = _step(conn, notes, folder, key, said.get(key, {}), who)
            if step and (not step.head["gone"] or step.send):
                out.append(_shown(step, later))
        except ObsidianError as e:
            row = conn.execute("SELECT file FROM boards WHERE key = ?", (key,)).fetchone()
            out.append({"key": key, "name": Path(row["file"]).stem if row else "", "gone": False, "state": "", "problem": str(e)})
    return {"ready": True, "boards": sorted(out, key=lambda b: b["name"].lower())}


def sync(conn: sqlite3.Connection, folder: Path) -> Row:
    """How many were made here and how many changed, those that could not be written and why, and whether something waits to go."""
    notes, _ = obsidian._folder(conn)
    for old in (folder / OUT).glob("*.stacks"):  # it is all made again, as it may not have gone
        old.unlink()
    said, later = _said(folder)
    who = _who(conn)
    made = changed = 0
    failed = []
    for key in _keys(conn, said):
        conn.commit()  # what is in the vault already is known here, whatever happens to the next one
        try:
            if step := _step(conn, notes, folder, key, said.get(key, {}), who):
                _do(conn, step, folder, who)
                made += step.make
                changed += step.write
                if key in later:
                    failed.append({"name": step.head["name"], "what": LATER})
        except ObsidianError as e:
            conn.rollback()
            failed.append({"name": "", "what": str(e)})
    conn.commit()
    return {"made": made, "changed": changed, "failed": failed, "waits": any((folder / OUT).glob("*.stacks"))}


def choose(conn: sqlite3.Connection, folder: Path, key: str, keep: bool) -> None:
    """Puts back in the vault a board that was deleted there, with what a device drew since, or deletes it for all."""
    notes, _ = obsidian._folder(conn)
    who = _who(conn)
    step = _step(conn, notes, folder, key, _said(folder)[0].get(key, {}), who)
    if not step or not step.ask:
        raise ObsidianError("Este quadro mudou de novo. Veja como ele está agora.")
    if keep:
        step = step._replace(make=True)
    else:
        gone = board_share.drawn(step.head, who, _now(), step.head["name"], step.head["scene"], gone=True)
        step = step._replace(head=gone, known=[*step.known, gone], send=True)
    _do(conn, step, folder, who)
