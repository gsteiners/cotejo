"""What depends on the system the program runs on: Windows or Linux, and where each keeps the data of the programs. It imports nothing of `app`, as `db.py` uses it."""

import os
import subprocess
import sys
from pathlib import Path
from typing import Literal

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
