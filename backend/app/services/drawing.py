"""Draws what the screen asks for in other processes.

PyMuPDF lets nothing else of Python run while it draws: in this process, a page of a heavy scan would hold back every other answer of
the server, as the text of the pages and the highlights, and two pages would never be drawn at once.

The last pictures are kept here, in memory, for who goes back to a page: the browser keeps none, as `security.py` forbids it.
"""

import multiprocessing
import os
import signal
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable, Tuple

PROCESSES = max(1, min(3, (os.cpu_count() or 2) // 2))  # the Reader asks for no more at once: `frontend/src/reader/line.ts`
SECONDS = 60  # the heaviest page known takes little more than one
KEPT = 96 * 1024 * 1024  # bytes: some 150 pages

_lock = threading.Lock()
_pool: Any = None
_kept: "OrderedDict[Tuple[Any, ...], bytes]" = OrderedDict()  # the last one used at the end


def _begin() -> None:
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # the server closes these processes itself


def apart(work: Callable[..., bytes], file: Path, *args: Any, **more: Any) -> bytes:
    """The picture that a function of `pdf.py` makes of a file, done in another process, or the one it made before if the file is the same."""
    global _pool
    at = file.stat()
    key = (work.__name__, str(file), at.st_mtime_ns, at.st_size, repr(args), repr(sorted(more.items())))
    with _lock:
        if key in _kept:
            _kept.move_to_end(key)
            return _kept[key]
        if _pool is None:
            _pool = multiprocessing.get_context("spawn").Pool(PROCESSES, _begin)
        asked = _pool.apply_async(work, (file, *args), more)
    try:
        picture = asked.get(SECONDS)
    except multiprocessing.TimeoutError as e:
        stop()
        raise ValueError("O desenho desta página demorou demais e foi interrompido.") from e
    with _lock:
        _kept[key] = picture
        while sum(map(len, _kept.values())) > KEPT:
            _kept.popitem(last=False)
    return picture


def stop() -> None:
    global _pool
    with _lock:
        pool, _pool = _pool, None
    if pool:
        pool.terminate()
