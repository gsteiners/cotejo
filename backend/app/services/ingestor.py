import json
import os
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional

import httpx

from app.db import PDF_DIR, insert_row, rebuild_fts, stored_pdf_path
from app.services import ai_review, carry, corrections, epub_pictures, redo
from app.services.citations import engine, identify, store
from app.services.epub import read_epub
from app.services.llm_provider import get_settings
from app.services.names import name_tokens, same_person, strip_accents
from app.services.pages import Page, flow, save_pages
from app.services.pdf import Eyes, read_pdf


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", strip_accents(text or "").lower()).strip("-")
    return s[:90] or "sem-titulo"


def make_bib_key(first_author: str, year: int, title: str) -> str:
    first_author, title = strip_accents(first_author), strip_accents(title)
    surname = re.sub(r"[^a-z]", "", (first_author.split()[-1] if first_author else "anon").lower()) or "anon"
    words = [re.sub(r"[^a-z]", "", w.lower()) for w in title.split() if len(w) > 3]
    stop = {"with", "from", "that", "this", "toward", "towards", "para", "pelo", "pela", "como", "entre", "sobre"}
    kw = next((w for w in words if w and w not in stop), words[0] if words else "obra")
    return f"{surname}{year}{kw}"


SECTION_NAMES = {
    "Introdução": r"introdu[çc][ãa]o|introduction",
    "Conclusão": r"conclus[ãa]o|considera[çc][õo]es finais|conclusions?",
    "Apêndice": r"ap[êe]ndice|anexo|appendix",
}
SECTION_RE = re.compile("|".join(rf"^\W*(?:\d+\W+)?(?:{rx})\W*$" for rx in SECTION_NAMES.values()), re.I | re.M)

def detect_section(text_before: str) -> str:
    found = list(SECTION_RE.finditer(text_before))
    if not found:
        return ""
    return next(name for name, rx in SECTION_NAMES.items() if re.search(rx, found[-1].group(0), re.I))


def ensure_thinker(
    conn: sqlite3.Connection,
    name: str,
    affiliation: str = "",
    openalex_id: str = "",
    bio: str = "",
    tags: Optional[List[str]] = None,
) -> int:
    clean = name.strip()
    slug = slugify(clean)
    if slug == slugify(""):  # a name in another alphabet
        slug = clean.lower()
    row = conn.execute("SELECT id FROM thinkers WHERE slug = ? OR lower(name) = lower(?)", (slug, clean)).fetchone()
    if row:
        return int(row["id"])
    if tokens := name_tokens(clean):
        near = conn.execute("SELECT id, name FROM thinkers WHERE slug LIKE ?", (f"%{slugify(tokens[-1])}%",))
        same = [int(r["id"]) for r in near if same_person(r["name"], clean)]
        if len(same) == 1:
            return same[0]
    cur = conn.execute(
        """INSERT INTO thinkers (name, slug, entity_type, years_active, affiliation, bio, tags_json, openalex_id, last_audited_at)
           VALUES (?, ?, 'author', ?, ?, ?, ?, ?, ?)""",
        (
            clean,
            slug,
            "",
            affiliation,
            bio,
            json.dumps(tags or []),
            openalex_id,
            datetime.now().strftime("%Y-%m-%d"),
        ),
    )
    thinker_id = int(cur.lastrowid)
    # Someone who was only cited, and in a current by name, now has a work here.
    for r in conn.execute("SELECT school_id, name FROM school_names").fetchall():
        if same_person(r["name"], clean):
            conn.execute("INSERT OR IGNORE INTO school_members (school_id, thinker_id) VALUES (?, ?)", (r["school_id"], thinker_id))
            conn.execute("DELETE FROM school_names WHERE school_id = ? AND name = ?", (r["school_id"], r["name"]))
    return thinker_id


READABLE = {"pdf": read_pdf, "epub": read_epub}


def parse_document(file: Path, cites: bool = True) -> Dict[str, Any]:
    """
    The pages of a PDF or an EPUB, its outline and, unless `cites` is false, its citations, which are what takes long. Uses no
    database, as it may run in another process.
    """
    # Files in Zotero are what their name says, but ours are always PDFs.
    parsed = {"notes": [], **READABLE.get(file.suffix.lower().lstrip("."), read_pdf)(file)}
    pages: List[Page] = parsed["pages"]
    full_text = flow(pages, markers=False).text  # with the notes, which are not known yet
    notes = parsed.pop("notes")
    parsed["reading"] = engine.read(pages, parsed["outline"], notes, Eyes(file), lambda page: epub_pictures.captions(file, page)) if cites else None
    for p in pages:
        p.__dict__.pop("words", None)  # what was unpacked would only make the way back from the other process longer
    return {**parsed, "full_text": full_text}


def store_reading(conn: sqlite3.Connection, work_id: int, document_id: int, parsed: Dict[str, Any]) -> Dict[str, Any]:
    """
    Keeps what was read in a document and replaces the citations of its work, except those the user reviewed. Without a `reading`, there are none to put in
    their place. What the user did over the old text goes to the new one (`carry.py`), which has to know the old before it is replaced.
    """
    from app.services import checking  # which imports this module

    pages, outline = parsed["pages"], parsed["outline"]
    before = carry.Before(conn, work_id, document_id, pages)
    carry.note_texts(conn, before)
    conn.execute("UPDATE works SET full_text = ? WHERE id = ?", (parsed["full_text"], work_id))
    conn.execute("UPDATE documents SET outline_json = ? WHERE id = ?", (json.dumps(outline, ensure_ascii=False), document_id))
    save_pages(conn, document_id, pages)
    conn.execute("DELETE FROM citation_events WHERE citing_work_id = ? AND review = ''", (work_id,))
    conn.execute("DELETE FROM notes WHERE document_id IN (SELECT id FROM documents WHERE work_id = ?)", (work_id,))
    stats = store.save(conn, work_id, document_id, pages, outline, parsed["reading"] or engine.Reading())
    conn.execute("UPDATE works SET reading_only = ? WHERE id = ?", (parsed["reading"] is None, work_id))
    if parsed["reading"] is None:  # nobody looked at how it cites
        conn.execute("UPDATE documents SET profile_json = '{}' WHERE id = ?", (document_id,))
    carried = corrections.reapply(conn, work_id, document_id, pages, before)
    redo.forget(conn, work_id)  # what was undone is of the text and of the citations of before
    carry.take(conn, work_id, before)
    ai_review.after_reading(conn, work_id)
    checking.after_reading(conn, work_id, carried)
    identify.drop_unused(conn)
    rebuild_fts(conn, work_id)
    return stats


def ingest_uploaded_pdf(conn: sqlite3.Connection, filename: str, file_bytes: bytes, *overrides: Any) -> Dict[str, Any]:
    """Keep the PDF in the library folder and read it. If anything fails, the file does not stay behind."""
    safe_name = re.sub(r"[^a-zA-Z0-9._-]+", "_", strip_accents(filename))
    pdf_file = PDF_DIR / f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{safe_name}"
    pdf_file.write_bytes(file_bytes)
    try:
        return _ingest_stored_pdf(conn, filename, pdf_file, *overrides)
    except Exception:
        pdf_file.unlink(missing_ok=True)
        raise


def _ingest_stored_pdf(
    conn: sqlite3.Connection,
    filename: str,
    pdf_file: Path,
    title_override: str = "",
    authors_override: str = "",
    year_override: int = 0,
    venue_override: str = "",
    cites: bool = True,
) -> Dict[str, Any]:
    parsed = parse_document(pdf_file, cites)
    first_page_lines = [ln.strip() for ln in parsed["pages"][0].text.splitlines() if ln.strip()]
    inferred_title = title_override.strip() or (first_page_lines[0][:220] if first_page_lines else Path(filename).stem)
    # 0 means unknown. The first page is searched, minus years in parentheses, which belong to citations.
    years = [int(y) for y in re.findall(r"(?<!\()\b(?:19|20)\d\d\b(?!\))", "\n".join(first_page_lines[:12]))]
    year = year_override or max((y for y in years if y <= datetime.now().year), default=0)

    # "Ana Prado; Bento Lima" (or comma-separated when no semicolon is given)
    sep = ";" if ";" in authors_override else ","
    authors = [a.strip() for a in authors_override.split(sep) if a.strip()] if authors_override else []
    heading = re.search(r"(?m)^\W*(?:abstract|resumo)\W*$", "\n".join(p.text for p in parsed["pages"][:12]), re.I)
    start = parsed["full_text"].find(heading[0].strip()) + len(heading[0].strip()) if heading else 0
    abstract = parsed["full_text"][start:start + 1000].strip()

    slug = slugify(f"{inferred_title}-{year}-{datetime.now().strftime('%H%M%S')}")
    bib_key = make_bib_key(authors[0] if authors else "", year, inferred_title)
    if conn.execute("SELECT 1 FROM works WHERE bib_key = ?", (bib_key,)).fetchone():
        bib_key = f"{bib_key}_{datetime.now().strftime('%H%M%S')}"

    cur = conn.execute(
        """INSERT INTO works (
             bib_key, title, slug, year, venue, venue_tier, work_type, kind,
             abstract, held, read_status, added_at, tags_json, tldr
           ) VALUES (?, ?, ?, ?, ?, '', 'other', 'primary', ?, 1, 'parsed', ?, ?, ?)""",
        (
            bib_key,
            inferred_title,
            slug,
            year,
            venue_override.strip(),
            abstract,
            datetime.now().strftime("%Y-%m-%d"),
            "[]",
            abstract[:240],
        ),
    )
    work_id = int(cur.lastrowid)
    document_id = insert_row(conn, "documents", {
        "work_id": work_id, "source": "upload", "path": stored_pdf_path(pdf_file), "format": "pdf", "is_main": 1, "status": "read",
    })
    for idx, author_name in enumerate(authors):
        tid = ensure_thinker(conn, author_name)
        conn.execute(
            "INSERT INTO work_authors (work_id, thinker_id, author_name, author_order) VALUES (?, ?, ?, ?)",
            (work_id, tid, author_name, idx),
        )

    cite_stats = store_reading(conn, work_id, document_id, parsed)
    identify.relink(conn)
    return {
        "work_id": work_id,
        "bib_key": bib_key,
        "title": inferred_title,
        "year": year,
        "page_count": len(parsed["pages"]),
        "citation_extraction": cite_stats,
    }


BIBTEX_WORK_TYPES = {
    "article": "article", "book": "book", "incollection": "chapter", "inbook": "chapter",
    "phdthesis": "thesis", "mastersthesis": "thesis",
}


def ingest_bibtex_entries(conn: sqlite3.Connection, bibtex: str) -> Dict[str, Any]:
    entries = re.split(r"(?=@\w+\s*\{)", bibtex.strip())
    imported = []
    for raw in entries:
        raw = raw.strip()
        if not raw.startswith("@"):
            continue
        header_m = re.match(r"@(\w+)\s*\{\s*([^,]+),", raw)
        if not header_m:
            continue
        entry_type = header_m.group(1).lower()
        bib_key = header_m.group(2).strip()

        def grab(field: str) -> str:
            fm = re.search(rf"\b{field}\s*=\s*(?:\{{((?:[^{{}}]|\{{[^{{}}]*\}})*)\}}|\"([^\"]*)\"|(\d+))", raw, re.IGNORECASE | re.DOTALL)
            if not fm:
                return ""
            val = fm.group(1) or fm.group(2) or fm.group(3) or ""
            return re.sub(r"\s+", " ", val.replace("{", "").replace("}", "")).strip()

        title = grab("title")
        if not title:
            continue
        year_s = grab("year")
        year = int(year_s[:4]) if year_s[:4].isdigit() else 0
        venue = grab("booktitle") or grab("journal") or grab("publisher") or grab("school")
        authors_raw = grab("author")
        authors = [a.strip() for a in re.split(r"\s+and\s+", authors_raw) if a.strip()]
        abstract = grab("abstract")
        url = grab("url")
        doi = grab("doi")

        slug = slugify(f"{title}-{year}")
        if conn.execute("SELECT 1 FROM works WHERE bib_key = ? OR slug = ?", (bib_key, slug)).fetchone():
            continue

        work_type = BIBTEX_WORK_TYPES.get(entry_type, "other")
        cur = conn.execute(
            """INSERT INTO works (
                 bib_key, title, slug, year, venue, work_type, kind, doi, url, abstract, full_text,
                 held, read_status, added_at, tags_json, tldr
               ) VALUES (?, ?, ?, ?, ?, ?, 'primary', ?, ?, ?, ?, 0, 'unread', ?, ?, ?)""",
            (
                bib_key,
                title,
                slug,
                year,
                venue,
                work_type,
                doi,
                url,
                abstract,
                abstract,
                datetime.now().strftime("%Y-%m-%d"),
                "[]",
                abstract[:240],
            ),
        )
        wid = int(cur.lastrowid)
        for idx, a_name in enumerate(authors):
            # Convert "Last, First" -> "First Last"
            if "," in a_name:
                parts = [p.strip() for p in a_name.split(",", 1)]
                a_name = f"{parts[1]} {parts[0]}".strip()
            tid = ensure_thinker(conn, a_name)
            conn.execute(
                "INSERT INTO work_authors (work_id, thinker_id, author_name, author_order) VALUES (?, ?, ?, ?)",
                (wid, tid, a_name, idx),
            )
        imported.append({"work_id": wid, "bib_key": bib_key, "title": title, "year": year})

    rebuild_fts(conn)
    identify.relink(conn)
    return {"imported_count": len(imported), "imported": imported}


def reconstruct_openalex_abstract(inverted_index: Optional[Dict[str, List[int]]]) -> str:
    if not inverted_index:
        return ""
    pos_map: Dict[int, str] = {}
    for word, positions in inverted_index.items():
        for p in positions:
            pos_map[p] = word
    return " ".join(pos_map[i] for i in sorted(pos_map.keys()))


# --------------------------------------------------------------------------- OpenAlex

Row = Dict[str, Any]
SEEDS = 3  # the most cited works of an author, of which those that cite them may come too
SOON = 60  # seconds: a shorter wait is for too many requests at once, and not for the limit of the day
OPENALEX_TIMEOUT = 30.0


class OpenAlexError(RuntimeError):
    """OpenAlex did not give what was asked. The message is for the user, and has nothing of what was sent nor of what came."""


class OpenAlexUnavailable(OpenAlexError):
    """Nor would it give anything else now: the key, the limit of the day, or the internet."""


class Found(NamedTuple):
    """What OpenAlex answered, before any of it is kept."""

    name: str  # of the author, as it is there; or the topic
    author: Row  # empty for a topic
    works: List[Row]
    citing: Dict[str, List[Row]]  # those that cite each work, by its id there: only of the works for which the search was answered
    problem: str  # why some of `citing` is missing, for the user


def openalex_url() -> str:
    """`COTEJO_OPENALEX_URL` is for trying things out."""
    return os.environ.get("COTEJO_OPENALEX_URL") or "https://api.openalex.org"


def _openalex_id(row: Row) -> str:
    return str(row["id"]).split("/")[-1]


def _back_at(seconds: int, now: datetime) -> str:
    """When the limit of the day is whole again. Each account has its own time for that, and so has each network without a key."""
    back = now + timedelta(seconds=seconds + 59)  # never a minute too early
    return f"Ele volta {'' if back.date() == now.date() else 'amanhã '}às {back:%H:%M}."


def _refused(resp: httpx.Response, has_key: bool) -> OpenAlexError:
    """What to tell the user of an answer that is not one. What OpenAlex says itself is not shown, as it might repeat the key."""
    if resp.status_code in (401, 403):
        return OpenAlexUnavailable(
            "O OpenAlex não aceitou a chave. Confira-a nas configurações, e se o e-mail da sua conta no OpenAlex já foi confirmado." if has_key
            else "O OpenAlex recusou o pedido sem chave. Cadastre uma chave gratuita nas configurações."
        )
    if resp.status_code == 429:
        try:
            reason = str(resp.json().get("reason") or "")
        except (ValueError, AttributeError):
            reason = ""
        # Both are in seconds; the first is that of the day, and the second may be of this second.
        waits = [int(w) for name in ("X-RateLimit-Reset", "Retry-After") if (w := resp.headers.get(name, "").strip()).isdecimal()]
        if reason != "daily_budget" and (reason or (waits and waits[-1] <= SOON)):
            return OpenAlexUnavailable("O OpenAlex está ocupado. Tente de novo daqui a pouco.")
        back = _back_at(waits[0], datetime.now()) if waits and waits[0] <= 86400 else "Tente de novo amanhã."
        return OpenAlexUnavailable(
            f"O limite diário do OpenAlex acabou. {back}" if has_key
            else f"O limite diário do OpenAlex sem chave acabou. {back} Com uma chave gratuita, cadastrada nas configurações, ele é dez vezes maior."
        )
    if resp.status_code >= 500:
        return OpenAlexError(f"O OpenAlex está com problemas (erro {resp.status_code}). Tente de novo mais tarde.")
    return OpenAlexError(f"O OpenAlex respondeu com o erro {resp.status_code}. Tente de novo mais tarde.")


async def _results(client: httpx.AsyncClient, path: str, **params: Any) -> List[Row]:
    try:
        resp = await client.get(path, params=params)
        if resp.status_code != 200:
            raise _refused(resp, "Authorization" in client.headers)
        rows = resp.json()["results"]
        return [r for r in rows if _openalex_id(r)]
    except httpx.TimeoutException as e:
        raise OpenAlexUnavailable("O OpenAlex demorou demais para responder. Tente de novo daqui a pouco.") from e
    except httpx.HTTPError as e:
        raise OpenAlexUnavailable("Não consegui falar com o OpenAlex. Confira a internet.") from e
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise OpenAlexError("Não entendi a resposta do OpenAlex. Tente de novo mais tarde.") from e


async def find_in_openalex(key: str, query: str, entity_type: str = "author", max_works: int = 15, harvest_citations: bool = True) -> Found:
    """An author's or a topic's most cited works, and optionally those that cite the first ones of the author. It writes nothing, so that no
    database waits for the internet. Without the works there is nothing, and it raises; without those that cite them, `problem` says why.

    The key, which is optional, goes only in a header: an address is written in logs and errors.
    """
    if key and not re.fullmatch(r"[!-~]+", key):  # it does not fit in a header, and what complains of that would show it
        raise OpenAlexUnavailable("O OpenAlex não aceitou a chave. Confira-a nas configurações, e se o e-mail da sua conta no OpenAlex já foi confirmado.")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    most_cited = {"sort": "cited_by_count:desc", "per-page": min(max_works, 30)}
    async with httpx.AsyncClient(base_url=openalex_url(), timeout=OPENALEX_TIMEOUT, headers=headers) as client:
        if entity_type != "author":
            return Found(query, {}, await _results(client, "/works", search=query, **most_cited), {}, "")
        authors = await _results(client, "/authors", search=query, **{"per-page": 1})
        if not authors:
            raise OpenAlexError(f"Nenhum autor encontrado no OpenAlex para “{query}”.")
        author = authors[0]
        works = await _results(client, "/works", filter=f"author.id:{_openalex_id(author)}", **most_cited)

        seeds = [_openalex_id(w) for w in works if (w.get("display_name") or "").strip()][:SEEDS] if harvest_citations else []
        citing: Dict[str, List[Row]] = {}
        failure = ""
        for seed in seeds:
            try:
                citing[seed] = await _results(client, "/works", filter=f"cites:{seed}", sort="cited_by_count:desc", **{"per-page": 10})
            except OpenAlexError as e:
                failure = str(e)
                if isinstance(e, OpenAlexUnavailable):
                    break
    if failure:
        what = f"só consegui saber quem cita {len(citing)} das {len(seeds)} mais citadas" if citing else "não consegui saber quem as cita"
        failure = f"As obras foram importadas, mas {what}. {failure}"
    return Found(author.get("display_name") or query, author, works, citing, failure)


def _names(work: Row) -> List[str]:
    return [name for a in work.get("authorships") or [] if (name := (a.get("author") or {}).get("display_name"))]


def _free_bib_key(conn: sqlite3.Connection, names: List[str], year: int, title: str, openalex_id: str) -> str:
    key = make_bib_key(names[0] if names else "", year, title)
    tries = (key, f"{key}_{openalex_id[-4:].lower()}", f"{key}_{openalex_id.lower()}")
    return next((k for k in tries if not conn.execute("SELECT 1 FROM works WHERE bib_key = ?", (k,)).fetchone()), tries[-1])


def store_from_openalex(conn: sqlite3.Connection, found: Found) -> Dict[str, Any]:
    """Keeps what was found. These are catalogue records only: no file comes with them."""
    oa_author_id = ""
    resolved_thinker_id: Optional[int] = None
    if found.author:
        oa_author_id = _openalex_id(found.author)
        affiliation = ((found.author.get("affiliations") or [{}])[0].get("institution") or {}).get("display_name") or ""
        resolved_thinker_id = ensure_thinker(conn, found.name, affiliation=affiliation, openalex_id=oa_author_id)

    added_works = []
    citing_added = 0
    oa_id_to_local: Dict[str, int] = {}

    for ow in found.works:
        title = (ow.get("display_name") or "").strip()
        if not title:
            continue
        oa_wid = _openalex_id(ow)
        year = int(ow.get("publication_year") or 0)
        cited_by = int(ow.get("cited_by_count") or 0)
        venue = (ow.get("primary_location") or {}).get("source", {}) or {}
        venue_name = venue.get("display_name") or ""
        abstract = reconstruct_openalex_abstract(ow.get("abstract_inverted_index"))
        doi = (ow.get("doi") or "").replace("https://doi.org/", "")
        author_names = _names(ow)

        slug = slugify(f"{title}-{year}")
        existing = conn.execute("SELECT id FROM works WHERE openalex_id = ? OR slug = ?", (oa_wid, slug)).fetchone()
        if existing:
            local_wid = int(existing["id"])
            conn.execute("UPDATE works SET openalex_id = ?, citation_count = MAX(citation_count, ?) WHERE id = ?", (oa_wid, cited_by, local_wid))
        else:
            bib_key = _free_bib_key(conn, author_names, year, title, oa_wid)
            cur = conn.execute(
                """INSERT INTO works (
                     bib_key, title, slug, year, venue, venue_tier, work_type, kind, doi, openalex_id, url,
                     abstract, full_text, held, read_status, citation_count, declared_ref_count, extracted_ref_count,
                     verification_status, added_at, tags_json, tldr
                   ) VALUES (?, ?, ?, ?, ?, '', 'other', 'primary', ?, ?, ?, ?, ?, 0, 'unread', ?, ?, ?, 'ok', ?, ?, ?)""",
                (
                    bib_key,
                    title,
                    slug,
                    year,
                    venue_name,
                    doi,
                    oa_wid,
                    ow.get("id", ""),
                    abstract,
                    abstract,
                    cited_by,
                    len(ow.get("referenced_works") or []),
                    0,
                    datetime.now().strftime("%Y-%m-%d"),
                    "[]",
                    abstract[:240],
                ),
            )
            local_wid = int(cur.lastrowid)
            for idx, aname in enumerate(author_names[:10]):
                tid = ensure_thinker(conn, aname)
                conn.execute(
                    "INSERT INTO work_authors (work_id, thinker_id, author_name, author_order) VALUES (?, ?, ?, ?)",
                    (local_wid, tid, aname, idx),
                )
            added_works.append({"work_id": local_wid, "title": title, "year": year, "citations": cited_by})

        oa_id_to_local[oa_wid] = local_wid

    for seed_oa_id, rows in found.citing.items():
        seed_local_id = oa_id_to_local[seed_oa_id]
        seed_row = conn.execute("SELECT title, year FROM works WHERE id = ?", (seed_local_id,)).fetchone()
        for cw in rows:
            ctitle = (cw.get("display_name") or "").strip()
            if not ctitle:
                continue
            coa_id = _openalex_id(cw)
            cyear = int(cw.get("publication_year") or 0)
            c_cites = int(cw.get("cited_by_count") or 0)
            cslug = slugify(f"{ctitle}-{cyear}")
            c_auths = _names(cw)
            ex = conn.execute("SELECT id FROM works WHERE openalex_id = ? OR slug = ?", (coa_id, cslug)).fetchone()
            if ex:
                c_local_id = int(ex["id"])
            else:
                cbib = _free_bib_key(conn, c_auths, cyear, ctitle, coa_id)
                c_venue = ((cw.get("primary_location") or {}).get("source") or {}).get("display_name") or ""
                c_abs = reconstruct_openalex_abstract(cw.get("abstract_inverted_index"))
                cur = conn.execute(
                    """INSERT INTO works (
                         bib_key, title, slug, year, venue, venue_tier, work_type, kind, openalex_id, url,
                         abstract, full_text, held, read_status, citation_count, added_at, tags_json, tldr
                       ) VALUES (?, ?, ?, ?, ?, '', 'other', 'primary', ?, ?, ?, ?, 0, 'unread', ?, ?, ?, ?)""",
                    (
                        cbib,
                        ctitle,
                        cslug,
                        cyear,
                        c_venue,
                        coa_id,
                        cw.get("id", ""),
                        c_abs,
                        c_abs,
                        c_cites,
                        datetime.now().strftime("%Y-%m-%d"),
                        "[]",
                        c_abs[:220],
                    ),
                )
                c_local_id = int(cur.lastrowid)
                for idx, an in enumerate(c_auths[:6]):
                    conn.execute(
                        "INSERT INTO work_authors (work_id, thinker_id, author_name, author_order) VALUES (?, NULL, ?, ?)",
                        (c_local_id, an, idx),
                    )
            # Add citation event if not present
            if not conn.execute(
                "SELECT 1 FROM citation_events WHERE citing_work_id = ? AND cited_work_id = ?",
                (c_local_id, seed_local_id),
            ).fetchone():
                conn.execute(
                    """INSERT INTO citation_events (
                         citing_work_id, cited_work_id, cited_thinker_id, cited_author_name, cited_title, cited_year,
                         where_loc, how_cited, stance, engagement_depth, page_num, section_name,
                         quote_passage, explanation, resolved, verified
                       ) VALUES (?, ?, ?, ?, ?, ?, 'in_text', 'explicit', 'cites', 'undetermined', 0, '', ?, ?, 1, 1)""",
                    (
                        c_local_id,
                        seed_local_id,
                        resolved_thinker_id,
                        found.name,
                        seed_row["title"],
                        seed_row["year"],
                        "",
                        "OpenAlex",
                    ),
                )
                citing_added += 1

    if resolved_thinker_id:
        w_cnt = conn.execute("SELECT COUNT(DISTINCT work_id) AS c FROM work_authors WHERE thinker_id = ?", (resolved_thinker_id,)).fetchone()["c"]
        c_cnt = conn.execute("SELECT COUNT(*) AS c FROM citation_events WHERE cited_thinker_id = ?", (resolved_thinker_id,)).fetchone()["c"]
        conn.execute(
            "UPDATE thinkers SET works_harvested = MAX(works_harvested, ?), citations_harvested = MAX(citations_harvested, ?), last_audited_at = ? WHERE id = ?",
            (w_cnt, c_cnt, datetime.now().strftime("%Y-%m-%d"), resolved_thinker_id),
        )

    rebuild_fts(conn)
    return {
        "thinker_id": resolved_thinker_id,
        "thinker_name": found.name,
        "openalex_author_id": oa_author_id,
        "works_added": len(added_works),
        "citing_searched": len(found.citing),  # of how many works those that cite them were looked for, and the answer came
        "citing_edges_added": citing_added,
        "problem": found.problem,
        "works": added_works,
    }
