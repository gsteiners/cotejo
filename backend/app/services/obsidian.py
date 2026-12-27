"""A note for each work in the user's Obsidian: the highlights they chose, to be tied to drawings and to other notes.

The vault is the user's. We only write in the folder they gave (`obsidian_dir`), when they ask for it, one `.md` for each work, and in it
only what is between our two marks (`BEGIN`, `END`). What is before and after is theirs, and so are the properties at the top, which are
written once, when the note is made.

  find    the note of a work, by its key in the first mark: the user may give the file another name, or put it in a folder inside that one
  look    what there is to choose from: what the note has, and what goes in it when nobody says otherwise (`usual`)
  write   makes the note, or writes again what is between the marks

The first mark has the digest of what was written under it. If the digest is another, somebody changed something there, and nothing is
written until the user has seen what would be lost (`lost`) and says so. It does not see spaces and empty lines, which a formatter may
change. So the note says all there is to know of itself, and nothing breaks if our database is changed for another; only the usual
highlights that the user did not want are kept here (`obsidian_left_out`), so that they do not come back each time.

Each passage ends with `^KEY`, its key in Zotero, for `[[note#^KEY]]`. Its links are those of the cards (`frontend/src/reader/links.ts`).

A crop has its picture, `KEY.jpg`, in a folder of its own beside the notes (`_crops`). The file says in a comment of the JPEG which rectangle
it is of and the digest of the rest. So one that did not change is not drawn again, and one the user drew over, or took out of the folder of
the notes, is never written again. We delete none: the user may have it in a drawing or in another note, and is told which are left (`left`).
"""

import hashlib
import json
import os
import re
import secrets
import sqlite3
from pathlib import Path
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Sequence, Set, Tuple
from urllib.parse import quote, urlencode

from app import language
from app.language import say
from app.services import abnt, excerpts, held, highlights, markdown, pdf, reading_notes, reviewing
from app.services.codebook import is_code, path_of

SETTING = "obsidian_dir"
BEGIN = re.compile(r"^[ \t]*<!-- cotejo ([A-Z0-9]{8}) ([0-9a-f]{12})(?: ([+-])nota)?\b.*?-->", re.M)
END = re.compile(r"^[ \t]*<!-- /cotejo\b.*?-->", re.M)
ADDRESS = re.compile(r"^\^([A-Z0-9]{8})[ \t]*$", re.M)
PICTURE = re.compile(r"!\[\[([A-Z0-9]{8}\.jpg)\]\]")
SIGNED = re.compile(rb"\xff\xfe\x00.cotejo ([0-9a-f]{12}) ([0-9a-f]{12})", re.S)  # the comment of a JPEG, with its length
PICTURE_WIDTH = 1200  # pixels, at most
LONGEST_NAME = 100
DEEPEST = 2  # levels of the outline that are headings of the note


class ObsidianError(ValueError):
    """The note cannot be written; the message is for the user."""


class Block(NamedTuple):
    """What is ours in a note: from `start` to `end`, with the marks, and the text `inside` them."""

    start: int
    end: int
    inside: str
    digest: str  # when it was written
    note: str  # whether it has a copy of the reading note: `+`, `-` when the user did not want it, or empty when there was none


class Pictures(NamedTuple):
    """Of the crops that go in a note."""

    shown: Set[str]  # the keys of those that have one
    new: Dict[Path, Tuple[bytes, Optional[bytes]]]  # what is to be written, and what is there now
    kept: List[Path]  # of the user, who changed them, and maybe not as the crop is now
    missing: int  # that could not be drawn


class Found(NamedTuple):
    file: Path
    text: str
    block: Block


# --------------------------------------------------------------------------- the folder


def vault_of(folder: Path) -> Optional[Path]:
    return next((f for f in (folder, *folder.parents) if (f / ".obsidian").is_dir()), None)


def check(raw: str) -> str:
    """The folder as it is to be kept. Windows copies a path with quotation marks."""
    path = raw.strip().strip('"').strip()
    if not path:
        return ""
    folder = Path(path)
    if not folder.is_absolute() or not folder.is_dir():
        raise ObsidianError("Não encontrei a pasta das notas do Obsidian. Copie o endereço dela no Explorador de Arquivos.")
    if not vault_of(folder):
        raise ObsidianError("Esta pasta não está em um cofre do Obsidian. Escolha uma que esteja dentro do cofre.")
    return str(folder)


def chosen(conn: sqlite3.Connection) -> str:
    """The folder of the notes; empty when the user has not chosen one. A copy of the program started to try things has its own."""
    if (other := os.environ.get("COTEJO_OBSIDIAN_DIR")) is not None:
        return other
    row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (SETTING,)).fetchone()
    return row[0] if row else ""


def _folder(conn: sqlite3.Connection) -> Tuple[Path, Path]:
    """That folder and its vault."""
    path = chosen(conn)
    if not path:
        raise ObsidianError("Escolha nas Configurações a pasta das notas do Obsidian.")
    folder = Path(check(path))
    vault = vault_of(folder)
    assert vault
    return folder, vault


# --------------------------------------------------------------------------- the note of a work


def _read(file: Path) -> str:
    """The text to the letter: the ends of the lines are the user's too."""
    try:
        return file.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise ObsidianError(f"Não consegui ler a nota “{file.stem}”.") from e


def _digest(text: str) -> str:
    return hashlib.sha256(" ".join(text.split()).encode()).hexdigest()[:12]


def _block(text: str, key: str, name: str) -> Block:
    begins = list(BEGIN.finditer(text))
    ours = [m for m in begins if m[1] == key]
    begin = ours[0]
    end = END.search(text, begin.end())
    following = next((m.start() for m in begins if m.start() > begin.start()), len(text))
    if len(ours) > 1 or not end or end.start() > following:
        raise ObsidianError(f"As marcas do Cotejo na nota “{name}” estão incompletas ou repetidas. Desfaça a mudança no Obsidian, ou apague as que restam para eu criar outra nota.")
    return Block(begin.start(), end.end(), text[begin.end():end.start()], begin[2], begin[3] or "")


def find(folder: Path, key: str) -> Tuple[Optional[Found], List[str]]:
    """The note of a work, and the names of others that say they are too, as a copy or what a synchronisation leaves when two sides changed."""
    files = []
    for file in (Path(at) / name for at, _, names in _walk(folder) for name in names if name.lower().endswith(".md")):
        try:
            text = _read(file)
        except ObsidianError:
            continue  # it is not one of ours, or cannot be told
        if any(m[1] == key for m in BEGIN.finditer(text)):
            files.append((file, text))
    if not files:
        return None, []
    files.sort(key=lambda f: ("sync-conflict" in f[0].name, len(f[0].name), str(f[0])))
    (file, text), *others = files
    return Found(file, text, _block(text, key, file.stem)), [f.stem for f, _ in others]


def _shown(file: Path, vault: Path) -> Dict[str, str]:
    return {"name": file.stem, "place": str(file.relative_to(vault).parent), "url": f"obsidian://open?path={quote(str(file), safe='')}"}


def _work(conn: sqlite3.Connection, work_id: int) -> sqlite3.Row:
    work = conn.execute("SELECT * FROM works WHERE id = ?", (work_id,)).fetchone()
    if not work:
        raise ObsidianError("Obra não encontrada.")
    if not work["zotero_key"]:
        raise ObsidianError("A nota reúne os destaques do Zotero, e esta obra não veio de lá.")
    return work


def _marks(conn: sqlite3.Connection, work_id: int) -> List[Dict[str, Any]]:
    """The highlights of a work that say something, in the order of the reading, with the page to cite. The comment has its lines."""
    items = {int(i["id"][1:]): i for i in excerpts.of_highlights(conn, f"({excerpts.SAYS} OR h.kind = '{highlights.CROP}') AND d.work_id = :w", {"w": work_id})}
    return [
        {
            **m, "text": items[m["id"]]["text"], "comment": (m["comment"] or "").strip(), "page": excerpts.page_label(items[m["id"]]), "codes": [path_of(t) for t in m["tags"] if is_code(t)],
            "essential": any(map(reviewing.is_essential, m["tags"])),
        }
        for m in highlights.of_work(conn, work_id) if m["id"] in items
    ]


def _usual(mark: Dict[str, Any]) -> bool:
    """
    What goes in the note when nobody says otherwise. An old highlight still to go over has none of these. One inside the PDF gets another
    key when Zotero imports it, and the links to its passage would break.
    """
    return not mark["embedded"] and bool(mark["essential"] or mark["codes"] or mark["comment"])


def _there(conn: sqlite3.Connection, found: Optional[Found], marks: Iterable[Dict[str, Any]]) -> Tuple[Set[str], int]:
    """The keys of the highlights the note has, and how many of its passages are of none. One that was joined to another is that other."""
    keys, by_id = {m["zotero_key"] for m in marks}, {m["id"]: m["zotero_key"] for m in marks}
    there, gone = set(), 0
    for key in ADDRESS.findall(found.block.inside.replace("\r", "")) if found else ():
        now = key if key in keys else by_id.get((highlights.find(conn, key, "") or {}).get("highlight"))
        if now:
            there.add(now)
        else:
            gone += 1
    return there, gone


def look(conn: sqlite3.Connection, work_id: int) -> Dict[str, Any]:
    work = _work(conn, work_id)
    folder, vault = _folder(conn)
    found, others = find(folder, work["zotero_key"])
    marks = _marks(conn, work_id)
    there, gone = _there(conn, found, marks)
    out = {r[0] for r in conn.execute("SELECT zotero_key FROM obsidian_left_out")}
    written = bool(reading_notes._of_item(conn, work["zotero_key"]))
    return {
        "note": _shown(found.file, vault) if found else None,
        "folder": str(folder.relative_to(vault)) if folder != vault else vault.name,
        "others": others,
        "gone": gone,
        "reading_note": written,
        "with_note": written and (not found or found.block.note != "-"),
        "marks": [
            {
                **{k: m[k] for k in ("id", "zotero_key", "color", "comment", "codes", "page", "essential", "review", "area")}, "text": excerpts._short(m["text"], 300), "embedded": bool(m["embedded"]),
                "there": m["zotero_key"] in there, "usual": _usual(m), "chosen": m["zotero_key"] in there or _usual(m) and m["zotero_key"] not in out,
            }
            for m in marks
        ],
    }


# --------------------------------------------------------------------------- the pictures of the crops


def _hash(data: bytes) -> bytes:
    return hashlib.sha256(data).hexdigest()[:12].encode()


def _sign(picture: bytes, area: bytes) -> bytes:
    said = b"cotejo " + area + b" " + _hash(picture)
    at = 4 + int.from_bytes(picture[4:6], "big") if picture[2:4] == b"\xff\xe0" else 2  # the header of a JPEG comes first
    return picture[:at] + b"\xff\xfe" + (len(said) + 2).to_bytes(2, "big") + said + picture[at:]


def _crops(conn: sqlite3.Connection, marks: Sequence[Dict[str, Any]], folder: Path, vault: Path) -> Pictures:
    """The pictures the note needs; those that are not there yet, or are of another rectangle, are drawn, and nothing is written."""
    crops = {f"{m['zotero_key']}.jpg".lower(): m for m in marks if m["area"]}
    pictures = Pictures(set(), {}, [], 0)
    if not crops:
        return pictures
    # `![[KEY.jpg]]` finds it anywhere in the vault: a second one with that name would be in doubt.
    there: Dict[str, Path] = {}
    for at, _, names in _walk(vault):
        for name in names:
            if name.lower() in crops and (name.lower() not in there or Path(at).is_relative_to(folder)):
                there[name.lower()] = Path(at) / name
    missing = 0
    for name, m in crops.items():
        area, file, before = _hash(json.dumps([m["page_num"], m["area"], PICTURE_WIDTH]).encode()), there.get(name), None
        if file:
            try:
                before = file.read_bytes()
            except OSError as e:
                raise ObsidianError(f"Não consegui ler a imagem “{file.name}”.") from e
            pictures.shown.add(m["zotero_key"])
            signed = SIGNED.search(before[:200])
            if signed and signed[1] == area:
                continue
            ours = signed and _hash(before[:signed.start()] + before[signed.end():]) == signed[2]
            if not ours or not file.is_relative_to(folder):
                pictures.kept.append(file)
                continue
        try:
            drawn = pdf.picture_of(*highlights.picture_of(conn, m["id"]), PICTURE_WIDTH, as_jpeg=True)
        except (ValueError, RuntimeError, OSError):  # the PDF is not there, or cannot be read
            missing += 1
            continue
        pictures.shown.add(m["zotero_key"])
        pictures.new[file or folder / language.of("recortes", "crops") / f"{m['zotero_key']}.jpg"] = (_sign(drawn, area), before)
    return pictures._replace(missing=missing)


# --------------------------------------------------------------------------- what is written


def _runs(runs: Sequence[abnt.Run]) -> str:
    signs = {"b": "**", "i": "*"}
    return "".join(markdown.around(markdown.plain(text), signs.get(style, "")) for text, style in runs)


def _chapters(conn: sqlite3.Connection, marks: Sequence[Dict[str, Any]]) -> Dict[int, List[str]]:
    """The headings of the outline each highlight is under, from the outside in. A file with no outline has none."""
    under: Dict[int, List[str]] = {}
    for document_id in dict.fromkeys(m["document_id"] for m in marks):
        doc = conn.execute("SELECT * FROM documents WHERE id = ?", (document_id,)).fetchone()
        outline = [(level, " ".join(title.split()), (page, *rest[:1])) for level, title, page, *rest in json.loads(doc["outline_json"] or "[]") if title.strip()]
        here = [m for m in marks if m["document_id"] == document_id]
        rows = conn.execute("SELECT * FROM highlights WHERE id IN (SELECT value FROM json_each(?))", (json.dumps([m["id"] for m in here]),)).fetchall()
        places = held.places(conn, doc, rows) if outline else {}
        at = (0, 0)
        for m in here:
            # Zotero gives each one, also a crop, the letter it is at. Going back in the text would open again a chapter that was closed.
            letter = re.match(r"\d+\|(\d+)\|", m["sort_index"] or "")
            at = max(at, places[m["zotero_key"]][0] if m["zotero_key"] in places else (m["page_num"], int(letter[1]) if letter else 0))
            path: List[Tuple[int, str]] = []
            for level, title, start in outline:
                if start <= at[:len(start)]:
                    path = [p for p in path if p[0] < level] + [(level, title)]
            under[m["id"]] = [title for _, title in path[:DEEPEST]]
    return under


def _passage(mark: Dict[str, Any], record: abnt.Record, files: Dict[int, sqlite3.Row], origin: str, picture: bool) -> str:
    said = abnt.citation(record, mark["page"])
    file = files[mark["document_id"]]
    page = mark["page_num"] if file["format"] == "pdf" else 0
    ours = urlencode({"destaque": mark["zotero_key"], "arquivo": file["zotero_key"], **({"p": page} if page else {})})
    theirs = urlencode({**({"page": page} if page else {}), "annotation": mark["zotero_key"]})
    text = excerpts.quotation(mark["text"], said) if mark["text"] else f"{say('Recorte da página')} {said}" if mark["area"] else said
    parts = [*([f"![[{mark['zotero_key']}.jpg]]"] if picture else []), markdown.escape(text)]
    if mark["comment"]:
        parts.append(f"**{say('Comentário: ').strip()}** {markdown.escape(mark['comment'])}")
    if mark["codes"]:
        parts.append(f"**{say('Códigos: ').strip()}** {markdown.escape('; '.join(mark['codes']))}")
    parts.append(" · ".join((
        markdown.link(say("Abrir no Cotejo"), f"{origin}/#/leitor?{ours}"), markdown.link(say("Abrir no Zotero"), f"zotero://open-pdf/library/items/{file['zotero_key']}?{theirs}"),
    )))
    # The address of a quotation goes in a line of its own, with an empty one on each side.
    return f"{markdown.quoted(f'{chr(10)}{chr(10)}'.join(parts))}\n\n^{mark['zotero_key']}"


def _inside(conn: sqlite3.Connection, work: sqlite3.Row, marks: Sequence[Dict[str, Any]], reading_note: str, record: abnt.Record, origin: str, shown: Set[str]) -> str:
    """What goes between the marks."""
    parts = [_runs(abnt.reference(record)), markdown.link(say("Mostrar no Zotero"), f"zotero://select/library/items/{work['zotero_key']}")]
    if reading_note:
        parts += [f"## {say('Nota de leitura')}", markdown.from_html(reading_note, 2)]
    if marks:
        parts.append(f"## {say('Destaques')}")
        files = {r["id"]: r for r in conn.execute("SELECT id, zotero_key, format FROM documents WHERE work_id = ?", (work["id"],))}
        chapters = _chapters(conn, marks)
        last: List[str] = []
        for m in marks:
            path = chapters[m["id"]]
            same = next((n for n, (a, b) in enumerate(zip(path, last)) if a != b), min(len(path), len(last)))
            parts += [f"{'#' * (n + 3)} {markdown.plain(title)}" for n, title in enumerate(path) if n >= same]
            last = path
            parts.append(_passage(m, record, files, origin, m["zotero_key"] in shown))
    return "\n\n".join(parts)


def _marked(key: str, inside: str, note: str) -> str:
    begin = f"<!-- cotejo {key} {_digest(inside)}{f' {note}nota' if note else ''}: {say('o Cotejo escreve de novo tudo daqui até a outra marca. Escreva antes ou depois delas.')} -->"
    return f"{begin}\n\n{inside}\n\n<!-- /cotejo: {say('daqui para baixo, o texto é seu.')} -->"


def _properties(conn: sqlite3.Connection, work: sqlite3.Row) -> str:
    said = lambda value: json.dumps(value, ensure_ascii=False)  # noqa: E731  what is JSON is YAML too
    authors = [r[0] for r in conn.execute("SELECT author_name FROM work_authors WHERE work_id = ? ORDER BY author_order, id", (work["id"],))]
    collections = [r[0] for r in conn.execute("SELECT DISTINCT c.name FROM collection_works cw JOIN collections c ON c.key = cw.collection_key WHERE cw.work_id = ? ORDER BY c.name COLLATE NOCASE", (work["id"],))]
    lines = [f"{language.of('título', 'title')}: {said(work['title'])}"]
    for name, values in ((language.of("autores", "authors"), authors), (language.of("coleções", "collections"), collections)):
        if values:
            lines += [f"{name}:", *(f"  - {said(v)}" for v in values)]
    if work["year"]:
        lines.append(f"{language.of('ano', 'year')}: {work['year']}")
    lines.append(f"zotero: {said(work['zotero_key'])}")
    return "\n".join(["---", *lines, "---"])


def _name(record: abnt.Record, vault: Path) -> str:
    """
    As `HALE 1990 O palco`. No other note of the vault may have the name, as `[[name]]` finds a note wherever it is: a link the user made
    to one of theirs could begin to open ours.
    """
    who = [p.surname.upper() for p in abnt.main_people(record)]
    authors = who[0] + " et al." if len(who) > 2 else language.of(" e ", " and ").join(who)
    name = " ".join(filter(None, (authors, str(record.year or ""), abnt._split_title(record.title)[0])))
    name = " ".join(re.sub(r'[\\/:*?"<>|#^\[\]\x00-\x1f]', " ", name).split())
    if len(name) > LONGEST_NAME:
        name = name[:LONGEST_NAME].rsplit(" ", 1)[0]
    name = name.strip(" .") or language.of("Obra sem título", "Untitled work")
    taken = {Path(f).stem.lower() for _, folders, files in _walk(vault) for f in files}
    more = language.of("destaques", "highlights")
    return next(n for n in (name, f"{name} ({more})", *(f"{name} ({more} {i})" for i in range(2, 10000))) if n.lower() not in taken)


def _walk(vault: Path) -> Iterable[Tuple[str, List[str], List[str]]]:
    """Without the folders Obsidian does not show, as that of its trash."""
    for at, folders, files in os.walk(vault):
        folders[:] = [f for f in folders if not f.startswith(".")]
        yield at, folders, files


def _put(file: Path, data: bytes, before: Optional[bytes]) -> None:
    """Writes the whole file at once: beside it, and then in its place. `before` is how it was read, None when it is new."""
    beside = file.with_name(f".cotejo-{secrets.token_hex(6)}.tmp")
    try:
        with open(beside, "xb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if before is None:
            if file.exists():
                raise FileExistsError(file)
            os.rename(beside, file)
        elif file.read_bytes() != before:
            raise ObsidianError(f"“{file.name}” mudou no cofre neste instante. Tente de novo.")
        else:
            os.replace(beside, file)
    except OSError as e:
        raise ObsidianError(f"Não consegui gravar “{file.name}”. Veja se a pasta existe e se outro programa não está usando o arquivo.") from e
    finally:
        try:
            beside.unlink(missing_ok=True)
        except OSError:
            pass


def _put_pictures(pictures: Pictures) -> None:
    for file, (data, before) in pictures.new.items():
        try:
            file.parent.mkdir(exist_ok=True)
        except OSError as e:
            raise ObsidianError(f"Não consegui gravar “{file.name}”. Veja se a pasta existe e se outro programa não está usando o arquivo.") from e
        _put(file, data, before)


def _lost(before: str, now: str) -> List[str]:
    """The lines that will not be there any more."""
    kept = {" ".join(line.split()) for line in now.splitlines()}
    return [line.strip() for line in before.splitlines() if line.strip(" >\t\r") and " ".join(line.split()) not in kept]


def write(conn: sqlite3.Connection, work_id: int, keys: Sequence[str], reading_note: Optional[str], origin: str, over: str = "") -> Dict[str, Any]:
    """
    Makes the note of a work or brings it up to date. `reading_note` is its HTML, None when the user does not want the copy. What was
    changed between the marks is only written over if `over` is the digest of what the user was shown.
    """
    work = _work(conn, work_id)
    folder, vault = _folder(conn)
    marks = _marks(conn, work_id)
    wanted = set(keys)
    if wanted - {m["zotero_key"] for m in marks}:
        raise ObsidianError("Os destaques desta obra mudaram enquanto você escolhia. Abra esta janela de novo.")
    picked = [m for m in marks if m["zotero_key"] in wanted]
    record = abnt.records(conn, [work_id])[work_id]
    pictures = _crops(conn, picked, folder, vault)
    inside = _inside(conn, work, picked, reading_note or "", record, origin, pictures.shown)
    has_note = "+" if reading_note else "-" if reading_note is None and reading_notes._of_item(conn, work["zotero_key"]) else ""
    block = _marked(work["zotero_key"], inside, has_note)
    found, _ = find(folder, work["zotero_key"])
    wrote, left = True, []
    if not found:
        file = folder / f"{_name(record, vault)}.md"
        _put_pictures(pictures)
        _put(file, f"{_properties(conn, work)}\n\n{block}\n".encode("utf-8"), None)
    else:
        file, old = found.file, found.block
        now = _digest(old.inside)
        if now != old.digest and over != now and (lost := _lost(old.inside, inside)):
            return {"note": _shown(file, vault), "wrote": False, "ask": {"seen": now, "lost": lost}, "left": [], "kept": [], "missing": 0}
        _put_pictures(pictures)  # first, so that the note never points to what is not there
        wrote = (now, old.digest, old.note) != (_digest(inside), _digest(inside), has_note)
        if wrote:
            ours = block.replace("\n", "\r\n") if "\r\n" in found.text else block
            _put(file, (found.text[:old.start] + ours + found.text[old.end:]).encode("utf-8"), found.text.encode("utf-8"))
            if gone := {name.lower() for name in PICTURE.findall(old.inside)} - {name.lower() for name in PICTURE.findall(inside)}:
                left = [Path(at) / name for at, _, names in _walk(vault) for name in names if name.lower() in gone]
    conn.executemany("DELETE FROM obsidian_left_out WHERE zotero_key = ?", [(m["zotero_key"],) for m in picked])
    conn.executemany("INSERT OR IGNORE INTO obsidian_left_out VALUES (?)", [(m["zotero_key"],) for m in marks if _usual(m) and m["zotero_key"] not in wanted])
    return {
        "note": _shown(file, vault), "wrote": wrote or bool(pictures.new), "ask": None,
        "left": [_shown(f, vault) for f in left], "kept": [_shown(f, vault) for f in pictures.kept], "missing": pictures.missing,
    }
