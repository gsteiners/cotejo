"""Where a primary source is kept, or what series it belongs to, read from the text of the reference.

`path_of` gives the steps from the general to the particular: Arquivos > Arquivo Nacional > Série Justiça > XM 1138.
A letter or a lawsuit whose reference names an archive goes under it too: what matters there is where the paper is. Pictures and diaries, which only the
user tells apart, stay with those of their kind, and the archive that is named comes below: Imagens > Fotografias > Biblioteca Nacional > Marc Ferrez.
Nothing is saved, so a better rule here needs no new reading of the books.

`of_official` does the same for a document of the State that was read as a book (`BRASIL. Ministério da Marinha. Relatório…`), and `Names` tells which
sources may be one written in two ways. It only tells: in the tree, two spellings are two sources.
"""

import math
import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from functools import lru_cache
from typing import Any, Dict, Iterable, Iterator, List, Literal, Mapping, NamedTuple, Optional, Sequence, Set, Tuple

from app.language import exact, say
from app.services.names import strip_accents


class Step(NamedTuple):
    level: str  # tipo | arquivo | fundo | série | caixa | título | ano
    label: str


Path = Tuple[Step, ...]

# All that a citation may be of. A new one also goes in `SOURCE_KINDS` (`types.ts`), here and in the reader for Android, and in the comment of `db.py`.
Kind = Literal["work", "letter", "newspaper", "periodical piece", "court case", "archive", "law", "report", "parliament", "photograph", "map", "painting", "image", "diary"]

KINDS = {
    "archive": "Arquivos e coleções", "letter": "Cartas sem arquivo indicado", "court case": "Processos sem arquivo indicado", "newspaper": "Jornais e revistas",
    "periodical piece": "Jornais e revistas", "report": "Relatórios", "law": "Legislação", "parliament": "Debates e atas do parlamento",
    "photograph": "Imagens", "map": "Imagens", "painting": "Imagens", "image": "Imagens", "diary": "Diários e memórias",
}
IMAGES = {"photograph": "Fotografias", "map": "Mapas e plantas", "painting": "Pinturas", "image": "Outras imagens"}
UNPLACED = "Sem arquivo indicado"
OFFICIAL, NO_BODY = "Documentos oficiais", "Órgão não indicado"  # only of the dissertation: the books have none of this kind
# Labels that gather what the reference does not tell apart: two books under one of them do not share a source.
VAGUE = {UNPLACED, "Outros", "Outros relatórios", "Outras atas", "Outros atos", "Arquivos e fontes oficiais", "Diary", "Journal Entry", "Log Entry", "Diary Entry", "Letter", "Ministério não indicado", NO_BODY, *IMAGES.values()}

# Archives often cited by historians of the nineteenth century, by name and by the abbreviations historians use for them. The first that is found wins, so the
# particular comes before the general. Small capitals often come out of a PDF in lower case: `an, Série Justiça, xm 1138`.
_ARCHIVES: Sequence[Tuple[str, str]] = (
    (r"Arquivo Nacional da Torre|Torre do Tombo|\bANTT\b", "Arquivo Nacional da Torre do Tombo"),
    (r"Archivo Nacional de Asunci[óo]n|\bANA(?=[-, ]+(?:CRB|SH|SCJ|SNE|Colecci))", "Archivo Nacional de Asunción"),
    (r"Archivo General de la Naci[óo]n|\bAGN\b", "Archivo General de la Nación"),
    (r"\bMHM(?=\b|-)|Museo Hist[óo]rico Militar", "Museo Histórico Militar (Asunción)"),
    (r"Arquivo Hist[óo]rico (?:do )?Itamarat[iy]|\bAHI\b", "Arquivo Histórico do Itamaraty"),
    (r"Arquivo Hist[óo]rico Ultramarino|\bAHU\b", "Arquivo Histórico Ultramarino"),
    (r"Arquivo Hist[óo]rico do Ex[ée]rcito|\bAHEx\b", "Arquivo Histórico do Exército"),
    (r"Arquivo P[úu]blico do Estado do Rio de Janeiro|\bAPERJ\b|\baperj\b", "Arquivo Público do Estado do Rio de Janeiro"),
    (r"Arquivo (?:P[úu]blico )?do Estado de S[ãa]o Paulo|\bA(?:P)?ESP\b", "Arquivo Público do Estado de São Paulo"),
    (r"Arquivo P[úu]blico (?:do Estado )?da Bahia|\bAPE?B(?:a)?\b(?!-)", "Arquivo Público do Estado da Bahia"),
    (r"Arquivo P[úu]blico (?:do Estado )?do Cear[áa]|\bAPEC\b", "Arquivo Público do Estado do Ceará"),
    (r"Arquivo P[úu]blico (?:do Estado )?do Rio Grande do Sul|\bAPERS\b", "Arquivo Público do Estado do Rio Grande do Sul"),
    (r"Arquivo Hist[óo]rico do Rio Grande do Sul|\bAHRS\b|\bAHRGS\b", "Arquivo Histórico do Rio Grande do Sul"),
    (r"Arquivo P[úu]blico Mineiro|\bAPM\b", "Arquivo Público Mineiro"),
    (r"Arquivo da Santa Casa d[ae] Miseric[óo]rdia da Bahia|Santa Casa da Bahia|\bASCMS\b", "Santa Casa de Misericórdia da Bahia"),
    (r"Arquivo (?:Geral )?da C[úu]ria|\bACMS?RJ\b", "Arquivo da Cúria do Rio de Janeiro"),
    (r"Servi[çc]o de Documenta[çc][ãa]o (?:Geral )?da Marinha|Diretoria do Patrim[ôo]nio Hist[óo]rico e Documenta[çc][ãa]o da Marinha|Arquivo da Marinha|\bSDM\b|\bDPHDM\b|\bSDGM\b", "Arquivo da Marinha"),
    (r"Instituto Hist[óo]rico e Geogr[áa]fico Brasileiro|\bIHGB\b", "Instituto Histórico e Geográfico Brasileiro"),
    (r"Biblioteca Nacional de (?:Portugal|Lisboa)|\bBNL\b", "Biblioteca Nacional de Portugal"),
    (r"Biblioteca Nacional\b|\bBNRJ\b|\bBN\b", "Biblioteca Nacional"),
    (r"Arquivo Nacional\b|\bAN(?:RJ)?\b|(?:^|[,(;] ?|\bin )an(?=, ?(?:S[ée]rie|Fundo|SPE|IG|xm\b|x m\b|cx|c[óo]d|ma[çc]o|\w{2,4} ?\d))", "Arquivo Nacional"),
    (r"Official Records of the Union and Confed\S*(?: ?erate)? Navies|\bORN\b|\bOR ?\.? ?N\b|\bNOR\b", "Official Records of the Navies"),
    (r"War of the Rebellion|Official Records(?! of the (?:Union and Confed\S*|\w+) Nav)|\bOR(?=,? (?:ser|vol|[IVX\d]))", "Official Records of the Armies"),
    (r"\bLibrary of Congress\b|\bLC\b|\bLOC\b", "Library of Congress"),
    (r"\b(?:HCA|ADM|CO|SP|WO|FO|T) ?\d{1,3}/\d+|Public Record Office|\bPRO\b(?!\s[a-z])", "National Archives (Reino Unido)"),
    (r"National Archives|\bNARA?\b|\bRG[ -]?\d+|Record Group \d+|, NA(?=[.;)\s]*$)", "National Archives (EUA)"),
    (r"Massachusetts Historical Society|\bMHS\b", "Massachusetts Historical Society"),
    (r"New[- ]York Historical Society|\bNYHS\b", "New-York Historical Society"),
)
ARCHIVES = [(re.compile(pattern), name) for pattern, name in _ARCHIVES]
CAP = r"[A-ZÀ-Ý][\w.’'&\-]*"
OF = r"(?:(?:de|da|do|das|dos|del|e|of|the|and|for)\s+)"
# Any other place that says it keeps papers.
KEEPER_RE = re.compile(
    rf"\b(?:(?:Arquivo|Archivo|Biblioteca|Museu|Museo)(?:\s+{OF}*{CAP}){{1,6}}"
    rf"|(?:{CAP}\s+){{1,5}}(?:Historical Society|State Library|State Archives|University Library|Public Library|Libraries|Library|Archives|Museum)\b(?:\s+of\s+(?:the\s+)?{CAP}(?:\s{CAP})?)?)"
)
COLLECTION_RE = re.compile(rf"\b((?:{CAP}\s+){{1,5}}(?:Papers|Collection|Family Letters|Letters|Diary|Diaries|Journal|Log|Logbook|Records|MSS\.?)|Diary of (?:{CAP}\s?){{1,4}})(?=[\s,.;:()]|$)")
# Words that only say what kind of papers they are: `The Diary` names nothing, `Yost Diary` does.
KIND_WORDS = set("the a an of and his her in family naval civil war papers paper collection letters letter diary diaries journal log logbook book records mss historical society public private state".split())
# The same of a whole name in the tree, where a citation that was badly read also leaves the word it begins with: `Carta`, `For`, `Apresentado`.
NAMELESS = KIND_WORDS | set("""
    ms manuscript manuscripts manuscrito manuscritos document documents documento documentos archive archives archivo arquivo caixa entry entries autobiography memorandum
    memoir memoirs report reports telegram telegrams circular miscellaneous other personal correspondence same anon anonymous
    carta cartas oficio oficios telegrama telegramas correspondencia mensagem relatorio relatorios ata atas anais annaes anuncio anuncios
    for from to by on sobre apresentado apresentada ao sr
""".split())
# An archive by an abbreviation only its book explains: `Crowninshield Family Papers, MS 54, PEM`.
SIGLA_AT_END_RE = re.compile(r"[,;] ([A-Z]{3,6})[.)\s]*$")
NOT_ARCHIVE = {"USN", "USS", "USA", "CSN", "CSA", "CSS", "III", "VII", "VIII", "XII", "XIII", "XIV", "XVI", "XVII", "XVIII", "BRASIL", "BRAZIL"}
NOT_COLLECTION_RE = re.compile(r"^(?:Official Records|Log Entry|Congressional|Historical|Journal of|Entry)", re.I)

NUMBER = r"(?:n[.ºo°]{0,2}\s*)?([A-Z]{0,3}[.\- ]?\d[\w./\-]*)"
FUND_RES = (
    re.compile(r"\b(RG[ -]?\d+|Record Group \d+)"),
    re.compile(r"\b(HCA|ADM|CO|SP|WO|FO)(?= ?\d{1,3}/\d)"),
    re.compile(rf"\b[Ff]und?o:?\s+((?:{OF}*{CAP}\s*){{1,6}})"),
    re.compile(rf"\b((?:Cole[çc][ãa]o|Colecci[óo]n)(?:\s+{OF}*{CAP}){{1,5}})"),
    re.compile(r"\b(CRB|SH|SCJ|SNE|CGA|SPE|APVRB)(?=\b)"),
)
SERIES_RES = (
    re.compile(rf"\b(?:[Ss][ée]rie|Se[çc][ãa]o)(?:\s+de)?:?\s+((?:{OF}*{CAP}\s*){{1,5}}|[IVX]+\b|\d+\b)"),
    re.compile(r"\b(?:ser\.|series)\s*([IVX\d]+)\b", re.I),
    re.compile(r"\b(?:Entry|E)[ -](\d+)\b"),
    re.compile(r"\b(?:HCA|ADM|CO|SP|WO|FO) ?(\d{1,3})(?=/\d)"),
    re.compile(r"\b(IG[ -]?\d+)\b"),
    re.compile(r"\bCRB[ ,]+(I-\d+)"),
)
# What holds the papers, the bigger before the smaller: the first found is the step of the tree.
BOX_RES = (
    ("Lata", re.compile(rf"\blatas?\s+{NUMBER}", re.I)),
    ("Caixa", re.compile(rf"\b(?:caixas?|cx)\b\.?\s*{NUMBER}", re.I)),
    ("Box", re.compile(rf"\bbox(?:es)?\s+{NUMBER}", re.I)),
    ("Rolo", re.compile(rf"\b(?:roll|reel|rolo)\s+{NUMBER}", re.I)),
    ("XM", re.compile(r"\bx ?m[ -]?(\d+)", re.I)),
    ("", re.compile(r"\b([IVX]{1,4} ?[MJGN][ -]?\d+)\b")),
    ("Códice", re.compile(rf"\bc[óo]d(?:ices?|\.)?\s*{NUMBER}", re.I)),
    ("Vol.", re.compile(r"\b(?:SH|SNE|SCJ)[ ,]+(?:vol\.? ?)?(\d+)")),
    ("Maço", re.compile(rf"\bma[çc]os?\s+{NUMBER}", re.I)),
    ("Carpeta", re.compile(rf"\bcarpeta\s+{NUMBER}", re.I)),
    ("Pacote", re.compile(rf"\b(?:pacote|pacotilha)\s+{NUMBER}", re.I)),
    ("Pasta", re.compile(rf"\b(?:pasta|folder)\s+{NUMBER}", re.I)),
    ("Livro", re.compile(rf"\blivro\s+{NUMBER}", re.I)),
    ("", re.compile(r"\b(?:HCA|ADM|CO|SP|WO|FO) ?\d{1,3}/(\d+)")),
)
VOLUME_RE = re.compile(r"\b(?:vol\.?|volume|v\.|pt\.)\s*([IVXL\d]+)\b|\b(\d{1,3}):\s?\d", re.I)

REPEATS_RE = re.compile(r"\b(?:ibid|ibidem|idem|op\. ?cit)\b", re.I)
YEAR_RE = re.compile(r"(?<![\d.])(1[4-9]\d\d|20[0-2]\d)(?!\d)")
REPORTS = (  # the United States first: their Navy and that of Brazil are not one source
    (r"secretary of the navy|navy department|\bU\. ?S\. Navy\b", "Marinha dos EUA"),
    (r"secretary of war|war department", "Guerra dos EUA"),
    (r"\bRPP\b|presidentes? d[ae]s? prov[íi]ncia|prov[íi]ncia d|president of the province", "Presidentes de província"),
    (r"\bRMN?M\b|marinha", "Marinha"),
    (r"\bRMG\b|guerra", "Guerra"),
    (r"\bRMJ\b|justi[çc]a", "Justiça"),
    (r"\bRMI\b|(?:minist[ée]rio|ministro|neg[óo]cios) do imp[ée]rio", "Império"),
    (r"\bRMAC?\b|agricultura", "Agricultura"),
    (r"es?strangeiros", "Estrangeiros"),
    (r"relat[óo]rio d[oe] (?:\S+ )?presidente|mensagem d\S+ (?:\S+ )?(?:vice-)?presidente", "Presidentes de província"),
    (r"assembl[ée]\S+ geral", "Ministério não indicado"),
)
PARLIAMENTS = (
    (r"\bACD\b|\bAPB\b|c[âa]mara dos (?:srs?\.? |senhores )?deputados|anais do parlamento|annaes do parlamento", "Anais da Câmara dos Deputados"),
    (r"\bAS\b|\bASI\b|senado", "Anais do Senado"),
    (r"conselho de estado", "Atas do Conselho de Estado"),
    (r"annals of congress", "Annals of Congress"),
    (r"cong(?:ressional|\.)? globe", "Congressional Globe"),
    (r"congressional record", "Congressional Record"),
    (r"parliamentary|hansard", "Parliamentary Papers"),
    (r"\b(?:house|h\.|senate|s\.) ?(?:ex|misc|doc|rep|journal)", "Documentos do Congresso dos EUA"),
)
LAWS = (
    (r"c[óo]digo", "Códigos"), (r"cole[cç]|colec|CLI?B", "Coleção das Leis"), (r"constitui", "Constituição"), (r"decreto", "Decretos"), (r"alvar", "Alvarás"),
    (r"\bavisos?\b", "Avisos"), (r"decis", "Decisões"), (r"instru", "Instruções"), (r"regulamento|regimento", "Regulamentos"), (r"carta r", "Cartas régias"), (r"\bleis?\b", "Leis"), (r"\bact\b|stat", "Leis dos EUA"),
)


# Where the program gathers what the references say, in names of its own. Elsewhere only these are.
GATHERED = {KINDS["report"], KINDS["law"], KINDS["parliament"]}
OWN = {UNPLACED, OFFICIAL, NO_BODY, "Outros", "Sem título", "Arquivos e fontes oficiais", "Processos judiciais", "Série I", "Série II", "Série III", "Série IV", *IMAGES.values()}


def shown(kind: str, label: str) -> str:
    """A label of the tree in the language of the user. `kind` is the first of its path. Archives, funds, series and newspapers keep their names."""
    if kind == KINDS["law"]:
        label = re.sub(r"^(n\. \S+) de (?=\d)", lambda m: f"{m[1]}{say(' de ')}", label)
    return exact(label) if kind in GATHERED or label in OWN else label


def _clean(label: str) -> str:
    return re.sub(r"\s+", " ", label).strip(" ,.;:()[]“”\"‘’'_-")


def _fold(label: str) -> str:
    return re.sub(r"[\W_]+", " ", strip_accents(label)).lower().strip()


def _first(patterns: Iterable[Tuple[str, str]], text: str, otherwise: str) -> str:
    return next((name for pattern, name in patterns if re.search(pattern, text, re.I if name != "Anais do Senado" else 0)), otherwise)


def _archive(text: str) -> str:
    for pattern, name in ARCHIVES:
        if pattern.search(text):
            return name
    if keeper := KEEPER_RE.search(text):
        return _clean(keeper[0])
    sigla = SIGLA_AT_END_RE.search(text)
    return sigla[1] if sigla and sigla[1] not in NOT_ARCHIVE else ""


def _own_words(label: str) -> List[str]:
    return [w for w in _fold(label).split() if w not in KIND_WORDS]


def _names_nothing(label: str) -> bool:
    """`The Papers`, `MS`: whose they are, the reference did not say, or it was not read."""
    return all(w in NAMELESS for w in _fold(label).split())


def _collection(text: str) -> str:
    for m in COLLECTION_RE.finditer(text):
        name = _clean(re.sub(r"^(?:(?:See|In|The|Entry|From|Ver|Diary Entry|Log Entry|Journal Entry)\s+)+", "", m[1]))
        if not NOT_COLLECTION_RE.match(name) and _own_words(name):
            return name
    return ""


def _inside(text: str, archive: str) -> List[Step]:
    """Fund, series and box, as far as the reference tells them."""
    steps: List[Step] = []
    if archive.startswith("Official Records"):
        if series := re.search(r"\b(?:ser(?:ies|\.)?)\s*([IVX\d]+)|\bOR\S*,\s([IV]{1,3})\b", text, re.I):
            number = (series[1] or series[2]).upper()
            steps.append(Step("série", f"Série {({'1': 'I', '2': 'II', '3': 'III', '4': 'IV'}).get(number, number)}"))
        if volume := VOLUME_RE.search(text):
            steps.append(Step("caixa", f"Vol. {(volume[1] or volume[2]).upper()}"))
        return steps
    fund = next((m[1] for r in FUND_RES if (m := r.search(text))), "") or _collection(text)
    if fund:
        fund = re.sub(r"^(?:Record Group |RG[ -]?)", "RG ", _clean(fund))
        steps.append(Step("fundo", fund))
    if series := next((m[1] for r in SERIES_RES if (m := r.search(text))), ""):
        # `Série Justiça. XVIIM 4664`: the numbering of the papers is not part of the name.
        label = _clean(re.split(r"\.\s|\s(?=[IVXL]{1,6} ?[MJGN]\b)|\s(?=C[óo]dices?\b|Ma[çc]os?\b|Caixas?\b)", series)[0])
        if label and _fold(label) != _fold(fund):
            steps.append(Step("série", label if fund in ("HCA", "ADM", "CO", "SP", "WO", "FO") or re.match(r"I[G-]", label) else f"Série {label}"))
    for name, pattern in BOX_RES:
        if box := pattern.search(text):
            number = _clean(box[1]).upper()
            steps.append(Step("caixa", f"{name} {number}".strip()))
            break
    return steps


def _by_year(text: str, year: int) -> List[Step]:
    found = str(year) if year else (m[1] if (m := YEAR_RE.search(text)) else "")
    return [Step("ano", found)] if found else []


@lru_cache(maxsize=50000)
def path_of(kind: str, name: str, text: str, year: int = 0) -> Path:
    """The steps of a source. `name` is the archive, newspaper or body it was read as coming from; `text`, its reference."""
    whole = f"{text} | {name}"
    top = Step("tipo", KINDS.get(kind, "Arquivos e coleções"))
    if kind in ("archive", "letter", "court case"):
        archive = _archive(text) or _archive(name)
        if archive:
            return (Step("tipo", KINDS["archive"]), Step("arquivo", archive), *_inside(text, archive))
        if collection := _collection(text) or (_collection(f"{name} ") if kind == "archive" else ""):
            return (Step("tipo", KINDS["archive"]), Step("arquivo", UNPLACED), Step("fundo", collection), *(s for s in _inside(text, "") if s.level == "caixa"))
        inside = _inside(text, "")
        if inside:
            return (Step("tipo", KINDS["archive"]), Step("arquivo", UNPLACED), *inside)
        if kind == "archive":
            return (top, Step("arquivo", UNPLACED), Step("título", _clean(name)[:80] or "Outros"))
        if kind == "court case":
            name = re.sub(r"^(?:ibid\w*|idem)\W+(?:[^|]*\| )?", "", text, flags=re.I)
        return (top, Step("título", _clean(name)[:80] or "Outros"))
    if kind in ("newspaper", "periodical piece"):
        return (top, Step("título", _clean(name)[:80] or "Outros"), *_by_year(text, year))
    if kind in ("report", "parliament"):
        names, others = (REPORTS, "Outros relatórios") if kind == "report" else (PARLIAMENTS, "Outras atas")
        body = _first(names, whole, others)
        return (top, Step("título", body), *([Step("título", _clean(name)[:80] or "Sem título")] if body == others else _by_year(text, year)))
    if kind in IMAGES or kind == "diary":
        archive, title = _archive(text) or _archive(name), _clean(text)
        steps = [Step("título", IMAGES[kind])] if kind in IMAGES else []
        steps += [Step("arquivo", archive)] if archive else []
        if _fold(name) != _fold(archive):
            steps.append(Step("título", _clean(name)[:80] or "Outros"))
        return (top, *steps, *([Step("título", title[:80])] if title and _fold(title) != _fold(name) else []))
    sort = _first(LAWS, text[:60], "Outros atos")
    number = re.search(r"\bn\S{0,3}\s*(\d[\d.]*)", text)
    label = " de ".join(filter(None, [f"n. {number[1].strip('.')}" if number else "", str(year or "")]))
    return (top, Step("título", sort), *([Step("ano", label)] if label else []))


# `BRASIL. Ministério da Marinha`, and not `BRASIL, Assis.`, `BANCO DO BRASIL.` nor a book whose title begins with `U.S.`
STATE = r"BRASIL|BRAZIL|IMP[ÉE]RIO DO BRA[SZ]IL|(?:REP[ÚU]BLICA DOS )?ESTADOS UNIDOS DO BRA[SZ]IL|UNITED STATES(?: OF AMERICA)?|ESTADOS UNIDOS(?: DA AM[ÉE]RICA)?"
STATE_RE = re.compile(rf"(?:^\W*|[:;]\s+)(?:(?:{STATE})(?:\s*\([^)]*\))?\s*[.:]|(?<![:;]\s)U\. ?S\.)\s*")
OFFICIAL_LAW = r"(?:lei|leis|decretos?|decreto-lei|alvar[áa]s?|avisos?|decis[ãa]o|decis[õo]es|instru[çc][õo]es|regulamentos?|regimentos?|c[óo]digo|\[?constitui[çc][ãa]o|cole[cç][cç]?[ãa]o d[aeo]s? (?:leis|decis)|carta r[ée]gia|act|statutes|constitution)\b"
OFFICIAL_KINDS: Sequence[Tuple[Kind, str]] = (
    ("law", rf"^{OFFICIAL_LAW}"), ("report", r"\brelat[óo]rios?\b|\breports?\b"),
    ("parliament", r"\b(?:ana[ei]s|annaes|ac?tas|debates|di[áa]rios? (?:d[oa] )?(?:congresso|c[âa]mara)|congressional (?:globe|record)|annals|hansard)\b"), ("law", rf"[.;]\s+{OFFICIAL_LAW}"),
)


def of_official(text: str, year: int = 0) -> Path:
    """
    The path of a document of the State, from its reference. A report, a law or the minutes of a parliament goes where those that the books cite as such are;
    any other is of the body that made it.
    """
    state = STATE_RE.search(text)
    said = re.sub(rf"^\W*(?:{STATE}|U\. ?S\.|Brasil \(governo\))\s*[.,:]\s*", "", text[state.end():] if state else text, flags=re.I)
    body = _clean(re.split(r"\.\s|[,;:|]\s", said, maxsplit=1)[0])[:80]
    for kind, pattern in OFFICIAL_KINDS:
        if re.search(pattern, said, re.I):
            # Whose report it is, its body says better than its title: `Ministério da Marinha. Relatório apresentado à Assembleia`.
            own = kind == "report" and _first(REPORTS, body, "")
            return path_of(kind, body, body if own else said, year or next((int(m[1]) for m in YEAR_RE.finditer(said)), 0))
    return (Step("tipo", OFFICIAL), Step("título", body if re.search(r"[^\W\d_]{3}", body) else NO_BODY))


def said_alone(path: Path) -> Tuple[str, ...]:
    """What a source is called away from the tree: the archive or newspaper or, as `Marinha` says little, the kind and the body."""
    if path[0].label in GATHERED and path[1].label not in VAGUE:
        return (path[0].label, path[1].label)
    if path[0].label in GATHERED or path[1].label == NO_BODY:
        return (path[2].label if len(path) > 2 and path[2].level == "título" else path[0].label,)
    name = institution(path)
    return (name,) if name else ()


def _same(label: str) -> str:
    """What makes two labels one: `O Globo` and `Globo`, `Relatório.` and `Relatório`, `n. 2.040` and `n. 2040`, `III M 703`, `IIIM-703` and `IIIM 703`."""
    plain = _fold(re.sub(r"(?<=\d)\.(?=\d{3}(?!\d))", "", label))
    return re.sub(r"^(?:o|a|os|as|the|el|la|le) (?=\w)", "", re.sub(r"\b([ivx]+) ?([mjgn]) ?(?=\d)|\b(ig) ?(?=\d)", lambda m: f"{m[1] or ''}{m[2] or m[3]} ", plain))


def paths(rows: Sequence[Mapping[str, Any]]) -> Dict[int, Path]:
    """
    The path of each citation of a primary source, by its id. A collection cited in full once (`Henneberry Papers, Chicago
    Historical Society`) lends its archive to the times the same book cites it alone (`Henneberry Papers`).
    """
    found: Dict[int, Path] = {}
    keeper: Dict[Tuple[int, str], Counter] = defaultdict(Counter)

    def owner(label: str) -> str:
        return (_own_words(label) or [""])[-1]

    for r in rows:
        path = path_of(r["cited_kind"], r["cited_author_name"], reference_of(r), r["cited_year"] or 0)
        found[r["id"]] = path
        if len(path) > 2 and path[2].level == "fundo" and path[1].label != UNPLACED:
            keeper[(r["citing_work_id"], owner(path[2].label))][path[1].label, path[2].label] += 1
    for r in rows:
        path = found[r["id"]]
        if len(path) > 2 and path[1].label == UNPLACED and path[2].level == "fundo" and (known := keeper.get((r["citing_work_id"], owner(path[2].label)))):
            (archive, fund), _ = known.most_common(1)[0]
            if len({a for a, _ in known}) > 1:  # the papers of that family are in more than one place
                continue
            found[r["id"]] = (path[0], Step("arquivo", archive), Step("fundo", fund), *path[3:])
    return found


def reference_of(row: Mapping[str, Any]) -> str:
    """The text of the reference: as it was read or, once the user wrote it, as they did. `Ibid., maço 3` needs what it repeats."""
    if row["review"] in ("corrected", "created") or not row["raw"]:
        return row["cited_title"]
    return f"{row['raw']} | {row['cited_title']}" if REPEATS_RE.search(row["raw"]) else row["raw"]


def tree(rows: Sequence[Mapping[str, Any]], placed: Optional[Mapping[int, Path]] = None) -> List[Dict[str, Any]]:
    """
    The sources as nested nodes: label, level, how many citations, which works use each, and the ids of the citations that
    stop there. `vague` are those that gather different sources: a label of `VAGUE`, or a name that says nothing (`The Papers`) where nothing
    above it says whose it is, as inside an archive it is a fund. The titles of newspapers are left as they are: `The State` is one. The most used come first, but years and boxes keep their order. `placed` are their `paths`, when these are only
    some of the citations of the books.
    """
    root: Dict[str, Any] = {"children": {}}
    placed = paths(rows) if placed is None else placed
    for r in rows:
        node = root
        for step in placed[r["id"]]:
            node = node["children"].setdefault(_same(step.label) or step.label, {"labels": Counter(), "level": step.level, "count": 0, "works": Counter(), "ids": [], "children": {}})
            node["labels"][step.label] += 1
            node["count"] += 1
            node["works"][r["citing_work_id"]] += 1
        node["ids"].append(r["id"])

    def natural(text: str) -> List[Any]:
        return [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.split(r"(\d+)", text) if p]

    def finished(node: Dict[str, Any], path: str, nobody: bool = True) -> List[Dict[str, Any]]:
        out = []
        for key, child in node["children"].items():
            here = f"{path}/{key}" if path else key
            label = child["labels"].most_common(1)[0][0]
            vague = label in VAGUE or nobody and child["level"] in ("fundo", "título") and _names_nothing(label)
            out.append({
                "key": here, "label": label, "vague": vague, "level": child["level"], "count": child["count"],
                "works": child["works"].most_common(), "ids": child["ids"], "children": finished(child, here, nobody and (vague or child["level"] == "tipo" and label != KINDS["newspaper"])),
            })
        return sorted(out, key=lambda n: (n["label"] == UNPLACED, natural(n["label"].lower())) if n["level"] in ("ano", "caixa") else (n["label"] == UNPLACED, [(0, -len(n["works"]), ""), (0, -n["count"], "")]))

    def named(nodes: List[Dict[str, Any]], kind: str = "") -> List[Dict[str, Any]]:
        for n in nodes:
            named(n["children"], kind or n["label"])
            n["label"] = shown(kind, n["label"]) if kind else say(n["label"])
        return nodes

    return named(finished(root, ""))


def ids_under(node: Mapping[str, Any]) -> List[int]:
    return [*node["ids"], *(i for child in node["children"] for i in ids_under(child))]


def places(tree: Sequence[Mapping[str, Any]], vague: bool = True) -> Iterator[Tuple[Mapping[str, Any], str, int]]:
    """
    The archives, newspapers and bodies of a `tree`, those in more works first, each followed by the funds and series inside it: the
    node, the kind it is of, and how deep it is. Boxes and years are only for the tree itself. Without the `vague` ones, what has a
    name inside them takes their place, as the papers of a family whose archive nobody said.
    """
    def inside(node: Mapping[str, Any]) -> List[Mapping[str, Any]]:
        return [n for n in node["children"] if n["level"] in ("arquivo", "fundo", "série", "título")]

    def named(nodes: Iterable[Mapping[str, Any]]) -> Iterator[Mapping[str, Any]]:
        for n in nodes:
            if n["vague"] and not vague:
                yield from named(inside(n))
            else:
                yield n

    def walk(node: Mapping[str, Any], kind: str, depth: int) -> Iterator[Tuple[Mapping[str, Any], str, int]]:
        yield node, kind, depth
        for n in named(inside(node)):
            yield from walk(n, kind, depth + 1)

    found = [(n, kind["label"]) for kind in tree for n in named(kind["children"])]
    for node, kind in sorted(found, key=lambda f: (-len(f[0]["works"]), -f[0]["count"], f[0]["label"])):
        yield from walk(node, kind, 0)


def institution(path: Path) -> Optional[str]:
    """The archive, newspaper or body: what is worth a column in the map of a book."""
    if len(path) < 2:
        return None
    if path[0].label == KINDS["image"] and len(path) > 2:  # who made it, or who keeps it, as all the photographs of a book are not one source
        return path[2].label
    return path[2].label if path[1].label == UNPLACED and len(path) > 2 else path[1].label


# --------------------------------------------------------------------------- one source, written in two ways

SMALL = set("o a os as um uma de da do das dos e em no na nos nas para por the of and for in on to el los las del le les du des y ministerio ministro".split())
ALIKE, SHARE = 0.85, 0.5  # of the letters, or of the words, when all those of the shorter name are in the other


def _spelled(word: str) -> str:
    """As it is written today: `Commercio`, `Theatro`, `Annaes`."""
    return re.sub(r"aes$", "ais", re.sub(r"(.)\1", r"\1", word.replace("ph", "f").replace("th", "t").replace("y", "i")))


def _words(name: str) -> List[str]:
    return [_spelled(w) for w in re.sub(r"\bn ?y\b", "new york", name).split() if w not in SMALL]


def _near(word: str) -> Set[str]:
    """Two words that have one of these in common are a letter apart at most, or nearly so, as scans make them: `Diário` and `Didrio`."""
    return {word, *(word[:i] + word[i + 1:] for i in range(len(word)))} if len(word) > 4 and not word.isdigit() else {word}


class Names:
    """
    The nodes of a tree by their names, to find those that may be a source written in another way. They are compared by their keys, which are in the language
    of the source whatever that of the screen. A word that many of them have, as `nacional`, says little. The name of a series says nothing without its archive.
    """

    def __init__(self, nodes: Iterable[Mapping[str, Any]]):
        self.nodes = [n for n in nodes if n["level"] != "série"]
        self.words = [_words(name_key(n)) for n in self.nodes]
        self.found: Dict[str, Set[int]] = defaultdict(set)
        self.initials: Dict[str, Set[int]] = defaultdict(set)
        self.many: Counter = Counter()
        for i, words in enumerate(self.words):
            self.many.update(set(words))
            for word in words:
                for near in _near(word):
                    self.found[near].add(i)
            if len(words) > 2:
                self.initials["".join(w[0] for w in words)].add(i)

    def _weight(self, words: Iterable[str]) -> float:
        return sum(1 / (1 + math.log(1 + self.many[w])) for w in words)

    def like(self, node: Mapping[str, Any]) -> List[Mapping[str, Any]]:
        """The most alike first. The node itself is there too, if it is one of them."""
        mine = _words(name_key(node))
        near = {w: _near(w) for w in mine}
        scores: Dict[int, float] = {}
        if node["level"] == "série":
            return []
        for i in {i for keys in near.values() for key in keys for i in self.found.get(key, ())}:
            theirs = self.words[i]
            short, long = sorted((set(mine), set(theirs)), key=self._weight)
            letters = SequenceMatcher(None, " ".join(mine), " ".join(theirs), autojunk=False).ratio()
            inside = all(any(_near(w) & _near(x) for x in long) for w in short)
            # `El Nacional` is no `Arquivo Nacional`: between kinds, the names must be nearer.
            share = self._weight(short) / (self._weight(long) or 1) if inside else 0.0
            if letters >= ALIKE or share > SHARE and (letters >= 0.7 or kind_key(node) == kind_key(self.nodes[i])):
                scores[i] = letters + share
        if re.fullmatch(r"[A-Z]{3,8}", node["label"]):
            scores.update((i, 2) for i in self.initials.get(node["label"].lower(), ()))
        elif len(mine) > 2 and (sigla := "".join(w[0] for w in mine)):
            scores.update((i, 2) for i in self.found.get(sigla, ()) if self.nodes[i]["label"] == sigla.upper())
        return [self.nodes[i] for i in sorted(scores, key=lambda i: (-scores[i], -len(self.nodes[i]["works"]), i))]


def name_key(node: Mapping[str, Any]) -> str:
    """Its name in its key, which is of the source and not of the screen, as the labels are."""
    return node["key"].rsplit("/", 1)[-1]


def kind_key(node: Mapping[str, Any]) -> str:
    return node["key"].split("/", 1)[0]
