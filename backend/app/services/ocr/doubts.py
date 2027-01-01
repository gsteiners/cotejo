"""Checking a copy whose text was done again: the doubts, the highlights with the text they would have, and any word of any page.

What the user says goes to `ocr_fixes` at once, and nothing else changes: `fixes.py` puts it over the words of the page each time these are asked for. The copy
only gets it when somebody needs the copy (`up_to_date`), as writing a file of hundreds of megabytes takes seconds: then the pages that changed are written
again, compared with the original as the first time, and only then does the new file take the place of the other.

It goes on after the copy is in Zotero: what is said then waits in the copy of here until the user puts that one there too (`exchange.py`).

A copy may have only some pages done again (`done_json`): the others are shown with the text that they have, and there nothing can be said.

Nobody has to check it all. The doubts come in four groups, the ones that matter most first: in a highlight, in a note or a sentence that cites (`gain.py`) or
over the number of a note that nothing calls, those in which the others read something else, and the rest.
"""

import json
import re
import sqlite3
import unicodedata
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from app.db import db_session, json_loads
from app.services import documents, highlights, pdf, under
from app.services.ocr import fixes, layer, originals, queue, vote
from app.services.ocr.fixes import Box, Fix
from app.services.pages import hyphened, load_pages, with_hyphens

Row = Dict[str, Any]
OUTDATED = "O arquivo do Zotero mudou depois desta cópia: refaça-a."
NO_ORIGINAL = queue.NO_ORIGINAL
NOT_REDONE = "O texto desta página não foi refeito."
_texts: Dict[int, Tuple[Any, Dict[str, str]]] = {}  # by document, what is under its highlights in the copy, and of which copy that is


# --------------------------------------------------------------------------- what there is to check


def _job(conn: sqlite3.Connection, work_id: int) -> Tuple[sqlite3.Row, Path, sqlite3.Row]:
    job, folder = queue.ready(conn, work_id)
    doc = conn.execute("SELECT * FROM documents WHERE id = ?", (job["document_id"],)).fetchone()
    if doc["sha256"] and doc["sha256"] != job["sha256"]:
        if not _is_in_place(conn, doc["id"]):
            raise ValueError(OUTDATED)
        if not originals.kept(conn, doc["zotero_key"], job["sha256"]):
            raise ValueError(NO_ORIGINAL)
    return job, folder, doc


def _is_in_place(conn: sqlite3.Connection, document_id: int) -> bool:
    return bool(conn.execute(f"SELECT {queue.IN_PLACE} {queue.JOBS} WHERE d.id = ?", (document_id,)).fetchone()[0])


def _late(job: sqlite3.Row, folder: Path, fixed: Dict[int, List[Fix]]) -> List[int]:
    """The pages of the copy that do not have yet what the user said. What was said of one that is not done again any more, as the file changed, waits for it to be."""
    return sorted(set(fixes.behind(folder, fixed)) & set(json_loads(job["done_json"], [])))


def _behind(conn: sqlite3.Connection, job: sqlite3.Row, folder: Path, doc: sqlite3.Row, fixed: Dict[int, List[Fix]]) -> Row:
    """In how many pages what the user said is not yet in the copy (`behind`), nor in the one that is in Zotero (`unsent`)."""
    return {"behind": len(_late(job, folder, fixed)), "unsent": len(queue.unsent(conn, doc["zotero_key"], job, fixed)) if _is_in_place(conn, doc["id"]) else 0}


def _marks(conn: sqlite3.Connection, document_id: int) -> List[Row]:
    return [dict(m) for m in conn.execute("SELECT * FROM highlights WHERE document_id = ? AND kind IN ('highlight', 'underline') AND page_num > 0 ORDER BY page_num, sort_index, id", (document_id,))]


def _marked(conn: sqlite3.Connection, document_id: int, marks: Sequence[Row]) -> Tuple[Dict[int, List[List[float]]], Dict[str, List[Tuple[int, List[List[float]]]]]]:
    """Where the highlights are: all of them by page, and those of each by its key."""
    pages = {p.num: p for p in load_pages(conn, document_id)}
    by_page: Dict[int, List[List[float]]] = {}
    by_key: Dict[str, List[Tuple[int, List[List[float]]]]] = {}
    for m in marks:
        for num in (m["page_num"], m["page_num"] + 1):
            if num in pages and (boxes := highlights.boxes_on(m, pages[num])):
                by_page.setdefault(num, []).extend(boxes)
                by_key.setdefault(m["zotero_key"], []).append((num, boxes))
    return by_page, by_key


def _touch(a: Box, b: Box) -> bool:
    """Whether a word is, by its middle, in the lines of a highlight."""
    return b[1] - 1 <= (a[1] + a[3]) / 2 <= b[3] + 1 and min(a[2], b[2]) - max(a[0], b[0]) > min(2, (a[2] - a[0]) / 2)


def _report(folder: Path) -> Dict[str, Row]:
    """What was done in each page when the copy was made: see `layer.make`."""
    return json.loads((folder / "relatorio.json").read_text("utf-8"))


CALLED_RE = re.compile(r"(?s)(.*?[^\W\d_])(\W*?)\s*(\d{1,3})\W*")
SIGNS_RE = re.compile(r"[.,;:?!)\]»”’\"']*")


def _called(doubt: Row) -> Optional[Tuple[str, int]]:
    """The word and the number of the note called after it, when another reader saw a number where we have none: `hidra.4` for `hidra.'`, in which the little 4 was
    taken for a sign. The signs of the word are then those that the other saw before the number, if it read the same word."""
    ours = re.match(r"(?s)(.*[^\W\d_ºª])", doubt["text"])
    if not ours or re.search(r"\d", doubt["text"]):
        return None
    for theirs in (doubt["model"], doubt["windows"]):
        m = CALLED_RE.fullmatch(theirs)
        if not m or not int(m[3]):
            continue
        read, here = vote.letters(m[1]), vote.letters(ours[1])
        if read == here and SIGNS_RE.fullmatch(m[2]):
            return ours[1] + m[2].replace('"', "”").replace("'", "’"), int(m[3])
        if SequenceMatcher(None, read, here, autojunk=False).ratio() >= 0.7:
            return doubt["text"], int(m[3])
    return None


def _fix_of(doubt: Row, some: Sequence[Fix], lost: Sequence[int]) -> Optional[int]:
    """The last thing that the user said of the words of a doubt."""
    return next((f.id for f in reversed(some) if f.id not in lost and all(fixes.within(b, f.boxes) for b in doubt["boxes"])), None)


def _shown(fix: Fix, lost: Sequence[int] = ()) -> Row:
    return {"id": fix.id, "page_num": fix.page, "boxes": fix.boxes, "was": fix.was, "text": fix.text, "note": fix.note, "kept": fix.kept, "lost": fix.id in lost}


def _lost(folder: Path, sha256: str, fixed: Mapping[int, Sequence[Fix]]) -> List[int]:
    return [i for num, some in fixed.items() for i in (fixes.over(fixes.rows_of(folder, num), some, sha256) if fixes.has_rows(folder, num) else [f.id for f in some])]


def overview(conn: sqlite3.Connection, work_id: int) -> Row:
    """All that the screen needs but the highlights and the pages."""
    job, folder, doc = _job(conn, work_id)
    result, fixed = json_loads(job["result_json"], {}), fixes.of_document(conn, doc["id"])
    lost = _lost(folder, job["sha256"], fixed)
    marks = _marks(conn, doc["id"])
    marked, _ = _marked(conn, doc["id"], marks)
    missing = ((result.get("cites") or {}).get("after") or {}).get("missing", [])
    doubts = []
    for key, page in _report(folder).items():
        num = int(key)
        for n, d in enumerate(page["doubts"]):
            in_mark = any(_touch(a, b) for a in d["boxes"] for b in marked.get(num, ()))
            note = _called(d)
            uncalled = note and any(m["number"] == note[1] and m["first"] <= num <= m["last"] + 1 for m in missing)
            group = "mark" if in_mark else "cited" if d.get("cited") or uncalled else "against" if d["alone"] and (d["options"] or result.get("model")) else "other"
            doubts.append({
                "id": f"{num}-{n}", "page_num": num, "boxes": d["boxes"], "text": d["text"], "note": note, "options": [o for o in d["options"] if not note or str(note[1]) not in o], "model": d["model"], "windows": d["windows"],
                "group": group, "fix": _fix_of(d, fixed.get(num, ()), lost),
            })
    return {
        "title": conn.execute("SELECT title FROM works WHERE id = ?", (work_id,)).fetchone()[0], "document_id": doc["id"], "result": result,
        "pages": [[r["page_num"], r["printed_page"], r["width"], r["height"]] for r in conn.execute("SELECT page_num, printed_page, width, height FROM pages WHERE document_id = ? ORDER BY page_num", (doc["id"],))],
        "doubts": doubts, "fixes": [_shown(f, lost) for some in fixed.values() for f in some], "marks": len(marks), "in_place": _is_in_place(conn, doc["id"]),
        "redone": json_loads(job["done_json"], []),
        **_behind(conn, job, folder, doc, fixed),
    }


def page(conn: sqlite3.Connection, work_id: int, num: int) -> Row:
    """The words of a page as they are now, line by line, with what the user said of them."""
    job, folder, doc = _job(conn, work_id)
    if num not in json_loads(job["done_json"], []):  # it has the text of before
        found = next(iter(load_pages(conn, doc["id"], num, num)), None)
        if not found:
            raise ValueError("Esta página não existe neste arquivo.")
        words = [{"row": found.text.count("\n", 0, w.start), "box": [w.x0, w.y0, w.x1, w.y1], "text": found.text[w.start:w.end], "note": 0, "changed": False, "doubt": False, "fix": None} for w in found.words]
        lost = fixes.of_document(conn, doc["id"]).get(num, [])
        return {"page_num": num, "redone": False, "words": words, "fixes": [_shown(f, [f.id]) for f in lost]}
    some = fixes.of_document(conn, doc["id"]).get(num, [])
    rows = fixes.rows_of(folder, num)
    lost = fixes.over(rows, some, job["sha256"])
    doubtful = [b for d in _report(folder)[str(num)]["doubts"] for b in d["boxes"]]
    return {
        "page_num": num, "redone": True,
        "words": [
            {
                "row": n, "box": w.box, "text": w.text + w.after, "note": w.note, "changed": w.changed, "doubt": fixes.within(w.box, doubtful),
                "fix": next((f.id for f in reversed(some) if f.id not in lost and fixes.within(w.box, [_around(f.boxes)] if " " in w.text else f.boxes)), None),
            }
            for n, r in enumerate(rows) for w in r.words
        ],
        "fixes": [_shown(f, lost) for f in some],
    }


def _around(boxes: Sequence[Box]) -> List[float]:
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


# --------------------------------------------------------------------------- the highlights


def _text_under(copy: Path, marks: Sequence[Row]) -> Dict[str, str]:
    """What a file has under each highlight, by its key."""
    nums = sorted({n for m in marks for n in ((m["page_num"], m["page_num"] + 1) if "nextPageRects" in m["position_json"] else (m["page_num"],))})
    read = pdf.read_pages(copy, nums)
    pairs = hyphened(p.text for p in read.values())  # of these pages only, as a whole book takes long to open
    pages, texts = {n: with_hyphens(p, pairs) for n, p in read.items()}, {}
    for m in marks:
        texts[m["zotero_key"]] = under.text_under(m, pages, pairs).text
    return texts


def marks_of(work_id: int) -> Row:
    """The highlights whose text would be another, with both; of the others, only how many there are."""
    copy = up_to_date(work_id)
    with db_session() as conn:
        _, _, doc = _job(conn, work_id)
        marks = _marks(conn, doc["id"])
        _, places = _marked(conn, doc["id"], marks)
    version = (copy.stat().st_mtime_ns, [(m["zotero_key"], m["text"], m["position_json"]) for m in marks])
    if _texts.get(doc["id"], (None,))[0] != version:
        with queue.lent() as apart:
            _texts[doc["id"]] = (version, apart(_text_under, copy, marks, seconds=queue.BUILD_SECONDS) if marks else {})
    now, changed = _texts[doc["id"]][1], []
    for m in marks:
        old, new = " ".join(m["text"].split()), now[m["zotero_key"]]
        if old == new:
            continue
        before, after = under.compared(old, new)
        changed.append({
            "id": m["id"], "page_num": m["page_num"], "color": m["color"], "embedded": bool(m["embedded"]), "was": before, "now": after,
            "places": [{"page_num": num, "box": _around(boxes)} for num, boxes in places.get(m["zotero_key"], ())],
        })
    return {"changed": changed, "same": len(marks) - len(changed)}


# --------------------------------------------------------------------------- what the user says


def say(conn: sqlite3.Connection, work_id: int, num: int, boxes: Sequence[Box], text: str, note: Optional[int] = None) -> Row:
    """What the words in a place are, or, with the text that is there, that they are right. Without `note`, the number of the note after them stays as it is. Saying something else of the same place takes its place."""
    job, folder, doc = _job(conn, work_id)
    if num not in json_loads(job["done_json"], []):
        raise ValueError(NOT_REDONE)
    some = fixes.of_document(conn, doc["id"]).get(num, [])
    rows = fixes.rows_of(folder, num)
    fixes.over(rows, some, job["sha256"])
    found = fixes.find(rows, boxes)
    if not found:
        raise ValueError("Estas palavras não estão mais assim na página. Abra-a de novo.")
    text = " ".join(unicodedata.normalize("NFC", text).split())
    if note is None:
        note = fixes.note_of(found) if text else 0
    if strange := sorted({c for c in text if layer.writable(c) != c}):
        raise ValueError(f"O texto da cópia não aceita estas letras: {' '.join(strange)}")
    places = [list(w.box) for _, w in found]
    whole = _around(places)
    before = [f for f in some if any(_overlap(a, b) for a in f.boxes for b in places)]
    at = f"{datetime.now():%Y-%m-%d %H:%M:%S}"
    if len(before) == 1 and all(abs(a - b) < 0.5 for a, b in zip(_around(before[0].boxes), whole)):
        fix_id = before[0].id
        conn.execute("UPDATE ocr_fixes SET text = ?, note = ?, sha256 = ?, at = ? WHERE id = ?", (text, note, job["sha256"], at, fix_id))
    else:
        fix_id = conn.execute(
            "INSERT INTO ocr_fixes (document_id, page_num, boxes_json, was, was_note, text, note, sha256, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (doc["id"], num, json.dumps(places), fixes.said(found), fixes.note_of(found), text, note, job["sha256"], at),
        ).lastrowid
    return _answer(conn, job, folder, doc, num, fix_id)


def _overlap(a: Box, b: Box) -> bool:
    return min(a[2], b[2]) - max(a[0], b[0]) > 0.2 and min(a[3], b[3]) - max(a[1], b[1]) > 0.2


def _answer(conn: sqlite3.Connection, job: sqlite3.Row, folder: Path, doc: sqlite3.Row, num: int, fix_id: Optional[int]) -> Row:
    fixed = fixes.of_document(conn, doc["id"])
    some = fixed.get(num, [])
    lost = _lost(folder, job["sha256"], {num: some})
    return {
        "page_num": num, "fix": fix_id, "fixes": [_shown(f, lost) for f in some], **_behind(conn, job, folder, doc, fixed),
        "doubts": {f"{num}-{n}": _fix_of(d, some, lost) for n, d in enumerate(_report(folder).get(str(num), {}).get("doubts", ()))},
    }


def take_back(conn: sqlite3.Connection, work_id: int, fix_id: int) -> Row:
    """Undoes what was said of a place, and what was said later over the same words, which had been read in what goes away."""
    job, folder, doc = _job(conn, work_id)
    fix = next((f for some in fixes.of_document(conn, doc["id"]).values() for f in some if f.id == fix_id), None)
    if not fix:
        raise ValueError("Esta correção não existe mais.")
    gone = [f.id for f in fixes.of_document(conn, doc["id"])[fix.page] if f.id == fix_id or f.id > fix_id and any(_overlap(a, b) for a in f.boxes for b in fix.boxes)]
    conn.executemany("DELETE FROM ocr_fixes WHERE id = ?", [(i,) for i in gone])
    return _answer(conn, job, folder, doc, fix.page, None)


# --------------------------------------------------------------------------- in the copy


def up_to_date(work_id: int) -> Path:
    """The copy, with all that the user said until now."""
    with fixes.writing:
        with db_session() as conn:
            job, folder = queue.ready(conn, work_id)
            copy, fixed = folder / "copia.pdf", fixes.of_document(conn, job["document_id"])
            if not (behind := _late(job, folder, fixed)):
                return copy
            _, _, doc = _job(conn, work_id)
            file, kept = documents.resolve_document(conn, doc), originals.kept(conn, doc["zotero_key"], job["sha256"])
        if not file and not kept:
            raise ValueError("O arquivo não está no caminho indicado.")
        new = folder / "nova.pdf"
        try:
            with queue.lent() as apart:
                original = originals.find(job["sha256"], file, kept, lambda f: apart(documents.sha256, f))
                if not original:
                    raise ValueError(NO_ORIGINAL if kept else OUTDATED)
                apart(layer.rewrite, original, copy, new, folder, {n: fixed.get(n, []) for n in behind}, job["sha256"], seconds=queue.BUILD_SECONDS)
                problem = apart(layer.differences, original, new, json.loads(job["done_json"]), set(behind), seconds=queue.BUILD_SECONDS)
            if problem:
                raise ValueError(f"A cópia não foi aceita: {problem}")
            try:
                new.replace(copy)
            except PermissionError as e:
                raise ValueError("A cópia está aberta em outro programa. Feche-a e tente de novo.") from e
        finally:
            new.unlink(missing_ok=True)
        fixes.note_written(folder, fixes.signs(fixed))
        return copy
