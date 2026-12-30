"""The name of a citation for what is kept outside the program, as a card in a drawing.

The ids of citations change when a work is read again, so a card says where the program read it: `<page>.<offset>.<sum>.<note>`, of the first of its origins
(`corrections.py`), which an exchange of the text or a correction of what is cited does not take away. `sum` is that of the reference as it was read, and ends
in `v` when the source is quoted in another work, as both come from the same reference. The reader for Android makes the same name (`nameOf`, in `src/links.ts` of
`cotejo-android`). Such names are in the drawings of the user: never change their shape.
"""

import json
import re
import sqlite3
from typing import Any, Dict, Mapping, Optional, Tuple

NAME_RE = re.compile(r"(\d{1,6})\.(\d{1,9})\.([0-9a-f]{8})(v?)\.(.{0,40})", re.S)
NAME = r"^\d{1,6}\.\d{1,9}\.[0-9a-f]{8}v?\.[^\r\n]{0,40}$"


def _sum(raw: str) -> str:
    """FNV-1a: short, and easy to make the same in the reader."""
    h = 0x811C9DC5
    for byte in raw.encode("utf-8"):
        h = (h ^ byte) * 0x01000193 & 0xFFFFFFFF
    return f"{h:08x}"


def name_of(row: Mapping[str, Any]) -> str:
    """`row` is one of `citation_events`."""
    origin = next(iter(json.loads(row["origins_json"])), None) or {"page": row["page_num"], "pos": row["end_pos"], "note": "", "raw": ""}
    return f"{origin['page']}.{origin['pos']}.{_sum(origin['raw'])}{'v' if row['via_source_id'] else ''}.{origin['note'][:40]}"


def find(conn: sqlite3.Connection, name: str, file: str) -> Optional[Dict[str, Any]]:
    """Where a citation is now, `file` being the key of its file in Zotero. `citation` is None when it is not here any more and its file is."""
    doc = conn.execute("SELECT id, work_id FROM documents WHERE zotero_key = ? AND zotero_key != ''", (file,)).fetchone()
    if not doc:
        return None
    said = NAME_RE.fullmatch(name)
    best: Optional[Tuple[Tuple[int, bool, int, int, int], int]] = None
    if said:
        page, pos, total, via, note = int(said[1]), int(said[2]), said[3], bool(said[4]), said[5]
        for r in conn.execute("SELECT id, page_num, end_pos, origins_json, via_source_id FROM citation_events WHERE citing_work_id = ? AND document_id = ?", (doc["work_id"], doc["id"])):
            for origin in json.loads(r["origins_json"]) or [{"page": r["page_num"], "pos": r["end_pos"], "note": "", "raw": ""}]:
                far = abs(origin["page"] - page)
                if far > 1:
                    continue
                mine, same_note = _sum(origin["raw"]), origin["note"][:40] == note
                if same_note and mine == total and not far and origin["pos"] == pos:
                    how = 0
                elif mine == total and origin["raw"]:  # its note may have another number now, and the text of the page, more letters
                    how = 1
                elif same_note and (note or not origin["raw"] and mine == total):  # the reference was read in another way
                    how = 2
                else:
                    continue
                order = (how, bool(r["via_source_id"]) != via, far, abs(origin["pos"] - pos), r["id"])
                if best is None or order < best[0]:
                    best = order, r["id"]
    return {"work_id": doc["work_id"], "document_id": doc["id"], "citation": best[1] if best else None}
