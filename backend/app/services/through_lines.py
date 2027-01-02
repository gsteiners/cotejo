"""The through lines of the dissertation: `o contrato do ponto`, raised in the introduction, argued in the second chapter and answered in the last.

A line has a name and, if the user wants, something that says where to look for it (`anchor`): a term or a place, a person, a code or a hypothesis. Its marks
are paragraphs with a role in it (`line_roles.ROLES`): planted, developed, resumed or closed. They are tied to the text as the goals are (`anchors.py`), and so
none vanishes: one whose paragraph is not found stays, and says so. As the goals, the lines are of a folder (`snapshots.KEPT`).

  listed      the lines with their marks, in the order of the text, and what is loose in each
  passages    where what the line is about is in the chapters, for the user to mark with a click
  asking, ask, suggested   the roles that a model suggests, in three parts, as no database may be held open while it thinks

What is loose (`_loose`) is a passage that was planted or developed and that nothing takes up: no passage that resumes the line in a later chapter, nor one that
closes it after that, also in the same chapter. Only what the user said counts, and not what the AI suggested. When what would take it up is a mark whose
paragraph is not found, that is told apart (`missing`), as the text may still have it.

**The AI only suggests, and only when asked.** The screen says to whom the passages go and how many they are, and the request brings the name of the model that
the user saw there (`model`): if it is another by then, nothing is sent. A suggestion is a mark that is not `reviewed`, until the user confirms it or gives it
another role. One that the user made or reviewed is never changed by a model, also when they did it while it was thinking.
"""

import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Literal, Mapping, Optional, Sequence, Tuple

from app.db import insert_row, json_loads
from app.services import anchors, goals, line_roles, llm_provider, people, support, vocabulary
from app.services.dissertation import _hits, homes, patterns_of, place
from app.services.llm_provider import AIError, Model

Kind = Literal["term", "place", "person", "code", "hypothesis"]
NO_ANCHOR: Dict[str, Any] = {"vocabulary_id": None, "vocabulary": "", "person_key": "", "person_name": "", "code": "", "hypothesis_id": None, "hypothesis": ""}
OPENS, TAKES_UP = ("planted", "developed"), ("resumed", "closed")
SHORTEST_WORD = 4  # letters, for a word of a hypothesis to say something

Row = Dict[str, Any]
Spot = Tuple[int, int, int, int]  # chapter, paragraph, start, end
At = Tuple[str, int]  # the key of a chapter, and a paragraph


# --------------------------------------------------------------------------- the list


def _rows(conn: sqlite3.Connection) -> List[sqlite3.Row]:
    return conn.execute("SELECT * FROM through_lines WHERE folder = ? ORDER BY id", (anchors.here(conn),)).fetchall()


def _marks(conn: sqlite3.Connection, line_id: int) -> List[sqlite3.Row]:
    return conn.execute("SELECT * FROM through_line_marks WHERE through_line_id = ? ORDER BY id", (line_id,)).fetchall()


def _shares(now: anchors.Now) -> Dict[At, float]:
    """How far into its chapter each paragraph begins, from 0 to 1, by the words."""
    words: Dict[str, int] = defaultdict(int)
    before = {}
    for p in now.parts:
        before[p.chapter, p.at] = words[p.chapter]
        words[p.chapter] += len(p.words)
    return {at: n / words[at[0]] for at, n in before.items()}


def _anchor(conn: sqlite3.Connection, r: sqlite3.Row, codes: Dict[str, str]) -> Optional[Row]:
    if r["vocabulary_id"]:
        entry = conn.execute("SELECT kind, name FROM vocabulary WHERE id = ?", (r["vocabulary_id"],)).fetchone()
        return {"kind": entry["kind"] if entry else "term", "key": str(r["vocabulary_id"]), "name": entry["name"] if entry else r["vocabulary"], "gone": not entry}
    if r["person_key"]:
        return {"kind": "person", "key": r["person_key"], "name": r["person_name"], "gone": False}
    if code := goals.told_code(r["code"], codes):
        return {"kind": "code", "key": code["key"], "name": code["path"], "gone": code["gone"]}
    if r["hypothesis_id"]:
        row = conn.execute("SELECT title FROM hypotheses WHERE id = ?", (r["hypothesis_id"],)).fetchone()
        return {"kind": "hypothesis", "key": str(r["hypothesis_id"]), "name": row["title"] if row else r["hypothesis"], "gone": not row}
    return None


def listed(conn: sqlite3.Connection, now: Optional[anchors.Now] = None) -> List[Row]:
    """
    The lines as they were made, each with its marks in the order of the text. `share` is where in its chapter a mark is, or None when its paragraph is not found:
    then it comes after the others of its chapter, and after all when the chapter is not found either.
    """
    now = now or anchors.Now(conn)
    shares, codes = _shares(now), goals.known_codes(conn)
    out = []
    for r in _rows(conn):
        marks = []
        for m in _marks(conn, r["id"]):
            chapter, how, part, kept = anchors.seen(m, now)
            marks.append({
                **{k: m[k] for k in ("id", "role", "note", "source", "ai_reason", "created_at", "updated_at")}, "reviewed": bool(m["reviewed"]),
                "chapter": chapter, "chapter_name": now.names.get(chapter) or m["chapter_name"], "place": anchors.told(now, part, how, kept or {}),
                "share": shares.get((part.chapter, part.at)) if part else None,
            })
        marks.sort(key=lambda m: (now.place.get(m["chapter"], len(now.chapters)), m["share"] is None, m["place"]["at"], m["id"]))
        out.append({**{k: r[k] for k in ("id", "name", "note", "created_at", "updated_at")}, "anchor": _anchor(conn, r, codes), "marks": marks, "loose": _loose(marks, now.place)})
    return out


def _loose(marks: Sequence[Row], order: Mapping[str, int]) -> Optional[Row]:
    """
    The passages that nothing takes up, or None. `missing`: what would take up the last of them is a mark whose paragraph is not found. `suggested`: it is a
    suggestion that the user did not review.
    """
    def taken(opening: Row, by: Iterable[Row]) -> bool:
        def after(m: Row) -> bool:
            here, there = order[opening["chapter"]], order.get(m["chapter"], -1)
            return there > here or there == here and m["role"] == "closed" and m["share"] is not None and (opening["share"] is None or m["share"] > opening["share"])
        return any(m["role"] in TAKES_UP and after(m) for m in by)

    mine = [m for m in marks if m["reviewed"]]
    found = [m for m in mine if m["share"] is not None]
    loose = [m for m in mine if m["role"] in OPENS and m["chapter"] in order and not taken(m, found)]
    if not loose:
        return None
    return {
        "marks": [m["id"] for m in loose], "missing": any(m["role"] in TAKES_UP and m["share"] is None for m in mine),
        "suggested": taken(loose[-1], [m for m in marks if not m["reviewed"] and m["share"] is not None]),
    }


def follow(conn: sqlite3.Connection) -> List[Row]:
    """The list, after noting where each mark is now (`anchors.follow`), and how what the lines are about is called."""
    now = anchors.Now(conn)
    for r in _rows(conn):
        for m in _marks(conn, r["id"]):
            anchors.follow(conn, "through_line_marks", m, now)
    goals.follow_hypotheses(conn, "through_lines")
    conn.execute("UPDATE through_lines SET vocabulary = v.name FROM vocabulary v WHERE v.id = vocabulary_id AND vocabulary != v.name")
    return listed(conn, now)


# --------------------------------------------------------------------------- where it is in the chapters


def _spots(conn: sqlite3.Connection, now: anchors.Now, line: sqlite3.Row) -> List[Tuple[Spot, str]]:
    """
    Where what the line is about is, and how it is known: `said`, its own words, or `used`, when the paragraph cites the page of a highlight with the code, or of
    a passage of the hypothesis, or quotes it. Of a code, the words are those of its last part, as `contratos` of `trabalho/contratos`.
    """
    whole = now.whole

    def said(patterns: Sequence[vocabulary.Pattern]) -> List[Spot]:
        return [(n, *hit) for n, c in enumerate(whole.chapters) for hit in _hits(c, patterns, True)]

    if line["vocabulary_id"]:
        try:
            return [(s, "said") for s in said(patterns_of(conn, line["vocabulary_id"]))]
        except LookupError:  # it was deleted
            return []
    if line["person_key"]:
        rows = people.everywhere(conn, whole)
        same = [r for r in rows if r["key"] == line["person_key"]] or [r for r in rows if people._same(r["name"], line["person_name"])]
        return [(s, "said") for s in same[0]["places"]] if len(same) == 1 else []  # the key is made of the name, which the text may now have in full
    if line["code"]:
        words = said([vocabulary._pattern(line["code"].split("/")[-1].strip().lower())])
        return [*((s, "used") for s in support.using_code(conn, whole, line["code"].lower())), *((s, "said") for s in words)]
    if line["hypothesis_id"]:
        row = conn.execute("SELECT * FROM hypotheses WHERE id = ?", (line["hypothesis_id"],)).fetchone()
        if not row:
            return []
        evidence = [e for side in ("supporting_evidence_json", "contradicting_evidence_json") for e in json_loads(row[side], [])]
        return [*((s, "used") for s in support.using_evidence(conn, whole, evidence)), *((s, "said") for s in _half_of(now, row["title"], said))]
    return []


def _half_of(now: anchors.Now, title: str, said: Any) -> List[Spot]:
    """Where a paragraph has at least half of the words of a sentence, and two."""
    words = {w for w in anchors._words(title) if len(w) >= SHORTEST_WORD}
    found: Dict[Tuple[int, int], Dict[str, Spot]] = defaultdict(dict)
    home = [homes(c) for c in now.whole.chapters]
    for word in sorted(words):
        for spot in said([vocabulary._pattern(word)]):
            if spot[1] in home[spot[0]]:
                found[spot[0], home[spot[0]][spot[1]]].setdefault(word, spot)
    return [min(spots.values()) for spots in found.values() if len(spots) >= max(min(2, len(words)), len(words) / 2)]


def _candidates(conn: sqlite3.Connection, now: anchors.Now, line: sqlite3.Row) -> Dict[At, Tuple[Spot, str, int]]:
    """The paragraphs, in the order of the text, each with the first place to show, how it is known, and how many there are. What is in a note counts with the paragraph that calls it."""
    there = {(p.chapter, p.at) for p in now.parts}
    home = [homes(c) for c in now.whole.chapters]
    found: Dict[Tuple[int, int], List[Tuple[Spot, str]]] = defaultdict(list)
    for spot, how in _spots(conn, now, line):
        if spot[1] in home[spot[0]]:
            found[spot[0], home[spot[0]][spot[1]]].append((spot, how))
    out = {}
    for (n, at), spots in sorted(found.items()):
        key = now.whole.chapters[n].key, at
        if key in there:
            first = min(spots, key=lambda s: (s[1] != "used", s[0][1] != at, s[0]))  # what is in the text itself is better to show than a note
            out[key] = (*first, len({s for s, _ in spots}))
    return out


def _placed(conn: sqlite3.Connection, now: anchors.Now, line_id: int) -> Dict[At, sqlite3.Row]:
    """The marks of a line by the paragraph that each is at now."""
    return {(part.chapter, part.at): m for m in _marks(conn, line_id) if (part := anchors.seen(m, now)[2])}


def passages(conn: sqlite3.Connection, line_id: int) -> Row:
    """Where to look for the marks of a line: the paragraphs that have what it is about, with the mark that each has. And the model that may be asked of them, if there is one."""
    line, now = _line(conn, line_id), anchors.Now(conn)
    found, placed = _candidates(conn, now, line), _placed(conn, now, line_id)
    parts = {(p.chapter, p.at): p for p in now.parts}
    items = []
    for key, (spot, how, count) in found.items():
        shown = vars(place(now.whole.chapters[spot[0]].paragraphs[spot[1]], *spot[2:]))
        items.append({**anchors.shown(parts[key]), **{k: shown[k] for k in ("note", "before", "hit", "after")}, "by": how, "count": count, "mark": placed[key]["id"] if key in placed else None})
    model = llm_provider.model_for(llm_provider.get_settings(conn))
    return {"items": items, "ai": {"model": str(model), "name": model.name, "service": model.service} if model else None, "most": line_roles.MOST}


# --------------------------------------------------------------------------- what the user does


def _line(conn: sqlite3.Connection, line_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM through_lines WHERE id = ? AND folder = ?", (line_id, anchors.here(conn))).fetchone()
    if not row:
        raise LookupError("Este fio não existe mais.")
    return row


def _mark(conn: sqlite3.Connection, mark_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT m.* FROM through_line_marks m JOIN through_lines l ON l.id = m.through_line_id WHERE m.id = ? AND l.folder = ?", (mark_id, anchors.here(conn))).fetchone()
    if not row:
        raise LookupError("Este trecho não está mais no fio.")
    return row


def _about(conn: sqlite3.Connection, anchor: Optional[Row]) -> Row:
    """What is stored of what a line is about: one thing, or nothing."""
    values = dict(NO_ANCHOR)
    kind, key = (anchor["kind"], anchor["key"]) if anchor else ("", "")
    if kind in ("term", "place"):
        entry = vocabulary.get(conn, int(key) if key.isdigit() else 0)
        values.update(vocabulary_id=entry["id"], vocabulary=entry["name"])
    elif kind == "person":
        row = next((r for r in people.everywhere(conn, anchors.Now(conn).whole) if r["key"] == key), None)
        if not row:
            raise LookupError("Não encontrei mais este nome nos capítulos.")
        values.update(person_key=key, person_name=row["name"])
    elif kind == "code":
        path = goals.known_codes(conn).get(key.lower())
        if not path:
            raise LookupError("Este código não existe mais. Recarregue a página.")
        values["code"] = path
    elif kind == "hypothesis":
        row = conn.execute("SELECT id, title FROM hypotheses WHERE id = ?", (int(key) if key.isdigit() else 0,)).fetchone()
        if not row:
            raise LookupError("Hipótese não encontrada.")
        values.update(hypothesis_id=row["id"], hypothesis=row["title"])
    return values


def create(conn: sqlite3.Connection, said: Row) -> int:
    folder = anchors.here(conn)
    if not folder:
        raise ValueError("Escolha antes a pasta da dissertação, em Dissertação inteira.")
    about, now = _about(conn, said.get("anchor")), anchors.stamp()
    return insert_row(conn, "through_lines", {"folder": folder, "name": " ".join(said["name"].split()), "note": said.get("note", "").strip(), **about, "created_at": now, "updated_at": now})


def _set(conn: sqlite3.Connection, table: str, row_id: int, values: Row) -> None:
    values = {**values, "updated_at": anchors.stamp()}
    conn.execute(f"UPDATE {table} SET {', '.join(f'{k} = ?' for k in values)} WHERE id = ?", [*values.values(), row_id])


def change(conn: sqlite3.Connection, line_id: int, said: Row) -> None:
    """Only what is in `said`: what a line is about stays, also when it was deleted, until the user says another thing of it."""
    _line(conn, line_id)
    values: Row = {**({"name": " ".join(said["name"].split())} if "name" in said else {}), **({"note": said["note"].strip()} if "note" in said else {})}
    if "anchor" in said:
        values.update(_about(conn, said["anchor"]))
    if values:
        _set(conn, "through_lines", line_id, values)


def delete(conn: sqlite3.Connection, line_id: int) -> None:
    conn.execute("DELETE FROM through_lines WHERE id = ?", (_line(conn, line_id)["id"],))


def _free(conn: sqlite3.Connection, now: anchors.Now, line_id: int, where: Row, mark_id: int = 0) -> anchors.Part:
    """The paragraph of a mark. One has one role in a line: a suggestion that was there goes, and a mark of the user is not covered."""
    part = anchors.located(now, **where)
    there = _placed(conn, now, line_id).get((part.chapter, part.at))
    if there and there["id"] != mark_id:
        if there["reviewed"]:
            raise ValueError("Este trecho já está neste fio. Mude o papel dele, em vez de marcá-lo de novo.")
        conn.execute("DELETE FROM through_line_marks WHERE id = ?", (there["id"],))
    return part


def mark(conn: sqlite3.Connection, line_id: int, said: Row) -> None:
    _line(conn, line_id)
    part, now = _free(conn, anchors.Now(conn), line_id, said["place"]), anchors.stamp()
    insert_row(conn, "through_line_marks", {"through_line_id": line_id, **anchors.tied(part), "role": said["role"], "note": said.get("note", "").strip(), "created_at": now, "updated_at": now})


def change_mark(conn: sqlite3.Connection, mark_id: int, said: Row) -> None:
    """Only what is in `said`. Giving it a role reviews a suggestion, also when it is the same one; what the AI said of it goes away with the role that it was for."""
    row = _mark(conn, mark_id)
    values: Row = {}
    if "role" in said:
        values.update(role=said["role"], reviewed=1, ai_reason=row["ai_reason"] if said["role"] == row["role"] else "")
    if "note" in said:
        values["note"] = said["note"].strip()
    if said.get("place"):
        values.update(anchors.tied(_free(conn, anchors.Now(conn), row["through_line_id"], said["place"], mark_id)))
    if values:
        _set(conn, "through_line_marks", mark_id, values)


def unmark(conn: sqlite3.Connection, mark_id: int) -> None:
    conn.execute("DELETE FROM through_line_marks WHERE id = ?", (_mark(conn, mark_id)["id"],))


def discard(conn: sqlite3.Connection, line_id: int) -> None:
    """Takes away all the suggestions that the user did not review."""
    conn.execute("DELETE FROM through_line_marks WHERE through_line_id = ? AND reviewed = 0", (_line(conn, line_id)["id"],))


# --------------------------------------------------------------------------- what the AI suggests


@dataclass
class Asked:
    """What goes to a model, and the paragraphs it is of, to find them again when it answers."""

    line_id: int
    cfg: Dict[str, str]
    model: Model
    messages: List[Row]
    kept: List[Tuple[str, anchors.Kept]]  # the chapter and the paragraph, in the order of the passages
    decided: List[bool]  # those to which the user gave the role


def _cut(text: str, start: int, end: int, longest: int) -> str:
    """A paragraph, or what is around a place of it, between whole words."""
    if len(text) <= longest:
        return text
    a = max(0, min((start + end - longest) // 2, len(text) - longest))
    a = text.find(" ", a) + 1 if a else 0
    b = len(text) if a + longest >= len(text) else max(text.rfind(" ", a, a + longest), a + 1)
    return f"{'…' if a else ''}{text[a:b]}{'…' if b < len(text) else ''}"


def asking(conn: sqlite3.Connection, line_id: int, model: str, places: Sequence[Row]) -> Asked:
    """
    Puts together what the user agreed to send: these paragraphs, and no other. Each must have what the line is about, or be one of its marks. `model` is the one
    that the screen named.
    """
    line, cfg = _line(conn, line_id), llm_provider.get_settings(conn)
    chosen = llm_provider.model_for(cfg)
    if not chosen:
        raise ValueError("A IA está desligada nas configurações.")
    if str(chosen) != model:
        raise ValueError("O modelo mudou nas configurações depois que esta tela foi aberta. Nada foi enviado: confira o modelo e peça de novo.")
    now = anchors.Now(conn)
    found, placed = _candidates(conn, now, line), _placed(conn, now, line_id)
    wanted = {(part.chapter, part.at): part for p in places for part in [anchors.located(now, **p)]}
    if any(key not in found and key not in placed for key in wanted):
        raise LookupError("Um destes trechos não é mais deste fio. Nada foi enviado: recarregue a página.")
    if len(wanted) > line_roles.MOST:
        raise ValueError(f"São trechos demais para um pedido só: escolha até {line_roles.MOST}.")
    parts = [p for p in now.parts if (p.chapter, p.at) in wanted]
    decided = [bool(m and m["reviewed"]) for p in parts for m in [placed.get((p.chapter, p.at))]]
    if all(decided):
        raise ValueError("Você já deu um papel a todos estes trechos.")
    longest = line_roles.fits(len(parts), chosen.is_local)
    sent = []
    for p, known in zip(parts, decided):
        _, at, start, end = found[p.chapter, p.at][0] if (p.chapter, p.at) in found else (0, p.at, 0, 0)
        text = " ".join(_cut(p.paragraph.text, *((start, end) if at == p.at else (0, 0)), longest).split())
        sent.append(line_roles.Passage(p.name, p.section, text, placed[p.chapter, p.at]["role"] if known else ""))
    return Asked(line_id, cfg, chosen, line_roles.messages(line["name"], line["note"], sent), [(p.chapter, anchors.keep(p)) for p in parts], decided)


def ask(asked: Asked) -> List[line_roles.Said]:
    """Without a database. Raises `AIError`, whose message is for the user."""
    if asked.model.is_local:
        llm_provider.wake(asked.cfg)
    said = line_roles.understood(llm_provider.ask_json(asked.cfg, asked.messages, line_roles.SCHEMA), len(asked.kept))
    if said is None:
        raise AIError(f"Não entendi a resposta do {asked.model.service or 'Ollama'}.")
    return said


def suggested(conn: sqlite3.Connection, asked: Asked, said: Sequence[line_roles.Said]) -> Row:
    """Keeps what it said as suggestions, over the earlier ones of these passages, and never over a mark of the user. Says how many, and how many it left out."""
    now, stamp, kept = anchors.Now(conn), anchors.stamp(), 0  # the chapters are read before, as that takes long
    conn.execute("BEGIN IMMEDIATE")
    _line(conn, asked.line_id)
    placed = _placed(conn, now, asked.line_id)
    for s in said:
        chapter, paragraph = asked.kept[s.number - 1]
        part, how = anchors.find(now.parts, paragraph, chapter)
        there = placed.get((part.chapter, part.at)) if part else None
        if asked.decided[s.number - 1] or not part or how != "here" or there and there["reviewed"]:
            continue
        values = {"role": s.role, "source": "ai", "reviewed": 0, "ai_reason": s.reason}
        if there:
            _set(conn, "through_line_marks", there["id"], values)
        else:
            insert_row(conn, "through_line_marks", {"through_line_id": asked.line_id, **anchors.tied(part), **values, "created_at": stamp, "updated_at": stamp})
        kept += 1
    return {"suggested": kept, "left_out": asked.decided.count(False) - kept}
