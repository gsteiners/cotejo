"""Uses `scripts/demo/browser.py` as the demonstration does, for `test_demo.py`: in a process of its own, as it changes how the program runs. Says what came out, in JSON."""

import asyncio
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parents[2] / "scripts" / "demo")]

import browser  # noqa: E402  (the folder is in COTEJO_DATA_DIR)

ROUTES = browser.app.openapi()["paths"]
IDS = {"work_id": 12, "document_id": 12, "num": 4, "event_id": 250}


def path(route: str) -> str:
    return re.sub(r"{(\w+)}", lambda m: str(IDS.get(m[1], 1)), route)


async def ask(method: str, at: str, body: object = None, query: str = "") -> tuple:
    status, _, said = await browser.answer(method, at, query, [["content-type", "application/json"]], b"" if body is None else json.dumps(body).encode())
    return status, said


async def main() -> dict:
    browser.begin("en")
    read = {}
    for route, methods in ROUTES.items():
        # The pictures are asked of the page that is open, and there is none here.
        if "get" in methods and not re.search(r"/(image|figure|picture)$", route):
            needs = "&".join(f"{p['name']}=1" for p in methods["get"].get("parameters", []) if p["in"] == "query" and p.get("required"))
            read[route] = (await ask("GET", path(route), query=needs))[0]
    every = [(method.upper(), path(route)) for route, methods in ROUTES.items() for method in methods]
    return {
        "read": read,
        "useless": [p.pattern for m, p in browser.REFUSED if not any(m in ("*", method) and p.fullmatch(at) for method, at in every)],
        "refused": [await ask("POST", at, {}) for at in ("/api/zotero/sync", "/api/works/12/ocr", "/api/program/folder")],
        "key": (await ask("POST", "/api/settings", {"deepl_key": "x"}))[0],
        "language": (await ask("POST", "/api/settings", {"language": "pt"}))[0],
        "waiting": json.loads((await ask("GET", "/api/highlight-queue"))[1])["waiting"],
        "widths": browser.WIDTHS,
    }


print(json.dumps(asyncio.run(main()), default=lambda b: b.decode()))
