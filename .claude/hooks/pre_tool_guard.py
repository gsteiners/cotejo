"""Refuses the commands that lose work for good, before Bash or PowerShell run them. Called by pre-tool-guard.sh.

It gets the call as JSON in the standard input, and answers with the exit code: 0 lets it go on, 2 refuses it, with the reason in stderr.

The command is cut into words as its shell would, so that what is only said, as in the message of a commit, does not count. What is inside
`$(...)`, `bash -c "..."` and the like is read as a command too. It is a guard against slips and not a sandbox: a script that deletes, or a
name made while the command runs, goes through.
"""

import fnmatch
import json
import os
import posixpath
import re
import sys
from pathlib import Path

ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
REMOVERS = {"rm", "remove-item", "ri", "del", "erase", "rd", "rmdir", "unlink"}
SHELLS = {"bash", "sh", "zsh", "dash", "pwsh", "powershell", "cmd"}
# Words that come before a command. Those of the second list may have options of their own.
BEFORE = {"!", "{", "}", "if", "then", "elif", "else", "while", "until", "do", "time", "exec", "command", "builtin", "nohup", "&", "."}
WRAPPERS = {"sudo", "env", "xargs", "nice", "timeout", "stdbuf", "winpty", "busybox"}
GIT_VALUES = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--config-env", "--attr-source"}
COMMIT_VALUES = {"--message", "--file", "--author", "--date", "--template", "--reuse-message", "--reedit-message", "--fixup", "--squash", "--trailer", "--cleanup", "--pathspec-from-file"}
SHORT_VALUES = {"commit": "mFcCt", "push": "o", "merge": "mFsX", "branch": "u", "checkout": "bB", "reset": "", "rebase": "xsX", "am": "", "stash": "m"}
UNKNOWN = "\0"  # in a word, what only the shell can know


class Blocked(Exception):
    pass


# --- cutting a command into words

def closing(text, i, windows):
    """Where the parenthesis opened before `i` closes."""
    depth, quote = 1, ""
    while i < len(text):
        c = text[i]
        if c == ("`" if windows else "\\") and quote != "'":
            i += 1
        elif quote:
            quote = "" if c == quote else quote
        elif c in "'\"":
            quote = c
        elif c in "()":
            depth += 1 if c == "(" else -1
            if not depth:
                return i
        i += 1
    return len(text)


def cut(text, windows):
    """The pipelines of a command, each a list of commands, each a list of words; and the commands found inside others."""
    lines, pipe, words, inner, bodies = [], [], [], [], []
    word, i, n = None, 0, len(text)
    escape = "`" if windows else "\\"

    def end_word():
        nonlocal word
        if word is not None:
            words.append(word)
        word = None

    def end_command(piped=False):
        nonlocal words, pipe
        end_word()
        if words:
            pipe.append(words)
        words = []
        if not piped and pipe:
            lines.append(pipe)
            pipe = []

    def inside(at):
        """`$(...)`: read apart, and here it is something unknown."""
        end = closing(text, at + 2, windows)
        inner.append(text[at + 2:end])
        return end + 1

    while i < n:
        c, two = text[i], text[i:i + 2]
        if windows and two in ("@'", '@"') and re.match(r"[ \t]*\r?\n", text[i + 2:]):  # a here-string ends at the beginning of a line
            m = re.search(r"\n%s@" % two[1], text[i + 2:])
            end = i + 2 + (m.start() if m else n)
            word, i = (word or "") + text[i + 2:end], end + 3
        elif c == "'":
            end = text.find("'", i + 1)
            while windows and end > 0 and text[end:end + 2] == "''":
                end = text.find("'", end + 2)
            end = n if end < 0 else end
            word, i = (word or "") + text[i + 1:end], end + 1
        elif c == '"':
            word, i = word or "", i + 1
            while i < n and text[i] != '"':
                if text[i] == escape and i + 1 < n:
                    word += text[i + 1] if windows or text[i + 1] in '"\\$`\n' else text[i:i + 2]
                    i += 2
                elif text[i:i + 2] == "$(":
                    i, word = inside(i), word + UNKNOWN
                elif text[i] == "`":
                    end = text.find("`", i + 1)
                    end = n if end < 0 else end
                    inner.append(text[i + 1:end])
                    word, i = word + UNKNOWN, end + 1
                else:
                    word, i = word + text[i], i + 1
            i += 1
        elif c == escape:
            if text[i + 1:i + 2] not in ("\n", "\r"):  # else the line goes on in the next one
                word = (word or "") + text[i + 1:i + 2]
            i += 3 if text[i + 1:i + 3] == "\r\n" else 2
        elif two == "$(":
            i, word = inside(i), (word or "") + UNKNOWN
        elif c == "`":
            end = text.find("`", i + 1)
            end = n if end < 0 else end
            inner.append(text[i + 1:end])
            word, i = (word or "") + UNKNOWN, end + 1
        elif c == "#" and word is None:
            i = (text.find("\n", i) + 1 or n + 1) - 1
        elif not windows and two == "<<" and text[i:i + 3] != "<<<":
            m = re.match(r"<<(-?)[ \t]*(['\"]?)([^\s'\"<>|;&()]+)\2", text[i:])
            if m:
                bodies.append((m[3].replace("\\", ""), bool(m[1]), list(words)))
            i += m.end() if m else 2
        elif c == "\n":
            fed = bodies[:]
            bodies.clear()
            end_command()
            i += 1
            for mark, tabs, to in fed:
                body = []
                while i < n:
                    stop = text.find("\n", i)
                    stop = n if stop < 0 else stop
                    line, i = text[i:stop].rstrip("\r"), stop + 1
                    if (line.lstrip("\t") if tabs else line) == mark:
                        break
                    body.append(line)
                if to and name_of(to[0]) in SHELLS:
                    inner.append("\n".join(body))
        elif two in ("&&", "||"):
            end_command()
            i += 2
        elif two in ("&>", ">&", "<&"):
            i += 2
        elif c == "|":
            end_command(piped=True)
            i += 1
        elif c == "&" and windows and not words and word is None:
            i += 1  # it calls what comes next
        elif c in ";&()" or windows and c in "{}":
            end_command()
            i += 1
        elif c in "<>":
            end_word()
            i += 1
        elif c.isspace():
            end_word()
            i += 1
        else:
            word, i = (word or "") + c, i + 1
    end_command()
    return lines, inner


# --- what a command is

def name_of(word):
    return re.sub(r"\.exe$", "", re.split(r"[\\/]", word)[-1].lower())


def command_of(words):
    """The words from the command on, without what comes before it."""
    words = list(words)
    while words:
        name = name_of(words[0])
        if re.match(r"[A-Za-z_]\w*\+?=", words[0]) or words[0] in BEFORE:
            words.pop(0)
        elif name in WRAPPERS:
            known = [i for i, w in enumerate(words[1:], 1) if name_of(w) in REMOVERS | SHELLS | {"git", "find"}]
            if not known:
                return words
            words = words[known[0]:]
        else:
            return words
    return words


def is_option(word, whole, least):
    """Whether it is that long option, which git also takes cut short."""
    word = word.split("=")[0]
    return len(word) >= len(least) and whole.startswith(word)


def git(words):
    i = 1
    while i < len(words) and words[i].startswith("-"):
        i += 2 if words[i] in GIT_VALUES else 1
    if i >= len(words):
        return
    sub, rest = words[i].lower(), words[i + 1:]
    options, names, dashes, takes = [], [], False, SHORT_VALUES.get(sub, "")
    short = ""
    while rest:
        w = rest.pop(0)
        if dashes or not w.startswith("-") or w == "-":
            names.append(w)
        elif w == "--":
            dashes = True
        elif w.startswith("--"):
            options.append(w)
            if sub == "commit" and w in COMMIT_VALUES and rest:
                rest.pop(0)
        else:
            for at, letter in enumerate(w[1:], 1):
                if letter in takes:
                    if at == len(w) - 1 and rest:
                        rest.pop(0)
                    break
                if sub == "commit" and letter in "Su":  # their value only comes together with them
                    break
                short += letter

    def has(whole, least):
        return any(is_option(o, whole, least) for o in options)

    if has("--no-verify", "--no-veri"):
        raise Blocked(f"`git {sub} --no-verify` goes around the hooks that look for private data. Fix what the hook found")
    if sub == "commit" and "n" in short:
        raise Blocked("`git commit -n` is `--no-verify`: it goes around the hooks. Fix what the hook found")
    if sub == "push" and ("f" in short or has("--force", "--forc") or has("--force-with-lease", "--force-w") or any(w.startswith("+") for w in names)):
        raise Blocked("a forced `git push` overwrites the history on the remote")
    if sub == "reset" and has("--hard", "--h"):
        raise Blocked("`git reset --hard` throws away changes that were not committed")
    if sub == "clean":
        raise Blocked("`git clean` deletes files that git does not know, and may reach data/")
    if sub == "checkout" and (dashes or any(w in (".", "./", ":/", ":.", "*") for w in names)):
        raise Blocked("`git checkout` of files throws away their changes")
    if sub == "restore":
        raise Blocked("`git restore` throws away changes that were not committed")
    if sub == "stash" and names[:1] in (["drop"], ["clear"]):
        raise Blocked(f"`git stash {names[0]}` deletes stashed work")
    if sub == "branch" and ("D" in short or ("d" in short or has("--delete", "--de")) and ("f" in short or has("--force", "--fo"))):
        raise Blocked("`git branch -D` deletes a branch with commits that may be nowhere else")


# --- what is deleted

def parts_of(path):
    path = path.replace("\\", "/")
    path = re.sub(r"^/(?:cygdrive/|mnt/)?([A-Za-z])(?=/|$)", r"\1:", path) if os.name == "nt" else path
    return [p.lower() for p in posixpath.normpath(path).split("/") if p]


def braces(word):
    m = re.search(r"\{([^{}]*,[^{}]*)\}", word)
    return [w for option in m[1].split(",") for w in braces(word[:m.start()] + option + word[m.end():])] if m else [word]


def expand(word, names, folder):
    known = {**names, "PWD": folder, "CLAUDE_PROJECT_DIR": str(ROOT), "HOME": str(Path.home()), "USERPROFILE": str(Path.home())}
    known = {k.lower(): v for k, v in known.items()}
    word = re.sub(r"\$(?:env:)?\{?(?:env:)?(\w+)\}?", lambda m: known.get(m[1].lower(), UNKNOWN), word, flags=re.I)
    return re.sub(r"^~(?=[\\/]|$)", lambda m: known["home"], word)


def in_data(word, names, folder, deep, windows):
    """Whether removing it removes something of data/: a place inside it, itself or, when `deep`, a folder that has it."""
    goal = parts_of(str(ROOT / "data"))
    for w in (p for b in ([word] if windows else braces(word)) for p in (b.split(",") if windows else [b])):
        w = re.sub(r"^(?:Microsoft\.PowerShell\.Core\\)?FileSystem::", "", expand(w, names, folder), flags=re.I)
        if not w:
            continue
        if UNKNOWN in w:  # nobody knows where it begins: it goes by the name
            if "data" in parts_of(w.split(UNKNOWN)[-1]):
                return True
            continue
        absolute = re.match(r"[A-Za-z]:|[\\/]", w)
        parts = parts_of(w if absolute else f"{folder}/{w}")
        if all(fnmatch.fnmatchcase(g, p) for g, p in zip(goal, parts)):
            if len(parts) > len(goal) or deep or len(parts) == len(goal) and not re.search(r"[*?\[]", parts[-1]):
                return True
    return False


def removal(words, before, names, folder, windows):
    name = name_of(words[0])
    if name == "find":
        does = "-delete" in words or any(w in ("-exec", "-execdir", "-ok") and name_of(words[i + 1]) in REMOVERS for i, w in enumerate(words[:-1]))
        places = []
        for w in words[1:]:
            if w.startswith("-"):
                break
            places.append(w)
        if does and any(in_data(p, names, folder, True, windows) for p in places or ["."]):
            raise Blocked("it deletes files of data/, which has the user's own work")
        return
    options = [w.lower() for w in words[1:] if w.startswith("-")] + [w.lower() for w in words[1:] if re.fullmatch(r"/[a-z]", w, re.I)]
    places = [w for w in words[1:] if not w.startswith("-") and not re.fullmatch(r"/[a-z]", w, re.I)]
    deep = any(re.match(r"-r|--rec|/s$", o) or re.fullmatch(r"-[a-z]*r[a-z]*", o) and not windows for o in options) or name in ("rd", "rmdir")
    # `Get-ChildItem data | Remove-Item`, `ls data | xargs rm`: what is deleted is said before.
    places += [w for command in before for w in command[1:] if not w.startswith("-")]
    if any(in_data(p, names, folder, deep or bool(before), windows) for p in places):
        raise Blocked("it deletes something of data/, which has the user's own work")


def check(text, windows, folder, names=None, depth=0):
    if depth > 8:
        raise Blocked("there are too many commands inside others to check it")
    names = dict(names or {})
    lines, inner = cut(text, windows)
    for i in inner:
        check(i, windows, folder, names, depth + 1)
    for pipe in lines:
        for at, raw in enumerate(pipe):
            if windows and len(raw) >= 3 and re.fullmatch(r"\$\w+", raw[0]) and raw[1] == "=":  # `$x = 'data'`
                names[raw[0][1:]] = expand(raw[2], names, folder)
                raw = raw[2:]
            for w in raw:
                m = re.fullmatch(r"\$?([A-Za-z_]\w*)=(.*)", w, re.S)
                if not m:
                    break
                names[m[1]] = expand(m[2], names, folder)
            words = command_of(raw)
            if not words:
                continue
            name = name_of(words[0])
            if name == "git":
                git([w for w in words])
            elif name in REMOVERS or name == "find":
                removal(words, pipe[:at] if name != "find" else [], names, folder, windows)
            elif name in ("cd", "pushd", "set-location", "sl", "push-location", "chdir"):
                to = next((w for w in words[1:] if not w.startswith("-") and w.lower() != "/d"), "")
                to = expand(to, names, folder)
                if to and UNKNOWN not in to:
                    folder = to if re.match(r"[A-Za-z]:|[\\/]", to) else f"{folder}/{to}"
            elif name in SHELLS:
                for i, w in enumerate(words[1:], 1):
                    if name == "cmd" and w.lower() in ("/c", "/k") or name in ("pwsh", "powershell") and re.fullmatch(r"-c\w*", w, re.I) or re.fullmatch(r"-[a-z]*c", w):
                        said = words[i + 1:] if name in ("cmd", "pwsh", "powershell") else words[i + 1:i + 2]
                        check(" ".join(said), name in ("cmd", "pwsh", "powershell"), folder, names, depth + 1)
                        break
            elif name in ("eval", "iex", "invoke-expression"):
                check(" ".join(words[1:]), windows, folder, names, depth + 1)


def main():
    try:
        call = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
        tool = call.get("tool_name", "")
        if tool not in ("Bash", "PowerShell"):
            return 0
        check(call["tool_input"]["command"], tool == "PowerShell", str(call.get("cwd") or ROOT))
    except Blocked as e:
        print(f"Blocked by .claude/hooks/pre_tool_guard.py: {e}. Do not look for another way to do it: if it is needed, ask the user to run it.", file=sys.stderr)
        return 2
    except Exception as e:  # any other exit code would let the command run
        print(f"Blocked: .claude/hooks/pre_tool_guard.py could not read this command ({type(e).__name__}: {e}).", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
