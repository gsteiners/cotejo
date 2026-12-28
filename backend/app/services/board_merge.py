"""Joins two versions of a board that were changed apart, with the last one that both had (`base`).

It only compares elements and never draws them, so those that our Excalidraw does not know go through whole. It has no database, no files and
no clock, and is to be written again in TypeScript for the tablet (`src/boards.ts`): what is here must be easy to do the same there, and so
the only digest is that of `_copy_id`, and values are only put in order by `_text`, which writes numbers as JavaScript does.

What it promises, tried over drawn changes in `tests/test_board_merge.py`:

  - the order does not count: `merge(base, a, b)` is `merge(base, b, a)`
  - joining again changes nothing: with what came out in the place of one side, it comes out again
  - nothing drawn or written vanishes: only what one side deleted and the other left as it was

Of each element, what changed on one side only is of that side, and what changed on both is of the newer: the one with the higher `version`
and, if they are equal, the lower `versionNonce`, as in Excalidraw. That is asked of each part of it and not of the whole element: moving a
box also moves the text in it, and raises the version of that text, which would then win over one that was written.

  place   goes with the others of its group, or a card would come apart
  size    apart from the place, as a box grows while somebody writes in it
  line    the points of an arrow, with its place and its ends
  words   when both sides changed them, both stay: that of the older goes beside, as a loose text (`_twice`)

Without a base, nothing is known to be deleted: all of both sides stays.

After that the pieces are put together again (`_mend`): no text says that it is in a box that is not there, a box has one text, an arrow is
not tied to what is gone, and its ends follow the boxes that the other side moved. An arrow of right angles only has its ends right when its
box is next moved, as finding its way is the work of Excalidraw.
"""

import json
import math
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Sequence, Set, Tuple

Element = Dict[str, Any]
Scene = Dict[str, Any]
Elements = Dict[str, Element]

STAMP = ("version", "versionNonce", "updated")
PLACE = ("x", "y")
SIZE = ("width", "height", "baseHeight", "scale", "crop", "points", "pressures", "simulatePressure")
LINE = ("x", "y", "width", "height", "points", "startBinding", "endBinding", "fixedSegments", "startIsSpecial", "endIsSpecial", "elbowed", "lastCommittedPoint")
TRACE = ("x", "y", "width", "height", "points")
WORDS = ("originalText", "rawText", "text", "width", "height", "autoResize")
LETTERS = ("fontSize", "fontFamily", "lineHeight", "baseFontSize")
BINDINGS = ("startBinding", "endBinding")
# What Excalidraw may write in another way without raising the version, just by opening and saving. `boundElements` is made here (`_bound`).
RESTATED = {*STAMP, "index", "boundElements", "seed", "lastCommittedPoint"}
RESTATED_IN_TEXT = {"text", "rawText", "width", "height", "lineHeight", "baseFontSize", "autoResize"}

PAD = 5  # between a box and its text, in Excalidraw
BESIDE = 24


class Joined(NamedTuple):
    scene: Scene
    twice: List[str]  # the texts that were put beside, by their ids
    kept: List[str]  # what one side deleted, and stays because the other changed it


# --------------------------------------------------------------------------- values


def _number(n: float) -> str:
    """As JavaScript writes it."""
    if isinstance(n, int) or not math.isfinite(n):
        return str(n) if isinstance(n, int) else "null"
    if n == int(n) and abs(n) < 1e21:
        return str(int(n))
    head, _, power = repr(abs(n)).partition("e")
    whole, _, rest = head.partition(".")
    rest = "" if rest == "0" else rest
    digits = (whole + rest).lstrip("0")
    point = len(whole) + int(power or 0) - (len(whole + rest) - len(digits))
    digits = digits.rstrip("0")
    if point > 21 or point < -5:
        said = f"{digits[0]}{'.' + digits[1:] if len(digits) > 1 else ''}e{'+' if point > 0 else '-'}{abs(point - 1)}"
    elif point <= 0:
        said = f"0.{'0' * -point}{digits}"
    else:
        said = f"{digits[:point].ljust(point, '0')}{'.' + digits[point:] if len(digits) > point else ''}"
    return f"-{said}" if n < 0 else said


def _text(value: Any) -> str:
    """The same text for the same value, whatever the order of its keys. All in ASCII, for the order of two of them to be the same in JavaScript."""
    if value is None or isinstance(value, (bool, str)):
        return json.dumps(value)
    if isinstance(value, (int, float)):
        return _number(value)
    if isinstance(value, dict):
        return "{" + ",".join(f"{json.dumps(k)}:{_text(value[k])}" for k in sorted(value)) + "}"
    return "[" + ",".join(map(_text, value)) + "]"


def _copy_id(element_id: str, words: str) -> str:
    """The id of a text that is put beside: the same each time that the same is joined. It is FNV-1a, twice."""
    data = f"{element_id}\n{words}".encode("utf-8")
    said = ""
    for seed in (0x811C9DC5, 0x01000193):
        h = seed
        for byte in data:
            h = ((h ^ byte) * 0x01000193) & 0xFFFFFFFF
        said += f"{h:08x}"
    return said


def _stamp(e: Element) -> Tuple[float, float]:
    """The greater is the newer."""
    return e.get("version") or 0, -(e.get("versionNonce") or 0)


def _words(e: Element) -> str:
    said = e.get("originalText")
    return said if isinstance(said, str) else str(e.get("text") or "")


def _is_line(e: Element) -> bool:
    return "points" in e and e.get("type") != "freedraw"


def _n(e: Element, key: str) -> float:
    n = e.get(key)
    return n if isinstance(n, (int, float)) else 0


# --------------------------------------------------------------------------- what changed


_GONE = object()


def _same(key: str, x: Any, y: Any) -> bool:
    """The end of an arrow is written in two ways, by an Excalidraw and by a newer one: then it is enough that it is tied to the same."""
    if key in BINDINGS and isinstance(x, dict) and isinstance(y, dict) and set(x) != set(y):
        return x.get("elementId") == y.get("elementId")
    return x is y or x == y


def _differ(x: Element, y: Element, keys: Iterable[str]) -> bool:
    return any(not _same(k, x.get(k, _GONE), y.get(k, _GONE)) for k in keys)


def changed(before: Element, now: Element) -> bool:
    """Whether somebody changed an element. With the version it had, only what both have is compared, as another Excalidraw may add keys of its own."""
    if _stamp(before) != _stamp(now):
        return True
    leave = RESTATED | RESTATED_IN_TEXT if now.get("type") == "text" and _words(before) == _words(now) else RESTATED
    return any(not _same(k, before[k], now[k]) for k in before.keys() & now.keys() if k not in leave)


def alike(x: Element, y: Element) -> bool:
    """Whether two are the same to who looks at them."""
    return all(x.get(k) == y.get(k) for k in (x.keys() | y.keys()) - {*STAMP, "index", "boundElements"})


def elements(scene: Optional[Scene]) -> Elements:
    """Those that were not deleted, by their ids. One without an id is known by what it is."""
    return {str(e.get("id") or _text(e)): e for e in (scene or {}).get("elements", []) if not e.get("isDeleted")}


# --------------------------------------------------------------------------- what goes together


def _units(*sides: Elements) -> Dict[str, str]:
    """To which unit each element belongs: those of a group, and a box with its text."""
    above: Dict[str, str] = {}

    def top(x: str) -> str:
        while above.setdefault(x, x) != x:
            x = above[x]
        return x

    for side in sides:
        for i, e in side.items():
            for other in [*(f"group {g}" for g in e.get("groupIds") or []), *([f"id {e['containerId']}"] if e.get("containerId") else [])]:
                one, two = top(f"id {i}"), top(other)
                above[max(one, two)] = min(one, two)
    return {i: top(f"id {i}") for side in sides for i in side}


def _sets(base: Elements) -> List[Set[str]]:
    """What is deleted and comes back as one: a box with its text, and a group."""
    found: Dict[str, Set[str]] = {}
    for i, e in base.items():
        if e.get("containerId") in base:
            found.setdefault(f"id {e['containerId']}", {e["containerId"]}).add(i)
        for g in e.get("groupIds") or []:
            found.setdefault(f"group {g}", set()).add(i)
    return list(found.values())


def _staying(base: Elements, a: Elements, b: Elements) -> Tuple[Set[str], List[str]]:
    """Which elements stay, and which of them one side had deleted."""
    stay = {i for i in a.keys() | b.keys() if (i in a and i in b) or i not in base or changed(base[i], a.get(i) or b[i])}
    sets = _sets(base)
    while True:
        more: Set[str] = set()
        for one in sets:
            for lost, other in ((a, b), (b, a)):
                if one.isdisjoint(lost) and not one.isdisjoint(stay):
                    more |= one & other.keys()
        for i in stay:  # a box that one side deleted while the other put a text in it
            for side in (a, b):
                box = side[i].get("containerId") if i in side else None
                if (box in a or box in b) and box != base.get(i, {}).get("containerId"):
                    more.add(box)
        if more <= stay:
            return stay, sorted(i for i in stay if i in base and not (i in a and i in b))
        stay |= more


# --------------------------------------------------------------------------- one element


class _Sides(NamedTuple):
    """An element on both sides, and how it was."""

    base: Element
    a: Element
    b: Element
    unit: int  # over 0 when the unit it belongs to is newer in `a`

    def pick(self, keys: Sequence[str], unit: bool = False) -> Element:
        """The side where these keys are taken from, all together."""
        a, b = self.a, self.b
        if all(a.get(k, _GONE) == b.get(k, _GONE) for k in keys):
            return a
        in_a, in_b = _differ(self.base, a, keys), _differ(self.base, b, keys)
        if in_a != in_b:
            return a if in_a else b
        if in_a and unit and self.unit:
            return a if self.unit > 0 else b
        if in_a and _stamp(a) != _stamp(b):
            return a if _stamp(a) > _stamp(b) else b
        return max(a, b, key=lambda e: (sum(k in e for k in keys), _text([e.get(k) for k in keys])))


def _take(out: Element, side: Element, keys: Iterable[str]) -> None:
    for k in keys:
        if k in side:
            out[k] = side[k]
        else:
            out.pop(k, None)


def _join(s: _Sides) -> Tuple[Element, Optional[Element]]:
    """An element that both sides have and, when both wrote in it, the one whose words are to go beside."""
    a, b = s.a, s.b
    if not s.base or (changed(s.base, a) and changed(s.base, b)):
        pass
    elif changed(s.base, a) or changed(s.base, b):
        return dict(a if changed(s.base, a) else b), None
    else:  # written in two ways: the one that says more
        return dict(max(a, b, key=lambda e: (len(e), _text(e)))), None
    if a.get("type") != b.get("type"):
        return dict(s.pick(("type",))), None

    out: Element = {}
    beside = None
    groups: List[Tuple[str, ...]] = [LINE] if _is_line(a) or _is_line(b) else [PLACE, SIZE]
    if a.get("type") == "text":
        groups = [PLACE]
        if _words(a) == _words(b):
            groups.append((*WORDS, *LETTERS))
        else:
            in_a, in_b = _words(a) != _words(s.base), _words(b) != _words(s.base)
            if in_a and in_b or not s.base:
                said, beside = (a, b) if (_stamp(a), _text(_words(a))) > (_stamp(b), _text(_words(b))) else (b, a)
            else:
                said = a if in_a else b
            letters = s.pick(LETTERS)
            _take(out, said, WORDS)
            _take(out, letters, LETTERS)
            if _n(said, "fontSize") and letters.get("fontSize") != said.get("fontSize"):  # nobody here can measure letters
                larger = _n(letters, "fontSize") / _n(said, "fontSize")
                out.update(width=_n(said, "width") * larger, height=_n(said, "height") * larger)
    for keys in groups:
        _take(out, s.pick(keys, unit=True), keys)
    done = {*STAMP, "index", *(k for keys in groups for k in keys), *(WORDS + LETTERS if a.get("type") == "text" else ())}
    for k in sorted((a.keys() | b.keys()) - done):
        _take(out, s.pick((k,), unit=k == "angle"), (k,))
    return out, beside


def _unit_newer(base: Elements, a: Elements, b: Elements, units: Dict[str, str]) -> Dict[str, int]:
    """For each unit, over 0 when it is newer in `a` and under 0 in `b`. Only what both changed counts, as the version of the rest says nothing of it."""
    newest: Dict[str, List[Tuple[float, float]]] = {}
    for i in a.keys() & b.keys():
        if i not in base or (changed(base[i], a[i]) and changed(base[i], b[i])):
            at = newest.setdefault(units[i], [_stamp(a[i]), _stamp(b[i])])
            at[:] = max(at[0], _stamp(a[i])), max(at[1], _stamp(b[i]))
    return {u: (x > y) - (x < y) for u, (x, y) in newest.items()}


# --------------------------------------------------------------------------- what is over what

Rank = Tuple[str, int]


def _ranks(side: Elements) -> Dict[str, Rank]:
    """
    The place of each in the pile. In a file it is the order they come in; `index` says the same, and can be compared with that of another file.
    One that has none, or a wrong one, goes after the one that comes before it.
    """
    ranks: Dict[str, Rank] = {}
    last, after = "", 0
    for i, e in side.items():
        index = e.get("index")
        last, after = (index, 0) if isinstance(index, str) and index > last else (last, after + 1)
        ranks[i] = (last, after)
    return ranks


def _pile(out: Elements, base: Elements, a: Elements, b: Elements) -> List[Element]:
    was, in_a, in_b = _ranks(base), _ranks(a), _ranks(b)
    ranks: Dict[str, Rank] = {}
    for i, e in out.items():
        x, y = in_a.get(i), in_b.get(i)
        if x is None or y is None:
            side, ranks[i] = (a, x) if x is not None else (b, y)  # type: ignore[assignment]
        elif (x == was.get(i)) != (y == was.get(i)):
            side, ranks[i] = (b, y) if x == was.get(i) else (a, x)
        else:
            side, ranks[i] = max((a, x), (b, y), key=lambda s: (_stamp(s[0][i]), s[1], _text(s[0][i].get("index"))))
        _take(e, side[i], ("index",))
    return [out[i] for i in sorted(out, key=lambda i: (ranks[i], i))]


# --------------------------------------------------------------------------- the pieces together again


def _by_age(i: str, sides: Sequence[Elements], also: Optional[str] = None) -> List[Elements]:
    """The sides that have an element, the newer first; with `also`, that of the box it is tied to tells apart those where it is the same."""
    have = [s for s in sides if i in s]
    if len(have) == 2:
        for one in (i, also):
            if (x := have[0].get(one or "")) != (y := have[1].get(one or "")):
                return have if (_stamp(x or {}), _text(x)) > (_stamp(y or {}), _text(y)) else have[::-1]
    return have


def _put_text(text: Element, i: str, out: Elements, sides: Sequence[Elements]) -> None:
    """
    A text back in its box, or on its arrow, when the box is of one side and the words of the other. If a side has both as they are now, it is
    where it was there. If not, it is put where Excalidraw would, and a box that got more lines grows by what they take.
    """
    at = text["containerId"]
    box = out[at]
    line = _is_line(box)
    found: List[Tuple[bool, float, float]] = []
    together = [s for s in _by_age(i, sides, at) if at in s and s[i].get("containerId") == at]
    for s in together:
        if _differ(s[i], text, ("width", "height", "textAlign", "verticalAlign")) or _differ(s[at], box, TRACE if line else ("width", "height", "angle", "type")):
            continue
        right, down = _n(box, "x") - _n(s[at], "x"), _n(box, "y") - _n(s[at], "y")
        found.append((not right and not down, _n(s[i], "x") + right, _n(s[i], "y") + down))
    if found:
        _, text["x"], text["y"] = next((f for f in found if f[0]), found[0])
        return
    width, height = _n(text, "width"), _n(text, "height")
    if line:
        points = box.get("points") or [[0, 0]]
        half = len(points) // 2
        middle = points[half] if len(points) % 2 else [(points[half - 1][n] + points[half][n]) / 2 for n in (0, 1)]
        text["x"], text["y"] = _n(box, "x") + middle[0] - width / 2, _n(box, "y") + middle[1] - height / 2
        return
    for s in together:
        if not _differ(s[at], box, ("width", "height")):
            more = height - _n(s[i], "height")
            if more > 0:
                box["height"] = _n(box, "height") + more * {"ellipse": math.sqrt(2), "diamond": 2}.get(str(box.get("type")), 1)
            break
    wide, high = _n(box, "width"), _n(box, "height")
    side, upper = {"ellipse": ((1 - math.sqrt(0.5)) / 2,) * 2, "diamond": (0.25, 0.25)}.get(str(box.get("type")), (0, 0))
    left, top = _n(box, "x") + PAD + wide * side, _n(box, "y") + PAD + high * upper
    room, tall = wide * (1 - 2 * side) - 2 * PAD - width, high * (1 - 2 * upper) - 2 * PAD - height
    text["x"] = left + room * {"left": 0, "right": 1}.get(str(text.get("textAlign")), 0.5)
    text["y"] = top + tall * {"top": 0, "bottom": 1}.get(str(text.get("verticalAlign")), 0.5)


def _follow(arrow: Element, i: str, out: Elements, sides: Sequence[Elements]) -> None:
    """The ends of an arrow go with the boxes they are tied to, when these are not where they were on the side that the arrow came from."""
    points = arrow.get("points")
    if arrow.get("elbowed") or arrow.get("angle") or not isinstance(points, list) or len(points) < 2:
        return
    moves = []
    for key, n in (("startBinding", 0), ("endBinding", -1)):
        tied = (arrow.get(key) or {}).get("elementId")
        box = out.get(tied)
        found = []
        for s in _by_age(i, sides, tied) if box else ():
            if (was := s.get(tied)) and not _differ(s[i], arrow, TRACE):
                move = []
                for x, size, k in (("x", "width", 0), ("y", "height", 1)):
                    grew = _n(box, size) - _n(was, size)
                    share = (_n(arrow, x) + points[n][k] - _n(was, x)) / _n(was, size) if grew and _n(was, size) else 0
                    move.append(_n(box, x) - _n(was, x) + share * grew)
                found.append((move[0], move[1]))
        moves.append((0, 0) if not found or (0, 0) in found else found[0])
    (sx, sy), (ex, ey) = moves
    if not any((sx, sy, ex, ey)):
        return
    arrow["x"], arrow["y"] = _n(arrow, "x") + sx, _n(arrow, "y") + sy
    now = [points[0], *([p[0] - sx, p[1] - sy, *p[2:]] for p in points[1:-1]), [points[-1][0] - sx + ex, points[-1][1] - sy + ey, *points[-1][2:]]]
    arrow["points"] = now
    for size, k in (("width", 0), ("height", 1)):
        arrow[size] = max(p[k] for p in now) - min(p[k] for p in now)


def _bound(out: Elements, sides: Sequence[Elements]) -> None:
    """What each element says that is tied to it: the same that those say of it."""
    tied: Dict[str, Dict[str, str]] = {}
    for i, e in out.items():
        for other in {e.get("containerId") if e.get("type") == "text" else None, *((e.get(k) or {}).get("elementId") for k in BINDINGS)} - {None}:
            tied.setdefault(other, {})[i] = "text" if e.get("type") == "text" else "arrow"
    for i, e in out.items():
        wanted = tied.get(i, {})
        before = [[r for r in s[i].get("boundElements") or [] if r.get("id") in wanted] for s in _by_age(i, sides)]
        rest = [{"id": other, "type": wanted[other]} for other in sorted(wanted)]
        whole = next((refs for refs in before if len(refs) == len(wanted) == len({r["id"] for r in refs})), rest)
        if whole or e.get("boundElements"):
            e["boundElements"] = whole


def _mend(out: Elements, base: Elements, sides: Sequence[Elements]) -> None:
    inside: Dict[str, List[str]] = {}
    boxes = {i for i, e in out.items() if e.get("type") != "text"}
    for i, e in out.items():
        for k, fit in (("frameId", out.keys()), ("containerId", boxes)):
            if e.get(k) and e[k] not in fit:  # that of the other side, if it is there
                e[k] = next((s[i][k] for s in _by_age(i, sides) if s[i].get(k) in fit), None)
        for k in BINDINGS:
            if e.get(k) and e[k].get("elementId") not in out:
                e[k] = None
        if e.get("containerId"):
            inside.setdefault(e["containerId"], []).append(i)
    for at, texts in inside.items():
        first = max(texts, key=lambda i: (i in base, max(_stamp(s[i]) for s in sides if i in s), i))
        for i in texts:
            if i != first:  # each side wrote in the same empty box
                _loose(out[i], out, out[at])
        inside[at] = [first]
    for line in (False, True):
        for at, (i,) in inside.items():
            if _is_line(out[at]) == line:
                _put_text(out[i], i, out, sides)
        if not line:
            for i, e in out.items():
                if e.get("type") == "arrow":
                    _follow(e, i, out, sides)


def _loose(text: Element, out: Elements, box: Element) -> None:
    """A text out of its box, and beside it."""
    near = text if _is_line(box) else box
    text.update(containerId=None, x=_n(near, "x") + _n(near, "width") + BESIDE, autoResize=False)


def _twice(out: Elements, older: Dict[str, Element]) -> List[str]:
    """The words that were changed on both sides and are not in the drawing go beside those that are."""
    made = []
    for i, said in sorted(older.items()):
        new = _copy_id(i, _words(said))
        if new in out:
            continue
        now = out[i]
        near = out.get(now.get("containerId") or "", now)
        near = now if _is_line(near) else near
        copy = {**said, "id": new, "x": _n(near, "x") + _n(near, "width") + BESIDE, "y": _n(now, "y"), "groupIds": [], "boundElements": None, "containerId": None}
        if said.get("containerId"):
            copy["autoResize"] = False  # its lines stay as they were in the box
        if copy.get("frameId") not in out:
            copy["frameId"] = None
        copy["index"] = f"{now['index']}V" if isinstance(now.get("index"), str) else None  # between it and the next
        out[new] = copy
        made.append(new)
    return made


# --------------------------------------------------------------------------- the whole


def _keys(base: Optional[Dict[str, Any]], a: Dict[str, Any], b: Dict[str, Any], leave: Iterable[str] = ()) -> Dict[str, Any]:
    """What is not of the elements has no version: when both changed it, any of the two will do, but always the same."""
    out = {}
    for k in sorted((a.keys() | b.keys()) - set(leave)):
        x, y, was = a.get(k, _GONE), b.get(k, _GONE), (base or {}).get(k, _GONE)
        if x is _GONE or y is _GONE:
            now = x if y is _GONE else y
            now = now if was is _GONE or now != was else _GONE
        else:
            now = x if x == y or y == was else y if x == was else max(x, y, key=_text)
        if now is not _GONE:
            out[k] = now
    return out


def _files(out: Iterable[Element], a: Scene, b: Scene) -> Dict[str, Any]:
    """The pictures of both sides, but for those of images that are gone."""
    shown = {e.get("fileId") for e in out}
    known = {e.get("fileId") for s in (a, b) for e in s["elements"]}
    both = _keys(None, a.get("files") or {}, b.get("files") or {})
    return {k: f for k, f in both.items() if k in shown or k not in known}


def merge(base: Optional[Scene], a: Scene, b: Scene) -> Joined:
    was, in_a, in_b = elements(base), elements(a), elements(b)
    sides = (in_a, in_b)
    stay, kept = _staying(was, in_a, in_b)
    units = _units(was, in_a, in_b)
    newer = _unit_newer(was, in_a, in_b, units)
    out: Elements = {}
    older: Dict[str, Element] = {}
    for i in sorted(stay):
        if i in in_a and i in in_b:
            out[i], beside = _join(_Sides(was.get(i, {}), in_a[i], in_b[i], newer.get(units[i], 0)))
            if beside:
                older[i] = beside
        else:
            out[i] = dict(in_a.get(i) or in_b[i])
    _mend(out, was, sides)
    pile = _pile(out, was, in_a, in_b)
    _bound(out, sides)
    for i, e in out.items():
        _date(e, [s[i] for s in sides if i in s])
    twice = _twice(out, older)
    for i in twice:
        pile.insert(next(n for n, e in enumerate(pile) if e is out[_of(i, older)]) + 1, out[i])
    scene = _keys(base, a, b, leave=("elements", "files", "appState"))
    scene["elements"] = pile
    scene["appState"] = _keys((base or {}).get("appState") or {}, a.get("appState") or {}, b.get("appState") or {})
    scene["files"] = _files(pile, a, b)
    return Joined(scene, twice, kept)


def _of(copy: str, older: Dict[str, Element]) -> str:
    return next(i for i, e in older.items() if _copy_id(i, _words(e)) == copy)


def _date(e: Element, from_: List[Element]) -> None:
    """Its version is that of the newest side if it is as there, and a new one if it has something of each."""
    newest = max(from_, key=lambda s: (_stamp(s), _text(s)))
    _take(e, newest, STAMP)
    if not alike(e, newest):
        same = [s for s in from_ if _stamp(s) == _stamp(newest) and alike(e, s)]
        if same:
            _take(e, same[0], STAMP)
        else:
            e["version"] = _stamp(newest)[0] + 1


def brought(mine: Scene, joined: Joined) -> Dict[str, int]:
    """For the user of the side that is `mine`: how many came from the other, changed or went. A card, or a box with its text, is one."""
    before, now = elements(mine), elements(joined.scene)

    def count(ids: Iterable[str], where: Elements) -> int:
        def name(i: str) -> str:
            e = where.get(where[i].get("containerId") or "", where[i])
            return f"group {e['groupIds'][-1]}" if e.get("groupIds") else str(e.get("id"))

        return len({name(i) for i in ids})

    came = [i for i in now if i not in before and i not in joined.twice and i not in joined.kept]
    return {
        "came": count(came, now),
        "changed": count((i for i in now if i in before and changed(before[i], now[i])), now),
        "gone": count((i for i in before if i not in now), before),
        "twice": len(joined.twice),
        "kept": count(joined.kept, now),
    }
