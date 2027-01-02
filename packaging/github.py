"""
A GitHub of this computer, with one release, for trying the update (`backend/app/services/updates.py`) without the real one:

    python packaging/github.py <folder with the packages> <version> [port]

The program asks it with `COTEJO_UPDATES_URL=http://127.0.0.1:<port>`. A file called `wrong` in the folder makes the sums wrong, and one called `none`, that there is no release.
"""

import hashlib
import json
import sys
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PROJECT = "gsteiners/cotejo"
NOTES = "## O que há de novo\n\n- **Atualização** pela tela\n\n**Full Changelog**: https://example.com\n"


class GitHub(BaseHTTPRequestHandler):
    def __init__(self, folder, version, *args):
        self.folder, self.version = folder, version
        super().__init__(*args)

    def packages(self):
        return [f for f in sorted(self.folder.iterdir()) if f.suffix in (".exe", ".deb")]

    def sums(self):
        wrong = (self.folder / "wrong").exists()
        return "".join(f"{'0' * 64 if wrong else hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in self.packages())

    def do_GET(self):
        files = f"/{PROJECT}/releases/download/v{self.version}/"
        if self.path == f"/repos/{PROJECT}/releases/latest" and not (self.folder / "none").exists():
            said = {"tag_name": f"v{self.version}", "body": NOTES, "assets": [{"name": f.name, "size": f.stat().st_size} for f in self.packages()]}
            return self.answer(json.dumps(said).encode())
        if self.path == files + "SHA256SUMS.txt":
            return self.answer(self.sums().encode())
        if self.path.startswith(files) and (found := [f for f in self.packages() if f.name == self.path[len(files):]]):
            # As GitHub does, which keeps the files elsewhere.
            self.send_response(302)
            self.send_header("Location", f"/kept/{found[0].name}")
            self.send_header("Content-Length", "0")
            return self.end_headers()
        if found := [f for f in self.packages() if f"/kept/{f.name}" == self.path]:
            return self.answer(found[0].read_bytes())
        self.send_error(404)

    def answer(self, body):
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def open_at(folder, version, port=0):
    return ThreadingHTTPServer(("127.0.0.1", port), partial(GitHub, Path(folder), version))


if __name__ == "__main__":
    open_at(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 8099).serve_forever()
