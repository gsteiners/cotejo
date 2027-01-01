"""What each word of a page is, after the readers of `readers.py`. It has no database, and asks nothing to anybody.

The text is that of Tesseract, the only one that says where each line lies. What may change in it:

  - a word, when the two others agree with each other against it: also one that it cut in two, joined to the next or did not see;
  - a word in which the model only reads `l`, `I` or `1` in the place of another of them, or an accent where Windows sees one too: there the picture is
    the same and the language decides;
  - the number of a note, which Tesseract takes for a quotation mark: one other reader is enough, if the note is at the foot of the page (`_foot`);
  - the number of the page, when it does not follow those of the pages around and another reader sees the one that does (`number_pages`);
  - what no other reader sees is dirt on the paper, and goes.

Everything else stays as Tesseract read it, and each difference is a `Doubt`. With only two readers there is no vote, and differences are only doubts.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from statistics import median
from typing import Dict, List, Mapping, NamedTuple, Optional, Sequence, Set, Tuple

from app.services.ocr.tesseract import Line, Seen

Box = Tuple[float, float, float, float]
DASH_RE = re.compile(r"(?<=[—–])(?!\d)")  # a word goes on after a dash, but `1840–50` is one
NUMBER_RE = re.compile(r"^(.*?[^\d])(\d{1,3})(\W{0,2})$")  # the number of a note at the end of a word
NOTE_RE = re.compile(r"\W?(\d{1,3})[.)]?$")  # and at the beginning of the note
CUT_RE = re.compile(r"\w-$")  # a word that goes on in the next line
SMUDGE_RE = re.compile(r"[|~_=\\<>^¦¬{}]+$")
UNSURE, SURE = 60, 90  # what Tesseract itself says of a word, from 0 to 100
LOST = 0.4  # a model that has in common with the page less than this lost itself in it


@dataclass(eq=False)
class Word:
    text: str
    box: Box
    sure: float
    note: int = 0  # the number of a note that ends it, or is all of it: then `text` is what comes before
    after: str = ""  # and this what comes after, as a dash or a comma
    changed: bool = False


@dataclass(eq=False)
class Row:
    box: Box
    slope: float
    offset: float
    size: float
    angle: int
    words: List[Word]


class Doubt(NamedTuple):
    words: List[Word]
    text: str
    model: str
    windows: str
    alone: bool  # nobody reads it as Tesseract does


@dataclass
class Page:
    rows: List[Row]
    doubts: List[Doubt] = field(default_factory=list)
    changes: List[Tuple[str, str]] = field(default_factory=list)  # what it was and what it is
    dropped: List[str] = field(default_factory=list)
    notes: List[int] = field(default_factory=list)  # at its foot
    called: Set[int] = field(default_factory=set)  # of those, the ones whose number is in the text
    edges: List[str] = field(default_factory=list)  # what the model has at the beginning and at the end
    windows: Optional[List[Seen]] = None


@dataclass(eq=False)
class Unit:
    """What is compared: a word, a part of one that has a dash, or one that goes on in the next line."""

    text: str
    words: List[Word]


def letters(text: str) -> str:
    return re.sub(r"[\W_]", "", text).lower()


def _stem(text: str) -> str:
    """Without the number of a note that may be stuck to it."""
    said = letters(text)
    return said.rstrip("0123456789") or said


def _bare(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))


def _plain(text: str) -> str:
    """With letters that are one picture for two, as `ﬁ`, and small numbers, as the others."""
    return re.sub("[ﬀ-ﬆ⁰¹²³⁴-⁹]", lambda m: unicodedata.normalize("NFKC", m[0]), text)


def _pieces(text: str) -> List[str]:
    return [p for p in DASH_RE.split(text) if letters(p)]


def _spoken(text: str) -> List[str]:
    """The words of the model, with those cut at the end of a line made whole."""
    said: List[str] = []
    for line in _plain(text).replace("**", "").splitlines():
        for n, piece in enumerate(p for w in line.split() for p in _pieces(w)):
            if n == 0 and said and CUT_RE.search(said[-1]):
                said[-1] = said[-1][:-1] + piece
            else:
                said.append(piece)
    return said


def _units(rows: Sequence[Row]) -> List[Unit]:
    units: List[Unit] = []
    for row in rows:
        first = True
        for word in row.words:
            for piece in _pieces(word.text):
                if first and units and CUT_RE.search(units[-1].text) and units[-1].words[-1] is not word:
                    units[-1] = Unit(units[-1].text[:-1] + piece, [*units[-1].words, word])
                else:
                    units.append(Unit(piece, [word]))
                first = False
    return units


def _over(a: Sequence[float], b: Sequence[float]) -> bool:
    """Whether two boxes are of the same word, or one of a piece of the other."""
    across, down = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return down > 0.4 * min(a[3] - a[1], b[3] - b[1]) and across > 0.6 * min(a[2] - a[0], b[2] - b[0])


def swap(ours: str, theirs: str) -> str:
    """Another word between the punctuation of the first, which Tesseract reads better."""
    around, inside = re.match(r"([\W_]*).*?([\W_]*)$", ours, re.S), re.match(r"[\W_]*(.*?)[\W_]*$", theirs, re.S)
    after = around[2][1:] if around[2][:1] in ("'", "’") and re.search("['’]", inside[1]) else around[2]  # it lost the `s` of `sunset’s`
    return around[1] + inside[1] + after


def halves(text: str, first: int) -> Tuple[str, str]:
    """A word cut where it has had that many letters, as at the end of a line."""
    at = next((n + 1 for n, _ in enumerate(text) if len(letters(text[:n + 1])) == first), len(text))
    return text[:at].rstrip("-") + "-", text[at:].lstrip("-")


def _alike(ours: str, theirs: str, windows: Sequence[str]) -> bool:
    a, b = re.sub(r"[\W_]", "", ours), re.sub(r"[\W_]", "", theirs)
    if a == b or not re.search(r"[^\W\d_]{2}", b) or re.search(r"\d", b):
        return False
    if re.sub("[lI1]", "l", a) == re.sub("[lI1]", "l", b):
        return True
    return _bare(a) == _bare(b) and any(_bare(letters(w)) == _bare(a).lower() and _bare(w) != w for w in windows)


def _foot(rows: Sequence[Row]) -> Tuple[List[int], List[Row]]:
    """The numbers of the notes at the foot of the page, and the rows where each begins."""
    begin = [(int(m[1]), r) for r in rows if len(r.words) > 1 and (m := NOTE_RE.match(r.words[0].text)) and re.match(r"\W*[^\W\d]", r.words[1].text)]
    # They go up by one, or a few where some are lost: a year may begin a line too, and the head of the page has its number beside a title. Of two such lists, the last.
    best: List[Tuple[int, Row]] = []
    for end in range(len(begin), 0, -1):
        chain = [begin[end - 1]]
        for n, r in reversed(begin[:end - 1]):
            if 0 < chain[0][0] - n <= 3:
                chain.insert(0, (n, r))
        if len(chain) > len(best):
            best = chain
    if len(best) == 1 and best[0][1].box[1] <= min(r.box[1] for r in rows):
        return [], []
    return [n for n, _ in best], [r for _, r in best]


def settle(lines: Sequence[Line], windows: Optional[Sequence[Seen]] = None, model: str = "") -> Page:
    """The words of a page. `windows` is None, and `model` empty, when there was no such reader."""
    rows = [Row(l.box, l.slope, l.offset, l.size, l.angle, [Word(_plain(w.text), (w.x0, w.y0, w.x1, w.y1), w.sure) for w in l.words]) for l in lines]
    page = Page(rows, windows=None if windows is None else list(windows))
    seen: Dict[int, List[Seen]] = {}
    for r in rows:
        beside = [v for v in windows or () if v.y0 < r.box[3] and v.y1 > r.box[1]]
        seen.update((id(w), [v for v in beside if _over((v.x0, v.y0, v.x1, v.y1), w.box)]) for w in r.words)
    said = _spoken(model)
    units = _units(rows)
    if said:
        match = SequenceMatcher(None, [_stem(u.text) for u in units], [_stem(s) for s in said], autojunk=False)
        if sum(b.size for b in match.get_matching_blocks()) < LOST * min(len(units), len(said)):
            said = []
    page.edges = said[:3] + said[-3:]
    page.notes, starts = _foot(rows)
    judge = _Judge(page, seen, starts, said, windows is not None)
    if said:
        for kind, i, j, k, m in match.get_opcodes():
            judge.stretch(units[i:j], said[k:m])
        judge.add_missed(rows)
    else:
        for u in units:
            judge.without_model(u)
    judge.smudges()
    for row in rows:
        row.words = [w for w in row.words if w.text or w.note]
    page.rows = [r for r in rows if r.words]
    return page


class _Judge:
    def __init__(self, page: Page, seen: Dict[int, List[Seen]], starts: Sequence[Row], said: Sequence[str], has_windows: bool):
        self.page, self.seen, self.starts = page, seen, starts
        self.model, self.has_windows = set(map(letters, said)), has_windows
        self.row_of = {id(w): r for r in page.rows for w in r.words}
        self.missed: List[Tuple[Optional[Word], List[str]]] = []  # what the model has and Tesseract does not, after which word
        self.last: Optional[Word] = None

    def windows(self, unit: Unit) -> List[str]:
        return list(dict.fromkeys(_plain(v.text) for w in unit.words for v in self.seen[id(w)]))

    def joined(self, words: Sequence[Word]) -> str:
        """What Windows has over many words, each of its own once."""
        found = {id(v): v for w in words for v in self.seen[id(w)]}
        return letters("".join(v.text.rstrip("-") for v in found.values()))

    def _in_notes(self, word: Word) -> bool:
        """Below the beginning of a note, in the same column."""
        row = self.row_of[id(word)]
        return any(s.box[1] <= row.box[1] + 1 and min(s.box[2], row.box[2]) > max(s.box[0], row.box[0]) for s in self.starts)

    def drop(self, unit: Unit) -> None:
        for w in unit.words:
            self.page.dropped.append(w.text)
            w.text = w.text.replace(unit.text, "", 1) if unit.text in w.text and len(_pieces(w.text)) > 1 else ""

    def doubt(self, units: Sequence[Unit], theirs: str) -> None:
        words = [w for u in units for w in u.words]
        text = " ".join(u.text for u in units)
        windows = " ".join(dict.fromkeys(v for u in units for v in self.windows(u)))
        alone = self.joined(words) != letters(text) and letters(theirs) != letters(text)
        self.page.doubts.append(Doubt(words, text, theirs, windows, alone))

    def change(self, unit: Unit, text: str) -> None:
        self.page.changes.append((unit.text, text))
        first, *others = unit.words
        if others:  # one that goes on in the next line
            first.text, others[0].text = halves(text, len(letters(first.text)))
            others[0].changed = True
        else:
            first.text = first.text.replace(unit.text, text, 1)
        first.changed = True
        unit.text = text

    def note(self, unit: Unit, said: str) -> bool:
        """The number of a note at the end of a word, as another reader sees it: at the foot of the page there is that note, or the third reader sees it too."""
        found, word = NUMBER_RE.match(said), unit.words[-1]
        if not found or word.note or self._in_notes(word) or not word.text.endswith(unit.text[-1:]):
            return False
        number, before = int(found[2]), found[1]
        # What Tesseract made of the number is a few signs or letters after the word: `novels.”'s` for `novels.”15`.
        ours, theirs = letters(unit.text), letters(before)
        if number in self.page.called or not theirs or not ours.startswith(theirs) or len(ours) - len(theirs) > 3 or not re.search(r"[\W_]$", before) and not theirs.isalpha():
            return False
        if number not in self.page.notes:  # `p.12` is no note: only what Tesseract could not read, and the two others did
            if not (self.model and self.has_windows and len(theirs) > 2 and theirs.isalpha() and ours != letters(said) == self.joined(unit.words)):
                return False
        end = re.match(r"[\W_]*" + r"[\W_]*".join(map(re.escape, theirs)), unit.text.lower())
        if not end:
            return False
        word.text = word.text[:len(word.text) - (len(unit.text) - end.end())] + re.search(r"[\W_]*$", before)[0]  # what is taken off is all in the last word
        word.after = found[3]
        word.note = number
        self.page.called.add(number)
        return True

    def one(self, unit: Unit, theirs: str) -> None:
        """A word that both have, and whether it stays."""
        self.last = unit.words[-1]
        if self.note(unit, theirs) or letters(unit.text) == letters(theirs):
            return
        near = self.windows(unit)
        text = swap(unit.text, theirs)
        fits = len(unit.words) == 1 or len(letters(text)) == len(letters(unit.text))
        if fits and self.has_windows and self.joined(unit.words) == letters(theirs) or fits and _alike(unit.text, theirs, near):
            self.change(unit, text)
        else:
            self.doubt([unit], theirs)

    def stretch(self, units: List[Unit], said: List[str]) -> None:
        if [_stem(u.text) for u in units] == [_stem(s) for s in said]:
            for u, s in zip(units, said):
                self.one(u, s)
            return
        if units and said and "".join(letters(u.text) for u in units) == "".join(map(letters, said)):
            self._respace(units, said)
            return
        if len(units) != len(said):
            dirt = [u for u in units if self._is_dirt(u)]
            for u in dirt:
                self.drop(u)
            units = [u for u in units if u not in dirt]
        if len(units) == len(said):
            for u, s in zip(units, said):
                self.one(u, s)
            return
        if units and said and self.has_windows and all(len(u.words) == 1 for u in units) and self.joined([u.words[0] for u in units]) == "".join(map(letters, said)):
            self._merge(units, said)  # Windows and the model say the same of all of it
            return
        # Of what is left, each word that Windows confirms has two for it.
        left = [u for u in units if self.joined(u.words) != letters(u.text)]
        if units:
            self.last = units[-1].words[-1]
        if said and (left or not units):
            self.missed.append((self.last, list(said)))
        if left and said:
            self.doubt(left, " ".join(said))
        elif left and self.has_windows:
            for u in left:
                self.doubt([u], "")

    def _is_dirt(self, unit: Unit) -> bool:
        if letters(unit.text) in self.model or any(self.seen[id(w)] for w in unit.words):
            return False
        sure, long = min(w.sure for w in unit.words), len(letters(unit.text)) > 2
        return not (sure >= SURE and long) if self.has_windows else sure < UNSURE and not long

    def _respace(self, units: List[Unit], said: List[str]) -> None:
        """Only the spaces between the words differ."""
        self.last = units[-1].words[-1]
        near = [v for u in units for w in u.words for v in self.seen[id(w)]]
        parts = [letters(v.text) for v in {id(v): v for v in near}.values()]
        if all(len(u.words) == 1 for u in units) and len({id(u.words[0]) for u in units}) == len(units) and parts == [letters(s) for s in said]:
            self._merge(units, said)
        elif len(said) < len(units):
            self.doubt(units, " ".join(said))

    def _merge(self, units: List[Unit], said: List[str]) -> None:
        """Puts what the others read in the place of many words, which become one with their spaces inside."""
        words = [u.words[0] for u in units]
        first = words[0]
        ours = " ".join(u.text for u in units)
        if len({id(self.row_of[id(w)]) for w in words}) > 1 or any(len(_pieces(w.text)) > 1 for w in words):
            pieces = [" ".join(_plain(v.text) for v in self.seen[id(w)]) for w in words]
            if len({id(w) for w in words}) < len(words) or not all(pieces):
                self.doubt(units, " ".join(said))
                return
            self.page.changes.append((ours, " ".join(said)))  # a word with a line in its middle: each piece as Windows sees it
            for w, piece in zip(words, pieces):
                w.text, w.changed = swap(w.text, piece) if not piece.endswith("-") else piece, True
            return
        text = swap(ours, " ".join(said))
        self.page.changes.append((ours, text))
        first.box = (min(w.box[0] for w in words), min(w.box[1] for w in words), max(w.box[2] for w in words), max(w.box[3] for w in words))
        first.text, first.changed = text, True
        self.seen[id(first)] = [v for w in words for v in self.seen[id(w)]]
        for w in words[1:]:
            w.text = ""
        self.last = first

    def without_model(self, unit: Unit) -> None:
        """With two readers there is no vote: only the numbers of the notes, which are at the foot to prove it."""
        own = unit.words[-1]
        near = self.windows(unit)
        if any(self.note(unit, v) for v in (*near, unit.text)):
            return
        if self.has_windows:
            if self._is_smudge(unit) and not self._is_missed(unit):
                self.drop(unit)
            elif own.sure < SURE and self.joined(unit.words) != letters(unit.text):  # Windows is wrong more often: of ten words that Tesseract is sure of and it reads otherwise, nine are right
                self.doubt([unit], "")
        elif own.sure < UNSURE:
            self.doubt([unit], "")

    def _is_smudge(self, unit: Unit) -> bool:
        return not any(self.seen[id(w)] for w in unit.words) and min(w.sure for w in unit.words) < (50 if len(letters(unit.text)) > 2 else UNSURE)

    def _is_missed(self, unit: Unit) -> bool:
        """Windows skips some words too: a whole one in a line that it did read is a doubt, and not dirt."""
        others = [w for w in self.row_of[id(unit.words[0])].words if w not in unit.words and letters(w.text)]
        return bool(re.search(r"^[^\W\d_]{3}", letters(unit.text))) and sum(bool(self.seen[id(w)]) for w in others) > max(2, len(others) / 2)

    def smudges(self) -> None:
        """What is no word: numbers of notes that stand alone, strokes, and all that is read in a picture by who has nobody to check it."""
        words = [w for r in self.page.rows for w in r.words if w.text]
        lost = not self.model and not self.has_windows and words and median(w.sure for w in words) < UNSURE
        for row in self.page.rows:
            for n, w in enumerate(row.words):
                if SMUDGE_RE.match(w.text) or lost and (w.sure < 85 or len(letters(w.text)) < 3):
                    self.page.dropped.append(w.text)
                    w.text = ""
                elif n and (m := re.match(r"(\d{1,3})\W?$", w.text)) and int(m[1]) in self.page.notes and int(m[1]) not in self.page.called and not self._in_notes(w):
                    base = row.box[3] + row.offset + row.slope * (w.box[0] - row.box[0])
                    if not row.angle and base - w.box[3] > 0.15 * row.size:
                        w.text, w.note = "", int(m[1])
                        self.page.called.add(w.note)

    def add_missed(self, rows: List[Row]) -> None:
        """Words that the two others see where Tesseract has none."""
        if not self.has_windows:
            return
        taken = {id(v) for some in self.seen.values() for v in some}
        free = [v for v in self.page.windows or () if id(v) not in taken and letters(v.text)]
        for after, said in self.missed:
            # The two go through the same words, and where they differ in one there is still a word there, if most of the others are the same.
            match = SequenceMatcher(None, [letters(t) for t in said], [letters(v.text) for v in free], autojunk=False)
            many = sum(b.size for b in match.get_matching_blocks()) > max(3, len(said) / 2)
            pairs = [(said[i + n], free[k + n], kind == "equal") for kind, i, j, k, m in match.get_opcodes() if kind == "equal" or many and j - i == m - k for n in range(j - i)]
            for text, v, same in pairs:
                if len(letters(text)) < 2 and not text.isdigit() and not many:
                    continue
                free.remove(v)
                after = self._add(rows, swap(_plain(v.text), text), v, after)
                if not same:
                    self.page.doubts.append(Doubt([after], after.text, text, v.text, True))

    def _add(self, rows: List[Row], text: str, v: Seen, after: Optional[Word]) -> Word:
        """A word where Windows sees it: in a line that is there, or in a new one after the word that comes before it."""
        word = Word(text, (v.x0, v.y0, v.x1, v.y1), UNSURE, changed=True)
        self.page.changes.append(("", text))
        size, middle = (v.y1 - v.y0) * 1.2, (v.y0 + v.y1) / 2
        row = next((r for r in rows if not r.angle and r.box[1] <= middle <= r.box[3] and r.box[0] - 3 * r.size < v.x1 and v.x0 < r.box[2] + 3 * r.size), None)
        if row:
            row.words.insert(next((n for n, w in enumerate(row.words) if w.box[0] > v.x0), len(row.words)), word)
            row.box = (min(row.box[0], v.x0), row.box[1], max(row.box[2], v.x1), row.box[3])
        else:
            row = Row(word.box, 0, 0, size, 0, [word])
            rows.insert(rows.index(self.row_of[id(after)]) + 1 if after else 0, row)
        self.row_of[id(word)] = row
        self.seen[id(word)] = [v]
        return word


# --------------------------------------------------------------------------- the numbers of the pages

ROMAN = ((100, "c"), (90, "xc"), (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i"))
ROMANS: Dict[str, int] = {}


def _roman(number: int) -> str:
    said = ""
    for value, sign in ROMAN:
        while number >= value:
            said, number = said + sign, number - value
    return said


ROMANS.update({_roman(n): n for n in range(1, 100)})


def _numbered(text: str) -> Optional[Tuple[str, int]]:
    said = text.strip(".,|:;-–—[]()").lower()
    return ("a", int(said)) if re.fullmatch(r"\d{1,4}", said) else ("r", ROMANS[said]) if said in ROMANS else None


def _corners(page: Page) -> List[Word]:
    """Where the number of a page is: the first and the last word of its first and of its last line."""
    level = sorted((r for r in page.rows if not r.angle), key=lambda r: r.box[1])
    return list({id(w): w for r in (*level[:1], *level[-1:]) for w in (r.words[0], r.words[-1])}.values())


def number_pages(pages: Dict[int, Page], known: Mapping[int, str] = {}) -> List[Tuple[int, str, str]]:
    """Corrects the number of a page by those around it, if another reader sees the right one, and says which were changed. `known` has the numbers of the pages
    that are not read again, as the program found them."""
    votes: Dict[int, Set[Tuple[str, int]]] = {n: {(kind, n - value) for w in _corners(p) if (found := _numbered(w.text)) for kind, value in [found]} for n, p in pages.items()}
    votes.update({n: {(found[0], n - found[1])} for n, text in known.items() if n not in pages and (found := _numbered(text))})
    changed = []
    for n, page in pages.items():
        around = [v for m in range(n - 12, n + 13) if m != n for v in votes.get(m, ())]
        best = max(set(around), key=lambda v: (around.count(v), v), default=None)
        if not best or around.count(best) < 5 or n - best[1] <= 0 or best in votes[n]:
            continue
        want = str(n - best[1]) if best[0] == "a" else _roman(n - best[1])
        for w in _corners(page):
            near = [v for v in page.windows or () if _over(v[2:6], w.box)]
            by_windows = any(_numbered(v.text) == (best[0], n - best[1]) for v in near)
            by_model = any(_numbered(t) == (best[0], n - best[1]) for t in page.edges) and len(letters(w.text)) <= len(want) + 1 and w.sure < 90
            if len(w.text) <= len(want) + 2 and (best[0] == "r" or not re.search(r"[^\W\d_]{3}", w.text)) and (by_windows or by_model):
                changed.append((n, w.text, want))
                w.text, w.changed = want, True
                break
    return changed
