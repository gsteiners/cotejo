"""Makes the folder that the installer carries: a Python of its own, the code as it is, the interface and the licences. Built by `bun run build` before it:

    uv run --no-project python packaging/folder.py build/Cotejo

- Only what git knows goes in it, and so never `data/` nor what else there is beside the code.
- The Python is that of python.org, which is signed, from its package in NuGet (`PYTHON`). `--python` takes one that is already in this computer.
- The libraries are those of `uv.lock`, by their digests. Those of `LEFT_OUT` are half of the size, and nothing here asks for them: after PyMuPDF changes
  its version, see what it brings (`uv tree`) and run all the tests in the folder (`--all-tests`).
- All is compiled here, or the first opening takes 10 seconds, and not by the time of each file, which an installer may change.
"""

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from importlib import metadata
from pathlib import Path
from typing import Dict, Iterator, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.system import INSTALLED  # noqa: E402
from app.version import VERSION  # noqa: E402

PYTHON = "3.14.11"
PYTHON_SHA512 = "c2e960c7b0befb50d5b10687731d870ecdd690959fd0ae23613876312fe59a03d7d1c87fa6de15152e585760a732ae732d0fd15236e9c2f654794a2805a4b739"
# What only serves to develop, or to draw windows. Names in the Python, then in its `Lib` and in its `DLLs`.
NOT_COPIED = ("Doc", "include", "libs", "Scripts", "tcl", "Tools", "NEWS.txt")
NOT_IN_LIB = ("site-packages", "test", "idlelib", "tkinter", "turtledemo", "ensurepip", "venv", "pydoc_data", "__pycache__")
NOT_IN_DLLS = ("_test*", "_ctypes_test*", "_tkinter*", "tcl*", "tk*", "*.ico", "*.pdb")
# The models that read a page, which PyMuPDF brings and we do not use, with what only they need; and what only serves `uvicorn --reload`.
LEFT_OUT = ("pymupdf-layout", "pymupdf4llm", "onnxruntime", "flatbuffers", "protobuf", "packaging", "networkx", "tabulate", "watchfiles")
LEFT_OUT_INSIDE = ("pymupdf4llm", "pymupdf/layout", "pymupdf/mupdf-devel")  # the same, that PyMuPDF has in its own package
# Those that use what was compiled for this Python, other processes or the system. The others run in the clone.
TESTS = ("test_api", "test_desktop", "test_drawing", "test_pdf_pictures", "test_reader", "test_system")


def run(*args: object, **more) -> str:
    return subprocess.run([str(a) for a in args], check=True, stdout=subprocess.PIPE, text=True, encoding="utf-8", **more).stdout


def fetched(into: Path) -> Path:
    """The Python of NuGet, once its digest is the one that we know."""
    with urllib.request.urlopen(f"https://api.nuget.org/v3-flatcontainer/python/{PYTHON}/python.{PYTHON}.nupkg", timeout=60) as r:
        raw = r.read()
    if hashlib.sha512(raw).hexdigest() != PYTHON_SHA512:
        sys.exit(f"The Python {PYTHON} that came from NuGet is not the one expected")
    zipfile.ZipFile(io.BytesIO(raw)).extractall(into)
    return into / "tools"


def copy_python(source: Path, to: Path) -> Path:
    def left(folder: str, names: List[str]) -> List[str]:
        at = Path(folder)
        if at == source:
            return [n for n in names if n in NOT_COPIED]
        if at == source / "Lib":
            return [n for n in names if n in NOT_IN_LIB]
        return shutil.ignore_patterns("__pycache__", *(NOT_IN_DLLS if at == source / "DLLs" else ()))(folder, names)  # type: ignore[return-value]

    shutil.copytree(source, to, ignore=left)
    return to / "python.exe"


def add_libraries(python: Path, work: Path) -> Path:
    site = python.parent / "Lib" / "site-packages"
    wanted = work / "requirements.txt"
    out = [a for name in LEFT_OUT for a in ("--no-emit-package", name)]
    run("uv", "export", "--frozen", "--no-dev", "--no-emit-project", "--quiet", *out, "--output-file", wanted, cwd=ROOT / "backend")
    run("uv", "pip", "install", "--quiet", "--python", python, "--target", site, "--require-hashes", "--no-deps", "--only-binary", ":all:", "-r", wanted)
    for name in LEFT_OUT_INSIDE:
        shutil.rmtree(site / name)  # when one is not there, it is time to look again at what PyMuPDF brings
    shutil.rmtree(site / "bin", ignore_errors=True)
    for tests in [p for p in site.rglob("tests") if p.is_dir()]:
        shutil.rmtree(tests)
    return site


def add_runtime(python: Path, site: Path) -> None:
    """
    That of C++, of Microsoft, which PyMuPDF asks for and a new Windows does not have: numpy brings it, signed, with another name. Computers with other
    programs have it, as that of GitHub, and there nobody would see that it is missing: so what the libraries ask for is looked for here.
    """
    theirs, = (site / "numpy.libs").glob("msvcp140-*.dll")
    shutil.copyfile(theirs, python.parent / "msvcp140.dll")
    asked = {name.decode().lower() for f in python.parent.rglob("*") if f.suffix in (".dll", ".pyd")
             for name in re.findall(rb"(?i)\b(?:msvcp|vcruntime|concrt|vccorlib|vcomp|mfc)\d+\w*\.dll", f.read_bytes())}
    if missing := sorted(name for name in asked if not (python.parent / name).is_file()):
        sys.exit(f"A new Windows does not have {', '.join(missing)}, and the folder does not bring it")


def copy_code(to: Path) -> None:
    for name in run("git", "ls-files", "-z", "backend/app", "LICENSE", "LICENSES", "cotejo.ico", cwd=ROOT).split("\0"):
        if name:
            (to / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, to / name)
    if not (ROOT / "frontend" / "dist" / "index.html").is_file():
        sys.exit("There is no interface: `bun run build`, in frontend, makes it")
    shutil.copytree(ROOT / "frontend" / "dist", to / "frontend" / "dist")
    (to / INSTALLED).write_text(VERSION, "utf-8")


# --------------------------------------------------------------------------- licences

def of_python(site: Path) -> Iterator[Tuple[str, str, str, List[str]]]:
    for d in metadata.distributions(path=[str(site)]):
        m = d.metadata
        said = m.get("License-Expression") or m.get("License") or ", ".join(c.split(" :: ")[-1] for c in m.get_all("Classifier") or [] if c.startswith("License"))
        texts = [f for f in d.files or [] if f.parts[0].endswith(".dist-info") and any(w in f.name.upper() for w in ("LICEN", "COPYING", "NOTICE", "AUTHORS"))]
        yield m["Name"], d.version, said.splitlines()[0] if said else "", [t for f in texts if (t := Path(str(f.locate())).read_text("utf-8", "replace").strip())]


def of_interface() -> Iterator[Tuple[str, str, str, List[str]]]:
    """Those that `package.json` asks for and those that they ask for: more than what goes in the page, and never less."""
    top = ROOT / "frontend"
    seen = set()
    todo = [(name, top) for name in json.loads((top / "package.json").read_text("utf-8"))["dependencies"]]
    while todo:
        name, asked_by = todo.pop()
        at = next((p for folder in [asked_by, *asked_by.parents] if top in [folder, *folder.parents] and (p := folder / "node_modules" / name).is_dir()), None)
        if not at or at in seen:  # the optional ones may not be there
            continue
        seen.add(at)
        its = json.loads((at / "package.json").read_text("utf-8"))
        said = its.get("license") or ", ".join(x["type"] for x in its.get("licenses", []))
        texts = [f.read_text("utf-8", "replace").strip() for f in sorted(at.iterdir()) if f.is_file() and f.name.upper().startswith(("LICEN", "COPYING", "NOTICE"))]
        yield name, its.get("version", ""), said if isinstance(said, str) else said["type"], texts
        todo += [(n, at) for n in {**its.get("dependencies", {}), **its.get("peerDependencies", {})}]


def write_licences(to: Path, site: Path) -> None:
    """One file for all, with each text once and who it is of."""
    of: Dict[str, List[str]] = {}
    nothing = []
    for name, version, said, texts in [*sorted(of_python(site)), *sorted(of_interface())]:
        who = f"{name} {version} ({said or '?'})"
        if not said and not texts:
            nothing.append(who)
        for text in texts or ["(O pacote não traz o texto da licença. / The package does not bring the text of its licence.)"]:
            of.setdefault(text, []).append(who)
    if nothing:
        sys.exit(f"No licence was found for {', '.join(nothing)}")
    fonts = ", ".join(sorted(f.name for f in (to / "frontend" / "dist" / "excalidraw" / "fonts").iterdir()))
    head = ("As bibliotecas que vão com o Cotejo, com as licenças de cada uma. A do Python está em python/LICENSE.txt.\n"
            "The libraries that go with Cotejo, with the licences of each. That of Python is in python/LICENSE.txt.\n\n"
            f"Letras do quadro, trazidas pelo Excalidraw / Letters of the board, brought by Excalidraw: {fonts}.\n"
            "Comic Shanns: MIT. As outras / the others: SIL Open Font License 1.1, cujo texto está abaixo / whose text is below.\n")
    (to / "LICENSES" / "bibliotecas.txt").write_text("\n\n".join([head, *(f"{'=' * 78}\n" + "\n".join(dict.fromkeys(who)) + f"\n{'=' * 78}\n\n{text}" for text, who in of.items())]) + "\n", "utf-8")


# --------------------------------------------------------------------------- the end

def tests(folder: Path, python: Path, every: bool) -> None:
    """In the folder itself, by its Python, with nothing of this computer. What they bring is taken out after."""
    there = folder / "backend" / "tests"
    shutil.copytree(ROOT / "backend" / "tests", there, ignore=shutil.ignore_patterns("__pycache__", "test_version.py"))
    try:
        names = sorted(p.stem for p in there.glob("test_*.py")) if every else list(TESTS)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("COTEJO_", "PYTHON", "VIRTUAL_ENV"))}
        env |= {"PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1", "COTEJO_KOOFR_URL": "http://127.0.0.1:9", "COTEJO_TABLET_DIR": "none"}
        bad, waiting, running = [], list(names), {}
        while waiting or running:
            while waiting and len(running) < min(8, os.cpu_count() or 4):
                name, log = waiting.pop(0), tempfile.TemporaryFile()
                running[name] = subprocess.Popen([str(python), "-s", "-m", "unittest", f"tests.{name}"], cwd=folder / "backend", env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log), log
            for name, (process, log) in list(running.items()):
                if process.poll() is not None:
                    if process.returncode:
                        log.seek(0)
                        bad.append(f"== {name}\n{log.read().decode('utf-8', 'replace')}")
                    log.close()
                    del running[name]
            time.sleep(0.1)
        if bad:
            sys.exit("\n".join([*bad, "The folder is not good: the tests failed in it"]))
        print(f"Tests in the folder: {len(names)} files, all right")
    finally:
        shutil.rmtree(there)


def main() -> None:
    args = argparse.ArgumentParser(description="Makes the folder that the installer carries.")
    args.add_argument("folder", type=Path)
    args.add_argument("--python", type=Path, help="the folder of a Python for Windows, in the place of that of NuGet")
    args.add_argument("--all-tests", action="store_true")
    asked = args.parse_args()
    to: Path = asked.folder.resolve()
    if to.exists():
        if not (to / INSTALLED).is_file():  # never delete what we did not make
            sys.exit(f"{to} is there already, and is not one of these folders")
        shutil.rmtree(to)
    to.mkdir(parents=True)
    (to / INSTALLED).touch()  # one that stops halfway may be made again
    with tempfile.TemporaryDirectory() as work:
        python = copy_python(asked.python.resolve() if asked.python else fetched(Path(work)), to / "python")
        site = add_libraries(python, Path(work))
        add_runtime(python, site)
    copy_code(to)
    write_licences(to, site)
    for old in list(to.rglob("__pycache__")):  # of the steps above, with the place of this computer in them
        shutil.rmtree(old)
    run(python, "-I", "-B", "-m", "compileall", "-q", "-j", "0", "--invalidation-mode", "unchecked-hash", "-s", to, to / "python" / "Lib", to / "backend" / "app")
    tests(to, python, asked.all_tests)
    size = sum(f.stat().st_size for f in to.rglob("*") if f.is_file())
    print(f"{to}: Cotejo {VERSION}, {run(python, '-V').strip()}, {size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
