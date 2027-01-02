"""Everything here runs against a throwaway data folder, never the real one.

Run from backend/ with `uv run python -m unittest`. Whoever uses these tests from outside, as the `pack` of the reader for Android, imports `tests`
before anything of `app`: `app.db` reads once where the data are, when it is imported, and after that nothing here could take it elsewhere.
"""

import atexit
import os
import shutil
import sys
import tempfile
import time

if "app.db" in sys.modules:
    raise RuntimeError(f"`app.db` was imported before `tests`, and the tests would run on {sys.modules['app.db'].DB_PATH}: import `tests` first")

FOLDER = os.path.realpath(tempfile.mkdtemp(prefix="cotejo_test_"))  # Windows may give it with a short name (`RUNNER~1`), and the program says whole ones
os.environ["COTEJO_DATA_DIR"] = FOLDER


def _clean_up() -> None:
    """Deletes the folder of these tests, and no other. A file that is still open stays, as Windows does not delete it: it is tried for a while."""
    for _ in range(20):
        shutil.rmtree(FOLDER, ignore_errors=True)
        if not os.path.exists(FOLDER):
            return
        time.sleep(0.1)


atexit.register(_clean_up)  # before anything of `app` is imported: what is registered first runs last, when its other processes have ended
os.environ.pop("COTEJO_DB_PATH", None)
os.environ["COTEJO_ZOTERO_URL"] = "http://127.0.0.1:9"  # nothing listens there: the Zotero open on this computer is the user's
os.environ["COTEJO_ZOTERO_DIR"] = os.path.join(FOLDER, "no-zotero")  # nor is it read: it is not there
os.environ.pop("COTEJO_OBSIDIAN_DIR", None)
os.environ["COTEJO_DEEPL_URL"] = "http://127.0.0.1:9"
os.environ["COTEJO_AI_URL"] = "http://127.0.0.1:9"
os.environ["COTEJO_OPENALEX_URL"] = "http://127.0.0.1:9"
os.environ["COTEJO_UPDATES_URL"] = "http://127.0.0.1:9"
os.environ["COTEJO_TESSERACT"] = "none"  # it would measure every PDF of the tests; `test_text_quality.py` has one of its own

from app.services import embedded  # noqa: E402  only now that the folders are those of the tests

embedded.start = lambda: None  # it would look inside every PDF of the tests, while they change; `test_embedded.py` has it work when asked
