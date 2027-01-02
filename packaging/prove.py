"""
Installs, uses, updates and removes the package of Linux, as somebody would, and stops at the first thing that is not right. What `prove.ps1` is for Windows.

Only as root, in a container to be thrown away: it makes a user, installs for real and begins with no library. Nothing is fetched, so what a system of
these has not got is seen. There is no Python there: it runs by the one of the package, taken out of it first. In Docker it needs `--cap-add SYS_PTRACE`, as
there root does not see the processes of the others, which it does in a real system and `prerm` asks for.

    dpkg-deb -x cotejo_1.1.0_amd64.deb /tmp/x
    /tmp/x/opt/cotejo/python/bin/python3 prove.py cotejo_1.1.0_amd64.deb cotejo_99.0.0_amd64.deb livro.pdf

The second one is the same folder with a later number, which the program also takes from a GitHub of this computer (`github.py`, beside this file), and the PDF the `book()` of backend/tests/files.py, which has ten citations.
"""

import configparser
import json
import os
import pwd
import subprocess
import shutil
import sys
import threading
import time
import urllib.request
from pathlib import Path

import github

APP = Path("/opt/cotejo")
ENTRY = Path("/usr/share/applications/cotejo.desktop")
SITE = "http://127.0.0.1:8000"
USER = "maestro"
HOME = Path("/home") / USER
DATA = HOME / ".local/share/cotejo"
NOWHERE = "http://127.0.0.1:9"
GITHUB = 8099
ASKED = Path("/tmp/asked")  # what the `pkexec` of this proof passes to the administrator, which is this process: the real one needs a screen to ask for the password
PKEXEC = f"""\
#!/bin/sh
printf '%s\\n' "$@" >{ASKED}/part && mv {ASKED}/part {ASKED}/command
while [ ! -e {ASKED}/code ]; do sleep 0.1; done
code=$(cat {ASKED}/code)
rm {ASKED}/code
exit $code
"""


def check(what, right):
    if not right:
        sys.exit(f"NOT RIGHT: {what}")
    print(f"ok  {what}", flush=True)


def root(*args):
    """What the administrator does. Gives whether it went well and what was said."""
    p = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env={**os.environ, "DEBIAN_FRONTEND": "noninteractive"})
    return p.returncode == 0, p.stdout


def user(command, wait=True):
    """What the user does, with nothing of somebody asked, as in every copy to try things. The library is where it is without `COTEJO_DATA_DIR`."""
    env = {"HOME": str(HOME), "USER": USER, "PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8", "COTEJO_TESSERACT": "none",
           "COTEJO_ZOTERO_URL": NOWHERE, "COTEJO_KOOFR_URL": NOWHERE, "COTEJO_DEEPL_URL": NOWHERE, "COTEJO_AI_URL": NOWHERE, "COTEJO_OPENALEX_URL": NOWHERE,
           "COTEJO_UPDATES_URL": f"http://127.0.0.1:{GITHUB}",
           "COTEJO_OBSIDIAN_DIR": "", "BROWSER": f"{HOME}/browser %s"}
    at = pwd.getpwnam(USER)
    p = subprocess.Popen(command, shell=True, cwd=HOME, env=env, user=at.pw_uid, group=at.pw_gid, extra_groups=[], start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return p.wait(90) if wait else p


def ask(path, **more):
    with urllib.request.urlopen(urllib.request.Request(SITE + path, **more), timeout=30) as r:
        return r.read()


def send(book):
    """A form with a file, as the page sends it."""
    line = "a-line-between"
    fields = {"title": "Os maestros do palco", "authors": "Ana Prado", "year": "1998"}
    body = "".join(f'--{line}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n' for k, v in fields.items()).encode()
    body += f'--{line}\r\nContent-Disposition: form-data; name="file"; filename="livro.pdf"\r\nContent-Type: application/pdf\r\n\r\n'.encode() + book + f"\r\n--{line}--\r\n".encode()
    return json.loads(ask("/api/ingest/pdf", data=body, headers={"Origin": SITE, "Content-Type": f"multipart/form-data; boundary={line}"}))


def ours():
    """The processes of the package, and not those of the Python that runs this."""
    found = []
    for p in Path("/proc").glob("[0-9]*"):
        try:
            if os.readlink(p / "exe").startswith(f"{APP}/"):
                found.append(p.name)
        except OSError:
            pass
    return found


def until(right, seconds=20):
    end = time.monotonic() + seconds
    while not right():
        if time.monotonic() > end:
            return False
        time.sleep(0.1)
    return True


def open_it(command):
    def answers():
        try:
            return bool(ask("/api/program"))
        except OSError:
            return False

    begun = time.monotonic()
    user(command, wait=False)
    if not until(answers, 90):
        log = DATA / "logs/cotejo.log"
        sys.exit("NOT RIGHT: it did not open\n" + (log.read_text() if log.exists() else "and there is no log"))
    print(f"    open in {time.monotonic() - begun:.1f} s", flush=True)
    return json.loads(ask("/api/program"))


def citations():
    return len(json.loads(ask("/api/works/1")).get("citations", []))  # the first of an empty library


def update(what):
    return json.loads(ask(f"/api/program/update/{what}", data=b"{}", headers={"Origin": SITE, "Content-Type": "application/json"}))


def state():
    return json.loads(ask("/api/program/update"))


def brought():
    update("download")
    until(lambda: state()["state"] != "downloading", 60)
    return state()


def as_administrator(allow):
    """Does what was asked with the password, or says that it was not given."""
    check("the password is asked for", until((ASKED / "command").exists))
    command = (ASKED / "command").read_text().splitlines()
    (ASKED / "command").unlink()
    well = allow and root(*command)[0]
    (ASKED / "answer").write_text("0" if well else "100" if allow else "126")
    (ASKED / "answer").rename(ASKED / "code")


def update_from_the_screen(newer):
    """The program finds a new version and installs it, as with the button on its screen."""
    released = Path("/tmp/released")
    released.mkdir()
    shutil.copy(newer, released)
    number = Path(newer).name.split("_")[1]
    threading.Thread(target=github.open_at(released, number, GITHUB).serve_forever, daemon=True).start()
    ASKED.mkdir()
    ASKED.chmod(0o777)
    Path("/usr/local/bin/pkexec").write_text(PKEXEC)
    Path("/usr/local/bin/pkexec").chmod(0o755)

    said = update("look")
    check(f"it finds the new version: {said['version']}", said["version"] == number and said["able"])
    (released / "wrong").touch()
    said = brought()
    check("a file that is not the published one is refused", said["state"] == "" and said["problem"])
    check("and deleted", not list((DATA / "atualizacao").iterdir()))
    (released / "wrong").unlink()
    check("the right one comes", brought()["state"] == "ready")

    log = DATA / "logs/cotejo.log"
    opened = log.read_text().count("open at port")
    update("install")
    as_administrator(False)
    check("without the password it goes on as it was, and says why", until(lambda: state()["state"] == "ready") and "administra" in state()["problem"])
    time.sleep(1)
    check("and no other is opened", log.read_text().count("open at port") == opened)
    begun = time.monotonic()
    check("it begins to be installed", update("install")["state"] == "installing")
    as_administrator(True)
    check("it opens again by itself", until(lambda: log.read_text().count("open at port") > opened, 60) or print((DATA / "atualizacao/instalacao.log").read_text()))
    print(f"    updated and open in {time.monotonic() - begun:.1f} s", flush=True)
    check("it was installed", root("dpkg-query", "-W", "-f", "${Version}", "cotejo")[1] == number)
    check("with the library as it was", citations() == 10)


def main():
    package, newer, book = sys.argv[1:]
    if os.getuid() or APP.exists() or HOME.exists():
        sys.exit("This is only for a container to be thrown away, as root")
    root("useradd", "--create-home", USER)
    (HOME / "browser").write_text(f'#!/bin/sh\necho "$1" >>{HOME}/opened\n')
    (HOME / "browser").chmod(0o755)

    well, said = root("dpkg", "-i", package)
    check("it installs, with nothing else", well or print(said))
    entry = configparser.ConfigParser(interpolation=None)
    entry.optionxform = str
    entry.read(ENTRY, "utf-8")
    command = entry["Desktop Entry"]["Exec"]
    check("it is in the menu, with its picture", Path(f"/usr/share/icons/hicolor/192x192/apps/{entry['Desktop Entry']['Icon']}.png").is_file())
    check("the folder is only of the administrator", not [p for p in APP.rglob("*") if p.lstat().st_uid or (not p.is_symlink() and p.stat().st_mode & 0o022)])

    it = open_it(command)
    check(f"it is the one installed, version {it['version']}", it["version"] == (APP / "instalado").read_text() and it["closable"])
    check(f"the library is of the user: {it['folder']}", it["folder"] == str(DATA))
    check("the page opens", b'<div id="root"' in ask("/"))
    check("and is shown in the browser", until(lambda: (HOME / "opened").exists()))
    check("it takes a PDF", send(Path(book).read_bytes())["work_id"] == 1)
    until(lambda: citations() == 10)
    check(f"and finds its citations: {citations()}", citations() == 10)
    document = json.loads(ask("/api/works/1"))["documents"][0]["id"]
    check("a page is drawn", len(ask(f"/api/documents/{document}/pages/1/image?width=900")) > 5000)
    user(command)
    check("a second click opens no other", until(lambda: len((HOME / "opened").read_text().split()) == 2) and (DATA / "logs/cotejo.log").read_text().count("open at port") == 1)

    update_from_the_screen(newer)

    # The package installed by hand finds it open and closes it.
    check("its processes are seen", ours())
    well, said = root("dpkg", "-i", newer)
    check("it updates with the program open", well or print(said))
    check("the old program was closed", until(lambda: not ours()))
    check("and by itself, not by force", (DATA / "logs/cotejo.log").read_text().rstrip().endswith("closed"))
    open_it(command)
    check("the library is as it was", citations() == 10)
    check("it closes", user(f"{command} --encerrar") == 0 and until(lambda: not ours()))

    # One that does not want to close: nothing may change.
    open_it(command)
    main_one = min(map(int, ours()))
    python = APP / "backend/app/desktop.py"
    kept = python.read_text("utf-8")
    python.write_text(kept.replace("return 0 if end() else OPEN_STILL", "return OPEN_STILL"), "utf-8")
    compiled = list((APP / "backend/app/__pycache__").glob("desktop.*"))
    aside = [(c, c.read_bytes()) for c in compiled]
    for c in compiled:
        c.unlink()
    check("when the user lets it go on, it is not removed", not root("dpkg", "-r", "cotejo")[0] and str(main_one) in ours() and python.is_file())
    check("nor updated", not root("dpkg", "-i", package)[0] and str(main_one) in ours() and root("dpkg-query", "-W", "-f", "${Version}", "cotejo")[1] != it["version"])
    python.write_text(kept, "utf-8")
    for c, was in aside:
        c.write_bytes(was)

    well, said = root("dpkg", "--purge", "cotejo")
    check("it is removed with the program open", well or print(said))
    check("with no process left", until(lambda: not ours()))
    check(f"the folder of the program is gone {list(APP.rglob('*'))[:3] if APP.exists() else ''}", not APP.exists())
    check("so are the command and the entry in the menu", not ENTRY.exists() and not Path("/usr/bin/cotejo").exists())
    check("and the library stayed", (DATA / "meu_acervo.db").stat().st_size > 0)
    log = (DATA / "logs/cotejo.log").read_text()
    check("the log has no error", "Traceback" not in log and "CRITICAL" not in log)
    print("All is right.")


if __name__ == "__main__":
    main()
