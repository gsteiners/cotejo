"""Opens Cotejo without a terminal: `pythonw -m app.desktop`, from `backend`. With `--encerrar`, closes the one that is open.

- One program for each library. Who opens it holds a file beside the database (`opened`), which the system lets go when the process ends, however it ends, and writes in it the
  port and the process. A second click finds it held, waits for the first to answer and only shows it; if it was closing, waits for that and opens another.
- The port is taken before the database is opened and the queues begin. It is always the same (`PORT`), as it goes in the cards and notes of the user; another one is taken only
  when another program has it, and the screen says so.
- Nobody sees a terminal, so what goes wrong is told in a window of the system, and the details go to `logs/cotejo.log`, in the folder of the data. There an error has its type and
  place, and its words only when they come from the system or from the database (`SAFE`): those of the others may have a passage, a note or a key. Addresses are never there, as what was searched goes in them.
- It closes as with Ctrl+C. What does not let go in `LIMIT` seconds is left.

The other processes of the program import this file when they begin: nothing heavy may be imported here outside the functions, nor done.
"""

import http.client
import json
import locale
import logging
import os
import signal
import socket
import sqlite3
import sys
import threading
import time
import traceback
import webbrowser
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, BinaryIO, Dict, List, Optional, Tuple

from app import system

HOST = "127.0.0.1"
PORT = int(os.environ.get("COTEJO_PORT") or 8000)
OTHERS = 20  # how many ports after it are tried
OPENS_IN = 90  # seconds: the first time, in a slow computer, and with a database to bring up to date
CLOSES_IN = 40
LIMIT = 15
OPEN_STILL = 3  # what `--encerrar` ends with when the program was left open: the installer then touches nothing. Another code is that of a Python that does not run
SAFE = (OSError, sqlite3.Error, ImportError)

log = logging.getLogger("cotejo")
_held: List[BinaryIO] = []  # until the process ends, and not only until the server does: something may still be letting go


class Problem(Exception):
    """What the user is told, already in their language."""


def address(port: int) -> str:
    return f"http://{HOST}:{port}/"


# --------------------------------------------------------------------------- what is written


class Lines(logging.Formatter):
    def formatException(self, ei: Any) -> str:
        said, e, seen = [], ei[1], set()
        while e is not None and id(e) not in seen:
            seen.add(id(e))
            words = f": {e}" if isinstance(e, SAFE) else ""
            said.append("".join(traceback.format_tb(e.__traceback__)) + type(e).__qualname__ + words)
            e = e.__cause__ or (None if e.__suppress_context__ else e.__context__)
        return "\nafter:\n".join(said)


class Written:
    """In the place of the terminal, which `pythonw` has not got: whatever still writes there would fail."""

    encoding = "utf-8"

    def write(self, text: str) -> int:
        return len(text)

    def flush(self) -> None:
        pass

    def isatty(self) -> bool:
        return False


def write_log(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / "cotejo.log"
    there = RotatingFileHandler(file, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    there.setFormatter(Lines("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(handlers=[there], level=logging.WARNING, force=True)
    log.setLevel(logging.INFO)
    sys.excepthook = lambda *e: log.critical("ended", exc_info=e)
    threading.excepthook = lambda a: log.error("in the thread %s", a.thread.name if a.thread else "", exc_info=(a.exc_type, a.exc_value, a.exc_traceback))  # type: ignore[arg-type]
    return file


# --------------------------------------------------------------------------- who is there


def who(port: int, seconds: float = 3) -> Optional[Dict[str, Any]]:
    """The Cotejo that answers at this port, if it is one. One from before this file has no `library`."""
    for path in ("/api/program", "/"):
        conn = http.client.HTTPConnection(HOST, port, timeout=seconds)
        try:
            conn.request("GET", path)
            said = conn.getresponse().read(200_000)
            if path == "/":
                return {"name": "Cotejo", "library": ""} if b"<title>Cotejo</title>" in said else None
            found = json.loads(said)
            if isinstance(found, dict) and found.get("name") == "Cotejo":
                return found
        except ValueError:
            continue
        except (OSError, http.client.HTTPException):
            return None
        finally:
            conn.close()
    return None


def take(port: int) -> Optional[socket.socket]:
    """The port, if it is free, already listening, so that nobody else takes it until the program answers."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE if sys.platform == "win32" else socket.SO_REUSEADDR, 1)
        s.bind((HOST, port))
        s.listen(2048)
        return s
    except OSError:
        s.close()
        return None


def opened() -> Path:
    from app.db import DB_PATH

    return DB_PATH.with_name(f"{DB_PATH.stem}.aberto")


def told(seconds: float) -> Optional[Dict[str, int]]:
    """The port and the process of the one that holds the file, which writes them a moment after."""
    until = time.monotonic() + seconds
    while True:
        try:
            return json.loads(opened().read_bytes())
        except (OSError, ValueError):
            if time.monotonic() > until:
                return None
            time.sleep(0.1)


# --------------------------------------------------------------------------- opening


def show_open() -> Optional[BinaryIO]:
    """Another click opened it, or is opening it. When that one was closing, gives what it held, for this one to open."""
    from app.language import say
    from app.routes.program import library

    until = time.monotonic() + OPENS_IN
    while time.monotonic() < until:
        there = told(5)
        if there and (found := who(there["port"], 10)) and found["library"] == library():
            webbrowser.open(address(there["port"]))
            return None
        if held := system.hold(opened()):
            if told(0):  # it had opened
                return held
            held.close()  # it gave up, and has already said why
            return None
        time.sleep(0.2)
    raise Problem(say("O Cotejo já está aberto, mas não responde. Espere um pouco e tente de novo. Se continuar assim, reinicie o computador."))


def find_port() -> Tuple[Optional[socket.socket], int]:
    """A port that is now ours, or that of this same library, open in a terminal."""
    from app.language import say
    from app.routes.program import library

    if s := take(PORT):
        return s, PORT
    there = who(PORT)
    if there and there["library"] == library():
        return None, PORT
    if there and not there["library"]:  # it may be of this library, and two programs would send the same things to Zotero
        raise Problem(say("Um Cotejo de antes da última atualização ainda está aberto. Feche a janela em que ele roda e abra-o de novo."))
    for port in range(PORT + 1, PORT + 1 + OTHERS):
        if s := take(port):
            return s, port
    raise Problem(say("Outros programas ocupam as portas que o Cotejo usa, da {} à {}. Feche algum deles, ou reinicie o computador.", PORT, PORT + OTHERS))


def serve(held: BinaryIO, s: socket.socket, port: int, file: Path) -> None:
    import uvicorn

    from app.db import NewerDatabase, init_db
    from app.language import say

    try:
        init_db()  # the program does it again: here, what goes wrong is known
    except NewerDatabase as e:
        log.error("%s", e)
        raise Problem(str(e)) from None
    from app.main import app
    from app.routes import program

    server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False, timeout_graceful_shutdown=5))

    def end() -> None:
        def leave() -> None:
            time.sleep(LIMIT)
            log.warning("something did not let go in %s seconds", LIMIT)
            logging.shutdown()
            os._exit(0)

        threading.Thread(target=leave, name="leave", daemon=True).start()
        server.should_exit = True

    def show() -> None:
        while not server.started:
            time.sleep(0.05)
        log.info("open at port %s", port)
        webbrowser.open(address(port))

    program.arrange(end, PORT if port != PORT else None)
    held.write(json.dumps({"port": port, "pid": os.getpid()}).encode())
    threading.Thread(target=show, name="show", daemon=True).start()
    server.run(sockets=[s])
    if not server.started:
        raise Problem(say("O Cotejo não conseguiu abrir. O registro diz o que houve: {}", file))
    log.info("closed")


def start() -> None:
    from app.db import DATA_DIR
    from app.language import say

    held = system.hold(opened()) or show_open()
    if not held:
        return
    _held.append(held)
    held.truncate(0)
    s, port = find_port()
    if not s:
        webbrowser.open(address(port))
        return
    with s:
        file = write_log(DATA_DIR / "logs")
        try:
            serve(held, s, port, file)
        except Problem:
            raise
        except Exception as e:
            log.exception("it did not open")
            raise Problem(say("O Cotejo não conseguiu abrir. O registro diz o que houve: {}", file)) from e


# --------------------------------------------------------------------------- closing


def _ask_to_end(port: int, force: bool) -> Optional[Dict[str, Any]]:
    conn = http.client.HTTPConnection(HOST, port, timeout=10)
    try:
        conn.request("POST", "/api/program/stop", json.dumps({"force": force}), {"Content-Type": "application/json", "Origin": address(port)[:-1]})
        answer = conn.getresponse()
        return json.loads(answer.read()) if answer.status == 200 else None
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        conn.close()


def end() -> bool:
    """Closes the one that is open and waits for it. Says whether none is: False when the user chose to let it finish what it was doing."""
    from app.language import say

    if held := system.hold(opened()):  # none, or it is in a terminal, where it is closed
        held.close()
        return True
    there = told(OPENS_IN)
    answer = there and _ask_to_end(there["port"], False)
    if answer and answer["doing"]:
        if not system.ask("\n\n".join([*answer["doing"], say("Encerrar mesmo assim?")])):
            return False
        answer = _ask_to_end(there["port"], True)
    until = time.monotonic() + (CLOSES_IN if answer else 0)
    while True:
        if held := system.hold(opened()):
            held.close()
            return True
        if time.monotonic() > until:
            break
        time.sleep(0.1)
    if not there:
        raise Problem(say("O Cotejo não respondeu, e continua aberto."))
    os.kill(there["pid"], signal.SIGTERM)  # the file is held, so this process is still that one
    return True


# --------------------------------------------------------------------------- the door


def choose_language() -> None:
    """Before the database is opened: that of the user, if it says it, or that of the system."""
    from app import language
    from app.db import DB_PATH

    language.use("pt" if (locale.getlocale()[0] or "pt").startswith(("pt", "Portuguese")) else "en")
    try:
        conn = sqlite3.connect(f"{DB_PATH.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
        try:
            language.load(conn)
        finally:
            conn.close()
    except sqlite3.Error:
        pass  # a new library, or one that says by itself what it has when it is opened


def main(args: List[str]) -> int:
    if sys.stdout is None or sys.stderr is None:
        sys.stdout = sys.stderr = Written()  # type: ignore[assignment]
    try:
        choose_language()
        if "--encerrar" in args:
            try:
                return 0 if end() else OPEN_STILL
            except Problem as e:
                system.tell(str(e))
                return OPEN_STILL
        start()
        return 0
    except Problem as e:
        system.tell(str(e))
    except Exception as e:  # before there is a log: the folder of the data cannot be written, or a file of the program is missing
        system.tell(f"O Cotejo não conseguiu abrir. / Cotejo could not open.\n\n{type(e).__name__}: {e}")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
