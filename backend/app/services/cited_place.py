"""Where a citation leads in the work it cites, when that work is here: the page it says, found by the number printed on it.

The page is in no column: it is in the text of the note, or after the year in the text of the book, and `manuscript.py` reads both as it does those of a
chapter. When the Reader cannot go to it, it is told why. The page of a citation read through another one (`via_source_id`) is that of the other work.
"""

import json
import re
import sqlite3
from collections import Counter
from typing import Any, Dict, List, Mapping, Optional, Tuple

from app.language import say
from app.services.citations.references import YEAR, Citation, fold
from app.services.manuscript import page_after_year, page_in_note, read_note
from app.services.pages import pages_of, place_of, printed_pages

BY_YEAR_RE = re.compile(rf"(?P<people>.+), (?P<year>{YEAR})[a-z]?", re.S)  # how `author_date.py` writes down a citation

ROMAN_PAGE_RE = re.compile(r"\W*(?:pp?\W+)?[ivxlc]+(?:\s?[-–]\s?[ivxlc]+)?", re.I)

Said = Tuple[int, str]  # the year of the edition, 0 when it is not there, and the page, as they are written


def _surname(name: str) -> str:
    return fold(name.split()[-1]) if name.split() else ""


def _in_note(note: str, raw: str, author: str) -> Said:
    """`raw` is only the beginning of a long reference, so the whole one is taken from the note."""
    read = read_note(note)

    def mine(c: Citation) -> bool:
        return _surname(author) in {_surname(a) for a in c.authors}

    found = [(c, page) for c, page in read if raw and c.raw[:200] == raw]
    if not found and (by_year := BY_YEAR_RE.fullmatch(raw)):
        found = [(c, page) for c, page in read if c.year == int(by_year["year"]) and _surname(by_year["people"].split(", ")[0]) in {_surname(a) for a in c.authors}]
    if not found and not raw:  # made by the user, who said what is cited and not in which words
        found = [(c, page) for c, page in read if mine(c)] or (read if len(read) == 1 else [])
    if not found:
        return 0, page_in_note(raw)
    c, page = next((x for x in found if mine(x[0])), found[0])
    return c.year, page


def _said(conn: sqlite3.Connection, row: Mapping[str, Any]) -> Said:
    year, page = 0, ""
    for origin in json.loads(row["origins_json"]):
        if row["note"]:
            said = _in_note(row["note"], origin["raw"], row["cited_author_name"])
        elif by_year := BY_YEAR_RE.fullmatch(origin["raw"]):
            text = conn.execute("SELECT text FROM pages WHERE document_id = ? AND page_num = ?", (row["document_id"], origin["page"])).fetchone()
            there = text and text[0].startswith(by_year["year"], origin["pos"])
            said = int(by_year["year"]), page_after_year(text[0], origin["pos"] + len(by_year["year"])) if there else ""
        else:
            said = 0, ""
        year, page = year or said[0], page or said[1]
    return year, page


ROW = """SELECT ce.id, ce.citing_work_id, ce.cited_work_id, ce.cited_author_name, ce.document_id, ce.origins_json, ce.where_loc, ce.via_source_id, COALESCE(n.text, '') AS note
         FROM citation_events ce LEFT JOIN notes n ON n.id = ce.note_id"""


def _edition(conn: sqlite3.Connection, row: Mapping[str, Any]) -> int:
    """The year of the edition the book cites. `Ibidem` and `op. cit.` do not say it, but another citation of the same work does."""
    others = conn.execute(f"{ROW} WHERE ce.citing_work_id = ? AND ce.cited_work_id = ? AND ce.via_source_id IS NULL AND ce.where_loc != 'reference_list'", (row["citing_work_id"], row["cited_work_id"]))
    years = Counter(year for r in others for year, _ in [_said(conn, r)] if year)
    return years.most_common(1)[0][0] if years else 0


def shown(said: str) -> str:
    """`45` and `pp. 45-47` as `p. 45` and `p. 45-47`; the rest as it is written."""
    bare = re.sub(r"^\W*p(?:p|gs?|[áa]gs?)?(?:\W+|(?=\d))", "", said, flags=re.I)
    return f"p. {bare}" if bare != said or re.match(r"[A-Z]{0,2}\d|[ivxlc]+\b", said, re.I) else said


def in_work(conn: sqlite3.Connection, work_id: int, said: str) -> Tuple[Optional[int], int, str]:
    """The file the Reader opens for a work, the page of it that has this number, and why there is none, or why it is not the first of those said."""
    doc = conn.execute("SELECT id, format, status FROM documents WHERE work_id = ? AND is_main = 1", (work_id,)).fetchone()
    if not doc:
        return None, 0, say("Esta obra não tem um arquivo para ler.")
    page = shown(said)
    if not pages_of(said) and not ROMAN_PAGE_RE.fullmatch(said):  # a chapter, `n. p.`
        return doc["id"], 0, say("“{}” não é uma página, e não sei onde fica no arquivo.", page)
    if doc["format"] != "pdf":
        return doc["id"], 0, say("Um EPUB não tem as páginas impressas, e não sei onde fica a {}.", page)
    pages = conn.execute("SELECT COUNT(*) FROM pages WHERE document_id = ?", (doc["id"],)).fetchone()[0]
    if not pages:
        return doc["id"], 0, say("O texto deste arquivo ainda não foi lido, e não sei onde fica a {}.", page)
    printed = printed_pages(conn, work_id)
    if at := place_of(printed, said):
        first, *others = pages_of(said) or [""]
        if not first or place_of(printed, first):
            return doc["id"], at, ""
        found = next(n for n in others if place_of(printed, n))
        return doc["id"], at, say("Não reconheci a p. {} neste arquivo. A primeira que encontrei, da {}, é a p. {}.", first, page, found)
    numbers = sorted(int(n) for n in printed if n.isdigit())
    if not numbers:
        return doc["id"], 0, say("Este arquivo não diz o número impresso das páginas, e não sei onde fica a {}.", page)
    numbered = len(set(printed.values()))
    if numbered < 0.8 * pages:
        return doc["id"], 0, say("Só em {} das {} páginas deste arquivo o número impresso foi reconhecido, e não sei onde fica a {}.", numbered, pages, page)
    return doc["id"], 0, say("Não encontrei a {} neste arquivo, que vai da p. {} à p. {}.", page, numbers[0], numbers[-1])


def of(conn: sqlite3.Connection, event_id: int) -> Dict[str, Any]:
    """`page_num` is 0 when the Reader cannot go to the page, and `remarks` say why, and whether the edition is another."""
    row = conn.execute(f"{ROW} WHERE ce.id = ?", (event_id,)).fetchone()
    if not row:
        raise LookupError("Esta citação não existe mais. Recarregue a página.")
    if not row["cited_work_id"]:
        raise LookupError("A obra citada não está no acervo.")
    work = conn.execute("SELECT year FROM works WHERE id = ?", (row["cited_work_id"],)).fetchone()
    year, said = _said(conn, row) if row["where_loc"] != "reference_list" else (0, "")
    remarks: List[str] = []
    document, at = None, 0
    if row["via_source_id"]:
        said = ""
        remarks.append(say("Quem cita leu esta obra em outra, e a página que ele indica é da outra."))
    elif not said:
        remarks.append(say("Não encontrei uma página nesta citação."))
    else:
        document, at, why = in_work(conn, row["cited_work_id"], said)
        remarks.append(why or say("Na {}, a que esta citação indica.", shown(said)))
        edition = year or _edition(conn, row)
        if edition and work["year"] and edition != work["year"]:
            remarks.append(say("A citação é da edição de {}, e a do acervo é de {}: a página pode não ser a mesma.", edition, work["year"]))
    return {"work_id": row["cited_work_id"], "document_id": document, "page": said, "page_num": at, "remarks": remarks}
