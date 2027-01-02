"""The text of each work, with its references as its own system writes them, and its PDF.

In the texts, and in what is made here, a work is called by its key and its page:

  @serrado:~     the whole reference, or the short one after the first time, in a note; the author, the year and the page where the system is by author and date
  @@serrado:~    only the year and the page, after the name of the author
  ~ 212 = =1     the page: any of that work, this one, that of the nearest quotation of it, that of what the work is known for saying (`Work.says`)

So the pages that are cited exist, and what is quoted is in them: the books are set twice, as only the first time says what is in each page.
`^[...]` is a note, `# ` begins a chapter and `! ` a figure.
"""

import random
import re
from pathlib import Path
from typing import Callable, Dict, List, Tuple

import pymupdf
from library import ABSENT, EVERY, HEADINGS, LEADS, NOTICE, QUOTED, SENTENCES, SOURCES, WORKS, Work
from press import Chapter, Figure, Paragraph, printed, stage_plan

TEXTS = Path(__file__).resolve().parent / "texts"
FIRST = 12  # the number of the page where the text of every work begins
REFERENCE = re.compile(r"(@@?)(\w+):(~|=\d?|\d+)")
QUOTE = re.compile(r"“([^”]+)”")
# In Portuguese, those that write `STANNICK, Comedy, p. 14`, and not `op. cit.`. The program takes some of these for the name of somebody: a mistake to correct.
SHORT_TITLES = ("restelo", "vidigueira")
SEED = "cotejo"  # with another, the books are others
Pages = Dict[str, Dict[int, str]]  # of each work, what is in each page, by the number printed on it


def _flat(text: str) -> str:
    return " ".join(text.split()).casefold()


def _inverted(author: str) -> str:
    names = author.split()
    return f"{names[-1].upper()}, {' '.join(names[:-1])}"


def listed(w: Work) -> str:
    """Its entry in a list of references, by ABNT, or as Chicago has it where the system is by author and date."""
    *_, organiser = w.volume.rpartition(", ")
    book = w.volume[:-len(organiser) - 2]
    if w.kind == "article":
        volume, number = w.volume.split(", ")
        return f"{_inverted(w.author)}. {w.title}. *{w.publisher}*, {w.place}, v. {volume}, n. {number}, p. 12-20, {w.year}."
    if w.kind == "chapter":
        return f"{_inverted(w.author)}. {w.title}. In: {_inverted(organiser)} (org.). *{book}*. {w.place}: {w.publisher}, {w.year}. p. 12-20."
    return f"{_inverted(w.author)}. *{w.title}*. {w.place}: {w.publisher}, {w.year}."


def _listed_in_english(w: Work) -> str:
    names = w.author.split()
    title = f"“{w.title}.” *{w.publisher}* {w.volume.split(', ')[0]}: 12–20." if w.kind == "article" else f"*{w.title}*. {w.place}: {w.publisher}."
    return f"{names[-1]}, {' '.join(names[:-1])}. {w.year}. {title}"


def _whole(w: Work, language: str, page: int) -> str:
    """The first time that a note cites it."""
    if language == "pt":
        return re.sub(r"(?:, p\. 12-20)?, (\d{4})\.(?: p\. 12-20\.)?$", rf", \1, p. {page}", listed(w))
    if w.kind == "article":
        volume, number = w.volume.split(", ")
        return f"{w.author}, “{w.title},” *{w.publisher}* {volume}, no. {number} ({w.year}): {page}"
    if w.kind == "chapter":
        book, organiser = w.volume.rsplit(", ", 1)
        return f"{w.author}, “{w.title},” in *{book}*, ed. {organiser} ({w.place}: {w.publisher}, {w.year}), {page}"
    return f"{w.author}, *{w.title}* ({w.place}: {w.publisher}, {w.year}), {page}"


def _short(w: Work, language: str, page: int, titled: bool) -> str:
    if language == "pt" and not titled:
        return f"{w.surname.upper()}, *op. cit.*, p. {page}"
    if language == "pt":
        return f"{w.surname.upper()}, *{w.short}*, p. {page}"
    return f"{w.surname}, {f'*{w.short}*' if w.kind == 'book' else f'“{w.short},”'}{',' if w.kind == 'book' else ''} {page}"


class Writer:
    """Puts the references in the text of one work. Without `pages` the numbers are only as wide as they will be."""

    def __init__(self, name: str, language: str, system: str, pages: Pages):
        self.name, self.language, self.system, self.pages = name, language, system, pages
        self.seen: List[str] = []
        self.last = ""  # the only work of the note before, for an ibidem
        self.asked = 0

    def page(self, key: str, said: str, before: str, after: str = "") -> int:
        self.asked += 1
        if said.isdigit():
            return int(said)
        if key in ABSENT:
            return random.Random(f"{SEED} {self.name} {self.asked}").randint(21, 240)
        there = self.pages.get(key)
        if there is None:
            return 15
        if said == "~":
            return random.Random(f"{SEED} {self.name} {self.asked}").choice(sorted(there)[:-1])
        quoted = [EVERY[key].says[int(said[1:]) - 1]] if said[1:] else [*reversed(QUOTE.findall(before)), *QUOTE.findall(after)]
        found = [n for q in quoted for n, text in there.items() if _flat(q.rstrip(",.")) in text]
        if not found:
            raise ValueError(f"{self.name}: none of {quoted} is in {key}")
        return found[0]

    def note(self, text: str, before: str) -> str:
        cited = [m[2] for m in REFERENCE.finditer(text)]
        alone = bool(re.fullmatch(rf"{REFERENCE.pattern}\.", text))

        def one(m: "re.Match[str]") -> str:
            key, page = m[2], self.page(m[2], m[3], before)
            if alone and self.last == key:
                return f"Ibidem, p. {page}" if self.language == "pt" else f"Ibid., {page}"
            if key in self.seen:
                return _short(EVERY[key], self.language, page, self.name in SHORT_TITLES)
            self.seen.append(key)
            return _whole(EVERY[key], self.language, page)

        done = REFERENCE.sub(one, text)
        self.last = cited[0] if alone else ""
        return done

    def text(self, text: str) -> str:
        """What cites by author and date."""
        def one(m: "re.Match[str]") -> str:
            w, page = EVERY[m[2]], self.page(m[2], m[3], text[:m.start()], text[m.end():])
            if m[2] not in self.seen:
                self.seen.append(m[2])
            if self.language == "pt":
                return f"{'' if m[1] == '@@' else f'{w.surname}, '}{w.year}, p. {page}"
            return f"{'' if m[1] == '@@' else f'{w.surname} '}{w.year}, {page}"

        return REFERENCE.sub(one, text)


def _written(key: str) -> List[Tuple[str, List[str]]]:
    """The chapters of a work with a text of its own."""
    chapters: List[Tuple[str, List[str]]] = []
    for line in (TEXTS / f"{key}.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            chapters.append((line[2:], []))
        elif line.strip():
            chapters[-1][1].append(line)
    return chapters


def _made(key: str) -> List[Tuple[str, List[str]]]:
    """The chapters of the others, from the sentences that they share. What each one is known for saying is only in it."""
    w, rnd = WORKS[key], random.Random(f"{SEED} {key}")
    bank = SENTENCES[w.language]
    own = rnd.sample(bank[w.shelf], len(bank[w.shelf]))
    others = [s for shelf, all_ in bank.items() if shelf != w.shelf for s in all_]
    rest = rnd.sample(others, len(others))
    plain, quoted = ([*rnd.sample(x, len(x))] for x in (LEADS[w.language], QUOTED[w.language]))
    cites = w.cites.split()
    chapters, called = [], 0
    headings = HEADINGS[w.language][w.shelf] if w.kind != "article" else HEADINGS[w.language][w.shelf][:2]
    for c, heading in enumerate(headings):
        paragraphs = []
        many = 4 if len(cites) > 3 else 3  # who has few to cite is not who cites most, whom the map of authors opens with
        for p in range(many):
            said = [f"{w.says[c]}."] if c < 2 and p == (len(key) + c) % many else []  # not in the same place in all
            for _ in range(2):
                said.append((own or rest).pop())
            for _ in range(rnd.choice((1, 2, 2))):
                # Those at the beginning of its list are cited most.
                cited = EVERY[cites[min(int(rnd.expovariate(0.45)), len(cites) - 1)] if called >= len(cites) else cites[called]]
                name = next(k for k, v in EVERY.items() if v is cited)
                called += 1
                if cited.says[0] and rnd.random() < 0.3:
                    lead, page = quoted[called % len(quoted)].format(q=rnd.choice(cited.says), n=cited.surname), "="
                else:
                    lead, page = plain[called % len(plain)].format(n=cited.surname), "~"
                if w.system == "year":
                    said.append(lead.replace(cited.surname, f"{cited.surname} (@@{name}:{page})", 1))
                elif cited.says[0] and cited.cites and rnd.random() < 0.12:
                    first = EVERY[cited.cites.split()[0]]
                    by = f"{first.author}, *{first.title}*, {first.year}, apud" if w.language == "pt" else f"{first.author}, *{first.title}* ({first.year}), quoted in"
                    said.append(f"{lead}^[{by} @{name}:~.]")
                else:
                    said.append(f"{lead}^[@{name}:{page}.]")
            if rnd.random() < (0.3 if w.system == "year" else 0.6):
                source = rnd.choice(SOURCES[w.language]).format(n=rnd.choice((2, 3, 7, 9, 14, 17)), d=rnd.choice((7, 9, 12, 14, 19, 21)), y=rnd.choice((1867, 1868, 1871, 1872, 1873, 1874)))
                said.append(f"{rest.pop()}^[{source}.]" if w.system != "year" else f"{rest.pop()[:-1]} ({source}).")
            paragraphs.append(" ".join(said).replace("..", "."))
        chapters.append((heading, paragraphs))
    return chapters


def split_notes(text: str) -> Tuple[List[str], List[str]]:
    """The pieces of a paragraph, and the notes between them."""
    pieces = re.split(r"\^\[((?:[^\[\]]|\[[^\]]*\])*)\]", text)
    return pieces[::2], pieces[1::2]


def _set(key: str, pages: Pages) -> bytes:
    w = WORKS[key]
    writer, number, at_end, chapters = Writer(key, w.language, w.system, pages), 0, [], []
    for heading, paragraphs in _written(key) if (TEXTS / f"{key}.txt").exists() else _made(key):
        content: List = []
        for text in paragraphs:
            if text.startswith("! "):
                content.append(Figure(stage_plan(), text[2:]))
                continue
            pieces, notes = split_notes(writer.text(text) if w.system == "year" else text)
            whole, foot = pieces[0], {}
            for note, piece in zip(notes, pieces[1:]):
                number += 1
                foot[number] = writer.note(note, whole)
                whole += f"^{number}^{piece}"
            at_end += [Paragraph(f"{n}. {t}", small=True) for n, t in foot.items()] if w.system == "end" else []
            content.append(Paragraph(whole, {} if w.system == "end" else foot))
        chapters.append((heading, content))
    if at_end:
        chapters.append(("Notas" if w.language == "pt" else "Notes", at_end))
    if w.system == "year":
        form: Callable[[Work], str] = listed if w.language == "pt" else _listed_in_english
        entries = sorted((form(EVERY[k]) for k in writer.seen), key=str.casefold)
        chapters.append(("Referências" if w.language == "pt" else "References", [Paragraph(e, small=True) for e in entries]))
    where = {"book": f"{w.place}: {w.publisher}, {w.year}", "article": f"{w.publisher}, {w.place}, {w.volume}, {w.year}", "chapter": f"{w.volume.rsplit(', ', 1)[0]}. {w.place}: {w.publisher}, {w.year}"}[w.kind]
    return printed(w.title.split(":")[0], [w.title.split(": ")[0], w.author, *([w.title.split(": ")[1]] if ":" in w.title else []), where, NOTICE[w.language]], chapters, FIRST)


def _read(content: bytes) -> Dict[int, str]:
    """What is in each page, by its number. The words that a line broke are not: nothing is hyphenated here."""
    with pymupdf.open(stream=content) as doc:
        pages = {FIRST - 1 + n: _flat(page.get_text()) for n, page in enumerate(doc) if n}
    after = [n for n, text in pages.items() if re.match(r"(?:notas|notes|refer[êe]nc\w+) ", text)]  # nobody cites those
    return {n: text for n, text in pages.items() if not after or n < after[0]}


def all_books() -> Tuple[Dict[str, bytes], Pages]:
    """The PDF of every work, and what is in their pages."""
    pages: Pages = {key: _read(_set(key, {})) for key in WORKS}
    books = {key: _set(key, pages) for key in WORKS}
    after = {key: _read(content) for key, content in books.items()}
    for key, w in WORKS.items():  # the numbers that were put in may have moved a line, and nothing else
        assert after[key].keys() == pages[key].keys(), f"{key} has other pages now"
        assert all(any(_flat(said) in text for text in after[key].values()) for said in w.says), f"{key} does not say what it is known for"
    return books, after
