"""The figures whose caption is in a highlight or in a citation.

In an EPUB a picture has no text, so nothing can be highlighted or cited in it, and in a PDF few would crop each figure they cite: the caption is what
stands for it, in a highlight that is as any other to Zotero. Which figures those are is worked out when they are about to be shown, from where the
caption is (`epub_pictures.py`, `pdf_pictures.py`), and nothing of that is stored. As in the excerpts, `h12` is a highlight and `c345` a citation.

A highlight has the figure when it has any part of the caption. A citation, only when half of its passage is there: the passages that the engine
finds go from one page to the next, through the caption of a figure that has nothing to do with them.

In a PDF the user may say where the figure is, draw one that was not found, as a table or one whose caption has no label, or take it off (`change`).
That is kept in `figure_areas`, by the place of the caption and not by the highlight, so the highlight and the citation of one caption have the same
figure. Without a caption that the program knows, it is the passage that stands for one, and then the figure is only of what is mostly that passage.

The same may be said in the tablet (`take`), which says it by the caption, as the ids of citations change. Of the two sides the last word counts, so
`figure_dates` has when each caption was last spoken of.

A caption is known by its text, so when only the text of a scan was done again both tables are rewritten with what it says now (`carry`). What is of
a caption that is not in the text any more is kept, and `lost` gives it.
"""

import json
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from app.services import epub_pictures, held, highlights, pdf_pictures, reviewing
from app.services.documents import resolve_document
from app.services.epub import page_of_cfi
from app.services.epub_pictures import LABELLED
from app.services.pages import Page, Position, load_pages

LEAST = 10  # points: the smallest side of what is drawn, as in a crop
PIXELS = 1.6  # to a point of a PDF, for the size to show it in

Drawn = Dict[Tuple[Position, Position], List[Dict[str, Any]]]  # the figures of each caption, or none when the user took them off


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
        areas = [] if in_epub else _areas(conn, document_id, wanted)
        may |= {n for r in areas for n in range(r["start_page"], r["end_page"] + 1) if n in pages}
        places = [(f"c{c['id']}", (c["start_page"], c["start_pos"]), (c["end_page"], c["end_pos"])) for c in some_citations]
        places += [
            (f"h{m['id']}", place.start, place.end) for m in some_marks
            if may & {first[m["id"]], first[m["id"]] + last} and (place := held.placed(m, pages, file))
        ]
        for key, start, end in places:
            # By their captions: what the program finds, what the user drew in its place, and what they drew for a passage that is no caption to it.
            labelled, instead, alone = (defaultdict(list) for _ in range(3))  # type: Tuple[Drawn, Drawn, Drawn]
            for n in range(start[0], end[0] + 1):
                if n in may:
                    for f in _figures(file, pages[n], in_epub, start, end):
                        labelled[(n, f["caption"][0]), (n, f["caption"][1])].append(f)
            for r in areas:
                span = (r["start_page"], r["start_pos"]), (r["end_page"], r["end_pos"])
                common = _common(pages, start, end, *span)
                if r["labelled"] and common:
                    instead[span] += _drawn(r, automatic=span in labelled)
                elif 2 * common > max(_common(pages, start, end, start, end), _common(pages, *span, *span)):
                    alone[span] += _drawn(r, automatic=False)
            labelled.update(instead)
            if key[0] == "c" and 2 * sum(_common(pages, start, end, *span) for span in labelled) < _common(pages, start, end, start, end):
                labelled.clear()
            if here := {**labelled, **alone}:
                left_out = next((list(span[0]) for span, some in here.items() if not some), None)
                found[key] = {"document_id": document_id, "figures": [f for some in here.values() for f in some], "left_out": left_out}
    return found


def change(
    conn: sqlite3.Connection, item: str, caption: Optional[Position], area: Optional[Tuple[int, Sequence[float]]], part: Optional[int] = None, more: bool = False, automatic: bool = False,
) -> Dict[str, Any]:
    """
    Keeps where the user drew the figure of a highlight or a citation, as a page and a box, or takes it off, without one. `caption` says where the
    caption of the figure begins, when there is one already, and `part`, which of the areas drawn for it this is about. With `more` the area is another
    part of the figure, as of a table that goes on in the next page. With `automatic`, the figure is again what the program finds by itself.
    """
    doc, start, end = _place(conn, item)
    now = of(conn, [item]).get(item) or {"figures": [], "left_out": None}
    at = caption or (tuple(now["left_out"]) if now["left_out"] else None)
    shown = next((f for f in now["figures"] if (f["caption_page"], f["caption"][0]) == at), None)
    mine = [a for a in _areas(conn, doc["id"], [at[0]] if at else []) if (a["start_page"], a["start_pos"]) == at]
    if caption and not shown and not mine or part and part not in {a["id"] for a in mine}:
        raise ValueError("Esta figura mudou enquanto isso. Abra o trecho de novo.")
    if mine:
        start, end = (mine[0]["start_page"], mine[0]["start_pos"]), (mine[0]["end_page"], mine[0]["end_pos"])
    elif shown:
        start, end = ((shown["caption_page"], offset) for offset in shown["caption"])
    labelled = mine[0]["labelled"] if mine else int(bool(shown))

    drawn = [(a["page_num"], a["box_json"], a["turn"]) for a in mine if a["box_json"]]
    if automatic:
        drawn = []
    elif area:
        num, box, turn = _drawing(conn, doc["id"], start, end, area)
        new = num, json.dumps(box), turn
        if more and shown and not mine:  # what the program found is one of the parts
            drawn = [(shown["page"], json.dumps(shown["box"]), shown["turn"])]
        which = next((n for n, a in enumerate(mine) if a["id"] == part), len(drawn) if more else 0)
        drawn[which:which + 1] = [new]
    elif mine:
        drawn = [d for d, a in zip(drawn, mine) if part and a["id"] != part]
    if not drawn and labelled and not automatic:
        drawn = [(start[0], "", 0)]
    _keep(conn, doc["id"], start, end, labelled, mine, drawn, reviewing.moment())
    return of(conn, [item])


def said_at(conn: sqlite3.Connection, document_id: int, start: Position, end: Position, text: str) -> str:
    """When something was last said of the figure of a caption, which the tablet has here with this text; empty if nothing was."""
    place = _located(conn, document_id, start, end, text) or (start, end)
    return max((d["at"] for d in dates(conn, document_id) if d["text"] == text and _span(d) == place), default="")


def take(conn: sqlite3.Connection, document_id: int, start: Position, end: Position, text: str, alone: bool, areas: Optional[Sequence[Tuple[int, Sequence[float]]]], at: str) -> bool:
    """
    What was said in the tablet of the figure of a caption, in the place of what there is: its areas, none if it was taken off, or None for the one that
    the program finds. `alone` is of a passage that is no caption to it. False is that it has no place here, as in another file; it is noted all the same,
    for the tablet to forget it.
    """
    place, drawn = _located(conn, document_id, start, end, text), []
    try:
        if place:
            drawn = [(num, json.dumps(box), turn) for num, box, turn in (_drawing(conn, document_id, *place, area) for area in areas or ())]
    except ValueError:
        place = None
    if not place:
        _date(conn, document_id, start, end, text, at)
        return False
    mine = [a for a in _areas(conn, document_id, [place[0][0]]) if _span(a) == place]
    labelled = mine[0]["labelled"] if mine else int(not alone)
    if areas is not None and not drawn and labelled:
        drawn = [(place[0][0], "", 0)]
    _keep(conn, document_id, *place, labelled, mine, drawn, at)
    return True


def _keep(conn: sqlite3.Connection, document_id: int, start: Position, end: Position, labelled: int, mine: Sequence[Dict[str, Any]], drawn: Sequence[Tuple[int, str, int]], at: str) -> None:
    """Puts what is said now of a caption in the place of what was (`mine`)."""
    conn.executemany("DELETE FROM figure_areas WHERE id = ?", [(a["id"],) for a in mine])
    text = _text(conn, document_id, start, end)
    conn.executemany(
        "INSERT INTO figure_areas (document_id, start_page, start_pos, end_page, end_pos, text, labelled, page_num, box_json, turn) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(document_id, *start, *end, text, labelled, *d) for d in drawn],
    )
    _date(conn, document_id, start, end, text, at)


def _date(conn: sqlite3.Connection, document_id: int, start: Position, end: Position, text: str, at: str) -> None:
    known = [d for d in dates(conn, document_id) if d["text"] == text and _span(d) == (start, end)]
    conn.executemany("DELETE FROM figure_dates WHERE id = ?", [(d["id"],) for d in known])
    # Never earlier than what is known, as the clock of the tablet may be ahead: it would take its own word for the last one.
    conn.execute(
        "INSERT INTO figure_dates (document_id, start_page, start_pos, end_page, end_pos, text, at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (document_id, *start, *end, text, max([at, *(d["at"] for d in known)])),
    )


def _span(row: Dict[str, Any]) -> Tuple[Position, Position]:
    return (row["start_page"], row["start_pos"]), (row["end_page"], row["end_pos"])


def _drawing(conn: sqlite3.Connection, document_id: int, start: Position, end: Position, area: Tuple[int, Sequence[float]]) -> Tuple[int, List[float], int]:
    """The page and the box of what the user drew, inside the page, and how it is read, which is as its caption."""
    num, (x0, y0, x1, y1) = area
    page = next(iter(load_pages(conn, document_id, num, num)), None)
    if not page:
        raise ValueError("O PDF não tem essa página.")
    box = [round(v, 1) for v in (max(0, x0), max(0, y0), min(page.width, x1), min(page.height, y1))]
    if min(box[2] - box[0], box[3] - box[1]) < LEAST:
        raise ValueError("A área é pequena demais. Desenhe um retângulo maior.")
    return num, box, pdf_pictures.turn_of(page, *_on(page, start, end)) if start[0] <= num <= end[0] else 0


def _place(conn: sqlite3.Connection, item: str) -> Tuple[sqlite3.Row, Position, Position]:
    """The file of a highlight or a citation, and where its passage is there."""
    table = "highlights" if item[0] == "h" else "citation_events"
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (int(item[1:]),)).fetchone()
    doc = row and conn.execute("SELECT * FROM documents WHERE id = ?", (row["document_id"],)).fetchone()
    if not doc:
        raise ValueError("Este trecho não existe mais.")
    if item[0] == "c":
        if row["start_page"]:
            return doc, (row["start_page"], row["start_pos"]), (row["end_page"], row["end_pos"])
    elif row["kind"] in highlights.ON_TEXT and doc["format"] == "pdf":
        first = row["page_num"]
        if place := held.placed(row, {p.num: p for p in load_pages(conn, doc["id"], first, first + 1)}, resolve_document(conn, doc)):
            return doc, place.start, place.end
    raise ValueError("Só dá para desenhar a figura em um PDF." if doc["format"] != "pdf" else "Este trecho não tem lugar no texto da página.")


def _text(conn: sqlite3.Connection, document_id: int, start: Position, end: Position) -> str:
    return _written(load_pages(conn, document_id, start[0], end[0]), start, end)


def _written(pages: Sequence[Page], start: Position, end: Position) -> str:
    """The text between two places, as `figure_areas` keeps it. `pages` are those it is in."""
    return "\n".join(p.text[slice(*_on(p, start, end))] for p in pages)


def _areas(conn: sqlite3.Connection, document_id: int, near: Iterable[int]) -> List[Dict[str, Any]]:
    """What the user said of the figures with a caption in these pages, each where its caption is now."""
    rows = conn.execute("SELECT * FROM figure_areas WHERE document_id = ? AND start_page IN (SELECT value FROM json_each(?)) ORDER BY id", (document_id, json.dumps(sorted(near)))).fetchall()
    return [area for area, placed in _moved(conn, document_id, rows) if placed]


def dates(conn: sqlite3.Connection, document_id: int) -> List[Dict[str, Any]]:
    """The captions of a file of whose figures the user said something, and when. One that is not in the text any more is where it was."""
    return [d for d, _ in _moved(conn, document_id, conn.execute("SELECT * FROM figure_dates WHERE document_id = ? ORDER BY id", (document_id,)).fetchall())]


def _moved(conn: sqlite3.Connection, document_id: int, rows: Sequence[sqlite3.Row]) -> List[Tuple[Dict[str, Any], bool]]:
    """Each of these rows with the place of its caption now, and whether it has one."""
    found = []
    for row in map(dict, rows):
        place = _located(conn, document_id, *_span(row), row["text"])
        if place:
            row.update(start_pos=place[0][1], end_pos=place[1][1])
        found.append((row, bool(place)))
    return found


def _located(conn: sqlite3.Connection, document_id: int, start: Position, end: Position, text: str) -> Optional[Tuple[Position, Position]]:
    """Where a caption is now: a new file in the place of the old one may have it a little off."""
    return _seek(load_pages(conn, document_id, start[0], end[0]), start, end, text)


def _seek(pages: Sequence[Page], start: Position, end: Position, text: str) -> Optional[Tuple[Position, Position]]:
    if _written(pages, start, end) == text:
        return start, end
    at = pages[0].text.find(text) if pages and start[0] == end[0] else -1
    return ((start[0], at), (start[0], at + len(text))) if at >= 0 else None


def carry(conn: sqlite3.Connection, document_id: int, old: Sequence[Page], new: Sequence[Page], place: Callable[[Position, Position], Optional[Tuple[Position, Position]]]) -> None:
    """
    Takes what the user said of the figures of a scan to its new text, in which `place` says where a passage of the old one is. A caption goes to the one
    that the program finds there, letter by letter, or its own figure would be shown beside the one the user drew.
    """
    known: Dict[Tuple[Tuple[Position, Position], str], Tuple[Position, Position, int]] = {}
    areas, said = ([dict(r) for r in conn.execute(f"SELECT * FROM {table} WHERE document_id = ? ORDER BY id", (document_id,))] for table in ("figure_areas", "figure_dates"))
    for row in [*areas, *said]:  # the areas first, as they say whether it is a caption
        key = _span(row), row["text"]
        if key in known:
            continue
        there = _seek(old[row["start_page"] - 1:row["end_page"]], *key[0], row["text"])
        now = place(*there) if there else None
        if not now:
            continue
        (first, a), (last, b) = now
        labelled = row.get("labelled", 0)
        for x, y in pdf_pictures.captions(new[first - 1]) if first == last else ():
            if 2 * (min(b, y) - max(a, x)) > (min if labelled else max)(b - a, y - x):
                a, b, labelled = x, y, 1
                break
        known[key] = (first, a), (last, b), labelled
    for row in areas:
        if now := known.get((_span(row), row["text"])):
            conn.execute(
                "UPDATE figure_areas SET start_page = ?, start_pos = ?, end_page = ?, end_pos = ?, text = ?, labelled = ? WHERE id = ?",
                (*now[0], *now[1], _written(new[now[0][0] - 1:now[1][0]], now[0], now[1]), now[2], row["id"]),
            )
    last_said: Dict[Tuple[Position, Position], str] = {}
    for row in said:  # of one caption only the last word stays: what was a passage and what was a caption may be the same now
        if now := known.get((_span(row), row["text"])):
            conn.execute("DELETE FROM figure_dates WHERE id = ?", (row["id"],))
            last_said[now[:2]] = max(row["at"], last_said.get(now[:2], ""))
    conn.executemany(
        "INSERT INTO figure_dates (document_id, start_page, start_pos, end_page, end_pos, text, at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        [(document_id, *start, *end, _written(new[start[0] - 1:end[0]], start, end), at) for (start, end), at in last_said.items()],
    )


def lost(conn: sqlite3.Connection, work_id: int) -> List[Dict[str, Any]]:
    """What the user drew for captions that are not in the text of their page any more: one for each caption, with the ids of its areas and the page of the first."""
    found: Dict[Tuple[int, Tuple[Position, Position], str], Dict[str, Any]] = {}
    for doc in conn.execute("SELECT id FROM documents WHERE work_id = ? AND status = 'read'", (work_id,)).fetchall():
        for area, placed in _moved(conn, doc["id"], conn.execute("SELECT * FROM figure_areas WHERE document_id = ? ORDER BY id", (doc["id"],)).fetchall()):
            if not placed:
                one = found.setdefault((doc["id"], _span(area), area["text"]), {"ids": [], "page": area["page_num"], "text": " ".join(area["text"].split())[:200], "drawn": bool(area["box_json"])})
                one["ids"].append(area["id"])
    return list(found.values())


def forget(conn: sqlite3.Connection, work_id: int, ids: Sequence[int]) -> None:
    """The user does not want what `lost` gave. It is said now, as whatever is said of a caption, for the tablet not to bring it back."""
    rows = [dict(r) for r in conn.execute("SELECT f.* FROM figure_areas f JOIN documents d ON d.id = f.document_id WHERE d.work_id = ? AND f.id IN (SELECT value FROM json_each(?))", (work_id, json.dumps(ids)))]
    conn.executemany("DELETE FROM figure_areas WHERE id = ?", [(r["id"],) for r in rows])
    for document_id, (start, end), text in {(r["document_id"], _span(r), r["text"]) for r in rows}:
        _date(conn, document_id, start, end, text, reviewing.moment())


def _common(pages: Dict[int, Page], start: Position, end: Position, first: Position, last: Position) -> int:
    """How many letters two passages have in common."""
    a, b = max(start, first), min(end, last)
    return sum(max(0, y - x) for n in range(a[0], b[0] + 1) if n in pages for x, y in [_on(pages[n], a, b)]) if a < b else 0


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
            found.append(_figure(page.num, f["box"], f["turn"], page.num, f["caption"]))
    return found


def _figure(num: int, box: Sequence[float], turn: int, caption_page: int, caption: Sequence[int]) -> Dict[str, Any]:
    width, height = [round((box[n + 2] - box[n]) * PIXELS) for n in ((1, 0) if turn else (0, 1))]
    return {
        "at": caption[0], "inline": False, "width": width, "height": height, "alt": "", "name": "",
        "page": num, "box": list(box), "turn": turn, "caption_page": caption_page, "caption": list(caption), "part": None, "automatic": False,
    }


def _drawn(area: Dict[str, Any], automatic: bool) -> List[Dict[str, Any]]:
    """The figure as the user drew it, and whether the program would find one by itself."""
    if not area["box_json"]:
        return []
    figure = _figure(area["page_num"], json.loads(area["box_json"]), area["turn"], area["start_page"], (area["start_pos"], area["end_pos"]))
    return [{**figure, "part": area["id"], "automatic": automatic}]
