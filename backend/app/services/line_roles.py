"""What a language model is asked of the passages of a through line, and what is understood of its answer: see `through_lines.py`.

It gets the name and the note of the line, and the passages that the user agreed to send, in the order of reading, each with its chapter and section, and
nothing else of the dissertation. Those to which the user already gave a role go with it, for the model to see the whole line, and what it says of them is not
listened to. It may leave out the ones that only have the word in passing.
"""

import json
from typing import Any, Dict, List, Literal, NamedTuple, Optional, Sequence, get_args

from app import language

Role = Literal["planted", "developed", "resumed", "closed"]
ROLES = get_args(Role)
MOST = 30  # passages in one request: the answer has a limit, and a model of this computer forgets the first ones of a long list
LONGEST = 1200  # characters of each
ROOM = 14000  # characters of all of them, for a model of this computer, whose memory is short (`num_ctx`)
LONGEST_REASON = 300

SCHEMA = {
    "type": "object",
    "properties": {"passages": {"type": "array", "items": {
        "type": "object",
        "properties": {"number": {"type": "integer"}, "role": {"type": "string", "enum": list(ROLES)}, "reason": {"type": "string"}},
        "required": ["number", "role", "reason"],
    }}},
    "required": ["passages"],
}
SYSTEM = """You help a historian to see how one thread runs through a dissertation. You get the name of the thread, what the author noted about it, and numbered passages of the dissertation in the order of reading. Say which role each passage has in that thread.

Roles:
- planted: the thread is raised for the first time, or a question or promise is left open for later
- developed: the thread goes on, with new evidence, an example or a step of the argument
- resumed: after being left aside, the thread is taken up again, often recalling what was said before
- closed: the thread gets its answer or conclusion, and nothing is left open

Rules:
- Judge only by what is written in the passages and by their order. Never suppose what the rest of the dissertation says.
- A thread does not need all the roles. Do not say that it is closed only because the passage is the last one.
- A passage with "role already given by the author" is there for you to understand the thread: do not answer about it.
- Leave out a passage that only has the word in passing and says nothing about the thread.
- number: that of the passage. reason: one short sentence, in {}, saying what in the passage shows the role."""


class Passage(NamedTuple):
    chapter: str  # its name
    section: str
    text: str
    role: str = ""  # the one that the user gave it


class Said(NamedTuple):
    number: int  # from 1, in the order in which they were sent
    role: str
    reason: str


def fits(count: int, local: bool) -> int:
    """How many characters each of so many passages may have."""
    return min(LONGEST, ROOM // max(1, count)) if local else LONGEST


def messages(name: str, note: str, passages: Sequence[Passage]) -> List[Dict[str, Any]]:
    told = [f"Thread: {name}", *([f"Note of the author: {note}"] if note else []), ""]
    for n, p in enumerate(passages, 1):
        where = f"{p.chapter} › {p.section}" if p.section and p.section != p.chapter else p.chapter
        told += [f"[{n}] {where}{f' (role already given by the author: {p.role})' if p.role else ''}", p.text, ""]
    return [{"role": "system", "content": SYSTEM.replace("{}", language.of("Portuguese", "English"))}, {"role": "user", "content": "\n".join(told).strip()}]


def understood(answer: str, count: int) -> Optional[List[Said]]:
    """What it said of each passage, once, without what is of no passage nor of no role. None when it is not an answer."""
    try:
        given = json.loads(answer)["passages"]
    except (ValueError, KeyError, TypeError):
        return None
    if not isinstance(given, list):
        return None
    found: Dict[int, Said] = {}
    for item in given:
        number, role = (item.get("number"), item.get("role")) if isinstance(item, dict) else (None, None)
        if isinstance(number, int) and not isinstance(number, bool) and 1 <= number <= count and role in ROLES and number not in found:
            reason = " ".join(str(item.get("reason") or "").split())
            found[number] = Said(number, role, reason if len(reason) <= LONGEST_REASON else f"{reason[:LONGEST_REASON - 1].rstrip()}…")
    return [found[n] for n in sorted(found)]
