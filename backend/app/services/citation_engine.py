"""Whom an author cites, two authors side by side, and the passages where one cites another.

An author is asked for by a record. That of somebody with many names (`same_people.py`) stands for them all, whichever it is: the works, the
citations and the memos are of all of them, and the answer has the record and the name to show.
"""

import json
import math
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime
from typing import Any, AsyncIterator, Callable, Dict, List, Optional, Set, Tuple

from app.db import db_session
from app.language import current, of, say
from app.services import crossing
from app.services.llm_provider import ai_enabled, get_settings, stream_llm
from app.services.names import name_tokens
from app.services.pages import page_ref
from app.services.same_people import People, Person

DEPTH_RANK = {
    "central": 4,
    "substantive": 3,
    "supporting": 2,
    "passing": 1,
    "undetermined": 0,
}

DEPTH_WEIGHT = {
    "central": 12.0,
    "substantive": 5.5,
    "supporting": 2.0,
    "passing": 0.8,
    "undetermined": 0.4,
}


def citing_authors(conn: sqlite3.Connection, works: Optional[Set[int]] = None) -> List[Dict[str, Any]]:
    """The authors with citations in these works, or in any: those a map can start from."""
    found = [
        dict(r)
        for r in conn.execute(
            """SELECT t.id, t.name, COUNT(*) AS cites FROM citation_events ce
               JOIN work_authors wa ON wa.work_id = ce.citing_work_id JOIN thinkers t ON t.id = wa.thinker_id
               WHERE :works IS NULL OR ce.citing_work_id IN (SELECT value FROM json_each(:works))
               GROUP BY t.id ORDER BY cites DESC, t.name""",
            {"works": None if works is None else json.dumps(sorted(works))},
        )
    ]

    def cites(ids: Set[int]) -> int:
        theirs = _get_thinker_work_ids(conn, ids, works)
        return conn.execute("SELECT COUNT(*) FROM citation_events WHERE citing_work_id IN (SELECT value FROM json_each(?))", (json.dumps([w["id"] for w in theirs]),)).fetchone()[0]

    return as_one(People(conn), found, lambda ids: {"cites": cites(ids)}, lambda a: (-a["cites"], a["name"]))


def as_one(people: People, authors: List[Dict[str, Any]], counts: Callable[[Set[int]], Dict[str, int]], order: Callable[[Dict[str, Any]], Any]) -> List[Dict[str, Any]]:
    """A list of records with those of one person as one, where `ids` has them all, for an address with any of them. `counts` is given these."""
    there = {a["id"] for a in authors}
    joined = [p for p in people.persons if p.ids & there]
    if not joined:
        return authors
    ones = [{"id": p.id, "name": p.name, **counts(p.ids), "ids": sorted(p.ids)} for p in joined]
    return sorted([a for a in authors if not people.record(a["id"])] + ones, key=order)


def _get_thinker_work_ids(conn: sqlite3.Connection, ids: Set[int], works: Optional[Set[int]] = None) -> List[sqlite3.Row]:
    """The works of an author, by all their records: all of them or, with `works`, those that are among these."""
    rows = conn.execute(
        """SELECT DISTINCT w.*
           FROM works w
           JOIN work_authors wa ON wa.work_id = w.id
           WHERE wa.thinker_id IN (SELECT value FROM json_each(?))
           ORDER BY w.year DESC, w.citation_count DESC""",
        (json.dumps(sorted(ids)),),
    ).fetchall()
    return rows if works is None else [r for r in rows if r["id"] in works]


def _person(thinker_id: Optional[int], name: str) -> Dict[str, Any]:
    """A person, as `crossing` takes them."""
    return {"id": thinker_id, "name": name}


THESE = "(? IS NULL OR ce.id IN (SELECT value FROM json_each(?)))"


def _these(only: Optional[Set[int]]) -> List[Optional[str]]:
    """The parameters of `THESE`."""
    return [None if only is None else json.dumps(sorted(only))] * 2


def _the_record(conn: sqlite3.Connection, people: People, thinker_id: Optional[int]) -> Optional[Dict[str, Any]]:
    """The record of an author, or the one that stands for it, with the name to show."""
    row = conn.execute("SELECT * FROM thinkers WHERE id = ?", (people.main(thinker_id),)).fetchone()
    person = people.record(thinker_id)
    return {**dict(row), "name": person.name if person else row["name"]} if row else None


def _filter_events(
    conn: sqlite3.Connection,
    people: People,
    thinker_id: int,
    min_events: int = 1,
    include_self: bool = False,
    year_from: Optional[int] = None,
    year_to: Optional[int] = None,
    work_types: Optional[List[str]] = None,
    where_locs: Optional[List[str]] = None,
    how_cited: Optional[List[str]] = None,
    search_q: str = "",
    only: Optional[Set[int]] = None,
    works: Optional[Set[int]] = None,
) -> Tuple[List[sqlite3.Row], List[sqlite3.Row], Dict[str, Any]]:
    """`only` are the citations that count, as those in the highlights with a code: see services/coded.py. `works` are the ones that cite, as in the maps."""
    own, themself = people.ids(thinker_id), people.record(thinker_id)
    all_works = _get_thinker_work_ids(conn, own, works)
    work_type_counts = Counter(w["work_type"] for w in all_works)

    in_scope_works = []
    for w in all_works:
        if year_from and w["year"] < year_from:
            continue
        if year_to and w["year"] > year_to:
            continue
        if work_types and w["work_type"] not in work_types:
            continue
        in_scope_works.append(w)

    in_scope_ids = [int(w["id"]) for w in in_scope_works]
    if not in_scope_ids:
        return all_works, [], {
            "in_scope_count": 0,
            "work_type_counts": dict(work_type_counts),
            "where_counts": {},
            "how_counts": {},
            "self_citations_excluded": 0,
            "unresolved_count": 0,
            "ref_list_only": 0,
        }

    placeholders = ",".join("?" for _ in in_scope_ids)
    raw_events = conn.execute(
        f"""SELECT ce.*, cw.year AS citing_year, cw.title AS citing_title, cw.venue AS citing_venue,
                   cw.work_type AS citing_work_type, cw.bib_key AS citing_bib_key,
                   tw.held AS cited_work_held, tw.venue AS cited_work_venue, tw.bib_key AS cited_work_bib_key,
                   tw.citation_count AS cited_work_cites
            FROM citation_events ce
            JOIN works cw ON cw.id = ce.citing_work_id
            LEFT JOIN works tw ON tw.id = ce.cited_work_id
            WHERE ce.citing_work_id IN ({placeholders}) AND ce.cited_kind = 'work'""",  # a map of authors: archives and newspapers are not
        in_scope_ids,
    ).fetchall()
    if only is not None:
        raw_events = [e for e in raw_events if e["id"] in only]

    where_counts = Counter(e["where_loc"] for e in raw_events)
    how_counts = Counter(e["how_cited"] for e in raw_events)
    self_excluded = 0
    unresolved_cnt = sum(1 for e in raw_events if not e["resolved"])
    ref_list_only = sum(1 for e in raw_events if e["where_loc"] == "reference_list")

    filtered = []
    q_low = (search_q or "").strip().lower()
    for e in raw_events:
        if not include_self and (e["cited_thinker_id"] in own or themself and people.of(e["cited_thinker_id"], e["cited_author_name"]) is themself):
            self_excluded += 1
            continue
        if where_locs and e["where_loc"] not in where_locs:
            continue
        if how_cited and e["how_cited"] not in how_cited:
            continue
        if q_low:
            hay = f"{e['cited_author_name']} {e['cited_title']} {e['quote_passage']} {e['citing_title']}".lower()
            if q_low not in hay:
                continue
        filtered.append(e)

    meta = {
        "in_scope_count": len(in_scope_works),
        "work_type_counts": dict(work_type_counts),
        "where_counts": dict(where_counts),
        "how_counts": dict(how_counts),
        "self_citations_excluded": self_excluded,
        "unresolved_count": unresolved_cnt,
        "ref_list_only": ref_list_only,
    }
    return all_works, filtered, meta


def get_citation_universe(
    conn: sqlite3.Connection,
    thinker_id: int,
    min_events: int = 1,
    include_self: bool = False,
    top_n: int = 60,
    rank_by: str = "engagement_importance",
    year_from: Optional[int] = None,
    year_to: Optional[int] = None,
    work_types: Optional[List[str]] = None,
    where_locs: Optional[List[str]] = None,
    how_cited: Optional[List[str]] = None,
    search_q: str = "",
    only: Optional[Set[int]] = None,
    works: Optional[Set[int]] = None,
    back: bool = False,
) -> Dict[str, Any]:
    """
    Whom an author cites: the first `top_n`, which `shown_persons` counts. With `back`, each of them says whether they cite the author back
    (`crossing.cites_back`), and after them come all the others of whom that is known, as who answers an author may be cited only once.
    """
    people = People(conn)
    thinker = _the_record(conn, people, thinker_id)
    if not thinker:
        raise ValueError("Autor não encontrado.")
    thinker_id, own = thinker["id"], json.dumps(sorted(people.ids(thinker_id)))

    all_works, events, meta = _filter_events(
        conn,
        people,
        thinker_id,
        min_events=min_events,
        include_self=include_self,
        year_from=year_from,
        year_to=year_to,
        work_types=work_types,
        where_locs=where_locs,
        how_cited=how_cited,
        search_q=search_q,
        only=only,
        works=works,
    )

    # Aggregate by cited person
    person_map: Dict[str, Dict[str, Any]] = {}
    work_agg: Dict[str, Dict[str, Any]] = {}
    yearly_totals: Dict[int, int] = defaultdict(int)

    # Memo lookup
    memo_targets = set(
        r["target_thinker_id"]
        for r in conn.execute(
            "SELECT target_thinker_id FROM memos_essays WHERE source_thinker_id IN (SELECT value FROM json_each(?)) AND kind = 'citation_memo' AND target_thinker_id IS NOT NULL",
            (own,),
        ).fetchall()
    )

    held_thinkers = set(
        r["thinker_id"]
        for r in conn.execute(
            "SELECT DISTINCT wa.thinker_id FROM work_authors wa JOIN works w ON w.id = wa.work_id WHERE w.held = 1 AND wa.thinker_id IS NOT NULL"
        ).fetchall()
    )
    referee_thinkers = set(r["id"] for r in conn.execute("SELECT id FROM thinkers").fetchall())

    for e in events:
        who = people.of(e["cited_thinker_id"], e["cited_author_name"])
        cited_id, name = (who.id, who.name) if who else (e["cited_thinker_id"], e["cited_author_name"])
        records = who.ids if who else {cited_id}
        pkey = str(cited_id) if cited_id else f"name:{name}"
        cyear = int(e["citing_year"] or 0)
        if cyear:
            yearly_totals[cyear] += 1

        if pkey not in person_map:
            person_map[pkey] = {
                "key": pkey,
                "thinker_id": cited_id,
                "name": name,
                "also": who.others if who else [],
                "events": 0,
                "citing_work_ids": set(),
                "cited_work_keys": set(),
                "first_year": cyear,
                "last_year": cyear,
                "deepest_engagement": "undetermined",
                "depth_counts": Counter(),
                "stances": Counter(),
                "top_work_title": e["cited_title"],
                "top_work_year": e["cited_year"],
                "sample_explanation": e["explanation"],
                "sample_quote": e["quote_passage"],
                "held": bool(records & held_thinkers),
                "referee": bool(records & referee_thinkers),
                "has_memo": bool(records & memo_targets),
            }
        p = person_map[pkey]
        p["events"] += 1
        p["citing_work_ids"].add(e["citing_work_id"])
        wkey = str(e["cited_work_id"]) if e["cited_work_id"] else f"{e['cited_title']}:{e['cited_year']}"
        p["cited_work_keys"].add(wkey)
        p["first_year"] = min(p["first_year"], cyear)
        p["last_year"] = max(p["last_year"], cyear)
        d = e["engagement_depth"] or "supporting"
        p["depth_counts"][d] += 1
        if DEPTH_RANK.get(d, 0) > DEPTH_RANK.get(p["deepest_engagement"], 0):
            p["deepest_engagement"] = d
            p["top_work_title"] = e["cited_title"]
            p["top_work_year"] = e["cited_year"]
            p["sample_explanation"] = e["explanation"]
        p["stances"][e["stance"] or "cites"] += 1

        # Work-level aggregation
        if wkey not in work_agg:
            work_agg[wkey] = {
                "key": wkey,
                "work_id": e["cited_work_id"],
                "title": e["cited_title"],
                "year": e["cited_year"],
                "author_name": name,
                "thinker_id": cited_id,
                "events": 0,
                "citing_work_ids": set(),
                "deepest_engagement": "undetermined",
                "stances": Counter(),
                "held": bool(e["cited_work_held"]),
                "rationale": e["explanation"],
                "sample_quote": e["quote_passage"],
            }
        wa = work_agg[wkey]
        wa["events"] += 1
        wa["citing_work_ids"].add(e["citing_work_id"])
        wa["stances"][e["stance"] or "cites"] += 1
        if DEPTH_RANK.get(d, 0) > DEPTH_RANK.get(wa["deepest_engagement"], 0):
            wa["deepest_engagement"] = d
            wa["rationale"] = e["explanation"]

    # Score & sort persons
    nodes: List[Dict[str, Any]] = []
    for pkey, p in person_map.items():
        if p["events"] < min_events:
            continue
        texts_count = len(p["citing_work_ids"])
        works_cited = len(p["cited_work_keys"])
        eng_score = (
            DEPTH_WEIGHT.get(p["deepest_engagement"], 1.0) * 4.0
            + sum(DEPTH_WEIGHT.get(k, 1.0) * v for k, v in p["depth_counts"].items())
            + texts_count * 6.0
        )
        dominant_stance = p["stances"].most_common(1)[0][0] if p["stances"] else "cites"

        nodes.append(
            {
                "key": pkey,
                "thinker_id": p["thinker_id"],
                "name": p["name"],
                **({"also": p["also"]} if p["also"] else {}),
                "events": p["events"],
                "texts_count": texts_count,
                "works_cited": works_cited,
                "first_year": p["first_year"],
                "last_year": p["last_year"],
                "deepest_engagement": p["deepest_engagement"],
                "engagement_score": round(eng_score, 2),
                "depth_counts": dict(p["depth_counts"]),
                "stances": dict(p["stances"]),
                "dominant_stance": dominant_stance,
                "top_work_title": p["top_work_title"],
                "top_work_year": p["top_work_year"],
                "held": p["held"],
                "referee": p["referee"],
                "has_memo": p["has_memo"],
            }
        )

    if rank_by == "total_citations":
        nodes.sort(key=lambda x: (x["events"], x["texts_count"]), reverse=True)
    elif rank_by == "breadth_texts":
        nodes.sort(key=lambda x: (x["texts_count"], x["events"]), reverse=True)
    elif rank_by == "first_cited_year":
        nodes.sort(key=lambda x: (x["first_year"], -x["events"]))
    else:  # engagement_importance
        nodes.sort(key=lambda x: (DEPTH_RANK.get(x["deepest_engagement"], 0), x["engagement_score"], x["events"]), reverse=True)

    total_persons = len(nodes)
    shown_nodes = nodes[:top_n]
    if back:
        names = dict(conn.execute("SELECT id, name FROM thinkers").fetchall())
        # The link of a citation is that of the work, which may be of two people: when its record has another surname, who counts is the one named.
        known = [n["name"] if "also" in n else names.get(n["thinker_id"]) for n in nodes]
        cited = [_person(n["thinker_id"], k) if k and name_tokens(k)[-1:] == name_tokens(n["name"])[-1:] else _person(None, n["name"]) for n, k in zip(nodes, known)]
        for n, answer in zip(nodes, crossing.cites_back(conn, _person(thinker_id, thinker["name"]), cited, works, only)):
            n["back"] = answer
    listed_nodes = shown_nodes + [n for n in nodes[top_n:] if n.get("back")]

    # Cited works summary & engagement ribbon
    works_list: List[Dict[str, Any]] = []
    engagement_counts = Counter()
    for wk in work_agg.values():
        engagement_counts[wk["deepest_engagement"]] += 1
        works_list.append(
            {
                "key": wk["key"],
                "work_id": wk["work_id"],
                "title": wk["title"],
                "year": wk["year"],
                "author_name": wk["author_name"],
                "thinker_id": wk["thinker_id"],
                "events": wk["events"],
                "texts_count": len(wk["citing_work_ids"]),
                "deepest_engagement": wk["deepest_engagement"],
                "stances": dict(wk["stances"]),
                "held": wk["held"],
                "rationale": wk["rationale"],
            }
        )
    works_list.sort(key=lambda x: (DEPTH_RANK.get(x["deepest_engagement"], 0), x["events"]), reverse=True)
    featured_central = [w for w in works_list if w["deepest_engagement"] == "central"][:3]
    if len(featured_central) < 3:
        featured_central = works_list[:3]

    min_y, max_y = min(yearly_totals, default=0), max(yearly_totals, default=0)

    # Essays & Memos
    essays = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM memos_essays WHERE source_thinker_id IN (SELECT value FROM json_each(?)) AND kind = 'universe_essay' ORDER BY updated_at DESC",
            (own,),
        ).fetchall()
    ]
    memos = [
        dict(r)
        for r in conn.execute(
            """SELECT m.*, t.name AS target_name
               FROM memos_essays m
               LEFT JOIN thinkers t ON t.id = m.target_thinker_id
               WHERE m.source_thinker_id IN (SELECT value FROM json_each(?)) AND m.kind = 'citation_memo'
               ORDER BY m.updated_at DESC""",
            (own,),
        ).fetchall()
    ]

    # Texts held by this thinker
    texts_out = []
    for w in all_works:
        ev_cnt = sum(1 for e in events if e["citing_work_id"] == w["id"])
        texts_out.append(
            {
                "id": w["id"],
                "bib_key": w["bib_key"],
                "title": w["title"],
                "year": w["year"],
                "venue": w["venue"],
                "venue_tier": w["venue_tier"],
                "work_type": w["work_type"],
                "held": bool(w["held"]),
                "citation_events_extracted": ev_cnt,
                "declared_ref_count": w["declared_ref_count"],
                "extracted_ref_count": w["extracted_ref_count"],
                "unresolved_ref_count": w["unresolved_ref_count"],
                "verification_status": w["verification_status"],
            }
        )

    return {
        "thinker": {
            "id": thinker["id"],
            "name": thinker["name"],
            "slug": thinker["slug"],
            "years_active": thinker["years_active"],
            "affiliation": thinker["affiliation"],
            "bio": thinker["bio"],
            "works_expected": thinker["works_expected"],
            "works_harvested": thinker["works_harvested"],
            "last_audited_at": thinker["last_audited_at"],
        },
        "summary": {
            "total_references": len(work_agg),
            "total_events": len(events),
            "checked_events": sum(e["review"] != "" for e in events),
            "total_persons": total_persons,
            "shown_persons": len(shown_nodes),
            "texts_held": len(all_works),
            "texts_read": sum(1 for w in all_works if w["read_status"] in {"parsed", "verified"}),
            "texts_in_scope": meta["in_scope_count"],
            "unresolved_citations": meta["unresolved_count"],
            "ref_list_only": meta["ref_list_only"],
            "self_citations_excluded": meta["self_citations_excluded"],
            "memos_count": len(memos),
            "year_min": min_y,
            "year_max": max_y,
            "work_type_counts": meta["work_type_counts"],
            "where_counts": meta["where_counts"],
            "how_counts": meta["how_counts"],
        },
        "source_engagement": {
            "total_cited_works": len(works_list),
            "assessed_works": sum(v for k, v in engagement_counts.items() if k != "undetermined"),
            "counts": {
                "central": engagement_counts.get("central", 0),
                "substantive": engagement_counts.get("substantive", 0),
                "supporting": engagement_counts.get("supporting", 0),
                "passing": engagement_counts.get("passing", 0),
                "undetermined": engagement_counts.get("undetermined", 0),
            },
            "featured_central": featured_central,
        },
        "nodes": listed_nodes,
        "works": works_list,
        "texts": texts_out,
        "essay": essays[0] if essays else None,
        "memos": memos,
    }


def get_shared_universe(
    conn: sqlite3.Connection,
    thinker_a_id: int,
    thinker_b_id: int,
    min_events: int = 1,
    include_self: bool = False,
    top_n: int = 60,
    search_q: str = "",
    only: Optional[Set[int]] = None,
    works: Optional[Set[int]] = None,
) -> Dict[str, Any]:
    """Whom two authors both cite, and whom only one of them does."""
    uni_a = get_citation_universe(conn, thinker_a_id, min_events=1, include_self=include_self, top_n=500, search_q=search_q, only=only, works=works)
    uni_b = get_citation_universe(conn, thinker_b_id, min_events=1, include_self=include_self, top_n=500, search_q=search_q, only=only, works=works)

    people = People(conn)
    a_work_ids = [t["id"] for t in uni_a["texts"]]
    b_work_ids = [t["id"] for t in uni_b["texts"]]
    a, b = (_person(u["thinker"]["id"], u["thinker"]["name"]) for u in (uni_a, uni_b))
    a_cites_b, b_cites_a = crossing.cites_back(conn, b, [a], works, only)[0], crossing.cites_back(conn, a, [b], works, only)[0]

    map_a = {n["key"]: n for n in uni_a["nodes"]}
    map_b = {n["key"]: n for n in uni_b["nodes"]}
    keys_a, keys_b = set(map_a.keys()), set(map_b.keys())
    shared_keys = keys_a & keys_b
    union_keys = keys_a | keys_b

    only_a = sorted([map_a[k] for k in map_a if k not in keys_b], key=lambda x: (DEPTH_RANK.get(x["deepest_engagement"], 0), x["events"]), reverse=True)[:25]
    only_b = sorted([map_b[k] for k in map_b if k not in keys_a], key=lambda x: (DEPTH_RANK.get(x["deepest_engagement"], 0), x["events"]), reverse=True)[:25]

    shared_persons = []
    for k in [k for k in map_a if k in keys_b]:  # in their order, as many tie
        na, nb = map_a[k], map_b[k]
        if min(na["events"], nb["events"]) < min_events:
            continue
        ratio = (nb["events"] + 0.5) / (na["events"] + 0.5)
        log_ratio = math.log(ratio, 3.0)  # -2 -> 9x A, -1 -> 3x A, 0 -> equal, +1 -> 3x B, +2 -> 9x B
        shared_persons.append(
            {
                "key": k,
                "thinker_id": na["thinker_id"],
                "name": na["name"],
                "a_events": na["events"],
                "a_texts": na["texts_count"],
                "a_depth": na["deepest_engagement"],
                "b_events": nb["events"],
                "b_texts": nb["texts_count"],
                "b_depth": nb["deepest_engagement"],
                "min_events": min(na["events"], nb["events"]),
                "sum_events": na["events"] + nb["events"],
                "log_ratio": round(max(-2.3, min(2.3, log_ratio)), 3),
                "held": na["held"] or nb["held"],
                "referee": na["referee"] or nb["referee"],
                "has_memo": na["has_memo"] or nb["has_memo"],
            }
        )
    shared_persons.sort(key=lambda x: (x["min_events"], x["sum_events"]), reverse=True)

    # Shared Works
    wmap_a = {w["key"]: w for w in uni_a["works"]}
    wmap_b = {w["key"]: w for w in uni_b["works"]}
    wkeys_shared = set(wmap_a.keys()) & set(wmap_b.keys())
    wkeys_union = set(wmap_a.keys()) | set(wmap_b.keys())
    shared_works = []
    for wk in [k for k in wmap_a if k in wkeys_shared]:
        wa, wb = wmap_a[wk], wmap_b[wk]
        shared_works.append(
            {
                "key": wk,
                "work_id": wa["work_id"],
                "title": wa["title"],
                "author_name": wa["author_name"],
                "year": wa["year"],
                "a_events": wa["events"],
                "a_texts": wa["texts_count"],
                "a_depth": wa["deepest_engagement"],
                "b_events": wb["events"],
                "b_texts": wb["texts_count"],
                "b_depth": wb["deepest_engagement"],
                "min_events": min(wa["events"], wb["events"]),
                "sum_events": wa["events"] + wb["events"],
                "held": wa["held"],
            }
        )
    shared_works.sort(key=lambda x: (x["min_events"], x["sum_events"]), reverse=True)

    jaccard_persons = round((len(shared_keys) / max(len(union_keys), 1)) * 100, 1)
    jaccard_works = round((len(wkeys_shared) / max(len(wkeys_union), 1)) * 100, 1)

    shared_essay = conn.execute(
        """SELECT * FROM memos_essays
           WHERE kind = 'shared_essay'
             AND ((source_thinker_id IN (SELECT value FROM json_each(:a)) AND target_thinker_id IN (SELECT value FROM json_each(:b)))
                  OR (source_thinker_id IN (SELECT value FROM json_each(:b)) AND target_thinker_id IN (SELECT value FROM json_each(:a))))
           ORDER BY updated_at DESC LIMIT 1""",
        {"a": json.dumps(sorted(people.ids(thinker_a_id))), "b": json.dumps(sorted(people.ids(thinker_b_id)))},
    ).fetchone()

    return {
        "thinker_a": uni_a["thinker"],
        "thinker_b": uni_b["thinker"],
        "summary_a": uni_a["summary"],
        "summary_b": uni_b["summary"],
        "cross_citations": {
            "a_cites_b_events": a_cites_b["events"] if a_cites_b else 0,
            "b_cites_a_events": b_cites_a["events"] if b_cites_a else 0,
            "a_self_excluded": uni_a["summary"]["self_citations_excluded"],
            "b_self_excluded": uni_b["summary"]["self_citations_excluded"],
        },
        "jaccard": {
            "persons_pct": jaccard_persons,
            "works_pct": jaccard_works,
            "shared_persons_total": len(shared_persons),
            "shared_works_total": len(shared_works),
        },
        "same_works": bool(a_work_ids) and sorted(a_work_ids) == sorted(b_work_ids),
        "only_a": only_a,
        "only_b": only_b,
        "shared_persons": shared_persons[:top_n],
        "shared_works": shared_works,
        "essay": dict(shared_essay) if shared_essay else None,
    }


def get_citation_ledger(
    conn: sqlite3.Connection,
    source_thinker_id: int,
    target_thinker_id: Optional[int] = None,
    target_author_name: Optional[str] = None,
    only: Optional[Set[int]] = None,
    works: Optional[Set[int]] = None,
    by_name: bool = False,
) -> Dict[str, Any]:
    """
    Every passage in which one author cites another, by work. The other is who a row of the list of `get_citation_universe` is: a link, or a
    spelling. With `by_name`, which is for the way back, it is every spelling that is surely theirs, so that it is the number that
    `crossing.cites_back` told: `answer` is that, and `read` the works it rests on. `cited_back` is always of the other way.
    """
    people = People(conn)
    src = _the_record(conn, people, source_thinker_id)
    if not src:
        raise ValueError("Autor não encontrado.")

    tgt = _the_record(conn, people, target_thinker_id)
    tgt_name = tgt["name"] if tgt else (target_author_name or "")
    who: Optional[Person] = people.of(target_thinker_id, tgt_name)
    if who:
        target_thinker_id, tgt_name = who.id, who.name
    source_thinker_id, sources, targets = src["id"], people.ids(source_thinker_id), who.ids if who else {target_thinker_id} - {None}
    source, target = _person(source_thinker_id, src["name"]), _person(target_thinker_id, tgt_name)
    if by_name:
        read, ids = crossing.between(conn, source, target, works, only)
        whose, params = "ce.id IN (SELECT value FROM json_each(?))", [json.dumps(ids)]
    else:
        read = set()
        src_work_ids = [int(r["id"]) for r in _get_thinker_work_ids(conn, sources, works)]
        whose = f"ce.citing_work_id IN (SELECT value FROM json_each(?)) AND {'ce.cited_thinker_id = ?' if target_thinker_id else 'lower(ce.cited_author_name) = lower(?)'} AND ce.cited_kind = 'work' AND {THESE}"
        params = [json.dumps(src_work_ids), target_thinker_id or tgt_name, *_these(only)]
        if who:  # as the row was made, over every name
            ids = [
                r["id"]
                for r in conn.execute(
                    f"SELECT ce.id, ce.cited_thinker_id, ce.cited_author_name FROM citation_events ce WHERE ce.citing_work_id IN (SELECT value FROM json_each(?)) AND ce.cited_kind = 'work' AND {THESE}",
                    [json.dumps(src_work_ids), *_these(only)],
                )
                if people.of(r["cited_thinker_id"], r["cited_author_name"]) is who
            ]
            whose, params = "ce.id IN (SELECT value FROM json_each(?))", [json.dumps(ids)]
    rows = conn.execute(
        f"""SELECT ce.*, cw.title AS citing_title, cw.year AS citing_year, cw.venue AS citing_venue,
                   cw.bib_key AS citing_bib_key
            FROM citation_events ce
            JOIN works cw ON cw.id = ce.citing_work_id
            WHERE {whose}
            ORDER BY cw.year ASC, ce.page_num ASC""",
        params,
    ).fetchall()

    # Group by cited work (for "Cited works by importance")
    cited_works_map: Dict[str, Dict[str, Any]] = {}
    citing_texts_map: Dict[int, Dict[str, Any]] = {}
    where_counts = Counter()
    how_counts = Counter()
    stance_counts = Counter()
    depth_work_counts = Counter()

    for r in rows:
        where_counts[r["where_loc"]] += 1
        how_counts[r["how_cited"]] += 1
        stance_counts[r["stance"]] += 1

        wk = f"{r['cited_work_id'] or r['cited_title']}:{r['cited_year']}"
        if wk not in cited_works_map:
            cited_works_map[wk] = {
                "work_id": r["cited_work_id"],
                "title": r["cited_title"],
                "year": r["cited_year"],
                "depth": r["engagement_depth"],
                "events_count": 0,
                "citing_work_ids": set(),
                "rationale": r["explanation"],
                "passages": [],
            }
        cw_item = cited_works_map[wk]
        cw_item["events_count"] += 1
        cw_item["citing_work_ids"].add(r["citing_work_id"])
        if DEPTH_RANK.get(r["engagement_depth"], 0) > DEPTH_RANK.get(cw_item["depth"], 0):
            cw_item["depth"] = r["engagement_depth"]
            cw_item["rationale"] = r["explanation"]
        if len(cw_item["passages"]) < 4:
            cw_item["passages"].append(
                {
                    "event_id": r["id"],
                    "quote": r["quote_passage"],
                    "citing_title": r["citing_title"],
                    "citing_year": r["citing_year"],
                    "page_num": r["page_num"],
                    "printed_page": r["printed_page"],
                    "section_name": r["section_name"],
                    "stance": r["stance"],
                }
            )

        cwid = int(r["citing_work_id"])
        if cwid not in citing_texts_map:
            citing_texts_map[cwid] = {
                "work_id": cwid,
                "bib_key": r["citing_bib_key"],
                "title": r["citing_title"],
                "year": r["citing_year"],
                "venue": r["citing_venue"],
                "events": [],
            }
        citing_texts_map[cwid]["events"].append(
            {
                "id": r["id"],
                "cited_work_id": r["cited_work_id"],
                "cited_title": r["cited_title"],
                "cited_year": r["cited_year"],
                "where_loc": r["where_loc"],
                "how_cited": r["how_cited"],
                "stance": r["stance"],
                "engagement_depth": r["engagement_depth"],
                "page_num": r["page_num"],
                "printed_page": r["printed_page"],
                "section_name": r["section_name"],
                "quote_passage": r["quote_passage"],
                "explanation": r["explanation"],
                "word_count": len((r["quote_passage"] or "").split()),
            }
        )

    works_by_importance = []
    for item in cited_works_map.values():
        depth_work_counts[item["depth"]] += 1
        works_by_importance.append(
            {
                "work_id": item["work_id"],
                "title": item["title"],
                "year": item["year"],
                "depth": item["depth"],
                "events_count": item["events_count"],
                "texts_count": len(item["citing_work_ids"]),
                "rationale": item["rationale"],
                "passages": item["passages"],
            }
        )
    works_by_importance.sort(key=lambda x: (DEPTH_RANK.get(x["depth"], 0), x["events_count"]), reverse=True)

    # Existing memo for this pair?
    existing_memo = None
    if targets:
        m = conn.execute(
            """SELECT * FROM memos_essays WHERE source_thinker_id IN (SELECT value FROM json_each(?)) AND target_thinker_id IN (SELECT value FROM json_each(?))
               AND kind = 'citation_memo' ORDER BY updated_at DESC LIMIT 1""",
            (json.dumps(sorted(sources)), json.dumps(sorted(targets))),
        ).fetchone()
        if m:
            existing_memo = dict(m)

    return {
        "source": {k: src[k] for k in ("id", "name", "slug")},
        "target_thinker_id": target_thinker_id,
        "target_name": tgt_name,
        "total_events": len(rows),
        "total_places": len(rows),
        "total_texts": len(citing_texts_map),
        "depth_summary": dict(depth_work_counts),
        "where_counts": dict(where_counts),
        "how_counts": dict(how_counts),
        "stance_counts": dict(stance_counts),
        "works_by_importance": works_by_importance,
        "texts": list(citing_texts_map.values()),
        "listed": where_counts["reference_list"],
        "read": [dict(r) for r in conn.execute("SELECT id, title, year FROM works WHERE id IN (SELECT value FROM json_each(?)) ORDER BY year, title", (json.dumps(sorted(read)),))],
        "answer": crossing.cites_back(conn, target, [source], works, only)[0] if by_name else None,
        "cited_back": crossing.cites_back(conn, source, [target], works, only)[0],
        "memo": existing_memo,
    }


MEMO_SYSTEM = {"pt": (
    "Você resume, em português, dados de citação de um acervo de história. Use só os dados recebidos, "
    "sem acrescentar obras, datas ou interpretações que não estejam neles. Markdown curto."
), "en": (
    "You summarise, in English, citation data from a library of history. Use only the data you are given, "
    "without adding works, dates or interpretations that are not in them. Short Markdown."
)}


def _memo_data(conn: sqlite3.Connection, kind: str, source_id: int, target_id: Optional[int]) -> Tuple[str, str]:
    """The title of a memo and the figures the model may use to write it."""
    if kind == "shared_essay":
        sh = get_shared_universe(conn, source_id, target_id)
        a, b = sh["thinker_a"]["name"], sh["thinker_b"]["name"]
        lines = [f"Autores citados por ambos: {sh['jaccard']['persons_pct']}%"]
        lines += [f"- {p['name']}: {a} cita {p['a_events']}x, {b} cita {p['b_events']}x" for p in sh["shared_persons"][:12]]
        lines += [f"Só {a} cita: {', '.join(p['name'] for p in sh['only_a'][:10])}"]
        lines += [f"Só {b} cita: {', '.join(p['name'] for p in sh['only_b'][:10])}"]
        return say("{} e {}: o que citam em comum", a, b), "\n".join(lines)
    if kind == "citation_memo":
        ledger = get_citation_ledger(conn, source_id, target_id, by_name=True)
        lines = []
        for w in ledger["works_by_importance"][:8]:
            lines.append(f"- {w['title']} ({w['year']}), {w['events_count']} citações")
            lines += [f"  {page_ref(p)}: {p['quote']}" for p in w["passages"]]
        return say("{} cita {}", ledger["source"]["name"], ledger["target_name"]), "\n".join(lines)
    uni = get_citation_universe(conn, source_id)
    lines = [f"- {n['name']}: {n['events']} citações; obra principal: {n['top_work_title']}" for n in uni["nodes"][:20]]
    return say("Quem {} cita", uni["thinker"]["name"]), "\n".join(lines)


async def stream_memo(kind: str, source_id: int, target_id: Optional[int] = None) -> AsyncIterator[Dict[str, Any]]:
    with db_session() as conn:
        cfg = get_settings(conn)
        title, data = _memo_data(conn, kind, source_id, target_id)
    if not ai_enabled(cfg):
        yield {"type": "error", "detail": say("Ligue a IA nas configurações para gerar resumos.")}
        return
    memo = {"type": "error", "detail": say("A IA não devolveu texto.")}
    async for ev in stream_llm(cfg, MEMO_SYSTEM[current()], f"{title}\n\n{of('Dados', 'Data')}:\n{data}", "Resumo"):
        if ev["type"] != "llm_done":
            yield ev
        elif ev["text"]:
            row = (kind, source_id, target_id, title, ev["text"], ev["model_used"], datetime.now().strftime("%Y-%m-%d"))
            with db_session() as conn:
                conn.execute(
                    """INSERT INTO memos_essays (kind, source_thinker_id, target_thinker_id, title, content_markdown, model_used, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    row,
                )
            memo = {"type": "done", "title": title, "content_markdown": ev["text"], "model_used": ev["model_used"]}
    yield memo
