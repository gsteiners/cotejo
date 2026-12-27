"""Everything here runs against a throwaway data folder, never the real one.

Run from backend/ with `uv run python -m unittest`.
"""

import os
import tempfile

os.environ["COTEJO_DATA_DIR"] = tempfile.mkdtemp(prefix="cotejo_test_")
os.environ.pop("COTEJO_DB_PATH", None)
os.environ["COTEJO_ZOTERO_URL"] = "http://127.0.0.1:9"  # nothing listens there: the Zotero open on this computer is the user's
os.environ.pop("COTEJO_OBSIDIAN_DIR", None)
os.environ["COTEJO_DEEPL_URL"] = "http://127.0.0.1:9"
os.environ["COTEJO_TESSERACT"] = "none"  # it would measure every PDF of the tests; `test_text_quality.py` has one of its own

from app.services import embedded  # noqa: E402  only now that the folders are those of the tests

embedded.start = lambda: None  # it would look inside every PDF of the tests, while they change; `test_embedded.py` has it work when asked
