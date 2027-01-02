"""Brings Pyodide, the Python that runs in a browser, with the libraries that the program asks for.

Only the sum of its core is written here: the list inside it has those of the libraries, so nothing comes in that is not the one that was tried. They are copied to
the site, and the page asks nothing of anybody else.
"""

import hashlib
import io
import json
import re
import tarfile
import urllib.request
from pathlib import Path
from typing import Dict, List

VERSION = "314.0.8"
CORE = f"https://github.com/pyodide/pyodide/releases/download/{VERSION}/pyodide-core-{VERSION}.tar.bz2"
CORE_SUM = "ff3e5f9d9bc8e98ff30b99515535fc24d375994f47a978c61975d653e162ca37"
REST = f"https://cdn.jsdelivr.net/pyodide/v{VERSION}/full/"
ASKED = ("fastapi", "pydantic", "httpx", "pillow")
LIST = "pyodide-lock.json"
FILES = ("pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", LIST)


def _bring(address: str, digest: str, kept: Path) -> bytes:
    """A file with this sum, which is kept for the next time."""
    at = kept / address.rsplit("/", 1)[1]
    if not at.is_file():
        with urllib.request.urlopen(urllib.request.Request(address, headers={"User-Agent": "curl/8"}), timeout=120) as said:
            body = said.read()
        kept.mkdir(parents=True, exist_ok=True)
        at.write_bytes(body)
    body = at.read_bytes()
    if hashlib.sha256(body).hexdigest() != digest:
        at.unlink()
        raise SystemExit(f"{address} is not the file that was expected")
    return body


def _needed(packages: Dict[str, dict]) -> List[str]:
    found: List[str] = []
    waiting = list(ASKED)
    while waiting:
        name = re.sub(r"[-_.]+", "-", waiting.pop(0)).lower()
        if name not in found:
            found.append(name)
            waiting += packages[name]["depends"]
    return sorted(found)


def put(to: Path, kept: Path) -> List[str]:
    """Writes in the folder what the worker loads, and says which libraries those are."""
    to.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(_bring(CORE, CORE_SUM, kept)), mode="r:bz2") as core:
        inside = {name: core.extractfile(f"pyodide/{name}").read() for name in FILES}
    packages = json.loads(inside[LIST])["packages"]
    names = _needed(packages)
    for name in names:
        p = packages[name]
        (to / p["file_name"]).write_bytes(_bring(REST + p["file_name"], p["sha256"], kept))
    for name, body in inside.items():
        (to / name).write_bytes(body)
    return names
