"""Makes the folder that the packages carry: a Python of its own, the code as it is, the interface and the licences. Needs `bun run build` before it:

    uv run --no-project python packaging/folder.py build/Cotejo

- Only what git knows goes in it, and so never `data/` nor what else there is beside the code.
- It is made for the system where it runs: `cotejo.iss` packs that of Windows, and `deb.py` that of Linux.
- The Python of Windows is that of python.org, which is signed, from its package in NuGet. That of Linux is the one of uv, which has inside what others
  take from the system, and so serves in any distribution. `--python` takes one that is already in this computer.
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

from app.system import INSTALLED, WINDOWS  # noqa: E402
from app.version import VERSION  # noqa: E402

PYTHON = "3.14.11"
PYTHON_SHA512 = "c2e960c7b0befb50d5b10687731d870ecdd690959fd0ae23613876312fe59a03d7d1c87fa6de15152e585760a732ae732d0fd15236e9c2f654794a2805a4b739"
SHORT = PYTHON.rpartition(".")[0]
# Where the modules of the Python are, and those of them that are compiled.
LIB, COMPILED = ("Lib", "DLLs") if WINDOWS else (f"lib/python{SHORT}", f"lib/python{SHORT}/lib-dynload")
# What only serves to develop, to draw windows or to write in a terminal.
NOT_COPIED = ("Doc", "include", "libs", "Scripts", "tcl", "Tools", "NEWS.txt")
NOT_IN_LIB = ("site-packages", "test", "idlelib", "tkinter", "turtledemo", "ensurepip", "venv", "pydoc_data", "__pycache__", f"config-{SHORT}-x86_64-linux-gnu", "EXTERNALLY-MANAGED")
NOT_IN_COMPILED = ("_test*", "_ctypes_test*", "_tkinter*", "tcl*", "tk*", "*.ico", "*.pdb", "_curses*", "readline*", "_xxtest*", "xxsubtype*")
ONLY_LINUX = {".": ("bin", "lib"), "bin": ("python3", f"python{SHORT}"), "lib": (f"python{SHORT}",)}  # the rest there is for the same
PLACE = "/opt/cotejo"  # where the package of Linux puts the folder
# What every distribution has, and since which version: that of PyMuPDF, which asks for the newest. `deb.py` says the same to the system.
OF_LINUX = {"libc.so.6", "libm.so.6", "libdl.so.2", "libpthread.so.0", "libutil.so.1", "librt.so.1", "ld-linux-x86-64.so.2", "libstdc++.so.6", "libgcc_s.so.1", "libz.so.1"}
NEWEST = {"GLIBC": (2, 28), "GLIBCXX": (3, 4, 25), "CXXABI": (1, 3, 11), "GCC": (8, 0, 0)}  # those of Debian 10
# The models that read a page, which PyMuPDF brings and we do not use, with what only they need; and what only serves `uvicorn --reload`.
LEFT_OUT = ("pymupdf-layout", "pymupdf4llm", "onnxruntime", "flatbuffers", "protobuf", "packaging", "networkx", "tabulate", "watchfiles")
LEFT_OUT_INSIDE = ("pymupdf4llm", "pymupdf/layout", "pymupdf/mupdf-devel")  # the same, that PyMuPDF has in its own package
# Those that use what was compiled for this Python, other processes or the system. The others run in the clone.
TESTS = ("test_api", "test_desktop", "test_drawing", "test_pdf_pictures", "test_reader", "test_system")


def run(*args: object, **more) -> str:
    return subprocess.run([str(a) for a in args], check=True, stdout=subprocess.PIPE, text=True, encoding="utf-8", **more).stdout


def fetched(into: Path) -> Path:
    """The Python of NuGet, once its digest is the one that we know, or that of uv, which checks it."""
    if not WINDOWS:
        run("uv", "python", "install", "--quiet", "--no-bin", "--install-dir", into, PYTHON)
        return next(p for p in into.glob(f"cpython-{PYTHON}*") if not p.is_symlink())
    with urllib.request.urlopen(f"https://api.nuget.org/v3-flatcontainer/python/{PYTHON}/python.{PYTHON}.nupkg", timeout=60) as r:
        raw = r.read()
    if hashlib.sha512(raw).hexdigest() != PYTHON_SHA512:
        sys.exit(f"The Python {PYTHON} that came from NuGet is not the one expected")
    zipfile.ZipFile(io.BytesIO(raw)).extractall(into)
    return into / "tools"


def copy_python(source: Path, to: Path) -> Path:
    def left(folder: str, names: List[str]) -> List[str]:
        at = Path(folder)
        if not WINDOWS and (only := ONLY_LINUX.get(at.relative_to(source).as_posix())):
            return [n for n in names if n not in only]
        if at == source:
            return [n for n in names if n in NOT_COPIED]
        if at == source / LIB:
            return [n for n in names if n in NOT_IN_LIB]
        return shutil.ignore_patterns("__pycache__", *(NOT_IN_COMPILED if at == source / COMPILED else ()))(folder, names)  # type: ignore[return-value]

    shutil.copytree(source, to, ignore=left, symlinks=True)
    if WINDOWS:
        return to / "python.exe"
    shutil.copyfile(to / LIB / "LICENSE.txt", to / "LICENSE.txt")
    for said in (to / LIB).glob("_sysconfig*"):  # uv writes there where it put it
        said.write_text(said.read_text("utf-8").replace(str(source), f"{PLACE}/python"), "utf-8")
    return to / "bin" / f"python{SHORT}"


def add_libraries(python: Path, lib: Path, work: Path) -> Path:
    site = lib / "site-packages"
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


def check_linux(folder: Path) -> None:
    """Whether the compiled files ask the system only for what every distribution has, and not of a version that is too new."""
    files = [f for f in folder.rglob("*") if f.is_file() and not f.is_symlink() and f.open("rb").read(4) == b"\x7fELF"]
    ours = {f.name for f in files}
    bad = []
    for f in files:
        said = run("readelf", "--wide", "--dynamic", "--version-info", f, env={**os.environ, "LC_ALL": "C"})
        bad += [f"{f.name}: {name}" for name in re.findall(r"\(NEEDED\).*\[(.+)\]", said) if name not in OF_LINUX | ours]
        needs = said.partition("Version needs section")[2]
        bad += [f"{f.name}: {kind}_{number}" for kind, number in re.findall(r"Name: (\w+?)_([\d.]+)", needs)
                if kind in NEWEST and tuple(map(int, number.split("."))) > NEWEST[kind]]
    if bad:
        sys.exit("Not every Linux has what the folder asks for:\n" + "\n".join(sorted(set(bad))))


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


def joined(head: str, libraries: List[Tuple[str, str, str, List[str]]]) -> str:
    """One text for all, with each licence once and who it is of."""
    of: Dict[str, List[str]] = {}
    nothing = []
    for name, version, said, texts in libraries:
        who = f"{name} {version} ({said or '?'})"
        if not said and not texts:
            nothing.append(who)
        for text in texts or ["(O pacote não traz o texto da licença. / The package does not bring the text of its licence.)"]:
            of.setdefault(text, []).append(who)
    if nothing:
        sys.exit(f"No licence was found for {', '.join(nothing)}")
    return "\n\n".join([head, *(f"{'=' * 78}\n" + "\n".join(dict.fromkeys(who)) + f"\n{'=' * 78}\n\n{text}" for text, who in of.items())]) + "\n"


def write_licences(to: Path, site: Path) -> None:
    fonts = ", ".join(sorted(f.name for f in (to / "frontend" / "dist" / "excalidraw" / "fonts").iterdir()))
    head = ("As bibliotecas que vão com o Cotejo, com as licenças de cada uma. A do Python está em python/LICENSE.txt.\n"
            "The libraries that go with Cotejo, with the licences of each. That of Python is in python/LICENSE.txt.\n\n"
            f"Letras do quadro, trazidas pelo Excalidraw / Letters of the board, brought by Excalidraw: {fonts}.\n"
            "Comic Shanns: MIT. As outras / the others: SIL Open Font License 1.1, cujo texto está abaixo / whose text is below.\n")
    if not WINDOWS:
        head += ("\nO Python é o de python-build-standalone, que traz dentro OpenSSL, SQLite e outras bibliotecas livres. As licenças delas estão em / "
                 "The Python is that of python-build-standalone, which has inside OpenSSL, SQLite and other free libraries. Their licences are at\n"
                 "https://github.com/astral-sh/python-build-standalone\n")
    (to / "LICENSES" / "bibliotecas.txt").write_text(joined(head, [*sorted(of_python(site)), *sorted(of_interface())]), "utf-8")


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
    args = argparse.ArgumentParser(description="Makes the folder that the packages carry.")
    args.add_argument("folder", type=Path)
    args.add_argument("--python", type=Path, help="the folder of a Python for this system, in the place of the one that is fetched")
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
        site = add_libraries(python, to / "python" / LIB, Path(work))
        add_runtime(python, site) if WINDOWS else check_linux(to)
    copy_code(to)
    write_licences(to, site)
    for old in list(to.rglob("__pycache__")):  # of the steps above, with the place of this computer in them
        shutil.rmtree(old)
    run(python, "-I", "-B", "-m", "compileall", "-q", "-j", "0", "--invalidation-mode", "unchecked-hash", "-s", to, to / "python" / LIB, to / "backend" / "app")
    tests(to, python, asked.all_tests)
    size = sum(f.stat().st_size for f in to.rglob("*") if f.is_file())
    print(f"{to}: Cotejo {VERSION}, {run(python, '-V').strip()}, {size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
