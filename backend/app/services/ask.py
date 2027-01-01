"""Questions, claims and hypotheses put to the library.

All three work the same way: find the passages that mention the subject and, if AI is on,
have it comment on those passages and nothing else. Everything shown opens in the Reader: the
passages that cite something come first, and then the best page of each of the works that speak of it.

A claim may say whose it is: an author, a work and a page. Then only those works are searched, whatever is in focus, and the page comes before all the rest.
"""

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Any, AsyncIterator, Dict, List, Optional, Set, Tuple

from app.db import db_session, json_loads
from app.language import current, of, say
from app.services import cited_place, maps
from app.services.llm_provider import get_settings, stream_llm
from app.services.names import name_tokens
from app.services.pages import flow, load_pages, page_ref, pages_of
from app.services.same_people import People
from app.services.search import find_pages, find_passages

SYSTEM = {"pt": (
    "Você ajuda uma pesquisa em história. Responda em português, usando somente os trechos "
    "numerados que receber e citando o número entre colchetes, como [2], em cada afirmação. "
    "Se os trechos não bastarem, diga o que falta. Nunca invente autor, obra, data ou página."
), "en": (
    "You help with research in history. Answer in English, using only the numbered passages you are given and citing their number "
    "in brackets, as [2], in each statement. If the passages are not enough, say what is missing. Never invent an author, work, date or page."
)}
TASKS = {"pt": {
    "question": "Responda à pergunta",
    "claim": "Diga se os trechos confirmam, contrariam ou não tratam da afirmação, e que ressalva falta a ela",
    "hypothesis": "Separe o que nos trechos favorece e o que enfraquece a hipótese, e diga que fonte a decidiria",
}, "en": {
    "question": "Answer the question",
    "claim": "Say whether the passages confirm, contradict or do not deal with the claim, and what qualification it lacks",
    "hypothesis": "Separate what in the passages favours the hypothesis from what weakens it, and say what source would decide it",
}}


def _numbered(passages: List[Dict[str, Any]]) -> str:
    return "\n\n".join(
        f"[{i}] {p['title']} ({p['year']}), {page_ref(p)}{of(', citando ', ', citing ') if p['cited'] else ''}"
        f"{'; '.join(c['author'] for c in p['cited'][:4])}:\n{p['quote']}"
        for i, p in enumerate(passages, 1)
    )


MOST_WORKS = 4  # whose page is shown, when an author has many here
MOST_PAGES = 3  # of `45-60`


@dataclass
class Where:
    """Where to look: `works` is None for all the library, and `page` is as the user wrote it."""

    works: Optional[Set[int]] = None
    collection: str = ""  # its name
    only: str = ""  # the author or the work that was chosen, as it is shown
    page: str = ""


def works_of(conn: sqlite3.Connection, author: str) -> Tuple[str, Set[int]]:
    """The works here by an author. A surname alone is enough when only one person here has it."""
    rows = conn.execute("SELECT work_id, author_name FROM work_authors ORDER BY work_id").fetchall()
    known = People(conn)
    found = [r for r in rows if known.same(r["author_name"], author)]
    tokens = name_tokens(author)
    if not found and len(tokens) == 1:
        found = [r for r in rows if name_tokens(r["author_name"])[-1:] == tokens]
        people: List[str] = []
        for r in found:
            if not any(known.same(r["author_name"], p) for p in people):
                people.append(r["author_name"])
        if len(people) > 1:
            raise ValueError(f"Há mais de um autor com este sobrenome no acervo: {'; '.join(people)}. Escreva o nome todo.")
    if not found:
        raise ValueError(f"Não há nenhuma obra de {author} no acervo.")
    return known.shown(max((r["author_name"] for r in found), key=len)), {r["work_id"] for r in found}


def where(conn: sqlite3.Connection, collection: str = "", author: str = "", work_id: Optional[int] = None, page: str = "") -> Where:
    """A work wins over its author, and both over the collection in focus."""
    author, page = author.strip(), page.strip()
    if page and not (author or work_id):
        raise ValueError("Para ir a uma página, escolha também o autor ou a obra.")
    if page and not pages_of(page) and not cited_place.ROMAN_PAGE_RE.fullmatch(page):
        raise ValueError("Escreva a página como um número: 45, 45-47 ou xii.")
    if work_id:
        row = conn.execute("SELECT title FROM works WHERE id = ?", (work_id,)).fetchone()
        if not row:
            raise ValueError("Obra não encontrada.")
        return Where({work_id}, "", row["title"], page)
    if author:
        name, works = works_of(conn, author)
        return Where(works, "", name, page)
    row = conn.execute("SELECT name FROM collections WHERE key = ?", (collection,)).fetchone()
    return Where(maps.scope(conn, collection=collection), row[0] if row else collection)


def choices(conn: sqlite3.Connection, author: str = "") -> Dict[str, Any]:
    """The authors with a work here to read, and those works; only his, if one is given."""
    problem, only = "", None
    if author.strip():
        try:
            only = works_of(conn, author.strip())[1]
        except ValueError as e:
            problem, only = str(e), set()
    readable = {r[0] for r in conn.execute("SELECT work_id FROM documents WHERE is_main = 1 AND status = 'read'")}
    known = People(conn)
    authors = {known.shown(r[0]) for r in conn.execute("SELECT DISTINCT author_name FROM work_authors WHERE work_id IN (SELECT value FROM json_each(?))", (json.dumps(sorted(readable)),))}
    works = maps._works(conn, readable if only is None else readable & only)
    return {"authors": sorted(authors, key=lambda a: (name_tokens(a)[-1:], a)), "works": sorted(works, key=lambda w: w["title"].lower()), "problem": problem}


def _indicated(conn: sqlite3.Connection, at: Where) -> Tuple[List[Dict[str, Any]], List[str]]:
    """The pages the user named, whole and without their notes, and why each one that is missing is so."""
    found: List[Dict[str, Any]] = []
    remarks: List[str] = []
    works = maps._works(conn, at.works or ())
    many = len(works) > 1
    for w in works:
        document, first, why = cited_place.in_work(conn, w["id"], at.page)
        if why:
            remarks.append(f"{w['title']}: {why}" if many else why)
        if not first:
            continue
        if len({p["work_id"] for p in found}) == MOST_WORKS:
            remarks.append(say("Mais obras deste autor têm esta página. Escolha uma para ver a dela."))
            break
        asked = {n: said for said in reversed(pages_of(at.page)[:MOST_PAGES]) for _, n, _ in [cited_place.in_work(conn, w["id"], said)] if n}
        for num in sorted(asked) or [first]:
            page = load_pages(conn, document, num, num)[0]
            # The number may have been read wrong, and the page found by those around it: then it is the one that was asked.
            printed = page.printed if num not in asked or asked[num] in pages_of(page.printed) else asked[num]
            found.append({
                "event_id": None, "work_id": w["id"], "title": w["title"], "year": w["year"], "page_num": num, "printed_page": printed, "section_name": "",
                "quote": flow([page], markers=False).text.strip(), "stance": "", "cited": [], "indicated": True,
            })
    return found, remarks


async def stream_ask(kind: str, text: str, at: Where = Where()) -> AsyncIterator[Dict[str, Any]]:
    """Only the works of `at` are searched, and the answer says so. The page that was named is the first of the passages."""
    name = at.collection
    with db_session() as conn:
        cfg = get_settings(conn)
        named, remarks = _indicated(conn, at) if at.page else ([], [])
        passages = find_passages(conn, text, works=at.works)
        cited = len(passages)
        passages += find_pages(conn, text, [p["quote"] for p in [*named, *passages]], works=at.works)
    yield {
        "type": "step", "id": "search", "title": say("Busca em {}", at.only) if at.only else say("Busca na coleção “{}”", name) if name else say("Busca no acervo"), "status": "done",
        "detail": say("{} trechos com citação e {} páginas de obras", cited, len(passages) - cited),
    }
    passages = [*named, *passages]

    answer = {"text": "", "model_used": ""}
    if passages:
        async for ev in stream_llm(cfg, SYSTEM[current()], f"{TASKS[current()][kind]}: {text}\n\n{of('Trechos', 'Passages')}:\n\n{_numbered(passages)}", "Leitura dos trechos"):
            if ev["type"] == "llm_done":
                answer = ev
            else:
                yield ev

    result = {"text": answer["text"], "model_used": answer["model_used"], "passages": passages, "collection": name, "only": at.only, "remarks": remarks}
    if kind == "question":
        now = datetime.now().isoformat(timespec="seconds")
        with db_session() as conn:
            conn.executemany(
                "INSERT INTO chat_messages (role, content, evidence_json, model_used, created_at) VALUES (?, ?, ?, ?, ?)",
                [
                    ("user", text, "{}", "", now),
                    ("assistant", result["text"], json.dumps({"passages": passages, "collection": name}), result["model_used"], now),
                ],
            )
    yield {"type": "done", **result}


def list_questions(conn) -> List[Dict[str, Any]]:
    return [
        {"id": r["id"], "role": r["role"], "text": r["content"], "model_used": r["model_used"],
         "passages": [], "works": [], "collection": "", **json_loads(r["evidence_json"], {})}
        for r in conn.execute("SELECT * FROM chat_messages ORDER BY id")
    ]
