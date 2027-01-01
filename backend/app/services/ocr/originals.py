"""The PDFs from before each exchange, kept in `data/originais`: where they are, and which file a copy is to be written from.

A copy is always written from the first original, however many times one took its place in Zotero (`exchange.py`): what the scanner left there, and not
what an earlier copy says. While the file of the library is one of our copies, the original is only here, and without it no word can be corrected any more.
"""

import sqlite3
from pathlib import Path
from typing import Callable, Optional

from app.db import DATA_DIR

ORIGINALS = DATA_DIR / "originais"


def kept(conn: sqlite3.Connection, attachment_key: str, sha256: str) -> Optional[Path]:
    """The original with this digest, if it is still there. Whether it is whole is not looked at, as reading it takes seconds: see `find`."""
    row = conn.execute("SELECT kept FROM pdf_exchanges WHERE attachment_key = ? AND old_sha256 = ? AND kept != '' ORDER BY id DESC LIMIT 1", (attachment_key, sha256)).fetchone()
    return file if row and (file := ORIGINALS / row["kept"]).is_file() else None


def find(sha256: str, library: Optional[Path], here: Optional[Path], digest: Callable[[Path], str]) -> Optional[Path]:
    """Which of the two is the original, by its content: the one that is kept here or, before any exchange, that of the library."""
    return next((f for f in (here, library) if f and digest(f) == sha256), None)
