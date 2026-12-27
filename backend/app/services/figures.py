"""The figures whose caption is in a highlight or in a citation.

In an EPUB a picture has no text, so nothing can be highlighted or cited in it, and in a PDF few would crop each figure they cite: the caption is what
stands for it, in a highlight that is as any other to Zotero. Which figures those are is worked out when they are about to be shown, from where the
caption is (`epub_pictures.py`, `pdf_pictures.py`), and nothing is stored. As in the excerpts, `h12` is a highlight and `c345` a citation.

A highlight has the figure when it has any part of the caption. A citation, only when half of its passage is there: the passages that the engine
finds go from one page to the next, through the caption of a figure that has nothing to do with them.
"""

import json
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from app.services import epub_pictures, held, highlights, pdf_pictures
from app.services.documents import resolve_document
from app.services.epub import page_of_cfi
from app.services.epub_pictures import LABELLED
from app.services.pages import Page, Position, load_pages

PIXELS = 1.6  # to a point of a PDF, for the size to show it in


def of(conn: sqlite3.Connection, ids: Sequence[str]) -> Dict[str, Dict[str, Any]]:
    """The file and the figures of each of these that has some."""
    chosen = {kind: json.dumps([int(i[1:]) for i in ids if i[0] == kind]) for kind in "hc"}
    marks = conn.execute(
        f"""SELECT h.* FROM highlights h JOIN documents d ON d.id = h.document_id
            WHERE d.format IN ('epub', 'pdf') AND h.kind IN {highlights.ON_TEXT} AND h.id IN (SELECT value FROM json_each(?))""", (chosen["h"],),
    ).fetchall()
    citations = conn.execute(
        """SELECT ce.id, ce.document_id, ce.start_page, ce.start_pos, ce.end_page, ce.end_pos FROM citation_events ce JOIN documents d ON d.id = ce.document_id
           WHERE d.format IN ('epub', 'pdf') AND ce.start_page > 0 AND ce.where_loc != 'reference_list' AND ce.id IN (SELECT value FROM json_each(?))""", (chosen["c"],),
    ).fetchall()
    of_file: Dict[int, Tuple[List[sqlite3.Row], List[sqlite3.Row]]] = defaultdict(lambda: ([], []))
    for kind, rows in enumerate((marks, citations)):
        for r in rows:
            of_file[r["document_id"]][kind].append(r)

    found: Dict[str, Dict[str, Any]] = {}
    for document_id, (some_marks, some_citations) in of_file.items():
        doc = conn.execute("SELECT * FROM documents WHERE id = ?", (document_id,)).fetchone()
        file = resolve_document(conn, doc)
        if not file:
            continue
        first = {m["id"]: m["page_num"] or page_of_cfi(m["position_json"]) for m in some_marks}
        in_epub = doc["format"] == "epub"
        last = 0 if in_epub else 1  # a highlight of a PDF may go on in the next page
        wanted = {n for page in first.values() for n in (page, page + last)} | {n for c in some_citations for n in range(c["start_page"], c["end_page"] + 1)}
        pages = {n: page for n in sorted(wanted - {0}) for page in load_pages(conn, document_id, n, n)}
        may = {n for n, p in pages.items() if (epub_pictures.captions(file, p) if in_epub else pdf_pictures.labels(p))}
        places = [(f"c{c['id']}", (c["start_page"], c["start_pos"]), (c["end_page"], c["end_pos"])) for c in some_citations]
        places += [
            (f"h{m['id']}", place.start, place.end) for m in some_marks
            if may & {first[m["id"]], first[m["id"]] + last} and (place := held.placed(m, pages, file))
        ]
        for key, start, end in places:
            here, inside = [], 0
            for n in range(start[0], end[0] + 1):
                if n in may:
                    some = _figures(file, pages[n], in_epub, start, end)
                    here += some
                    a, b = _on(pages[n], start, end)
                    inside += sum(max(0, min(b, y) - max(a, x)) for x, y in {tuple(f["caption"]) for f in some})
            if here and (key[0] == "h" or 2 * inside >= sum(b - a for n in range(start[0], end[0] + 1) if n in pages for a, b in [_on(pages[n], start, end)])):
                found[key] = {"document_id": document_id, "figures": here}
    return found


def on_page(conn: sqlite3.Connection, doc: sqlite3.Row, num: int, at: int) -> Tuple[Path, List[float], int]:
    """What `pdf.picture_of` needs to draw the figure whose caption begins there in the page."""
    file = resolve_document(conn, doc) if doc["format"] == "pdf" else None
    pages = load_pages(conn, doc["id"], num, num)
    figure = next((f for p in pages for f in pdf_pictures.pictures(file, p) if f["caption"][0] == at), None) if file else None
    if not file or not figure:
        raise ValueError("Não encontrei esta figura.")
    return file, figure["box"], figure["turn"]


def _on(page: Page, start: Position, end: Position) -> Tuple[int, int]:
    """The part of a page that is between these two places."""
    return start[1] if page.num == start[0] else 0, end[1] if page.num == end[0] else len(page.text)


def _figures(file: Path, page: Page, in_epub: bool, start: Position, end: Position) -> List[Dict[str, Any]]:
    """Those of a page whose caption has something between these two places."""
    first, last = _on(page, start, end)

    def touches(a: int, b: int) -> bool:
        return first < b and a < last

    if in_epub:
        return [p for p in epub_pictures.pictures(file, page.num, page.text) if p["caption"] and touches(*p["caption"])]
    if not any(touches(at, at + LABELLED) for at in pdf_pictures.labels(page)):
        return []  # looking at a scan takes a while
    found = []
    for f in pdf_pictures.pictures(file, page):
        if touches(*f["caption"]):
            sides = [round((f["box"][n + 2] - f["box"][n]) * PIXELS) for n in ((1, 0) if f["turn"] else (0, 1))]
            found.append({"at": f["caption"][0], "inline": False, "width": sides[0], "height": sides[1], "alt": "", "name": "", "page": page.num, "caption": f["caption"]})
    return found
