"""What the file of a PDF says under each highlight, and the highlights whose text in Zotero is another.

Zotero keeps in a highlight the text that was there when it was made. When the text of a scan is done again (`services/ocr`, or by hand) the highlight stays
in its place with the old words. `stale` finds those and `highlights.update_texts` brings them up to date, changing nothing but the words and the order.

A text that differs is not always an old one. Zotero and this program do not read a page in the same way: over a library where no file had changed, one
highlight in ten had other spaces, the number of a note or a hyphen. So each is told by what is different:

  small   the letters are the same: spaces, hyphens, signs, the numbers of the notes, a letter of the word beside. Nobody is called to see these, only
          offered them
  doubt   why it should not be changed before the user looks:
            edited    the user wrote it by hand, as what the old file said there was already something else (`highlight_texts`, from `carry.note_texts`)
            unknown   other letters, and the text of the file was not done again since that is noted: it may have been written by hand too
            length    much more text than there was, or much less, as in a table whose columns are read in another order

A file whose text was not done again never opens a space inside a word of the highlight: some PDFs have `mea sures` where the page and Zotero say
`measures`. The hyphens at the end of a line are those the book writes elsewhere (`pages.hyphened`).
"""

import json
import re
import sqlite3
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from itertools import accumulate
from typing import Any, Collection, Dict, FrozenSet, List, Mapping, NamedTuple, Optional, Sequence, Tuple

from app.services import highlights
from app.services.pages import Page, Position, highlight_text, hyphened, load_pages, with_hyphens

Pairs = FrozenSet[Tuple[str, str]]
SHORTER, LONGER = 0.6, 1.6  # of the letters there were, how many are the same passage
EDGE = 3  # letters
SHORT_OF = 0.1  # of the height of a line, how far from the edge of a word a box ends when it leaves out a sign
LETTERS_APART = 12  # in a few words, less than these say nothing of the length


class Under(NamedTuple):
    text: str = ""  # ready to be quoted
    with_numbers: str = ""  # the same, with the numbers that call the notes, which Zotero keeps
    start: Optional[Position] = None


def text_under(highlight: Any, pages: Mapping[int, Page], pairs: Pairs = frozenset()) -> Under:
    """
    What is under a highlight, given the pages it may be on, with their hyphens told apart (`with_hyphens`). Each page is read by itself: in a file that
    was only opened, nobody has said where its running head and its notes are.
    """
    texts, start = ["", ""], None
    for num in (highlight["page_num"], highlight["page_num"] + 1):
        at = highlights.place_on(highlight, pages[num], None) if num in pages else None
        if not at or at.get("end", 0) <= at.get("start", 0):
            continue
        first, last = _within(highlight["text"], pages[num], at)
        start = start or (num, first)
        for n in (0, 1):
            texts[n] = _joined(texts[n], highlight_text([pages[num]], (num, first), (num, last), markers=bool(n)), pairs)
    return Under(*texts, start)


def _within(said: str, page: Page, at: Mapping[str, Any]) -> Tuple[int, int]:
    """Where a highlight begins and ends in a page, without the signs of its first and last words that it left out: neither its text has one there, nor its boxes go so far."""
    start, end, said = at["start"], at["end"], said.strip()
    text = page.text[start:end]
    for at_end in (False, True):
        signs = len(re.search(r"\W*$" if at_end else r"^\W*", text)[0])
        word = next((w for w in page.words if (w.start < end <= w.end if at_end else w.start <= start < w.end)), None)
        if not signs or signs == len(text) or not word or not said or not said[-1 if at_end else 0].isalnum():
            continue
        over = [b for b in at["boxes"] if b[1] - 1 <= (word.y0 + word.y1) / 2 <= b[3] + 1 and min(b[2], word.x1) > max(b[0], word.x0)]
        if over and (word.x1 - max(b[2] for b in over) if at_end else min(b[0] for b in over) - word.x0) > SHORT_OF * (word.y1 - word.y0):
            start, end = (start, end - signs) if at_end else (start + signs, end)
    return start, end


def _joined(text: str, more: str, pairs: Pairs) -> str:
    """What goes on in the next page, where a word may be split."""
    word, rest = re.search(r"([^\W\d_]+)-$", text), re.match(r"[^\W\d_]+", more)
    if word and rest and (word[1].lower(), rest[0].lower()) in pairs:
        return text + more
    return text[:-1] + more if word and more[:1].islower() else f"{text} {more}".strip()


def letters(text: str) -> str:
    """Only letters and digits, whatever the accents, the ligatures and the raised letters: `nº` is `no`."""
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKD", text)).lower()


def _alike(a: str, b: str) -> bool:
    """Whether two texts have the same letters, but for one or two at the ends: a highlight often takes some of the word beside it, or the number of a note."""
    return a == b or 0 < abs(len(a) - len(b)) <= EDGE < min(len(a), len(b)) / 2 and (a in b or b in a)


def says(said: str, under: Under) -> bool:
    """Whether a text is that of the file, letter by letter. In any order, as Zotero sometimes mixes up those of two words that touch each other."""
    old, both = letters(said), (letters(under.text), letters(under.with_numbers))
    return any(_alike(old, new) or Counter(old) == Counter(new) for new in both)


def compared(old: str, new: str) -> Tuple[List[Tuple[str, bool]], List[Tuple[str, bool]]]:
    """Two texts in stretches of whole words, each with whether the other has it too."""
    a, b = old.split(), new.split()
    ours: List[Tuple[str, bool]] = []
    theirs: List[Tuple[str, bool]] = []
    for kind, i, j, k, m in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        for side, words in ((ours, a[i:j]), (theirs, b[k:m])):
            if words:
                side.append((" ".join(words), kind == "equal"))
    return ours, theirs


def _closed_up(said: str, text: str) -> str:
    """The text of the file, without the spaces that it has inside a word that the highlight has whole."""
    a, b = said.split(), text.split()
    words: List[str] = []
    for kind, i, j, k, m in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if kind != "replace" or m - k < 2:
            words += b[k:m]
            continue
        old, new = "".join(a[i:j]), "".join(b[k:m])
        ends = set(accumulate(map(len, a[i:j])))
        cuts = list(accumulate(map(len, b[k:m])))
        for x, y, n in SequenceMatcher(None, old, new, autojunk=False).get_matching_blocks():
            cuts = [c for c in cuts if not (y < c < y + n and x + c - y not in ends)]
        words += [new[c:d] for c, d in zip([0, *cuts], cuts)]
    return " ".join(words)


# --------------------------------------------------------------------------- those that say something else


class Stale(NamedTuple):
    row: sqlite3.Row
    text: str
    sort_index: str
    small: bool
    doubt: str  # '' | edited | unknown | length
    noted: Optional[Dict[str, Any]]  # what `highlight_texts` has of it


# By document and reading of it: what is under each highlight, with what it was found from; None when the two say the same.
_known: Dict[int, Tuple[int, Dict[str, Tuple[Tuple[Any, ...], Optional[Tuple[Under, str, str]]]]]] = {}


def stale(conn: sqlite3.Connection, work_id: int, only: Optional[Collection[int]] = None) -> Tuple[List[Stale], int]:
    """The highlights of the PDFs of a work whose text is not that of the file, in reading order, and how many others there are. `only` are the ids to look at."""
    found: List[Stale] = []
    same = 0
    for doc in conn.execute("SELECT id, readings FROM documents WHERE work_id = ? AND format = 'pdf' ORDER BY is_main DESC, id", (work_id,)).fetchall():
        marks = [
            m for m in conn.execute(
                """SELECT * FROM highlights WHERE document_id = ? AND kind IN ('highlight', 'underline') AND embedded = 0 AND page_num > 0 AND TRIM(text) != ''
                   ORDER BY page_num, sort_index, id""", (doc["id"],),
            ) if only is None or m["id"] in only
        ]
        noted = {
            r["zotero_key"]: dict(r)
            for r in conn.execute("SELECT * FROM highlight_texts WHERE zotero_key IN (SELECT zotero_key FROM highlights WHERE document_id = ?)", (doc["id"],))
        }
        for m, now in _under(conn, doc, marks, noted):
            if now is None:
                same += 1
            elif now[1]:
                under, text, sort_index = now
                found.append(Stale(m, text, sort_index, *_told(m["text"], text, under, noted.get(m["zotero_key"])), noted.get(m["zotero_key"])))
    return found, same


def _under(conn: sqlite3.Connection, doc: sqlite3.Row, marks: Sequence[sqlite3.Row], noted: Mapping[str, Any]) -> List[Tuple[sqlite3.Row, Optional[Tuple[Under, str, str]]]]:
    """Each highlight, with None if the file says the same, or what it says, the text it would have and its order. That text is empty when there is none under it."""
    reading, known = _known.get(doc["id"], (-1, {}))
    if reading != doc["readings"]:
        known = {}
        _known[doc["id"]] = doc["readings"], known
    looks = {m["zotero_key"]: (m["text"], m["page_num"], m["position_json"], m["sort_index"], m["zotero_key"] in noted) for m in marks}
    missing = [m for m in marks if known.get(m["zotero_key"], (None,))[0] != looks[m["zotero_key"]]]
    if missing:
        read = load_pages(conn, doc["id"])
        if not read:
            return []
        pairs = hyphened(p.text for p in read)
        wanted = {n for m in missing for n in (m["page_num"], m["page_num"] + 1)}
        pages = {p.num: with_hyphens(p, pairs) for p in read if p.num in wanted}
        for m in missing:
            key, under = m["zotero_key"], text_under(m, pages, pairs)
            text = under.text if key in noted else _closed_up(m["text"], under.text)
            order = m["sort_index"]
            if under.start and under.start[0] == m["page_num"]:
                order = highlights._placed(pages[m["page_num"]], under.start[1], json.loads(m["position_json"]))["sort_index"]
            known[key] = looks[key], None if text == " ".join(m["text"].split()) else (under, text, order)
    return [(m, known[m["zotero_key"]][1]) for m in marks]


def _told(said: str, text: str, under: Under, noted: Optional[Mapping[str, Any]]) -> Tuple[bool, str]:
    """Whether only small things change, and why the user should look before."""
    old, new = letters(said), letters(text)
    small = _alike(old, new) or _alike(old, letters(under.with_numbers))
    if noted and (noted["edited"] or noted["said"] != said):
        return small, "edited"
    if small:
        return True, ""
    if not noted and not says(said, under):
        return False, "unknown"
    apart = abs(len(new) - len(old)) > LETTERS_APART and not SHORTER <= len(new) / max(len(old), 1) <= LONGER
    return False, "length" if apart else ""


def of_work(conn: sqlite3.Connection, work_id: int) -> Dict[str, Any]:
    """The same for the screen, each with both texts compared."""
    found, same = stale(conn, work_id)
    changed = []
    for s in found:
        was, now = compared(s.row["text"], s.text)
        changed.append({"id": s.row["id"], "page_num": s.row["page_num"], "color": s.row["color"], "was": was, "now": now, "small": s.small, "doubt": s.doubt})
    return {"changed": changed, "same": same}
