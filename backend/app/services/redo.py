"""What the user undid, and may do again.

`undone`, in `citation_edits`, `highlight_edits` and `code_edits`, is 0 while an edit is in force, and 1 when it was undone for good. From 2 on, the user undid it
and may do it again, and the number is its turn: the last one undone is the first to come back, so that each finds things as they were when it was undone.

For that to hold, nothing else may happen in between. A new change in a work ends what could be done again there, of its citations and of its highlights, as in
any program, and so does a new reading of its file (`forget`). Undoing and redoing one thing touches only its own number: an edit that comes back is the same
row, with the same id, and is undone again as it was the first time.
"""

import sqlite3
from typing import Any, Dict, Optional, Set


def turn(conn: sqlite3.Connection, work_id: int) -> int:
    """That of what is being undone now in a work. Citations and highlights share the count, as the Reader has one button for both."""
    last = [conn.execute(f"SELECT MAX(undone) FROM {table} WHERE work_id = ?", (work_id,)).fetchone()[0] or 0 for table in ("citation_edits", "highlight_edits")]
    return max(1, *last) + 1


def last_of(conn: sqlite3.Connection, table: str, work_id: int) -> int:
    """The one that is to come back first, of the citations or of the highlights; 0 when there is none."""
    row = conn.execute(f"SELECT id FROM {table} WHERE work_id = ? AND undone > 1 ORDER BY undone DESC LIMIT 1", (work_id,)).fetchone()
    return row[0] if row else 0


def redoable(conn: sqlite3.Connection, work_id: int) -> Optional[Dict[str, Any]]:
    """What redoing would do in a work: `of` is `citations` or `highlights`, and `works` in how many it was undone."""
    row = conn.execute(
        """SELECT * FROM (
             SELECT id, 'citations' AS of, action, undone, CASE WHEN batch THEN (SELECT COUNT(*) FROM citation_edits WHERE batch = e.batch AND undone > 1) ELSE 1 END AS works
             FROM citation_edits e WHERE work_id = :w AND undone > 1
             UNION ALL SELECT id, 'highlights', action, undone, 1 FROM highlight_edits WHERE work_id = :w AND undone > 1)
           ORDER BY undone DESC LIMIT 1""",
        {"w": work_id},
    ).fetchone()
    return {k: row[k] for k in ("id", "of", "action", "works")} if row else None


def forget(conn: sqlite3.Connection, work_id: int) -> None:
    """Nothing undone in this work can be done again. A correction made in many works goes whole, and takes along what was undone in the others."""
    works: Set[int] = set()
    reached = {work_id}
    while reached:
        work = reached.pop()
        works.add(work)
        batches = [r[0] for r in conn.execute("SELECT DISTINCT batch FROM citation_edits WHERE work_id = ? AND undone > 1 AND batch", (work,))]
        for batch in batches:
            reached |= {r[0] for r in conn.execute("SELECT work_id FROM citation_edits WHERE batch = ? AND undone > 1", (batch,))} - works
    conn.executemany("UPDATE citation_edits SET undone = 1 WHERE work_id = ? AND undone > 1", [(w,) for w in works])
    conn.execute("UPDATE highlight_edits SET undone = 1 WHERE work_id = ? AND undone > 1", (work_id,))


def forget_highlights(conn: sqlite3.Connection) -> None:
    """The same of the highlights of every work, when codes went back to other names: what was undone has those of before."""
    conn.execute("UPDATE highlight_edits SET undone = 1 WHERE undone > 1")
