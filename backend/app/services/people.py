"""Who is named in the text of the dissertation, chapter by chapter, and whether the reader was told who they are.

There is no AI and no list of people: a name is a run of capitalised words, and it is of a person (`_Names`) when it

  - comes after a title or an occupation: `general Osório`, `o historiador Robert Darnton`;
  - is a noble title: `visconde do Rio Branco`;
  - begins with a given name, those being the ones the authors cited in the library have;
  - is of an author the dissertation cites, also by the surname alone;
  - or was written by the user (`added`).

A surname alone is of the last one named who has it. The notes and the citations in parentheses do not count, as they name nobody to
the reader, nor the headings. Who is in them is told apart (`_apart`), and changes nothing of what is said of the text.

Who was introduced and is introduced again a little later (`twice`) is found by a narrower rule than that of the first time (`_sure`).

The user says who is not a person (`hidden`), who needs no introduction (`known`) and who may have two (`twice`).
"""

import re
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, NamedTuple, Optional, Set, Tuple

from app.services import vocabulary
from app.services.author_names import given_names
from app.services.citations.author_date import PAREN_RE
from app.services.citations.notes import LO, UP
from app.services.dissertation import Whole, choices, choose, of_chapters, place, read, span
from app.services.manuscript import OPENINGS
from app.services.names import _tokens, compatible, name_tokens, same_person, strip_accents
from app.services.same_people import People, key_of

FAR = 8000  # words without a name after which the reader may not remember it

WORD = rf"(?:[{UP}][{LO}{UP}'’]*(?:-[{UP}{LO}][{LO}]+)?|[{UP}]\.)"
SMALL = r"(?:d[aeo]s?|del?|della|di|van|von|der|la|du|y|d[’'](?=[A-Z]))"
NAME_RE = re.compile(rf"(?<![\w-]){WORD}(?:\s?(?:{SMALL}\s+){{0,2}}{WORD}|\s{SMALL}\s?{WORD}|\s{WORD})*(?![\w])")
NUMERAL_RE = re.compile(r"[IVX]+")

RANKS = (
    r"almirante|vice-almirante|contra-almirante|chefe de (?:esquadra|divisão)|capit(?:ão|ães)(?:[ -]tenente|[ -]de[ -](?:mar[ -]e[ -]guerra|fragata|corveta))?|comandante|comodoro|(?:primeiro|segundo)?[ -]?tenente(?:-coronel)?|"
    r"alferes|general|brigadeiro|coronel|major|marechal|sargento|cabo|soldado|marinheiro|grumete|aprendiz|imperador|imperatriz|rei|rainha|princesa|regente|presidente|governador|ministro|conselheiro|senador|deputado|"
    r"secretário|inspetor|juiz|padre|frei|bispo|papa|cônego|dom|d\.|dona|doutora?|dra?\.|professora?|capelão|cirurgião|médico|menor|menino|órfão|liberto|escravizado|escravo|preto|pardo|contramestre|mestre|barqueiro|oficial"
)
TRADES = (
    r"historiadora?|autora?|sociólog[oa]|antropólog[oa]|filósof[oa]|jurista|escritora?|jornalista|romancista|poeta|economista|cientista|político|abolicionista|memorialista|viajante|naturalista|pesquisadora?|marxista|intelectual|"
    r"educadora?|pedagog[oa]|advogado|fotógrafo|editor|diplomata|estadista|reformador|líder|cronista|biógraf[oa]|geógraf[oa]|crític[oa]"
)
RANK_RE = re.compile(rf"(?<!\w)(?:{RANKS}|{TRADES})\s+$", re.I)
NOBLE_RE = re.compile(rf"(?<!\w)(?:bar(?:ão|onesa)|viscond(?:e|essa)|cond(?:e|essa)|marqu(?:ês|esa)|du(?:que|quesa)|príncipe)\s+(?:d[aeo]s?\s+|d[’'])$", re.I)
WHO_RE = re.compile(rf"(?<!\w)(?:{RANKS}|{TRADES}|filh[oa]|irm[ãa]o?|espos[oa]|viúva|pai|mãe|sobrinho|neto|amigo|discípulo)(?!\w)", re.I)
# What names a ship, a street or a law, and not whoever it was called after.
THING_RE = re.compile(
    r"(?<!\w)(?:navio(?:-escola)?|fragata|corveta|vapor|encouraçado|brigue(?:-barca)?|canhoneira|cruzador|monitor|patacho|iate|USS|HMS|CSS|rua|praça|avenida|largo|cidade|província|vila|estado|porto|baía|cabo|ilhas?|rio|serra|"
    r"escola|colégio|hospital|forte|fortaleza|fundação|editora|livraria|lei|decreto|reforma|gabinete|museu|arquivo|biblioteca|instituto|universidade|companhia|casa|santa casa)\s+(?:d[aeo]s?\s+)?[“\"]?$", re.I)
# Words that begin the names of things.
HEADS = set(
    "guerra marinha armada arsenal companhia companhias escola escolas imperio republica ministerio rio sao santa santo nova novo porto ilha estados estado brasil america congresso camara senado corpo batalha tratado lei leis "
    "decreto codigo constituicao casa imperial real uniao exercito universidade arquivo biblioteca museu instituto revista jornal diario segunda primeira terceira segundo primeiro velho antigo alto baixo norte sul leste oeste atlantico "
    "pacifico europa africa asia deus igreja sociedade fundacao capitulo tabela figura grafico mapa quadro anexo apendice revolucao regencia abolicao independencia conselho comissao departamento secretaria quartel hospital academia "
    "tribunal policia guarda gabinete partido liga associacao confederacao confederados navy war civil united union south north new york royal the house history novembro dezembro janeiro fevereiro marco abril maio junho julho agosto "
    "setembro outubro jan fev mar abr mai jun jul ago set out nov dez historia colegio campanha fabrica minas armas aurora horizonte ordem secretario ajudante geral curador negocios west american academic nossa nosso senhora vossa sua excelencia ordenancas regulamento aviso relatorio relatorios annual report boy naval apprentice mar prata paraguai argentina uruguai portugal inglaterra franca espanha".split()
)
# Words that begin sentences, also in a text that never has them in small letters.
OPENERS = set("segundo conforme para sobre contra em no na nos nas o a os as um uma se que quem quando onde com sem por pelo pela ao mesmo ele ela eles elas isso isto esse essa este esta nem ou e de do da entre todavia".split())
# A capital after one of these is only the beginning of a sentence.
STARTS_RE = re.compile(r"(?:^|[.!?…:]\s+|[“\"«]\s*|[.!?…][”\"»]\s+|\)\s+(?=\S)|—\s*)$")
TOLD_AFTER_RE = re.compile(
    r"\s*,\s+(?:(?:que|cuj[oa]s?|quem|filh[oa]|nascid[oa]|conhecid[oa]|então|à época|na época|antig[oa]|futur[oa]|também)\b|(?:um|uma|o|os|as)\s|a\s(?!partir|fim|princípio|rigor|bordo|respeito|despeito)|"
    rf"(?!(?:el[ea]s?|e|mas|em|no|na|nos|nas|por|para|ao|à|às|aos|como|com|sem|segundo|ou|nem|porém|entretanto|contudo|quando|onde|embora|ambos|já|de|do|da|sobre|entre|se|assim|todavia|portanto|ainda|depois|antes|logo|pois|cf|p|ver|v)\b)[{LO}][{LO}-]+(?:\s[{LO}][{LO}-]+)*(?=[,\s]))")
TOLD_IS_RE = re.compile(r"\s+(?:foi|era|é|fora|havia sido|tornou-se|seria)\s+(?:um|uma|o|a|os|as|então)\s")
TOLD_DATES_RE = re.compile(r"\s*\((?:[^()]{0,20}\s)?(?:c\.\s*)?1[4-9]\d\d\s*[-–—]\s*(?:c\.\s*)?(?:1[4-9]|20)\d\d\)")
VERBS = re.compile(rf"\s*,\s+(?:[{LO}-]+(?:ou|ava|iu|eu|am|ia)|afirma|mostra|argumenta|defende|escreve|diz)\b")

# The same, for who was introduced before (`_sure`): only what does say who it is.
LINKS = r"d[aeo]s?|del|a|o|à|ao|às|aos|as|os|e|em|n[ao]s?|com|sem|por|pel[ao]s?|para|que|ou|um|uma|se|não|sobre|entre|como|quando|mas|segundo|contra"
VERB = rf"(?:[{LO}-]+(?:ou|aram|eram|iram|ara|[^{UP}e]ira|avam?|iam|iu|eu|ando|endo|indo|-l[oa]s?)|foi|era|é|são|diz|tinha|havia|dizia|fazia|queria|podia|devia)"
QUALITY = rf"(?:(?!(?:{LINKS}|{VERB})\s)[{LO}][{LO}-]+\s+)"  # `importante`, `norte-americano`
# These go with a name each time, and alone they introduce nobody: in a history of a war, `o general Osório` is on every page.
STYLES = (
    r"almirante|vice-almirante|contra-almirante|chefe de (?:esquadra|divisão)|capit(?:ão|ães)(?:[ -]tenente|[ -]de[ -](?:mar[ -]e[ -]guerra|fragata|corveta))?|comandante|comodoro|(?:primeiro|segundo)?[ -]?tenente(?:-coronel)?|"
    r"alferes|general|brigadeiro|coronel|major|marechal|sargento|cabo|imperador|imperatriz|rei|rainha|princesa|regente|presidente|governador|ministro|conselheiro|senador|deputado|secretário|juiz|padre|frei|bispo|papa|cônego|"
    r"dom|d\.|dona|doutora?|dra?\.|professora?|capelão|mestre|oficial"
)
POST = rf"(?:ex-)?(?:{RANKS}|{TRADES})"
KIN = r"filh[oa]|irm[ãa]o?|espos[oa]|viúva|pai|mãe|sobrinho|neto|discípulo"
ROLE_AGAIN_RE = re.compile(rf"(?<![\w-])(?!(?i:{STYLES})\s+$)(?i:{POST})\s+{QUALITY}{{0,2}}$")
WHO_AGAIN_RE = re.compile(
    rf"(?:(?P<comma>\s*,)\s+(?:que\s+(?:foi|era|é|fora|seria|havia sido)\s+)?|\s+(?:foi|era|é|fora|havia sido|tornou-se|seria)\s+)(?:(?:então|à época|na época|também)\s+)?"
    rf"(?:uma?\s+d[oa]s\s+{QUALITY}{{0,3}}?(?:{POST})(?:e?s)?|(?:(?P<the>o|a)\s+|uma?\s+)?{QUALITY}{{0,3}}?(?:{POST}|{KIN}))(?![\w-])(?P<rest>[^,.;:!?()]*)(?P<next>,\s+[{UP}])?")
HINT_RE = re.compile(r"\s*,\s+(?:que|cuj[oa]s?|filh[oa]|nascid[oa]|conhecid[oa]|antig[oa]|futur[oa])\b")
BORN_RE = re.compile(r"\s*,\s+nascid[oa]\s+(?:em|a|n[ao]s?)\s")


class Said(NamedTuple):
    """A name in its place."""

    chapter: int
    paragraph: int
    start: int
    end: int
    words: int  # before it, in the whole dissertation
    text: str
    told: str  # how the reader is told who it is: role | after | dates; empty when they are not
    full: bool  # more than a surname
    sure: str = ""  # how well it does (`_sure`): who | role | hint; empty when it may be a mistake


@dataclass
class Person:
    forms: Counter = field(default_factory=Counter)
    said: List[Said] = field(default_factory=list)
    author: bool = False

    @property
    def name(self) -> str:
        """The fullest way it is in the text or, when that is only a surname, in the references."""
        return max(self.forms, key=lambda f: (len(name_tokens(f)) > 1, self.forms[f] > 0, len(name_tokens(f)), self.forms[f], f))


# --------------------------------------------------------------------------- finding the names


class _Found(NamedTuple):
    start: int
    end: int
    text: str
    why: str  # title | noble | given | author | added | surname


class _Names:
    def __init__(self, conn: sqlite3.Connection, whole: Whole, added: Iterable[str]):
        self.given = given_names(conn)
        self.added = [a for a in added if a.strip()]
        ways = [w for places in vocabulary.STARTERS["place"].values() for w in places.split(",")] + [w for e in conn.execute("SELECT * FROM vocabulary WHERE kind = 'place'") for w in vocabulary.ways_of(e)]
        self.places = {strip_accents(w.strip()).lower() for w in ways}
        self.common: Set[str] = OPENINGS | OPENERS
        for c in whole.chapters:
            for i in c.text:
                self.common.update(strip_accents(w) for w in re.findall(rf"(?<![\w-])[{LO}]{{2,}}", c.paragraphs[i].text))
        self.authors: Dict[str, List[str]] = defaultdict(list)  # by surname
        named = [a for r in whole.references if r.is_person and r.citation for a in r.citation.authors]
        named += [a for c in whole.chapters for u in c.uses if not u.primary and u.how != "explicit" for a in u.authors]
        for name in named:
            tokens = name_tokens(name)
            if tokens and not any(name_tokens(n) == tokens for n in self.authors[tokens[-1]]):
                self.authors[tokens[-1]].append(name)
        # `Silva` alone in a citation is one of those the list has in full.
        for surname, names in self.authors.items():
            self.authors[surname] = [n for n in names if len(name_tokens(n)) > 1] or names

    def in_text(self, text: str) -> List[_Found]:
        clean = PAREN_RE.sub(lambda m: "(" + " " * (len(m[0]) - 2) + ")" if re.search(r"\d{4}|ibid|idem", m[0], re.I) and not TOLD_DATES_RE.match(m[0]) else m[0], text)
        found: List[_Found] = []
        for name in self.added:
            found += [_Found(m.start(), m.end(), m[0], "added") for m in re.finditer(rf"(?<!\w){re.escape(name)}(?!\w)", clean)]
        for m in NAME_RE.finditer(clean):
            if any(m.start() < f.end and f.start < m.end() for f in found):
                continue
            found += self._judge(clean, m.start(), m.end())
        return sorted(found)

    def _judge(self, text: str, start: int, end: int) -> List[_Found]:
        words = [(w.start() + start, w.end() + start) for w in re.finditer(WORD, text[start:end])]
        # The first word of a sentence that is common elsewhere is not part of the name: `Segundo Darnton`, `Depois Nabuco`.
        first = text[slice(*words[0])]
        if STARTS_RE.search(text[max(0, start - 8):start]) and strip_accents(first).lower() in self.common and (len(words) > 1 or not self._author(first)):
            words = words[1:]
            if not words:
                return []
            start = words[0][0]
        # `General Osório`, with a capital, is the title and the name.
        titled = re.match(rf"(?:{RANKS})(?=\s)", text[start:end], re.I)
        if titled and re.match(rf"\s+{SMALL}\s", text[start + titled.end():end]):
            return []  # `Ministro da Justiça` is an office
        if titled and len(words) > 1:
            words = [w for w in words if w[0] >= start + titled.end()]
            if not words:
                return []
            start = words[0][0]
        name = text[start:end]
        before = text[max(0, start - 40):start]
        head = strip_accents(text[slice(*words[0])]).lower().strip(".")
        noble = NOBLE_RE.search(before)
        if noble:
            return [_Found(start - len(noble[0]), end, text[start - len(noble[0]):end], "noble")]
        if THING_RE.search(before) and not (RANK_RE.search(before) and not re.search(r"(?<!\w)Cabo\s+$", before)) or head in HEADS or len(words) > 8 or name.isupper() and len(name) > 3:
            return []
        titled_before = bool(titled or RANK_RE.search(before))
        if strip_accents(name).lower() in self.places:  # `Salvador` is the city, also when someone has that surname
            return []
        if len(words) == 1 or len(words) == 2 and NUMERAL_RE.fullmatch(text[slice(*words[1])]):
            if titled_before and len(name) > 2 and (len(words) == 2 or not name.isupper()):
                return [_Found(start, end, name, "title")]
            return [_Found(start, end, name, "author" if self._author(name) else "surname")] if len(name) > 2 and len(words) == 1 else []
        if titled_before:
            return [_Found(start, end, name, "title")]
        if self._author(name):
            return [_Found(start, end, name, "author")]
        if head in self.given or len(head) == 1 and text[words[0][1] - 1] == ".":
            return [_Found(start, end, name, "given")]
        return []

    def _author(self, name: str) -> List[str]:
        tokens = name_tokens(name)
        return [a for a in self.authors.get(tokens[-1], ()) if compatible(name, a)] if tokens else []


# --------------------------------------------------------------------------- who is who


def _same(a: str, b: str) -> bool:
    """Whether two names in one dissertation are of one person: `Maria Firmina` and `Maria Firmina dos Reis`, `Darnton` and `Robert Darnton`."""
    x, y = sorted((_tokens(a), _tokens(b)), key=len)
    # Every rule below needs the same first or the same last name. Most pairs have neither, and in a long text they are hundreds of thousands.
    if not x or x[0] != y[0] and x[-1] != y[-1]:
        return False
    return x == y or same_person(a, b) or len(x) > 1 and (y[:len(x)] == x or compatible(a, b))


def _after(text: str, end: int) -> str:
    return re.sub(r"^\s*\((?!\s*(?:c\.\s*)?1\d{3}\s*[-–—])[^()]*\d{4}[^()]*\)", "", text[end:end + 220])  # `Taunay (1869), que partiu jovem`


def _told(text: str, start: int, end: int, why: str) -> str:
    after = _after(text, end)
    if TOLD_DATES_RE.match(after):
        return "dates"
    before = re.split(r"[.!?;:,(]", text[max(0, start - 90):start])[-1]
    if why != "noble" and WHO_RE.search(before) and re.search(r"\S+\s+(?:\S+\s+){0,4}$", before) and len(before.split()) < 12 and re.search(rf"(?:{WHO_RE.pattern})(?:\s+(?:[{LO}-]+|[{UP}][\w-]+)){{0,4}}\s*$", before, re.I):
        return "role"
    if re.match(rf"(?:{RANKS})\s", text[max(0, start - 1):].lstrip()[:30], re.I) and why == "title":
        return "role"
    if re.search(r"(?:^|[.!?]\s+)(?:Segundo|Para|Conforme|Com|Como|Em|De acordo com|Sobre|Contra|Por|Sem|Depois de|Desde)\s+$", text[max(0, start - 20):start]):
        return ""  # `Segundo Nabuco, a escravidão…`: the comma ends what comes before the sentence
    if TOLD_IS_RE.match(after) or TOLD_AFTER_RE.match(after) and not VERBS.match(after):
        return "after"
    return ""


def _sure(text: str, start: int, end: int) -> str:
    """
    Whether this does say who somebody is, by a narrower rule than `_told`. There, a mistake only hides a warning; here, it blames who did nothing wrong, as in
    `Prado e Hale, cada um no seu palco`. `who` is by the dates, the birth, or a post, a trade or a relative after the name; `role`, by a trade just
    before it, or a post with something more (`o general reformado`); and `hint`, by what else may say it, as `que dirigiu a companhia`.
    """
    after = _after(text, end)
    if TOLD_DATES_RE.match(after) or BORN_RE.match(after):
        return "who"
    m = WHO_AGAIN_RE.match(after)
    # Not `Nabuco, o general Osório e Mitre`, `Nabuco, o imperador e o ministro`, nor `como escreveu Nabuco, o imperador hesitava` or `o ministro da Guerra, Ferraz`.
    if m and not re.match(rf"\s+[{UP}]", m["rest"]) and not (m["comma"] and (re.search(r"\se\s+[oa]s?\s", m["rest"]) or m["the"] and (m["next"] or re.search(rf"\s{VERB}(?!\w)", m["rest"])))):
        return "who"
    if ROLE_AGAIN_RE.search(text[max(0, start - 90):start]):
        return "role"
    return "hint" if HINT_RE.match(after) else ""


def twice(person: Person) -> List[Dict[str, int]]:
    """
    Where somebody is introduced again, in the same chapter or less than `FAR` words after: `at` and `first` are places in `said`. A trade before the name
    only counts there with the whole name, as `o historiador Darnton` is a way of not repeating it; and a hint, only where they are first named.
    """
    out: List[Dict[str, int]] = []
    first = -1
    for n, s in enumerate(person.said):
        if first >= 0 and (s.sure == "who" or s.sure == "role" and s.full):
            before = person.said[first]
            if s.chapter == before.chapter or s.words - before.words < FAR:
                out.append({"at": n, "first": first, "words": s.words - before.words})
        if s.sure and (s.sure != "hint" or not n):
            first = n
    return out


def find(conn: sqlite3.Connection, whole: Whole) -> Tuple[Dict[str, Person], Dict[str, Any]]:
    """The people of the text, by a key made of the name, and what the user said of them."""
    chosen = choices(conn)
    return _find(whole, _Names(conn, whole, chosen["added"])), chosen


def _find(whole: Whole, names: _Names) -> Dict[str, Person]:
    raw: List[Tuple[int, int, _Found, int]] = []
    before = 0
    for n, c in enumerate(whole.chapters):
        for i in c.text:
            p = c.paragraphs[i]
            if p.kind != "heading":
                raw += [(n, i, f, before + p.text.count(" ", 0, f.start)) for f in names.in_text(p.text)]
            before += p.text.count(" ") + 1

    people: List[Person] = []
    full = sorted({f.text for _, _, f, _ in raw if f.why != "surname"} | {a for _, _, f, _ in raw if f.why == "author" for a in names._author(f.text)[:1]}, key=lambda t: (-len(name_tokens(t)), t))
    who: Dict[str, Person] = {}
    for text in full:
        same = [p for p in people if any(_same(text, f) for f in p.forms)] if len(name_tokens(text)) > 1 else []
        if len(name_tokens(text)) == 1:
            known = names._author(text)
            same = [p for p in people if known and any(_same(known[0], f) for f in p.forms) or not known and any(name_tokens(f)[-1:] == name_tokens(text) for f in p.forms)]
        person = same[0] if len(same) == 1 else Person()
        if len(same) != 1:
            people.append(person)
        person.forms[text] += 0
        who[text] = person
    by_surname: Dict[str, List[Person]] = defaultdict(list)
    for p in people:
        for last in {t[-1] for f in p.forms if (t := name_tokens(f))}:
            by_surname[last].append(p)
    last_named: Dict[str, Person] = {}
    for n, i, f, at in raw:
        tokens = name_tokens(f.text)
        if not tokens:
            continue
        person = who.get(f.text) if f.why != "surname" else None
        if len(tokens) == 1 and f.why in ("surname", "author"):
            person = last_named.get(tokens[-1]) or person or (by_surname[tokens[-1]][0] if len(by_surname.get(tokens[-1], ())) == 1 else None)
        if not person:
            continue
        last_named[tokens[-1]] = person
        person.forms[f.text] += 1
        text = whole.chapters[n].paragraphs[i].text
        told = _told(text, f.start, f.end, f.why)
        person.said.append(Said(n, i, f.start, f.end, at, f.text, told, len(tokens) > 1 or f.why == "noble", _sure(text, f.start, f.end) if told else ""))
    out: Dict[str, Person] = {}
    for p in people:
        if p.said:
            p.author = any(names._author(f) for f in p.forms)
            out[" ".join(name_tokens(p.name))] = p
    return out


# --------------------------------------------------------------------------- the notes and the citations


class Apart(NamedTuple):
    """Somebody in a note or in a citation."""

    chapter: int
    paragraph: int
    start: int
    end: int
    how: str  # note | citation


SEE_RE = re.compile(r"\b(?:Ver|Vide|Veja|Cf|Conferir|Apud|In)\b")  # with a capital, it would be part of the name after it
PUBLISHED_RE = re.compile(r"\s*,?\s*(?:\[?c?\.?\s*)?1[5-9]\d\d|\s*,?\s*20\d\d")  # after `Rio de Janeiro: José Olympio`


def _may_be_person(name: str, names: _Names, in_note: bool) -> bool:
    """
    Whether an author that is not in the list of references may be somebody. In a note it must have a given name: there `São Paulo: Graal, 1989` and
    `Columbia University, 2003` look like a surname and a year, and a real surname alone is nearly always of somebody whose whole name is in another note.
    """
    tokens, words = name_tokens(name), strip_accents(name).lower().split()
    if not tokens or words[0].strip(".,()") in HEADS or " ".join(words) in names.places or len(tokens) == 1 and len(name) > 2 and name.isupper():
        return False
    return not in_note or len(tokens) > 1 and (tokens[0] in names.given or len(tokens[0]) == 1)


def _apart(conn: sqlite3.Connection, whole: Whole, names: _Names, found: Dict[str, Person]) -> Tuple[Dict[str, List[Apart]], Dict[str, Person]]:
    """
    Who is in the notes and in the citations, by the keys of `found`, and the authors who are nowhere else, by theirs.

    The authors are those of the citations that were read (`chapter.uses`). Anybody else counts in a note only if the text names them, or the publishers
    and the cities of the references would come in as people. `Porto (1998)` in the text is a citation, when the text was not seen to name them there.
    """
    joined = People(conn)
    keys = {id(p): key for key, p in found.items()}
    alone: List[Person] = []
    places_of: Dict[int, List[Apart]] = defaultdict(list)
    seen: Dict[str, Person] = {}

    def author(name: str) -> Person:
        """Who a citation is of. One that only has the surname, and is not in the references, is somebody else who is cited with it."""
        if name not in seen:
            tokens = name_tokens(name)
            pool = [*(p for p in found.values() if p.author or len(tokens) > 1), *alone]
            same = [p for p in pool if any(name_tokens(f) == tokens for f in p.forms)] or [p for p in pool if any(_same(name, f) for f in p.forms)]
            same = same or [p for p in pool if any(joined.same(name, f) for f in p.forms if len(name_tokens(f)) > 1)]
            if not same:
                same = [Person(author=True)]
                alone.append(same[0])
            seen[name] = same[0]
        person = seen[name]
        if id(person) not in keys:
            person.forms[name] += 1
        return person

    for n, c in enumerate(whole.chapters):
        named = {(id(p), s.paragraph) for p in found.values() for s in p.said if s.chapter == n}
        for u in c.uses:
            if u.primary or u.reference and not u.reference.is_person or u.how == "explicit" and not u.reference:
                continue
            listed = u.reference.citation.authors if u.reference and u.reference.citation else []
            text, in_note = c.paragraphs[u.paragraph].text, c.paragraphs[u.paragraph].note > 0
            for a in u.authors:
                known = [x for x in listed if compatible(a, x)] or names._author(a)
                name = known[0] if len(known) == 1 or listed and known else a
                if not u.reference and (not _may_be_person(name, names, in_note) or in_note and text[u.start].isdigit() and re.search(r":\s[^.;:()]*$", text[:u.start])):
                    continue
                person = author(name)
                if u.how != "explicit" or (id(person), u.paragraph) not in named:
                    places_of[id(person)].append(Apart(n, u.paragraph, *span(c.paragraphs[u.paragraph], u), "note" if in_note else "citation"))

    by_surname: Dict[str, List[Person]] = defaultdict(list)
    for p in found.values():
        for last in {t[-1] for f in p.forms if (t := name_tokens(f))}:
            by_surname[last].append(p)
    for n, c in enumerate(whole.chapters):
        for i in c.at:
            text = c.paragraphs[i].text
            last_named: Dict[str, Optional[Person]] = {}  # in this note: after `Antônio Barroso`, whom the text does not name, `Barroso` is him
            for f in names.in_text(SEE_RE.sub(lambda m: m[0].lower(), text)) if c.paragraphs[i].note else ():
                tokens = name_tokens(f.text)
                if not tokens or re.search(r":\s*$", text[:f.start]) and PUBLISHED_RE.match(text, f.end):
                    continue
                if len(tokens) > 1:
                    same = [p for p in found.values() if any(_same(f.text, x) for x in p.forms)]
                    last_named[tokens[-1]] = same[0] if len(same) == 1 else None
                elif tokens[-1] not in last_named:
                    same = by_surname.get(tokens[-1], [])
                    known = names._author(f.text)
                    if len(same) != 1 or known and not any(_same(k, x) for k in known for x in same[0].forms):
                        continue
                    last_named[tokens[-1]] = same[0]
                person = last_named[tokens[-1]]
                if person and not any(a.chapter == n and a.paragraph == i and a.start < f.end and f.start < a.end for a in places_of[id(person)]):
                    places_of[id(person)].append(Apart(n, i, f.start, f.end, "note"))

    for p in alone:
        keys[id(p)] = " ".join(name_tokens(p.name))
    others = {keys[id(p)]: p for p in alone if places_of[id(p)]}
    return {keys[i]: sorted(at) for i, at in places_of.items() if at}, others


# --------------------------------------------------------------------------- what is asked


def _said_of(key: str, person: Person, names: Iterable[str]) -> str:
    """Which of these names, kept when the user said something of somebody, is of this person. A fuller form that appears later must not undo what was said."""
    keys = {key, *(" ".join(name_tokens(f)) for f in person.forms)}
    return next((k for k in names if k in keys), "")


def _rows(whole: Whole, people: Dict[str, Person], apart: Dict[str, List[Apart]], chosen: Dict[str, Any], shown: Callable[[str], str] = str) -> List[Dict[str, Any]]:
    def by_chapter(places: Iterable[Any]) -> Dict[str, int]:
        return {whole.chapters[c].key: n for c, n in Counter(x.chapter for x in places).items()}

    rows = []
    for key, p in people.items():
        told_at = next((n for n, s in enumerate(p.said) if s.told), -1)
        returns = [
            {"at": n, "words": b.words - a.words} for n, (a, b) in enumerate(zip(p.said, p.said[1:]), 1)
            if not b.full and not b.told and (b.words - a.words >= FAR or b.chapter - a.chapter > 1)
        ]
        rows.append({
            "key": key, "name": shown(p.name), "forms": [{"form": f, "count": n} for f, n in p.forms.most_common() if n], "is_author": p.author, "known": _said_of(key, p, chosen["known"]),
            "hidden": _said_of(key, p, chosen["hidden"]), "counts": by_chapter(p.said), "total": len(p.said), "first": whole.chapters[p.said[0].chapter].key if p.said else "",
            "told_at": told_at, "told": p.said[told_at].told if told_at >= 0 else "", "returns": returns,
            "apart": by_chapter(apart.get(key, ())), "again": twice(p), "twice": _said_of(key, p, chosen["twice"]),
        })
    return rows


def table(conn: sqlite3.Connection) -> Dict[str, Any]:
    """
    Each person against the chapters. `first` is where the name first is; `told_at`, the place in `places` where the reader is told who it is,
    or -1; `returns`, the ones after a long absence, by the surname alone; `again`, the ones where somebody is introduced another time (`twice`);
    and `apart`, how many times they are in the notes and citations of each chapter. `cited` are the authors who are only in these, with the same fields.
    """
    whole, _ = read(conn)
    chosen = choices(conn)
    names = _Names(conn, whole, chosen["added"])
    people = _find(whole, names)
    apart, others = _apart(conn, whole, names, people)
    rows = _rows(whole, people, apart, chosen)
    rows.sort(key=lambda r: (-len(r["counts"]), -r["total"], r["name"]))
    cited = _rows(whole, others, apart, chosen, People(conn).shown)
    cited.sort(key=lambda r: (-len(r["apart"]), -sum(r["apart"].values()), r["name"]))
    return {"chapters": of_chapters(whole), "people": rows, "cited": cited, "added": chosen["added"], "far": FAR}


def places(conn: sqlite3.Connection, key: str) -> List[Dict[str, Any]]:
    """Where someone is named, in the order of the text, and then where they are only in a note or a citation, which `apart` says."""
    whole, _ = read(conn)
    names = _Names(conn, whole, choices(conn)["added"])
    people = _find(whole, names)
    apart = _apart(conn, whole, names, people)[0]
    if key not in people and key not in apart:
        raise LookupError("Não encontrei mais este nome nos capítulos.")

    def shown(s: Any) -> Dict[str, Any]:
        return {"chapter": whole.chapters[s.chapter].key, **vars(place(whole.chapters[s.chapter].paragraphs[s.paragraph], s.start, s.end))}

    return [{**shown(s), "told": s.told, "apart": ""} for s in (people[key].said if key in people else ())] + [{**shown(a), "told": "", "apart": a.how} for a in apart.get(key, ())]


def everywhere(conn: sqlite3.Connection, whole: Whole, aside: bool = True) -> List[Dict[str, Any]]:
    """
    Each person with all their `places`, in the text and, with `aside`, in the notes and in the citations: chapter, paragraph, start and end. Without who the user
    said is not a person, and with the names that they joined as one, also when the text has both.
    """
    chosen = choices(conn)
    names, joined = _Names(conn, whole, chosen["added"]), People(conn)
    people = _find(whole, names)
    apart, others = _apart(conn, whole, names, people) if aside else ({}, {})
    rows: Dict[str, Dict[str, Any]] = {}
    for key, p in {**people, **others}.items():
        if _said_of(key, p, chosen["hidden"]):
            continue
        same = next((known for f in p.forms if (known := joined.named(f))), None)
        name = same.name if same else p.name
        row = rows.setdefault(key_of(name) if same else key, {"name": name, "places": []})
        row["places"] += [(s.chapter, s.paragraph, s.start, s.end) for s in (*p.said, *apart.get(key, ()))]
    return [{"key": key, **row} for key, row in rows.items()]


def say(conn: sqlite3.Connection, name: str, what: str, on: bool) -> None:
    """What the user says of a name: that it is not a person, that it needs no introduction, that it may be introduced twice, or that it is one the program did not see."""
    name = " ".join(name.split())
    if what == "added" and on and (len(name) < 3 or not re.match(rf"[{UP}]", name)):
        raise ValueError("Escreva o nome como está no texto, com maiúscula.")
    now = [n for n in choices(conn)[what] if n != name]
    choose(conn, **{what: [*now, name] if on else now})
