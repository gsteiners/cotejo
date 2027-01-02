"""New versions of an installed program: knows that there is one, brings it, and has the system install it. Each step after the first is a click of the user.

- Only what came in a package does any of this (`installed`). A clone is updated by git, and asks nothing.
- It asks GitHub which is the last version, at most once a day (`EVERY`) and when the page asks for it, unless the user switched it off (`updates`, in the settings).
  Only the request goes: nothing of the library or of the user.
- Of what GitHub answers, only the number and the notes are used. The address of the file is made here, always of this project, and its name too.
- A file is only installed when its digest is the one in `SHA256SUMS.txt`, of the same release, and that is seen again just before. This finds a file that came spoiled, and not
  an account of GitHub that somebody else took: only a signature would.
- The package itself does the rest, as when somebody opens it: it closes the program, which asks when it is doing something, and does not touch the library. What was there goes on
  when it does not get to change anything.
- Windows: the installer, for this user alone, which opens the program again (`/ABRIR`, in `cotejo.iss`). Linux: `apt-get` by `pkexec`, which asks for the password of the administrator,
  from a shell that outlives the program and opens it again. With no `pkexec`, the package is opened in the program that the system has for it.
- `COTEJO_UPDATES_URL` is a GitHub of this computer, for trying things out.
"""

import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

import httpx

from app import system
from app.db import DATA_DIR, ROOT_DIR, db_session
from app.language import current
from app.services.llm_provider import get_settings
from app.version import VERSION

PROJECT = "gsteiners/cotejo"
PAGE = f"https://github.com/{PROJECT}/releases"
FOLDER = DATA_DIR / "atualizacao"
EVERY = timedelta(days=1)
AGAIN = 3600  # seconds, after GitHub did not answer
LARGEST = 1_000_000_000
NOTES = 4000  # characters
FOUND = "update_found"  # in `app_settings`: the last answer of GitHub, and when it came
TIMEOUT = httpx.Timeout(30, connect=8)
NUMBER = re.compile(r"v(\d{1,5}\.\d{1,5}\.\d{1,5})")
OURS = re.compile(r"(?:Cotejo-Setup-|cotejo_)(\d+\.\d+\.\d+)(?:\.exe|_amd64\.deb)(\.part)?")

# `$1` is the package, `$2` where its words go and `$3` this process. When that one is gone, whatever came of it, the program is opened again.
_LINUX = """
pkexec apt-get install -y -o DPkg::Lock::Timeout=120 "$1" >"$2" 2>&1
code=$?
[ -e "/proc/$3/exe" ] || exec cotejo
exit $code
"""

log = logging.getLogger("cotejo")


class UpdateError(Exception):
    """What the user is told."""


_asking = threading.Lock()  # one question to GitHub at a time
_changing = threading.Lock()  # what is below
_stop = threading.Event()
_failed_at: Optional[float] = None
_worker: Optional[threading.Thread] = None
_now: Dict[str, Any] = {"state": "", "done": 0, "total": 0, "problem": ""}  # state: "", "downloading", "ready", "installing" or "shown", in the program of the system
_ready: Optional[Tuple[Path, str]] = None  # the file and its digest


def installed() -> bool:
    return (ROOT_DIR / system.INSTALLED).is_file()


def able() -> bool:
    """Whether it can be installed from here. Otherwise it is only told of, with the page where it is."""
    return installed() and (system.WINDOWS or shutil.which("apt-get") is not None)


def _addresses() -> Tuple[str, str]:
    """Of what GitHub answers to programs, and of its files."""
    other = os.environ.get("COTEJO_UPDATES_URL")
    if not other:
        return "https://api.github.com", "https://github.com"
    if urlsplit(other).hostname not in ("127.0.0.1", "localhost"):
        raise RuntimeError("COTEJO_UPDATES_URL precisa ser deste computador.")
    return other.rstrip("/"), other.rstrip("/")


def _order(version: str) -> Tuple[int, ...]:
    return tuple(map(int, version.split(".")))


def _file(version: str) -> str:
    """As `cotejo.iss` and `deb.py` name them."""
    return f"Cotejo-Setup-{version}.exe" if system.WINDOWS else f"cotejo_{version}_amd64.deb"


def _plain(notes: str) -> str:
    """The notes of a release without the marks of Markdown, nor the line that GitHub adds for who programs."""
    lines = [s for s in notes.replace("\r\n", "\n").split("\n") if "Full Changelog" not in s]
    text = re.sub(r"<!--.*?-->", "", "\n".join(lines), flags=re.S)
    text = re.sub(r"!?\[([^\]\n]*)\]\([^)\n]*\)", r"\1", text)
    text = re.sub(r"^[ \t]*[-*][ \t]+", "• ", re.sub(r"^#+[ \t]*", "", text, flags=re.M), flags=re.M)
    text = re.sub(r"\n{3,}", "\n\n", text.replace("**", "").replace("`", "")).strip()
    return text if len(text) <= NOTES else text[:NOTES].rsplit("\n", 1)[0] + "\n…"


# --------------------------------------------------------------------------- knowing


def _found(conn: sqlite3.Connection) -> Dict[str, Any]:
    row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (FOUND,)).fetchone()
    return json.loads(row[0]) if row else {}


def _latest() -> Dict[str, Any]:
    """The last version that was published, without the drafts and those to be tried. None yet is an answer too."""
    api, _ = _addresses()
    with httpx.Client(timeout=TIMEOUT, headers={"User-Agent": "Cotejo", "Accept": "application/vnd.github+json"}) as client:
        answer = client.get(f"{api}/repos/{PROJECT}/releases/latest")
        if answer.status_code == 404:
            return {"version": "", "notes": "", "size": 0}
        answer.raise_for_status()
        said = answer.json()
    number = NUMBER.fullmatch(said["tag_name"])
    version = number[1] if number else ""
    size = next((int(a["size"]) for a in said["assets"] if version and a["name"] == _file(version)), 0)
    return {"version": version if size else "", "notes": _plain(said.get("body") or ""), "size": size}  # one with no package for this system is no news


def _due(found: Dict[str, Any]) -> bool:
    if _failed_at is not None and time.monotonic() - _failed_at < AGAIN:
        return False
    return not found or abs(datetime.now() - datetime.fromisoformat(found["at"])) > EVERY


def look(now: bool = False) -> Dict[str, Any]:
    """What there is, after asking GitHub if it is time to, or if the user asks for it `now`. Only then is it said that it did not answer."""
    global _failed_at
    if not installed():
        return shown()
    with _asking:
        with db_session() as conn:
            found, on = _found(conn), get_settings(conn)["updates"] == "1"
        if now or (on and _due(found)):
            try:
                latest = {**_latest(), "at": datetime.now().isoformat(timespec="seconds")}
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
                _failed_at = time.monotonic()
                log.info("GitHub did not say the last version: %s", type(e).__name__)
                if now:
                    raise UpdateError("Não consegui perguntar ao GitHub se há uma versão nova. Veja se há internet e tente de novo mais tarde.") from e
            else:
                _failed_at = None
                with db_session() as conn:
                    conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", (FOUND, json.dumps(latest, ensure_ascii=False)))
    return shown()


def _newer() -> Dict[str, Any]:
    """That of the last answer, if it is later than this one."""
    with db_session() as conn:
        found = _found(conn)
    return found if found.get("version") and _order(found["version"]) > _order(VERSION) else {}


def shown() -> Dict[str, Any]:
    with db_session() as conn:
        on, at = get_settings(conn)["updates"] == "1", _found(conn).get("at")
    new = _newer() if installed() else {}
    return {"installed": installed(), "on": on, "looked_at": at, "version": new.get("version"), "notes": new.get("notes", ""), "size": new.get("size", 0),
            "able": able(), "page": f"{PAGE}/tag/v{new['version']}" if new else PAGE, **_now}


# --------------------------------------------------------------------------- bringing


def _say(**change: Any) -> None:
    with _changing:
        _now.update(change)


def _sum_of(client: httpx.Client, base: str, name: str) -> str:
    answer = client.get(f"{base}/SHA256SUMS.txt")
    answer.raise_for_status()
    found = re.search(rf"^([0-9a-f]{{64}}) [ *]{re.escape(name)}$", answer.text, re.M)
    if not found:
        raise UpdateError("A versão nova não tem a soma que prova que o arquivo chegou inteiro. Nada foi instalado.")
    return found[1]


def _digest(file: Path) -> str:
    with open(file, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _bring(version: str) -> Optional[Tuple[Path, str]]:
    """None when it was told to stop."""
    name = _file(version)
    base = f"{_addresses()[1]}/{PROJECT}/releases/download/v{version}"
    FOLDER.mkdir(exist_ok=True)
    file, part = FOLDER / name, FOLDER / f"{name}.part"
    with httpx.Client(timeout=TIMEOUT, follow_redirects=True, headers={"User-Agent": "Cotejo"}) as client:
        right = _sum_of(client, base, name)
        if file.is_file() and _digest(file) == right:
            return file, right
        with client.stream("GET", f"{base}/{name}") as answer, open(part, "wb") as to:
            answer.raise_for_status()
            total, done = int(answer.headers.get("Content-Length") or 0), 0
            for piece in answer.iter_bytes(1 << 18):
                done += len(piece)
                if _stop.is_set():
                    return None
                if done > LARGEST:
                    raise UpdateError("O arquivo da versão nova é maior do que devia ser. Nada foi instalado.")
                to.write(piece)
                _say(done=done, total=max(total, done))
    if _digest(part) != right:
        part.unlink()
        raise UpdateError("O arquivo da versão nova chegou estragado, e foi apagado. Nada foi instalado. Tente de novo.")
    os.replace(part, file)
    return file, right


def _bringing(version: str) -> None:
    global _ready
    try:
        _ready = _bring(version)
        _say(state="ready" if _ready else "")
    except UpdateError as e:
        _say(state="", problem=str(e))
    except httpx.HTTPError as e:
        log.info("the new version did not come: %s", type(e).__name__)
        _say(state="", problem="A versão nova não terminou de chegar. Veja se há internet e tente de novo.")
    except OSError as e:
        log.warning("the new version could not be kept: %s", e)
        _say(state="", problem="Não consegui guardar o arquivo da versão nova. Veja se há espaço no disco.")


def download() -> Dict[str, Any]:
    global _worker
    new = _newer()
    if not new or not able():
        raise UpdateError("Não há versão nova para instalar.")
    with _changing:
        if _now["state"] in ("", "shown"):
            _stop.clear()
            _now.update(state="downloading", done=0, total=new["size"], problem="")
            _worker = threading.Thread(target=_bringing, args=(new["version"],), name="update", daemon=True)
            _worker.start()
    return shown()


# --------------------------------------------------------------------------- installing


def _command(file: Path) -> Optional[List[str]]:
    """None when there is nothing to ask the administrator with."""
    said = FOLDER / "instalacao.log"
    if system.WINDOWS:
        return [str(file), "/SILENT", "/SP-", "/NORESTART", "/ABRIR=1", f"/LANG={current()}", f"/LOG={said}"]
    return ["/bin/sh", "-c", _LINUX, "sh", str(file), str(said), str(os.getpid())] if shutil.which("pkexec") else None


def install() -> None:
    """Begins it. The package closes this program in a moment: whoever asks after that gets no answer, and while there is one, it says if it could not."""
    with _changing:
        if _now["state"] != "ready" or not _ready:
            raise UpdateError("Não há versão nova para instalar.")
        file, right = _ready
        try:
            whole = _digest(file) == right
        except OSError:
            whole = False
        if not whole:
            _now.update(state="", problem="")
            raise UpdateError("O arquivo da versão nova mudou depois de chegar. Nada foi instalado. Tente de novo.")
        command = _command(file)
        if not command:
            system.open_folder(file)  # a file is opened in the same way, by the program of the system that installs packages
            _now.update(state="shown", problem="")
            return
        try:
            # Not in the folder of the program, which is taken out, nor with anything of this process.
            p = subprocess.Popen(command, cwd=FOLDER, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 **({"creationflags": subprocess.CREATE_NO_WINDOW} if system.WINDOWS else {"start_new_session": True}))
        except OSError as e:
            log.warning("the new version did not begin to be installed: %s", e)
            raise UpdateError("O sistema não deixou abrir o instalador. O Cotejo continua como estava. Tente pela página das versões.") from e
        _now.update(state="installing", problem="")
    log.info("installing another version")
    threading.Thread(target=_follow, args=(p,), name="installing", daemon=True).start()


def _follow(p: "subprocess.Popen[bytes]") -> None:
    """Only ends with this program open when nothing was changed."""
    code = p.wait()
    log.info("the installation ended with %s", code)
    if code == 126:  # of `pkexec`, when the window of the password was closed
        problem = "A atualização não foi feita, porque a senha de administrador não foi dada. O Cotejo continua como estava."
    else:
        problem = "A atualização não foi feita, e o Cotejo continua como estava. Tente de novo, ou pela página das versões."
    _say(state="ready", problem=problem)


def agreed() -> bool:
    """Whether the user already agreed to leave halfway what the program is doing: `install` is only called after that was asked."""
    return _now["state"] == "installing"


# --------------------------------------------------------------------------- with the program


def clean() -> None:
    """Takes out the packages that were already installed, and what did not finish coming. That of Windows may still be ending: it goes the next time."""
    if not FOLDER.is_dir():
        return
    for file in FOLDER.iterdir():
        ours = OURS.fullmatch(file.name)
        if ours and (ours[2] or _order(ours[1]) <= _order(VERSION)):
            try:
                file.unlink()
            except OSError:
                pass


def stop() -> None:
    _stop.set()
    if _worker:
        _worker.join(2)
