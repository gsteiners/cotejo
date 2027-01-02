"""What depends on the system the program runs on: Windows or Linux, and where each keeps the data of the programs. It imports nothing of `app`, as `db.py` uses it."""

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import BinaryIO, Iterable, Literal, Optional, Tuple

WINDOWS = sys.platform == "win32"
NAME: Literal["windows", "linux"] = "windows" if WINDOWS else "linux"  # what the screen asks to choose its instructions

INSTALLED = "instalado"  # a file that only the packages have, beside `backend`; a clone keeps its data in its own folder


def data_folder(root: Path) -> Path:
    """
    Where the library is when `COTEJO_DATA_DIR` does not say it. Never in the folder of an installed program, which each update replaces, nor in Documents,
    which OneDrive synchronises: it would spoil an open database.
    """
    if not (root / INSTALLED).is_file():
        return root / "data"
    if WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Cotejo"
    told = os.environ.get("XDG_DATA_HOME", "")
    return (Path(told) if told.startswith("/") else Path.home() / ".local" / "share") / "cotejo"  # one that is not whole counts as none, as the rule of it says


def open_folder(folder: Path) -> None:
    """Shows a folder to the user, in the program the system has for it."""
    if WINDOWS:
        os.startfile(folder)
    else:
        subprocess.Popen(["xdg-open", str(folder)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def hold(file: Path) -> Optional[BinaryIO]:
    """Takes a file for this process until it is closed or the process ends, or None when another has it. Any process can still read it."""
    f = open(file, "a+b", buffering=0)
    try:
        if sys.platform == "win32":
            import msvcrt

            f.seek(1 << 30)  # nobody can read what is locked in Windows: a place with nothing
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


# Windows of the system itself, for when there is no screen of ours to say it. In Linux, by one of the programs that the desktops bring.
_TELL = (("zenity", "--error", "--no-markup", "--title=Cotejo", "--text"), ("kdialog", "--title", "Cotejo", "--error"), ("notify-send", "Cotejo"), ("xmessage",))
_ASK = (("zenity", "--question", "--no-markup", "--title=Cotejo", "--text"), ("kdialog", "--title", "Cotejo", "--yesno"))


def _box(text: str, flags: int) -> int:
    import ctypes

    return ctypes.windll.user32.MessageBoxW(None, text, "Cotejo", flags | 0x10000 | 0x40000)  # in front of the others


def _by(programs: Iterable[Tuple[str, ...]], text: str) -> bool:
    """Whether the first of them that there is ended well, which is how they say yes."""
    how = next((p for p in programs if shutil.which(p[0])), None)
    return bool(how) and subprocess.run([*how, text], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def tell(text: str) -> None:
    """Something that went wrong, until the user closes it."""
    print(text, file=sys.stderr)
    _box(text, 0x10) if WINDOWS else _by(_TELL, text)


def ask(text: str) -> bool:
    """Yes or no. No, when there is nothing to ask with."""
    return _box(text, 0x4 | 0x30 | 0x100) == 6 if WINDOWS else _by(_ASK, text)
