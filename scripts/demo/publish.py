"""Makes the folder of the demonstration, which GitHub Pages serves as it is:

    cd frontend; bun run demo                                              # the page, in frontend/dist-demo
    cd backend; uv run python ../scripts/demo/publish.py ../build/demo        # a folder that is not there yet

What goes in it: the interface (`frontend/demo`), Pyodide (`pyodide.py`), the code of the program, the library about the theatre (`make.py`) and its pages, drawn here
because a browser has no PyMuPDF. What is heavy is in `files/<mark>`, and the mark is made of all that is there, so the browser may keep it for ever.

It refuses to end if something of this computer is in it (`_guard`). Nothing of it goes to git: GitHub makes it again, from a clean clone.
"""

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from importlib.util import find_spec
from pathlib import Path
from typing import Any, Dict, Iterator, List, Tuple

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PAGE = ROOT / "frontend" / "dist-demo"
WHERE = "/acervo"  # the folder of the library in the browser: `DATA`, in `browser.py`
WIDTHS = (900, 1800)
# Where each visitor begins, by their language: a work that has something to correct on that page, and what the program read there.
START = {"pt": ("vidigueira", "%Pintassilgo%"), "en": ("quillmoor", "%Playgoer%")}


def _zip(files: Dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name, body in sorted(files.items()):
            z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), body, zipfile.ZIP_DEFLATED)
    return out.getvalue()


def code() -> bytes:
    """What the program is made of, with the one library that Pyodide does not have."""
    app = ROOT / "backend" / "app"
    files = {f"app/{f.relative_to(app).as_posix()}": f.read_bytes() for f in app.rglob("*.py")}
    form = Path(find_spec("python_multipart").submodule_search_locations[0])
    files |= {f"python_multipart/{f.relative_to(form).as_posix()}": f.read_bytes() for f in form.rglob("*.py")}
    return _zip({**files, "browser.py": (HERE / "browser.py").read_bytes()})


def _ways(folder: Path) -> List[str]:
    """The ways in which the address of a folder is written in a database or in a file."""
    plain = {str(folder), folder.as_posix(), str(folder).lower(), folder.as_posix().lower()}
    return sorted(plain | {w.replace("\\", "\\\\") for w in plain}, key=len, reverse=True)


def moved(database: Path, folder: Path) -> None:
    """The library says where it is in some of its rows: from here on it is in the browser."""
    # What comes after it, until the end of the address, has the bars of this computer too.
    address = re.compile("(?:" + "|".join(map(re.escape, _ways(folder))) + r')([^"]*)')
    with closing(sqlite3.connect(database)) as conn, conn:
        conn.create_function("moved", 1, lambda text: address.sub(lambda m: WHERE + re.sub(r"\\+", "/", m[1]), text))
        for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND sql NOT LIKE 'CREATE VIRTUAL%'").fetchall():
            for column in [c[1] for c in conn.execute(f"PRAGMA table_info({table})")]:
                for way in _ways(folder):
                    conn.execute(f"UPDATE {table} SET {column} = moved({column}) WHERE typeof({column}) = 'text' AND instr({column}, ?)", (way,))
    with closing(sqlite3.connect(database)) as conn:
        conn.execute("PRAGMA journal_mode = DELETE")
        conn.execute("VACUUM")


def library(data: Path) -> Tuple[bytes, Dict[str, str]]:
    """The library, and the address where each visitor begins."""
    database = data / "meu_acervo.db"
    with closing(sqlite3.connect(database)) as conn:
        begin = {}
        for lang, (key, like) in START.items():
            row = conn.execute(
                """SELECT e.citing_work_id, e.id FROM citation_events e JOIN documents d ON d.work_id = e.citing_work_id
                   WHERE d.path LIKE ? AND e.confidence != 'high' AND e.review = '' AND e.cited_author_name LIKE ? ORDER BY e.start_page, e.id""", (f"%{key}.pdf", like)).fetchone()
            if not row:
                raise SystemExit(f"There is nothing left to correct in {key}, where the demonstration begins")
            begin[lang] = f"#/leitor/{row[0]}?c={row[1]}"
    moved(database, data)
    files = {"meu_acervo.db": database.read_bytes()}
    files |= {f"pdfs/{f.name}": b"%PDF-" for f in (data / "pdfs").iterdir()}  # that the file is there is all that the program asks: its pages come drawn
    files |= {f"dissertacao/{f.name}": f.read_bytes() for f in (data / "dissertacao").iterdir()}
    return _zip(files), begin


def _draw(file: Path, to: Path) -> int:
    import pymupdf
    from PIL import Image
    to.mkdir(parents=True)
    with pymupdf.open(file) as doc:
        for num, page in enumerate(doc, 1):
            for width in WIDTHS:
                zoom = width / page.rect.width
                drawn = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
                Image.frombytes("RGB", (drawn.width, drawn.height), drawn.samples).save(to / f"{num}-{width}.webp", "WEBP", quality=70, method=4)
        return len(doc)


def pages(data: Path, to: Path) -> int:
    """Every page of every work, in the two widths, each work in a process."""
    files = sorted((data / "pdfs").iterdir())
    with ProcessPoolExecutor(min(8, os.cpu_count() or 2)) as pool:
        return sum(pool.map(_draw, files, [to / f.stem.split("_")[-1] for f in files]))


def licences() -> str:
    """Of all that is published. The libraries of Pyodide have theirs inside each file."""
    sys.path.insert(0, str(ROOT / "packaging"))
    from folder import joined, of_interface, of_python
    from pyodide import VERSION
    form = [row for row in of_python(Path(find_spec("python_multipart").submodule_search_locations[0]).parent) if row[0] == "python-multipart"]
    ours = "\n\n".join(f.read_text("utf-8").strip() for f in (ROOT / "LICENSE", *sorted((ROOT / "LICENSES").iterdir())))
    head = (f"Cotejo: https://github.com/gsteiners/cotejo\n\n{ours}\n\n{'=' * 78}\n\n"
            "As bibliotecas que vão com esta demonstração, com as licenças de cada uma. / The libraries that go with this demonstration, with the licences of each.\n\n"
            f"Pyodide {VERSION} (MPL-2.0), sem mudanças / unchanged: https://github.com/pyodide/pyodide/tree/{VERSION}. Traz o Python / It brings Python (PSF-2.0), https://docs.python.org/3/license.html, "
            "e o que o Emscripten junta / and what Emscripten adds (MIT), https://github.com/emscripten-core/emscripten.\n"
            "As bibliotecas de Python, em files/…/py, têm a licença dentro de cada arquivo. / The libraries of Python, in files/…/py, have the licence inside each file.\n")
    return joined(head, [*form, *sorted(of_interface())])


def _inside(site: Path) -> Iterator[Tuple[str, bytes]]:
    """Every file that is going to be published, those in a zip too. Those of Pyodide have the sums that were expected."""
    for f in site.rglob("*"):
        if not f.is_file() or f.parent.name == "py":
            continue
        body = f.read_bytes()
        yield f.relative_to(site).as_posix(), body
        if f.suffix == ".zip":
            with zipfile.ZipFile(io.BytesIO(body)) as z:
                yield from ((f"{f.name}: {name}", z.read(name)) for name in z.namelist())


def _guard(site: Path, folders: List[Path]) -> None:
    """Nothing of whoever makes it: neither the folders of this computer, nor a work that was not invented for this."""
    sys.path.insert(0, str(HERE))
    from library import WORKS
    ways = {w.encode(): str(f) for f in folders for w in _ways(f) if len(w) > 4}
    for name, body in _inside(site):
        low = body.lower()
        for way, folder in ways.items():
            if way.lower() in low:
                raise SystemExit(f"{name} says where {folder} is, in this computer")
        if name.endswith(".db"):
            with tempfile.TemporaryDirectory() as t:
                (at := Path(t) / "x.db").write_bytes(body)
                with closing(sqlite3.connect(at)) as conn:
                    titles = {r[0] for r in conn.execute("SELECT title FROM works")}
                    kept = {r[0] for r in conn.execute("SELECT key FROM app_settings")}
            if titles != {w.title for w in WORKS.values()} or kept - {"dissertation", "language"}:
                raise SystemExit("The library is not only the one of the demonstration")


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ask.add_argument("folder", type=Path, help="a folder that is not there yet")
    ask.add_argument("--kept", type=Path, default=ROOT / "build" / "pyodide", help="where the files of Pyodide stay for the next time")
    told = ask.parse_args()
    site = told.folder.resolve()
    if site.exists():
        sys.exit(f"{site} is there already")
    if not (PAGE / "index.html").is_file() or not (ROOT / "frontend" / "dist" / "saved.html").is_file():
        sys.exit("The interface is not built: `bun run build` and `bun run demo`, in frontend/")
    sys.path.insert(0, str(HERE))
    import pyodide

    with tempfile.TemporaryDirectory(prefix="cotejo-demo-") as t:
        made = Path(t).resolve() / "library"
        subprocess.run([sys.executable, str(HERE / "make.py"), str(made)], check=True, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        shutil.copytree(PAGE, site)
        for name in ("saved.html", "icon-192.png"):
            shutil.copy2(ROOT / "frontend" / "dist" / name, site)
        (site / "licencas.txt").write_text(licences(), encoding="utf-8", newline="\n")
        files = site / "files" / "new"
        names = pyodide.put(files / "py", told.kept)
        drawn = pages(made / "data", files / "pages")
        (files / "code.zip").write_bytes(code())
        packed, begin = library(made / "data")
        (files / "library.zip").write_bytes(packed)
        shutil.move(site / "worker.js", files / "worker.js")
        first = [f for f in files.rglob("*") if f.is_file() and f.name != "worker.js" and "pages" not in f.relative_to(files).parts]
        (files / "list.json").write_text(json.dumps({"files": {f.relative_to(files).as_posix(): f.stat().st_size for f in sorted(first)}, "packages": names}), encoding="utf-8")
        mark = hashlib.sha256(b"".join(hashlib.sha256(f.relative_to(files).as_posix().encode() + b"\0" + f.read_bytes()).digest() for f in sorted(files.rglob("*")) if f.is_file())).hexdigest()[:12]
        files.rename(site / "files" / mark)
        index = (site / "index.html").read_text(encoding="utf-8")
        for hole, value in {"{{mark}}": mark, "{{pt}}": begin["pt"], "{{en}}": begin["en"]}.items():
            if index.count(hole) != 1:
                sys.exit(f"index.html has no place for {hole}")
            index = index.replace(hole, value)
        (site / "index.html").write_text(index, encoding="utf-8", newline="\n")
        _guard(site, [Path(t).resolve(), ROOT, Path.home()])
    size = lambda at: sum(f.stat().st_size for f in at.rglob("*") if f.is_file()) / 1e6
    print(f"{site}: {size(site):.0f} MB, {size(site / 'files' / mark / 'pages'):.0f} of them the {drawn} pages. Mark {mark}")


if __name__ == "__main__":
    main()
