"""Makes the package for Ubuntu, Mint and Debian, of the folder that `folder.py` makes in Linux. It needs `dpkg-deb`, which they have:

    python3 packaging/deb.py build/Cotejo build/out

- The program goes to `PLACE`, which only the administrator writes, with a command, `cotejo`, and its entry in the menu. The library is of each user, in
  their own folder (`system.data_folder`): nothing here touches it, not even `apt purge`.
- Before an update or a removal, `prerm` closes the program of each user that has it open, as the button on its screen does, with the question of when it is
  doing something. When it stays open, the system is told to stop, and nothing changes.
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from folder import NEWEST, PLACE, ROOT, VERSION  # noqa: E402

PAGE = "https://github.com/gsteiners/cotejo"
RUN = f"{PLACE}/python/bin/python3 -E -s -m app.desktop"

CONTROL = """\
Package: cotejo
Version: {version}
Architecture: amd64
Maintainer: Gabriel Steiner <85535370+gsteiners@users.noreply.github.com>
Installed-Size: {size}
Depends: libc6 (>= {libc}), libstdc++6 (>= 8), libgcc-s1 | libgcc1, zlib1g, util-linux
Recommends: xdg-utils, zenity | kdialog, pkexec | policykit-1
Suggests: tesseract-ocr, tesseract-ocr-por
Section: editors
Priority: optional
Homepage: {page}
Description: Workbench for reading and citation analysis
 Cotejo finds who each book cites, in its notes and in its text, and brings
 together the citations, the highlights and the codes of a research, with the
 works of Zotero. It runs on this computer and opens in the browser.
"""

COMMAND = f"""\
#!/bin/sh
cd {PLACE}/backend && exec {RUN} "$@"
"""

ENTRY = """\
[Desktop Entry]
Type=Application
Name=Cotejo
GenericName=Citation analysis
GenericName[pt]=Análise de citações
Comment=Read the works of a research and see who they cite
Comment[pt]=Leia as obras de uma pesquisa e veja quem elas citam
Exec=cotejo
Icon=cotejo
Terminal=false
StartupNotify=false
Categories=Office;Education;
Keywords=citations;references;bibliography;Zotero;reading;
Keywords[pt]=citações;referências;bibliografia;Zotero;leitura;
"""

# Bash, as it reads what is between two zeros. The program is asked as its own user and with what that user has around it, or it would not find the
# library nor the screen to ask on.
PRERM = f"""\
#!/bin/bash
opened() {{
  for p in /proc/[0-9]*; do
    [[ "$(readlink "$p/exe" 2>/dev/null)" == {PLACE}/python/bin/* ]] || continue
    mapfile -d '' -t args 2>/dev/null <"$p/cmdline" || continue
    [[ " ${{args[*]}} " == *" -m app.desktop "* && " ${{args[*]}} " != *" --encerrar "* ]] && echo "${{p#/proc/}}"
  done
}}

case "$1" in
  remove | upgrade | deconfigure)
    for pid in $(opened); do
      user="$(stat -c %U "/proc/$pid" 2>/dev/null)" || continue
      mapfile -d '' -t around 2>/dev/null <"/proc/$pid/environ" || continue
      (cd {PLACE}/backend && runuser -u "$user" -- env -i -- "${{around[@]}}" {RUN} --encerrar) </dev/null >/dev/null 2>&1
      if [ $? -eq 3 ]; then # OPEN_STILL, in desktop.py
        echo "O Cotejo continua aberto. Encerre-o pelo botão no alto da tela dele e tente de novo." >&2
        echo "Cotejo is still open. Close it with the button at the top of its screen and try again." >&2
        exit 1
      fi
    done
    ;;
  failed-upgrade) # that of the older version could not: because it is open, or because it was broken
    [ -z "$(opened)" ] || exit 1
    ;;
esac
exit 0
"""

COPYRIGHT = f"""\
Cotejo: {PAGE}
AGPL-3.0: {PLACE}/LICENSE
Partes / parts: MIT, {PLACE}/LICENSES/MIT-stacks-referee.txt
Bibliotecas / libraries: {PLACE}/LICENSES/bibliotecas.txt
Python: {PLACE}/python/LICENSE.txt
"""


def write(to: Path, text: str, run: bool = False) -> None:
    to.parent.mkdir(parents=True, exist_ok=True)
    to.write_text(text, "utf-8", newline="\n")
    to.chmod(0o755 if run else 0o644)


def main() -> None:
    args = argparse.ArgumentParser(description="Makes the package for Ubuntu, Mint and Debian.")
    args.add_argument("folder", type=Path, help="that of folder.py")
    args.add_argument("out", type=Path)
    args.add_argument("--version", default=VERSION, help="another number, only to try an update")
    args.add_argument("--fast", action="store_true", help="a larger file, made sooner")
    asked = args.parse_args()
    asked.out.mkdir(parents=True, exist_ok=True)
    os.umask(0o022)
    with tempfile.TemporaryDirectory() as work:
        top = Path(work) / "cotejo"
        shutil.copytree(asked.folder, top / PLACE[1:], symlinks=True)
        write(top / "usr/bin/cotejo", COMMAND, run=True)
        write(top / "usr/share/applications/cotejo.desktop", ENTRY)
        write(top / "usr/share/doc/cotejo/copyright", COPYRIGHT)
        icon = top / "usr/share/icons/hicolor/192x192/apps/cotejo.png"
        icon.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / "frontend/public/icon-192.png", icon)
        for at in top.rglob("*"):
            if not at.is_symlink():
                at.chmod(0o755 if at.is_dir() or at.stat().st_mode & 0o100 else 0o644)
        top.chmod(0o755)
        size = sum(f.lstat().st_size for f in top.rglob("*") if not f.is_dir()) // 1024
        write(top / "DEBIAN/control", CONTROL.format(version=asked.version, size=size, libc=".".join(map(str, NEWEST["GLIBC"])), page=PAGE))
        write(top / "DEBIAN/prerm", PRERM, run=True)
        file = asked.out / f"cotejo_{asked.version}_amd64.deb"
        # Not by zstd, which the newer ones use and Debian 10 and 11 cannot open.
        subprocess.run(["dpkg-deb", "--build", "--root-owner-group", *(["-Zgzip", "-z1"] if asked.fast else ["-Zxz"]), str(top), str(file)], check=True)
    print(f"{file}: {file.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
