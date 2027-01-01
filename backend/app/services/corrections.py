"""The user's corrections of what was extracted, and how they outlive a new reading of the file.

`citation_events` holds only citations that count, so a rejected one leaves it. Every change is a row of
`citation_edits` with the whole citations before and after it, which is what undoing puts back.

When a file is read again, the citations the user reviewed stay as they are and the others are replaced.
Each citation knows its origins: the extracted ones it stands for, by page, note and text of the reference.
A new citation that matches an origin of something the user already dealt with is dropped, so what was
corrected does not come back wrong, and what was rejected does not come back at all.

When only the text of a scan was done again, the old and the new words may have nothing in common, and it is the
place in the page that tells (`carry.py`). Then the rows of `citation_edits` are rewritten too, with what they
say in the new text: undoing puts back a citation as it is in the text that is there.

A note may be corrected too, with all its citations (`correct_note`, by the rules of `note_edits.py`). It leaves unreviewed the citations that were so,
which are then replaced as the others, and so the note is corrected again before anything is matched. The rows such an edit keeps are always
those of the reading that is there.

What was undone may be done again (`redo`), until something else is corrected or the file is read again: see `redo.py`.
"""

import json
import re
import sqlite3
import unicodedata
from bisect import bisect_left
from datetime import datetime
from difflib import SequenceMatcher
from functools import lru_cache
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Sequence, Set, Tuple

from app.db import index_passages, insert_row
from app.services import note_edits, redo as again
from app.services.note_edits import Renoted
from app.services.pages import Flow, Page, Position, flow, load_pages, passage_text

if TYPE_CHECKING:
    from app.services import carry  # which imports this module

Row = Dict[str, Any]
MAX_PASSAGE = 6000  # characters
NOWHERE = {"start_page": 0, "start_pos": 0, "end_page": 0, "end_pos": 0}


class CorrectionError(ValueError):
    """The correction cannot be made; the message is for the user."""


# --------------------------------------------------------------------------- making and undoing changes


def get(conn: sqlite3.Connection, event_id: int) -> Row:
    row = conn.execute("SELECT * FROM citation_events WHERE id = ?", (event_id,)).fetchone()
    if not row:
        raise CorrectionError("Esta citação não existe mais. Recarregue a página.")
    return dict(row)


def _write(conn: sqlite3.Connection, row: Row) -> int:
    """Saves a whole citation, whether it is there or not. What it pointed to may have been deleted since."""
    row = dict(row)
    for column, table in (("cited_work_id", "works"), ("cited_thinker_id", "thinkers"), ("document_id", "documents"), ("note_id", "notes"), ("cited_source_id", "cited_sources"), ("via_source_id", "cited_sources")):
        if row.get(column) and not conn.execute(f"SELECT 1 FROM {table} WHERE id = ?", (row[column],)).fetchone():
            row[column] = None
    event_id = row.pop("id", None)
    if event_id and conn.execute("SELECT 1 FROM citation_events WHERE id = ?", (event_id,)).fetchone():
        conn.execute(f"UPDATE citation_events SET {', '.join(f'{k} = ?' for k in row)} WHERE id = ?", [*row.values(), event_id])
        return event_id
    return insert_row(conn, "citation_events", {**row, **({"id": event_id} if event_id else {})})


def _make(conn: sqlite3.Connection, work_id: int, action: str, before: Sequence[Row], after: Sequence[Row], batch: int = 0, notes: Optional[Row] = None) -> Tuple[int, List[Row]]:
    """Makes a change and records it: gives the number of the edit and the citations as they are now."""
    for event_id in {r["id"] for r in before} - {r.get("id") for r in after}:
        conn.execute("DELETE FROM citation_events WHERE id = ?", (event_id,))
    ids = [_write(conn, r) for r in after]
    after = [get(conn, i) for i in ids]
    index_passages(conn, [*ids, *(r["id"] for r in before)])
    again.forget(conn, work_id)
    edit_id = insert_row(conn, "citation_edits", {
        "work_id": work_id, "action": action, "batch": batch, "before_json": json.dumps(before, ensure_ascii=False), "after_json": json.dumps(after, ensure_ascii=False),
        "created_at": f"{datetime.now():%Y-%m-%d %H:%M:%S}", "notes_json": json.dumps(notes, ensure_ascii=False) if notes else "",
    })
    return edit_id, after


def _change(conn: sqlite3.Connection, work_id: int, action: str, before: Sequence[Row], after: Sequence[Row], notes: Optional[Row] = None) -> Row:
    """Makes a change in one work, and tells the screen of it. A row of `after` without an id is a new citation."""
    edit_id, after = _make(conn, work_id, action, before, after, notes=notes)
    ids = [r["id"] for r in after]
    renoted = [{"note_id": n["id"]} for n in notes["after"]] if notes else []  # some may have no citation
    return {
        "edit_id": edit_id, "changed": after, "removed": sorted({r["id"] for r in before} - set(ids)), "undoable": undoable(conn, work_id), "redoable": again.redoable(conn, work_id),
        "ai": _opinions_after(conn, work_id, [*before, *after, *renoted]),
    }


def _opinions_after(conn: sqlite3.Connection, work_id: int, touched: Sequence[Row]) -> Row:
    """What the language model says of the notes of some citations depends on what is read in them now."""
    from app.services import ai_review  # which imports this module

    ai_review.update_opinions(conn, work_id, sorted({r["note_id"] for r in touched if r.get("note_id")}))
    return ai_review.opinions_of(conn, work_id)


def undoable(conn: sqlite3.Connection, work_id: int) -> Optional[Row]:
    """The latest correction of a work still in force."""
    row = conn.execute(
        """SELECT id, action, created_at AS at, CASE WHEN batch THEN (SELECT COUNT(*) FROM citation_edits WHERE batch = e.batch AND undone = 0) ELSE 1 END AS works
           FROM citation_edits e WHERE work_id = ? AND undone = 0 ORDER BY id DESC LIMIT 1""",
        (work_id,),
    ).fetchone()
    return dict(row) if row else None


def _edit(row: sqlite3.Row) -> Row:
    return {**dict(row), "before": json.loads(row["before_json"]), "after": json.loads(row["after_json"]), "notes": json.loads(row["notes_json"] or "null")}


def edits_of(conn: sqlite3.Connection, work_id: int) -> List[Row]:
    return [_edit(r) for r in conn.execute("SELECT * FROM citation_edits WHERE work_id = ? AND undone = 0 ORDER BY id", (work_id,))]


def undo(conn: sqlite3.Connection, edit_id: int, for_good: bool = False) -> Row:
    """
    Puts back what a correction changed, unless a later one has changed the same citation again. One made in several works
    is undone in all of them; what it gives back is of the work of this edit. What is undone `for_good` cannot be done again.
    """
    found = conn.execute("SELECT work_id, undone, batch FROM citation_edits WHERE id = ?", (edit_id,)).fetchone()
    if not found or found["undone"]:
        raise CorrectionError("Esta correção já foi desfeita.")
    if found["batch"]:
        for other in conn.execute("SELECT id, work_id FROM citation_edits WHERE batch = ? AND undone = 0 AND id != ? ORDER BY id", (found["batch"], edit_id)).fetchall():
            _undo(conn, other["id"], other["work_id"], True, for_good)
    return _undo(conn, edit_id, found["work_id"], False, for_good)


def _undo(conn: sqlite3.Connection, edit_id: int, work_id: int, elsewhere: bool, for_good: bool) -> Row:
    edits = edits_of(conn, work_id)
    edit = next(e for e in edits if e["id"] == edit_id)
    before, touched = edit["before"], {r["id"] for r in edit["before"] + edit["after"]}
    renoted = _notes_in(edit)
    if any(e["id"] > edit_id and (touched & {r["id"] for r in e["before"]} or renoted & _notes_in(e)) for e in edits):
        title = conn.execute("SELECT title FROM works WHERE id = ?", (work_id,)).fetchone()[0]
        raise CorrectionError(
            f"Em “{title}”, uma destas citações foi corrigida de novo depois. Desfaça primeiro essa correção, no Leitor." if elsewhere
            else "Esta citação foi corrigida de novo depois. Desfaça primeiro a correção mais recente."
        )
    removed = {r["id"] for r in edit["after"]} - {r["id"] for r in before}
    for event_id in removed:
        conn.execute("DELETE FROM citation_events WHERE id = ?", (event_id,))
    if edit["notes"]:
        before = _put_back(conn, work_id, edit)
        touched |= {r["id"] for r in before}
    # The file may have been read again since, so each citation is found again in it.
    place = _Finder(conn)
    ids = [_write(conn, place.settle(r)) for r in before]
    if for_good:
        again.forget(conn, work_id)
    conn.execute("UPDATE citation_edits SET undone = ? WHERE id = ?", (1 if for_good else again.turn(conn, work_id), edit_id))
    index_passages(conn, touched)
    changed = [get(conn, i) for i in ids]
    return {
        "changed": changed, "removed": sorted(removed), "undoable": undoable(conn, work_id), "redoable": again.redoable(conn, work_id),
        "ai": _opinions_after(conn, work_id, [*edit["after"], *changed, *({"note_id": n["id"]} for n in (edit["notes"] or {}).get("before", []))]),
    }


def redo(conn: sqlite3.Connection, edit_id: int) -> Row:
    """Does again the last correction that was undone, in all the works it was made in. It is the same edit, in force again."""
    found = conn.execute("SELECT work_id, undone, batch FROM citation_edits WHERE id = ?", (edit_id,)).fetchone()
    if not found or not found["undone"]:
        raise CorrectionError("Esta correção já está valendo.")
    if found["undone"] == 1:
        raise CorrectionError("Houve outra mudança depois, e esta correção não pode mais ser refeita.")
    if found["batch"]:
        for other in conn.execute("SELECT id, work_id FROM citation_edits WHERE batch = ? AND undone > 1 AND id != ? ORDER BY id", (found["batch"], edit_id)).fetchall():
            _redo(conn, other["id"], other["work_id"], elsewhere=True)
    return _redo(conn, edit_id, found["work_id"], elsewhere=False)


def _redo(conn: sqlite3.Connection, edit_id: int, work_id: int, elsewhere: bool) -> Row:
    if again.last_of(conn, "citation_edits", work_id) != edit_id:
        title = conn.execute("SELECT title FROM works WHERE id = ?", (work_id,)).fetchone()[0]
        raise CorrectionError(f"Em “{title}”, outra correção foi desfeita depois. Refaça primeiro essa correção, no Leitor." if elsewhere else "Refaça primeiro a correção que foi desfeita por último.")
    edit = _edit(conn.execute("SELECT * FROM citation_edits WHERE id = ?", (edit_id,)).fetchone())
    before, after, notes = edit["before"], edit["after"], edit["notes"]
    for r in before:
        get(conn, r["id"])  # or it says that it is not there any more
    known = {r["id"] for r in before + after}
    change = Renoted(notes["before"], notes["after"], notes["chosen"], notes["note"]) if notes and notes["after"] else None
    if change:  # as in `_correct_note`. What is in these notes and was not in the correction goes along with them
        beside = [r for r in _of_notes(conn, change.before) if r["id"] not in known]
        change = change._replace(after=_save_notes(conn, change.after))
        after = after + [note_edits.follow(change, r) for r in beside]
    removed = {r["id"] for r in before} - {r["id"] for r in after}
    for event_id in removed:
        conn.execute("DELETE FROM citation_events WHERE id = ?", (event_id,))
    place = _Finder(conn)
    ids = [_write(conn, place.settle(r)) for r in after]
    if change:
        _drop_notes(conn, work_id, change)
    conn.execute("UPDATE citation_edits SET undone = 0 WHERE id = ?", (edit_id,))
    index_passages(conn, known | set(ids))
    changed = [get(conn, i) for i in ids]
    return {
        "edit_id": edit_id, "changed": changed, "removed": sorted(removed), "undoable": undoable(conn, work_id), "redoable": again.redoable(conn, work_id),
        "ai": _opinions_after(conn, work_id, [*before, *changed, *({"note_id": n["id"]} for n in (change.after if change else []))]),
        **({"note_id": change.after[change.chosen]["id"]} if change else {}),
    }


# --------------------------------------------------------------------------- the corrections


def _place(conn: sqlite3.Connection, document_id: int, start: Position, end: Position) -> Row:
    """The columns that follow from where a passage begins and ends."""
    if start >= end:
        raise CorrectionError("O trecho está vazio.")
    pages = load_pages(conn, document_id, start[0], end[0])
    if not pages or pages[0].num != start[0] or pages[-1].num != end[0]:
        raise CorrectionError("O texto deste arquivo ainda não foi lido. Leia as citações dele primeiro.")
    place = columns_of(pages, document_id, start, end)
    if not place["quote_passage"]:
        raise CorrectionError("O trecho está vazio.")
    if len(place["quote_passage"]) > MAX_PASSAGE:
        raise CorrectionError("O trecho é grande demais. Marque só o que se apoia na citação.")
    return place


def columns_of(pages: Sequence[Page], document_id: int, start: Position, end: Position) -> Row:
    """The same, whatever the passage is, from the pages it is in."""
    first, last = pages[0], pages[-1]
    return {
        "document_id": document_id, "start_page": start[0], "start_pos": start[1], "end_page": end[0], "end_pos": min(end[1], len(last.text)),
        "page_num": end[0], "printed_page": last.printed_at(end[1] - 1), "quote_passage": passage_text(pages, start, end),
        "context_before": passage_text([first], (first.num, max(first.body_start, start[1] - 300)), start) if start[1] > first.body_start else "",
        "context_after": passage_text([last], end, (last.num, end[1] + 300)) if end[1] < last.body_end else "",
    }


def _reviewed(row: Row, **changes: Any) -> Row:
    review = "created" if row.get("review") == "created" else changes.pop("review", "corrected")
    return {**row, **changes, "review": review, "verified": 1}


def confirm(conn: sqlite3.Connection, event_id: int) -> Row:
    row = get(conn, event_id)
    return _change(conn, row["citing_work_id"], "confirm", [row], [_reviewed(row, review="corrected" if row["review"] == "corrected" else "confirmed")])


def reject(conn: sqlite3.Connection, event_id: int, also: Sequence[int] = ()) -> Row:
    rows = [get(conn, i) for i in (event_id, *also)]
    return _change(conn, rows[0]["citing_work_id"], "reject", rows, [])


def _thinker(conn: sqlite3.Connection, name: str) -> Optional[int]:
    from app.services.ingestor import name_tokens, same_person, slugify  # which imports this module

    if not (tokens := name_tokens(name)):
        return None
    near = conn.execute("SELECT id, name FROM thinkers WHERE slug LIKE ?", (f"%{slugify(tokens[-1])}%",)).fetchall()
    same = [r["id"] for r in near if same_person(r["name"], name)]
    return same[0] if len(same) == 1 else None


def _same_cited(row: Row) -> Tuple[str, str, int]:
    return row["cited_author_name"], row["cited_title"], row["cited_year"]


def update(conn: sqlite3.Connection, event_id: int, fields: Row, everywhere: bool = False, also: Sequence[int] = ()) -> Row:
    """
    Changes which work is cited, or how. With `everywhere`, the cited work is changed in every other citation
    of the same one in this book, as a wrong reading usually repeats itself; `also` says in which others.
    """
    row = get(conn, event_id)
    changes = {k: v for k, v in fields.items() if v is not None}
    cited = {k: changes[k] for k in changes.keys() & {"cited_work_id", "cited_author_name", "cited_title", "cited_year", "cited_zotero_key", "cited_kind"}}
    if cited:
        cited = _cited(conn, {**{k: row[k] for k in ("cited_author_name", "cited_title", "cited_year", "cited_kind")}, "cited_work_id": None, "cited_zotero_key": "", **cited})
        changes.update(cited)
    before, after = [row], [_reviewed(row, **changes)]
    if (everywhere or also) and cited:
        for r in conn.execute("SELECT * FROM citation_events WHERE citing_work_id = ? AND id != ?", (row["citing_work_id"], event_id)).fetchall():
            if r["id"] in also or everywhere and _same_cited(dict(r)) == _same_cited(row):
                before.append(dict(r))
                after.append(_reviewed(dict(r), **cited))
    return _change(conn, row["citing_work_id"], "update", before, after)


IDENTITY = ("cited_work_id", "cited_author_name", "cited_title", "cited_year", "cited_zotero_key", "cited_kind")


def update_all(conn: sqlite3.Connection, event_ids: Sequence[int], fields: Row) -> Row:
    """
    Says which work is cited by many citations, in whatever works they are. It is a single correction to undo, kept as an edit
    in each work. The citations that already say so are left alone: the user has not looked at them one by one.
    """
    cited = _cited(conn, {"cited_work_id": None, "cited_zotero_key": "", "cited_year": 0, "cited_kind": "work", **{k: v for k, v in fields.items() if k in IDENTITY and v is not None}})
    by_work: Dict[int, List[Row]] = {}
    for event_id in dict.fromkeys(event_ids):
        row = get(conn, event_id)
        if any(row[k] != cited[k] for k in IDENTITY):
            by_work.setdefault(row["citing_work_id"], []).append(row)
    if not by_work:
        raise CorrectionError("Nada a corrigir: todas estas citações já dizem isso.")
    batch = 0
    for work_id, rows in by_work.items():
        edit_id, after = _make(conn, work_id, "update", rows, [_reviewed(r, **cited) for r in rows], batch)
        if not batch:
            batch = edit_id
            conn.execute("UPDATE citation_edits SET batch = id WHERE id = ?", (edit_id,))
        _opinions_after(conn, work_id, after)
    return {"edit_id": batch, "citations": sum(map(len, by_work.values())), "works": len(by_work), "example": next(iter(by_work.values()))[0]["id"]}


def _cited(conn: sqlite3.Connection, cited: Row) -> Row:
    """Completes the cited work: one of the library brings its own data."""
    from app.services.citations.identify import source_for

    if cited["cited_work_id"]:
        work = conn.execute("SELECT id, title, year, zotero_key FROM works WHERE id = ?", (cited["cited_work_id"],)).fetchone()
        if not work:
            raise CorrectionError("A obra citada não está mais no acervo.")
        author = conn.execute("SELECT thinker_id, author_name FROM work_authors WHERE work_id = ? ORDER BY author_order, id LIMIT 1", (work["id"],)).fetchone()
        return {
            "cited_work_id": work["id"], "cited_title": work["title"], "cited_year": work["year"], "cited_zotero_key": work["zotero_key"],
            "cited_author_name": author["author_name"] if author else cited["cited_author_name"], "cited_thinker_id": author["thinker_id"] if author else None,
            "cited_kind": "work", "cited_source_id": source_for(conn, "work", author["author_name"] if author else "", work["title"], work["year"], work["id"], work["zotero_key"]),
            "resolved": 1,
        }
    cited = {**cited, "cited_author_name": cited["cited_author_name"].strip(), "cited_title": cited["cited_title"].strip(), "resolved": 1}
    if not cited["cited_author_name"] or not cited["cited_title"]:
        raise CorrectionError("Informe o autor e o título da obra citada.")
    if cited["cited_zotero_key"]:
        cited["cited_kind"] = "work"
    is_work = cited["cited_kind"] == "work"
    return {
        **cited, "cited_thinker_id": _thinker(conn, cited["cited_author_name"]) if is_work else None,
        "cited_source_id": source_for(conn, cited["cited_kind"], cited["cited_author_name"], cited["cited_title"], cited["cited_year"], None, cited["cited_zotero_key"]),
    }


def resize(conn: sqlite3.Connection, event_id: int, document_id: int, start: Position, end: Position) -> Row:
    row = get(conn, event_id)
    _check_document(conn, row["citing_work_id"], document_id)
    return _change(conn, row["citing_work_id"], "resize", [row], [_reviewed(row, **_place(conn, document_id, start, end))])


def resize_as(conn: sqlite3.Connection, event_id: int, start: Position, end: Position, quote: str) -> Row:
    """The same, by somebody who had another copy of the text: the passage is where it says `quote`, near that place."""
    where = _where(conn, get(conn, event_id), start, end, quote)
    if not where:
        raise CorrectionError("Não encontrei este trecho no texto do livro. Mude-o aqui, no Leitor.")
    return resize(conn, event_id, *where)


def _where(conn: sqlite3.Connection, row: Row, start: Position, end: Position, quote: str) -> Optional[Tuple[int, Position, Position]]:
    """The document and the place where a passage is, for somebody who had another copy of the text. `row` says of which work and document."""
    row = _Finder(conn).settle({**row, "start_page": start[0], "start_pos": start[1], "end_page": end[0], "end_pos": end[1], "page_num": end[0], "quote_passage": quote})
    return (row["document_id"], (row["start_page"], row["start_pos"]), (row["end_page"], row["end_pos"])) if row["start_page"] else None


def update_as(conn: sqlite3.Connection, event_id: int, start: Position, end: Position, quote: str, fields: Row) -> Row:
    """The work and the passage of a citation in one correction, the passage as in `resize_as`."""
    where = _where(conn, get(conn, event_id), start, end, quote)
    if not where:
        raise CorrectionError("Não encontrei este trecho no texto do livro. Mude-o aqui, no Leitor.")
    return update(conn, event_id, {**fields, **_place(conn, *where)})


def split(conn: sqlite3.Connection, event_id: int, at: Optional[Position] = None) -> Row:
    """Two citations out of one: each with its part of the passage or, without `at`, both with all of it."""
    row = get(conn, event_id)
    first, second = _reviewed(row), {k: v for k, v in _reviewed(row).items() if k != "id"}
    if at:
        start, end = (row["start_page"], row["start_pos"]), (row["end_page"], row["end_pos"])
        if not start < at < end:
            raise CorrectionError("Escolha uma palavra dentro do trecho, depois da primeira.")
        first.update(_place(conn, row["document_id"], start, at))
        second.update(_place(conn, row["document_id"], at, end))
    return _change(conn, row["citing_work_id"], "split", [row], [first, second])


def merge(conn: sqlite3.Connection, event_id: int, other_id: int) -> Row:
    """One citation with the passages of two; which work is cited comes from the first."""
    row, other = get(conn, event_id), get(conn, other_id)
    if event_id == other_id or row["citing_work_id"] != other["citing_work_id"]:
        raise CorrectionError("Escolha outra citação da mesma obra.")
    origins = json.loads(row["origins_json"]) + [o for o in json.loads(other["origins_json"]) if o not in json.loads(row["origins_json"])]
    changes: Row = {"origins_json": json.dumps(origins, ensure_ascii=False)}
    placed = [r for r in (row, other) if r["start_page"]]
    if placed and len({r["document_id"] for r in placed}) == 1:
        changes.update(_place(
            conn, placed[0]["document_id"], min((r["start_page"], r["start_pos"]) for r in placed), max((r["end_page"], r["end_pos"]) for r in placed)
        ))
    if other["note_text"] and other["note_text"] not in row["note_text"]:
        changes["note_text"] = f"{row['note_text']}\n{other['note_text']}".strip()
    return _change(conn, row["citing_work_id"], "merge", [row, other], [_reviewed(row, **changes)])


def create(conn: sqlite3.Connection, work_id: int, document_id: int, start: Position, end: Position, fields: Row) -> Row:
    """A citation the program did not find, from a passage the user marked."""
    from app.services.ingestor import detect_section
    from app.services.citations.notes import section_at

    _check_document(conn, work_id, document_id)
    cited = _cited(conn, {
        "cited_work_id": None, "cited_author_name": "", "cited_title": "", "cited_year": 0, "cited_zotero_key": "", "cited_kind": "work",
        **{k: v for k, v in fields.items() if v is not None and k.startswith("cited_")},
    })
    place = _place(conn, document_id, start, end)
    note = conn.execute(  # the note called at the end of the passage, or inside it
        """SELECT * FROM notes WHERE document_id = :d AND (marker_page, marker_start) >= (:p, :a) AND (marker_page, marker_start) <= (:q, :b + 3)
           ORDER BY marker_page DESC, marker_start DESC LIMIT 1""",
        {"d": document_id, "p": start[0], "a": start[1], "q": end[0], "b": end[1]},
    ).fetchone()
    outline = json.loads(conn.execute("SELECT outline_json FROM documents WHERE id = ?", (document_id,)).fetchone()[0])
    row = {
        "citing_work_id": work_id, **cited, **place, "where_loc": "footnotes" if note else "in_text", "how_cited": "explicit",
        "stance": fields.get("stance") or "cites", "engagement_depth": fields.get("engagement_depth") or "undetermined",
        "section_name": section_at(outline, end) or detect_section(place["context_before"]),
        "note_id": note["id"] if note else None, "note_text": f"[{note['number']}] {note['text']}"[:4000] if note else "",
        "explanation": "Criada por você", "confidence": "high", "review": "created", "verified": 1,
        "origins_json": json.dumps([{"page": end[0], "pos": end[1], "note": note["number"] if note else "", "raw": ""}]),
    }
    return _change(conn, work_id, "create", [], [row])


def create_as(conn: sqlite3.Connection, work_id: int, start: Position, end: Position, quote: str, fields: Row) -> Row:
    """The same, by somebody who had another copy of the text, as in `resize_as`. It goes in the main file of the work."""
    main = conn.execute("SELECT id FROM documents WHERE work_id = ? AND is_main = 1", (work_id,)).fetchone()
    where = main and _where(conn, {"citing_work_id": work_id, "document_id": main["id"], "note_id": None, "note_text": ""}, start, end, quote)
    if not where:
        raise CorrectionError("Não encontrei este trecho no texto do livro. Crie a citação aqui, no Leitor.")
    return create(conn, work_id, *where, fields)


def create_from_note(conn: sqlite3.Connection, work_id: int, note_id: int, raw: str, fields: Row, how: str = "criada por você") -> Row:
    """A citation the program did not find in one of the notes it read. The passage is the one the note supports, if its marker was found."""
    note = conn.execute("SELECT n.*, d.work_id FROM notes n JOIN documents d ON d.id = n.document_id WHERE n.id = ?", (note_id,)).fetchone()
    if not note or note["work_id"] != work_id:
        raise CorrectionError("Esta nota não existe mais. Recarregue a página.")
    at = (note["marker_page"], note["marker_start"]) if note["marker_page"] else (note["start_page"], note["start_pos"])
    row = {
        "citing_work_id": work_id, **_cited(conn, {"cited_work_id": None, "cited_zotero_key": "", "cited_year": 0, "cited_kind": "work", **{k: v for k, v in fields.items() if k in IDENTITY and v is not None}}), **_supported(conn, dict(note)), "where_loc": "footnotes", "how_cited": "not_named",
        "stance": fields.get("stance") or "cites", "engagement_depth": fields.get("engagement_depth") or "undetermined",
        "note_id": note_id, "note_text": f"[{note['number']}] {note['text']}"[:4000], "explanation": f"Nota {note['number']} · {how}",
        "confidence": "high", "review": "created", "verified": 1,
        "origins_json": json.dumps([{"page": at[0], "pos": at[1], "note": note["number"], "raw": raw[:200]}], ensure_ascii=False),
    }
    return _change(conn, work_id, "create", [], [row])


# --------------------------------------------------------------------------- the notes themselves


def _supported(conn: sqlite3.Connection, note: Row) -> Row:
    """The passage that a note supports: that of its other citations or, without any, the sentence before its marker. Without a marker, where the note is."""
    from app.services.citations.notes import section_at, sentence_before

    document_id, at = note["document_id"], (note["marker_page"], note["marker_start"])
    neighbour = conn.execute("SELECT * FROM citation_events WHERE note_id = ? AND start_page > 0 ORDER BY id LIMIT 1", (note["id"],)).fetchone()
    place: Row = {}
    if neighbour:
        place = _place(conn, document_id, (neighbour["start_page"], neighbour["start_pos"]), (neighbour["end_page"], neighbour["end_pos"]))
    elif note["marker_page"]:
        running = flow(load_pages(conn, document_id, at[0] - 1, at[0]))  # it may begin in the page before
        start, end = sentence_before(running.text, running.index(at))
        place = _place(conn, document_id, *running.interval(start, end)) if start < end else {}
    else:
        at = note["start_page"], note["start_pos"]
    if not place:
        page = load_pages(conn, document_id, at[0], at[0])[0]
        place = {**NOWHERE, "document_id": document_id, "page_num": at[0], "printed_page": page.printed_at(at[1]) if note["marker_page"] or note["kind"] == "footnote" else ""}
    outline = json.loads(conn.execute("SELECT outline_json FROM documents WHERE id = ?", (document_id,)).fetchone()[0])
    return {**place, "section_name": (note["section"] or section_at(outline, at))[:120]}


def _notes_in(edit: Row) -> Set[int]:
    return {n["id"] for side in ("before", "after") for n in edit["notes"][side]} if edit["notes"] else set()


def _save_notes(conn: sqlite3.Connection, rows: Sequence[Row]) -> List[Row]:
    """Writes whole notes, whether they are there or not, and gives them with their ids. What the model said of a text is known again by the text."""
    from app.services import ai_review  # which imports this module

    saved = []
    for row in rows:
        answered = conn.execute("SELECT 1 FROM ai_answers WHERE key = ?", (ai_review.key_of(row["text"]),)).fetchone()
        row = {**row, "ai_read": int(bool(answered))}
        if row.get("id") and conn.execute("SELECT 1 FROM notes WHERE id = ?", (row["id"],)).fetchone():
            conn.execute(f"UPDATE notes SET {', '.join(f'{k} = ?' for k in row)} WHERE id = ?", [*row.values(), row["id"]])
            saved.append(row)
        else:
            saved.append({**row, "id": insert_row(conn, "notes", row)})
    return saved


def _drop_notes(conn: sqlite3.Connection, work_id: int, change: Renoted) -> None:
    """The notes that are not there any more, once their citations left them. One that was only a comment is known now by the note it is in, if this has no citation."""
    from app.services import checking  # which imports this module

    for n in change.before:
        if n["id"] not in {a["id"] for a in change.after}:
            conn.execute("DELETE FROM notes WHERE id = ?", (n["id"],))
    pairs = []
    for old in change.before:
        new = next((n for n in change.after if n["id"] == old["id"]), change.after[change.chosen])
        if not conn.execute("SELECT 1 FROM citation_events WHERE note_id = ?", (new["id"],)).fetchone():
            pairs.append((old, new))
    checking.carry(conn, work_id, pairs)


def _taken(conn: sqlite3.Connection, change: Renoted, rows: Sequence[Row], chosen: Optional[int] = None) -> List[Row]:
    """The citations of the notes that changed, as they are now: with the note, what is said of it, and the passage when it was only known by another marker. `chosen` is the citation that the user had open."""
    found = []
    for row in rows:
        new = note_edits.follow(change, row, change.after[change.chosen] if row["id"] == chosen else None)
        note = next(n for n in change.after if n["id"] == new["note_id"])
        called = next(((n["marker_page"], n["marker_start"]) for n in change.before if n["id"] == row["note_id"]), (0, 0))
        moved = called != (note["marker_page"], note["marker_start"])
        if note["marker_page"] and (not row["start_page"] or moved and not row["review"]):
            new.update(_supported(conn, note))
            new["explanation"] = " · ".join(p for p in new["explanation"].split(" · ") if p != "chamada não encontrada no texto")
        if note["number"] != "?":
            new["explanation"] = re.sub(r"^((?:Nota\b[^·]*?) )(?:\d+|sem número)(?= ·|$)", lambda m: f"{m[1]}{note['number']}", new["explanation"])
        found.append(new)
    return found


def _of_notes(conn: sqlite3.Connection, notes: Sequence[Row]) -> List[Row]:
    return [dict(r) for r in conn.execute("SELECT * FROM citation_events WHERE note_id IN (SELECT value FROM json_each(?)) ORDER BY id", (json.dumps([n["id"] for n in notes if n.get("id")]),))]


def correct_note(conn: sqlite3.Connection, event_id: int, wish: Row) -> Row:
    """
    Corrects the note of a citation, and so of all those that it has. `wish` is one of the three of `note_edits.py`: `join`, `span` with its
    `document_id` and maybe a `number`, or `number` and `text`. What is cited stays as it was, and so does whether somebody looked at it.
    """
    row = get(conn, event_id)
    note = conn.execute("SELECT * FROM notes WHERE id = ?", (row["note_id"],)).fetchone() if row["note_id"] else None
    return _correct_note(conn, row["citing_work_id"], dict(note) if note else None, row, wish)


def correct_note_as(conn: sqlite3.Connection, event_id: int, start: Position, end: Position, number: str, text: str) -> Row:
    """The same, by somebody who marked the note over another copy of the text. If the note would not say the same here, only its words are taken, as if they were typed."""
    row = get(conn, event_id)
    note = conn.execute("SELECT * FROM notes WHERE id = ?", (row["note_id"],)).fetchone() if row["note_id"] else None
    where = note and note_edits.as_marked(conn, load_pages(conn, note["document_id"]), dict(note), start, end, number, text)
    return correct_note(conn, event_id, {"document_id": note["document_id"], "span": where, "number": number} if where else {"number": number, "text": text})


def correct_lone_note(conn: sqlite3.Connection, note_id: int, wish: Row) -> Row:
    """The same, by the note itself, which may have no citation."""
    note = conn.execute("SELECT n.*, d.work_id FROM notes n JOIN documents d ON d.id = n.document_id WHERE n.id = ?", (note_id,)).fetchone()
    if not note:
        raise CorrectionError("Esta nota não existe mais. Recarregue a página.")
    note = dict(note)
    return _correct_note(conn, note.pop("work_id"), note, None, wish)


def _correct_note(conn: sqlite3.Connection, work_id: int, note: Optional[Row], row: Optional[Row], wish: Row) -> Row:
    """`row` is the citation that the user had open, if any."""
    if "span" in wish:
        document_id = wish["document_id"]
        _check_document(conn, work_id, document_id)
        note = note if note and note["document_id"] == document_id else None
    elif not note:
        raise CorrectionError("Esta citação não tem nota. Marque na página o texto da nota.")
    else:
        document_id = note["document_id"]
    pages = load_pages(conn, document_id)
    if "join" in wish:
        notes = note_edits.notes_of(conn, document_id)
        at = next(n for n, other in enumerate(notes) if other["id"] == note["id"])
        beside = at - 1 if wish["join"] == "before" else at + 1
        if not 0 <= beside < len(notes):
            raise CorrectionError("Não há nota antes desta neste arquivo." if wish["join"] == "before" else "Não há nota depois desta neste arquivo.")
        change = note_edits.join(pages, *(notes[n] for n in sorted((at, beside))))
        kept = {"join": wish["join"]}
    elif "span" in wish:
        start, end = wish["span"]
        if not pages or not 1 <= start[0] <= end[0] <= len(pages) or start >= end:
            raise CorrectionError("O trecho está vazio.")
        number = wish.get("number", "")
        change = note_edits.span(conn, pages, document_id, note, start, end, number)
        if not change:
            raise CorrectionError("O trecho está vazio.")
        kept = {"span": [list(start), list(end)], "says": note_edits.words(pages, start, end), **({"number": number} if number else {})}
    else:
        number, text = " ".join(wish["number"].split()), " ".join(wish["text"].split())
        if not number or not text:
            raise CorrectionError("Informe o número e o texto da nota.")
        change = note_edits.typed(conn, pages, note, number, text)
        kept = {"number": number, "text": text}
    if any(len(n["text"]) > note_edits.MAX_NOTE for n in change.after):
        raise CorrectionError("O trecho é grande demais para uma nota.")
    rows = _of_notes(conn, change.before)
    if row and row["id"] not in {r["id"] for r in rows}:
        rows.append(row)
    if change.before == change.after and (not row or row["note_id"] == change.after[change.chosen]["id"]):
        raise CorrectionError("Nada a corrigir: a nota já é essa.")
    change = change._replace(after=_save_notes(conn, change.after))
    after = _taken(conn, change, rows, row["id"] if row else None)
    said = _change(conn, work_id, "note", rows, after, {"wish": kept, "note": change.note, "before": change.before, "after": change.after, "chosen": change.chosen})
    _drop_notes(conn, work_id, change)
    return {**said, "note_id": change.after[change.chosen]["id"]}


def _put_back(conn: sqlite3.Connection, work_id: int, edit: Row) -> List[Row]:
    """Undoes the correction of a note, and gives the citations as they were. Those made since go to the note that is there again."""
    was, now = edit["notes"]["before"], edit["notes"]["after"]
    if not now:  # the note that was read last was already right
        return edit["before"]
    was = _save_notes(conn, was)
    of = {n["id"]: n for n in was}
    before = [{**r, "note_text": note_edits.said(of[r["note_id"]])} if r["note_id"] in of and "\n[" not in r["note_text"] else r for r in edit["before"]]
    if was:
        back = Renoted(now, was)
        known = {r["id"] for r in before}
        for r in _of_notes(conn, now):
            if r["id"] not in known:
                before.append(note_edits.follow(back, r))
        for r in before:  # they leave the notes that go before these go
            _write(conn, r)
        _drop_notes(conn, work_id, back)
    else:
        conn.executemany("DELETE FROM notes WHERE id = ?", [(n["id"],) for n in now])
    return before


def _renote(conn: sqlite3.Connection, edits: Sequence[Row], document_id: int, pages: Sequence[Page], before: "Optional[carry.Before]") -> Dict[int, List[Tuple[Row, Row]]]:
    """Corrects again the notes that were just read. Gives, for each edit, the citations that nobody reviewed, as they were read and as they are."""
    found: Dict[int, List[Tuple[Row, Row]]] = {}
    for e in edits:
        if not e["notes"]:
            continue
        change, found[e["id"]] = note_edits.again(conn, e, document_id, pages, before), []
        if change and change.after:
            change = change._replace(after=_save_notes(conn, change.after))
            rows = _of_notes(conn, change.before)
            after = _taken(conn, change, rows)
            for r in after:
                _write(conn, r)
            _drop_notes(conn, e["work_id"], change)
            found[e["id"]] = list(zip(rows, after))
            e["notes"].update(note=change.note, before=change.before, after=change.after, chosen=change.chosen)
        else:  # nothing to undo in this reading. What it was about stays, for the next one
            e["notes"]["after"] = []
        conn.execute("UPDATE citation_edits SET notes_json = ? WHERE id = ?", (json.dumps(e["notes"], ensure_ascii=False), e["id"]))
    return found


def _check_document(conn: sqlite3.Connection, work_id: int, document_id: int) -> None:
    if not conn.execute("SELECT 1 FROM documents WHERE id = ? AND work_id = ?", (document_id, work_id)).fetchone():
        raise CorrectionError("Este arquivo não é desta obra.")


# --------------------------------------------------------------------------- after a new reading


def fold(text: str) -> str:
    """Only letters and digits, lower case and without accents: what stays the same when a file is read another way."""
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFD", text)).lower()


_letters = lru_cache(maxsize=None)(fold)  # of a single character


class Searchable:
    """The text of a document, or another one, to find in it a passage written a little differently."""

    def __init__(self, pages: Sequence[Page] = (), text: Optional[Flow] = None):
        self.flow: Flow = text or flow(pages, markers=False)
        letters, self._index = [], []
        for i, c in enumerate(self.flow.text):
            for letter in _letters(c):
                letters.append(letter)
                self._index.append(i)
        self.text = "".join(letters)

    def _nearest(self, wanted: str, near: int) -> int:
        """Where `wanted` begins, taking the occurrence closest to `near`; -1 when it is not there."""
        before = self.text.rfind(wanted, 0, near + len(wanted))
        after = self.text.find(wanted, near)
        found = [i for i in (before, after) if i >= 0]
        return min(found, key=lambda i: abs(i - near)) if found else -1

    def find(self, passage: str, near: Position = (0, 0), least: int = 12) -> Optional[Tuple[Position, Position]]:
        """Where it is, or nothing when it has less than `least` letters, as what is short may be anywhere."""
        wanted = fold(passage)
        if len(wanted) < least:
            return None
        around = bisect_left(self._index, self.flow.index(near))
        start = self._nearest(wanted, around)
        end = start + len(wanted)
        if start < 0:  # a word may have changed in the middle: the two ends are enough, if they are about as far apart
            tail = self._nearest(wanted[-60:], around)
            if tail < 0:
                return None
            end = tail + len(wanted[-60:])
            start = self.text.rfind(wanted[:40], max(0, end - 2 * len(wanted)), end)
            start = tail if start < 0 else start
        a, b = self._index[start], self._index[end - 1] + 1
        opening, closing = re.match(r"[\W_]*", passage)[0], re.search(r"[\W_]*$", passage)[0]  # quotation marks, full stop
        if opening and self.flow.text[max(0, a - len(opening)):a] == opening:
            a -= len(opening)
        if closing and self.flow.text.startswith(closing, b):
            b += len(closing)
        return self.flow.interval(a, b)


class _Finder:
    """Finds citations again in the document their work is now read from."""

    def __init__(self, conn: sqlite3.Connection, pages: Optional[Sequence[Page]] = None, document_id: int = 0):
        self.conn = conn
        self._pages = {document_id: list(pages)} if pages is not None else {}
        self._texts: Dict[int, Searchable] = {}

    def pages(self, document_id: int) -> List[Page]:
        if document_id not in self._pages:
            self._pages[document_id] = load_pages(self.conn, document_id)
        return self._pages[document_id]

    def settle(self, row: Row, document_id: Optional[int] = None) -> Row:
        """The same citation, with the place its passage has now, or none if the passage is not there any more."""
        row = self.placed(row, document_id)
        note = self.conn.execute("SELECT id FROM notes WHERE id = ?", (row["note_id"],)).fetchone() if row["note_id"] else None
        if not note and row["note_text"] and self.pages(row["document_id"] or 0):
            number, _, text = row["note_text"].partition("] ")
            same = self.conn.execute(
                "SELECT id FROM notes WHERE document_id = ? AND number = ? ORDER BY substr(text, 1, 40) != ?, abs(marker_page - ?) LIMIT 1",
                (row["document_id"], number.lstrip("["), text[:40], row["page_num"]),
            ).fetchone()
            row = {**row, "note_id": same["id"] if same else None}
        return row

    def placed(self, row: Row, document_id: Optional[int] = None) -> Row:
        """The same, without looking at its note."""
        if not document_id:
            main = self.conn.execute("SELECT id FROM documents WHERE work_id = ? ORDER BY is_main DESC, id LIMIT 1", (row["citing_work_id"],)).fetchone()
            document_id = row["document_id"] if self.pages(row["document_id"] or 0) else main["id"] if main else 0
        pages = self.pages(document_id or 0)
        if not pages or not row["quote_passage"]:
            return row
        start, end = (row["start_page"], row["start_pos"]), (row["end_page"], row["end_pos"])
        in_place = row["document_id"] == document_id and start[0] and end[0] <= len(pages)
        if not in_place or passage_text(pages[start[0] - 1:end[0]], start, end) != row["quote_passage"]:
            if document_id not in self._texts:
                self._texts[document_id] = Searchable(pages)
            found = self._texts[document_id].find(row["quote_passage"], (row["page_num"], 0))
            row = {**row, **NOWHERE, "document_id": document_id}
            if found:
                start, end = found
                row.update(
                    start_page=start[0], start_pos=start[1], end_page=end[0], end_pos=end[1],
                    page_num=end[0], printed_page=pages[end[0] - 1].printed_at(end[1] - 1),
                )
        return row


def how_alike(origin: Row, new: Row, claimed: Row) -> int:
    """How surely an extracted citation is the one an origin tells of: 3 to 1, or 0 when it is another."""
    if origin["note"] != new["note"]:
        return 0
    a, b = fold(origin["raw"]), fold(new["raw"])
    if a == b:
        return 3
    if min(len(a), len(b)) >= 12 and (a in b or b in a):
        return 2
    if a:  # a better way of extracting may cut the reference in another place
        return int(SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.6)
    # One the user created: the program has found it now if the same surname is in the same note or passage.
    surname = fold((claimed["cited_author_name"].split() or [""])[-1])
    here = (claimed["start_page"], claimed["start_pos"]) <= (new["page"], new["pos"]) <= (claimed["end_page"], claimed["end_pos"])
    return int(len(surname) > 2 and surname in b and (bool(origin["note"]) or here))


PASSAGE = ("document_id", "page_num", "printed_page", "start_page", "start_pos", "end_page", "end_pos", "quote_passage", "context_before", "context_after")


def _key(origin: Row, row: Row) -> Tuple[str, bool]:
    """What an extracted citation is known by. A source and the work it is quoted in (`Carta de 1850, citada em …`) come from one reference, and only the first has a `via`."""
    return json.dumps(origin, sort_keys=True), bool(row["via_source_id"])


def reapply(conn: sqlite3.Connection, work_id: int, document_id: int, pages: Sequence[Page], before: "Optional[carry.Before]" = None) -> List[Tuple[Row, Row]]:
    """
    Called when the citations of a work have just been extracted again: gives precedence to the user's. `before` is what there was, which tells where
    each thing is now when only the text of the pages changed. Gives the citations that were taken to the new text so, as they were and as they are.
    """
    from app.services import carry  # which imports this module

    kept = [dict(r) for r in conn.execute("SELECT * FROM citation_events WHERE citing_work_id = ? AND review != ''", (work_id,))]
    edits = edits_of(conn, work_id)
    renoted = _renote(conn, edits, document_id, pages, before)
    handled = kept + [r for e in edits if not e["notes"] for r in e["before"]]
    if not handled and not edits:
        return []
    place = _Finder(conn, pages, document_id)
    resized = {r["id"] for e in edits if e["action"] == "resize" for r in e["after"]}
    over: Dict[Optional[int], Optional[carry.Carried]] = {}  # by the document each citation was read in

    def settled(row: Row) -> Tuple[Row, Optional[carry.Carried]]:
        if row["document_id"] not in over:
            over[row["document_id"]] = carry.carried(conn, work_id, before, row["document_id"])
        same = over[row["document_id"]]
        return place.settle(same.row(row) if same else row, document_id), same

    now: List[Row] = []
    claims: Dict[Tuple[str, bool], Tuple[carry.Claim, Optional[carry.Carried]]] = {}  # by origin, so that each claims a single citation
    for row in handled:
        row_now, same = settled(row)
        now.append(row_now)
        moved = row_now["page_num"] - row["page_num"] if row_now["start_page"] else 0
        for origin in json.loads(row["origins_json"]):
            if (key := _key(origin, row)) not in claims:
                claims[key] = (same.claim(origin, row, row_now) if same else carry.Claim({**origin, "page": origin["page"] + moved}, row_now), same)

    fresh = {
        r["id"]: (json.loads(r["origins_json"])[0], dict(r))
        for r in conn.execute("SELECT id, note_id, origins_json, via_source_id FROM citation_events WHERE citing_work_id = ? AND review = '' AND origins_json != '[]'", (work_id,))
    }
    pairs = []
    quoted = before.quoted if before else set()
    for key, (claim, same) in claims.items():
        for event_id, (new, event) in fresh.items():
            via = bool(event["via_source_id"])
            if key[1] != via and (key[0], via) in claims:  # the other one of the two is spoken for
                continue
            near = abs(new["page"] - claim.origin["page"])
            likeness, common = same.likeness(claim, new, event) if same else (how_alike(claim.origin, new, claim.row) if near <= 1 else 0, 0.0)
            if likeness:
                pairs.append((-likeness, -common, key[1] != via and (key[1] or key[0] in quoted), near, abs(new["pos"] - claim.origin["pos"]), event_id, key))
    found: Dict[Tuple[str, bool], Row] = {}  # the citation that each origin is of, as it was extracted now
    for *_, event_id, key in sorted(pairs):  # the surest first
        if event_id in fresh and key not in found:
            found[key] = get(conn, event_id)
            conn.execute("DELETE FROM citation_events WHERE id = ?", (event_id,))
            del fresh[event_id]

    def final(row: Row, row_now: Row, same: Optional[carry.Carried]) -> Row:
        origins = {_key(o, row): o for o in json.loads(row["origins_json"])}
        twin = next((found[key] for key in found if key in origins), None)
        if twin and row["start_page"] and not row_now["start_page"] and row["id"] not in resized:  # the passage is not in the text any more, but the reference is
            row_now = {**row_now, **{k: twin[k] for k in PASSAGE}}
        if same:
            if twin and not row_now["note_text"]:
                row_now = {**row_now, "note_id": twin["note_id"], "note_text": twin["note_text"]}
            new = [json.loads(found[k]["origins_json"])[0] if k in found else same.origin(claims[k][0] if k in claims else same.claim(o, row, row_now)) for k, o in origins.items()]
            row_now = {**row_now, "origins_json": json.dumps([o for n, o in enumerate(new) if o not in new[:n]], ensure_ascii=False)}
        return row_now

    carried = []
    for row, row_now in zip(kept, now):
        last = final(row, row_now, over[row["document_id"]])
        if last != row:
            _write(conn, last)
        if over[row["document_id"]] and row_now["start_page"]:
            carried.append((row, last))

    def rewritten(row: Row) -> Row:
        """A row of an edit in the new text. One that nobody had touched is now what the program reads there."""
        row_now, same = settled(row)
        if not same:
            return row
        twin = next((found[key] for o in json.loads(row["origins_json"]) if (key := _key(o, row)) in found), None)
        return {**twin, "id": row["id"]} if twin and not row["review"] else final(row, row_now, same)

    ours = {r["id"] for r in handled} | {r["id"] for e in edits if not e["notes"] for r in e["after"]}
    for e in edits:
        rows = {side: [r for r in e[side] if not e["notes"] or r["id"] in ours] for side in ("before", "after")}
        sides = [[rewritten(r) for r in rows[side]] for side in ("before", "after")]
        for pair in renoted.get(e["id"], ()):  # what nobody reviewed is what was read now, and not what was read then
            if conn.execute("SELECT 1 FROM citation_events WHERE id = ? AND review = ''", (pair[0]["id"],)).fetchone():
                for side, r in zip(sides, pair):
                    side.append(r)
        if sides != [e["before"], e["after"]]:
            conn.execute("UPDATE citation_edits SET before_json = ?, after_json = ? WHERE id = ?", (*(json.dumps(rows, ensure_ascii=False) for rows in sides), e["id"]))
    return carried
