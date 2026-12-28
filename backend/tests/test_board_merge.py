"""Two versions of a board, joined: first what is asked of it case by case, then what must be true of whatever two people may do, over thousands of drawn changes."""

import copy
import json
import os
import random
import unittest

from app.services import board_merge
from app.services.board_merge import _number, _text, merge

PAIRS = int(os.environ.get("BOARD_PAIRS", 3000))


def rect(i, x=0, y=0, **more):
    return {"id": i, "type": "rectangle", "x": x, "y": y, "width": 100, "height": 50, "angle": 0, "strokeColor": "#000", "groupIds": [], "frameId": None, "boundElements": None,
            "version": 1, "versionNonce": 5, "index": None, "isDeleted": False, "link": None, **more}


def text(i, said, box=None, x=5, y=5, **more):
    return {**rect(i, x, y), "type": "text", "text": said, "originalText": said, "width": 10 * len(said), "height": 20, "fontSize": 16, "fontFamily": 5, "lineHeight": 1.25,
            "autoResize": True, "textAlign": "left", "verticalAlign": "top", "containerId": box, **more}


def arrow(i, start, end, points, x=0, y=0, **more):
    tied = [{"elementId": e, "focus": 0, "gap": 1} if e else None for e in (start, end)]
    return {**rect(i, x, y), "type": "arrow", "points": points, "startBinding": tied[0], "endBinding": tied[1], "elbowed": False,
            "width": max(p[0] for p in points) - min(p[0] for p in points), "height": max(p[1] for p in points) - min(p[1] for p in points), **more}


def scene(*elements, **more):
    out = []
    for n, e in enumerate(elements):
        out.append({**e, "index": e["index"] or f"a{chr(65 + n)}"})
    for e in out:
        ties = [{"id": o["id"], "type": o["type"]} for o in out if o.get("containerId") == e["id"] or e["id"] in [(o.get(k) or {}).get("elementId") for k in ("startBinding", "endBinding")]]
        e["boundElements"] = ties or e["boundElements"]
    return {"type": "excalidraw", "version": 2, "source": "cotejo", "elements": out, "appState": {"viewBackgroundColor": "#ffffff"}, "files": {}, **more}


def now(before, i, raise_by=1, **changes):
    """The scene with an element changed, as Excalidraw does: a higher version and another nonce."""
    after = copy.deepcopy(before)
    e = next(e for e in after["elements"] if e["id"] == i)
    e.update({"version": e["version"] + raise_by, "versionNonce": e["versionNonce"] * 7 % 1009 + raise_by, **changes})
    return after


def without(before, *ids):
    return {**before, "elements": [e for e in copy.deepcopy(before["elements"]) if e["id"] not in ids]}


def holds(case, joined):
    """No text without its box, no box with two texts, no arrow tied to what is not there, and both ends of each tie saying the same."""
    there = {e["id"]: e for e in joined["elements"]}
    case.assertEqual(len(there), len(joined["elements"]), "each once")
    ties = {}
    for i, e in there.items():
        if e.get("containerId"):
            case.assertIn(e["containerId"], there)
            ties.setdefault(e["containerId"], set()).add(i)
        for k in ("startBinding", "endBinding"):
            if e.get(k):
                case.assertIn(e[k]["elementId"], there)
                ties.setdefault(e[k]["elementId"], set()).add(i)
        case.assertIn(e.get("frameId"), {None, *there})
    for i, e in there.items():
        case.assertEqual({r["id"] for r in e.get("boundElements") or []}, ties.get(i, set()))
        case.assertLessEqual(sum(there[r["id"]]["type"] == "text" for r in e.get("boundElements") or []), 1)


class MergeCase(unittest.TestCase):
    def join(self, base, a, b):
        """Joined, after seeing that the order does not count and that joining again changes nothing."""
        before = _text([base, a, b])
        done = merge(base, a, b)
        self.assertEqual(_text(merge(base, b, a).scene), _text(done.scene), "the order counts")
        for one, two in ((done.scene, a), (b, done.scene), (done.scene, done.scene)):
            again = merge(base, one, two)
            self.assertEqual((_text(again.scene), again.twice), (_text(done.scene), []), "joining again changes it")
        after = merge(done.scene, done.scene, done.scene)
        self.assertEqual((_text(after.scene), after.twice, after.kept), (_text(done.scene), [], []))
        self.assertEqual(_text([base, a, b]), before, "what was given is changed")
        holds(self, done.scene)
        self.done = done
        return {e["id"]: e for e in done.scene["elements"]}


class TestMerge(MergeCase):
    def setUp(self):
        self.base = scene(rect("caixa"), text("fala", "Entra o ator", "caixa"), rect("outra", 300), arrow("seta", "caixa", "outra", [[0, 0], [200, 0]], 100, 25))

    def test_of_one_side_only(self):
        a = now(self.base, "caixa", strokeColor="#f00")
        a["elements"].append(rect("nova", 0, 500, index="aZ"))
        out = self.join(self.base, a, without(now(self.base, "outra", y=80), "seta"))
        self.assertEqual((out["caixa"]["strokeColor"], out["outra"]["y"], set(out)), ("#f00", 80, {"caixa", "fala", "outra", "nova"}))
        self.assertEqual(self.done.kept, [])

    def test_deleted_and_changed(self):
        out = self.join(self.base, without(self.base, "outra"), now(self.base, "outra", strokeColor="#0f0"))
        self.assertEqual((out["outra"]["strokeColor"], self.done.kept), ("#0f0", ["outra"]))

    def test_a_box_comes_back_with_its_text_and_its_card(self):
        base = scene(rect("a", groupIds=["g"]), text("t", "Cena", "a", groupIds=["g"]), rect("b", 0, 50, groupIds=["g"]), text("u", "Peça", "b", 5, 55, groupIds=["g"]), rect("c", 900))
        out = self.join(base, without(base, "a", "t", "b", "u"), now(base, "t", text="Cena 2", originalText="Cena 2"))
        self.assertEqual((set(out), self.done.kept), ({"a", "t", "b", "u", "c"}, ["a", "b", "t", "u"]))
        self.assertEqual(self.join(base, without(base, "b", "u"), now(base, "t", text="Cena 2", originalText="Cena 2")).keys(), {"a", "t", "c"}, "only part of the card was deleted")

    def test_moved_on_both(self):
        out = self.join(self.base, now(self.base, "outra", 3, x=500), now(self.base, "outra", 1, x=-500))
        self.assertEqual(out["outra"]["x"], 500)
        a, b = now(self.base, "outra", x=500, versionNonce=9), now(self.base, "outra", x=-500, versionNonce=8)
        self.assertEqual(self.join(self.base, a, b)["outra"]["x"], -500, "the lower nonce")

    def test_painted_here_and_moved_there(self):
        out = self.join(self.base, now(self.base, "outra", strokeColor="#f00"), now(self.base, "outra", 5, x=700))
        self.assertEqual((out["outra"]["strokeColor"], out["outra"]["x"]), ("#f00", 700))

    def test_words_are_not_lost_to_who_only_moved_the_box(self):
        a = now(now(self.base, "caixa", height=90), "fala", text="Entra o ator\ne sai", originalText="Entra o ator\ne sai", height=40)
        b = now(now(self.base, "caixa", 8, x=1000, y=1000), "fala", 8, x=1005, y=1005)
        out = self.join(self.base, a, b)
        self.assertEqual((out["fala"]["originalText"], out["fala"]["x"], out["fala"]["y"]), ("Entra o ator\ne sai", 1005, 1005))
        self.assertEqual((out["caixa"]["x"], out["caixa"]["height"], self.done.twice), (1000, 90, []))

    def test_a_box_grows_for_the_words_of_the_other_side(self):
        a = now(self.base, "fala", text="1\n2\n3", originalText="1\n2\n3", height=60)
        b = now(now(self.base, "caixa", width=300, height=70), "fala", x=6)
        out = self.join(self.base, a, b)
        self.assertEqual((out["caixa"]["width"], out["caixa"]["height"], out["fala"]["y"]), (300, 110, 5))

    def test_words_changed_on_both(self):
        a = now(self.base, "fala", 1, text="Sai o ator", originalText="Sai o ator")
        b = now(self.base, "fala", 2, text="Entra a atriz", originalText="Entra a atriz")
        out = self.join(self.base, a, b)
        self.assertEqual(out["fala"]["originalText"], "Entra a atriz")
        (beside,) = self.done.twice
        self.assertEqual((out[beside]["originalText"], out[beside]["containerId"], out[beside]["x"], out[beside]["y"]), ("Sai o ator", None, 124, 5))
        self.assertEqual([e["id"] for e in self.done.scene["elements"]], ["caixa", "fala", beside, "outra", "seta"])
        self.join(self.base, a, now(self.base, "fala", 2, text="Sai o ator", originalText="Sai o ator"))
        self.assertEqual(self.done.twice, [], "the same words")

    def test_letters_made_larger_while_the_words_changed(self):
        out = self.join(self.base, now(self.base, "fala", fontSize=32, width=240, height=40), now(self.base, "fala", text="Sai", originalText="Sai", width=30))
        self.assertEqual([out["fala"][k] for k in ("originalText", "fontSize", "width", "height")], ["Sai", 32, 60, 40])

    def test_a_card_does_not_come_apart(self):
        base = scene(rect("a", groupIds=["g"]), rect("b", 0, 50, groupIds=["g"]))
        a = now(now(base, "a", 1, x=200), "b", 6, x=200)
        b = now(now(base, "a", 4, x=-90), "b", 4, x=-90)
        out = self.join(base, a, b)
        self.assertEqual((out["a"]["x"], out["b"]["x"]), (200, 200))

    def test_the_arrow_follows(self):
        a = now(now(self.base, "caixa", y=-100), "seta", y=-75, points=[[0, 0], [200, 100]], height=100)
        b = now(now(self.base, "outra", y=100), "seta", 2, points=[[0, 0], [200, 100]], height=100)
        out = self.join(self.base, a, b)
        self.assertEqual([out["seta"][k] for k in ("x", "y", "points", "width", "height")], [100, -75, [[0, 0], [200, 200]], 200, 200])

    def test_the_arrow_lets_go(self):
        out = self.join(self.base, without(self.base, "outra"), now(self.base, "seta", strokeColor="#00f"))
        self.assertEqual((out["seta"]["endBinding"], out["seta"]["startBinding"]["elementId"]), (None, "caixa"))

    def test_a_text_put_in_a_box_that_the_other_deleted(self):
        a = copy.deepcopy(self.base)
        a["elements"].append(text("nota", "Aqui", "outra", 305, index="aZ"))
        self.assertIn("outra", self.join(self.base, a, without(self.base, "outra")))

    def test_both_wrote_in_the_same_empty_box(self):
        a, b = copy.deepcopy(self.base), copy.deepcopy(self.base)
        a["elements"].append(text("de-a", "Um", "outra", 305, index="aZ"))
        b["elements"].append(text("de-b", "Dois", "outra", 305, index="aZ"))
        out = self.join(self.base, a, b)
        self.assertEqual(sorted((out[i]["containerId"] or "", out[i]["x"]) for i in ("de-a", "de-b")), [("", 424), ("outra", 305)])

    def test_what_our_excalidraw_does_not_know(self):
        note = {**rect("papel", 50, 50), "type": "stickynote", "baseHeight": 70, "dobra": {"canto": [1, 2.5]}, "index": "aZ"}
        a = copy.deepcopy(self.base)
        a["elements"].append(note)
        self.assertEqual(self.join(self.base, a, now(self.base, "caixa", x=1))["papel"], note)
        b = now(now(a, "caixa", x=1), "papel", x=90)
        self.assertEqual(self.join(a, a, b)["papel"], b["elements"][-1])

    def test_only_opened_and_saved_by_another_excalidraw(self):
        b = copy.deepcopy(self.base)
        for e in b["elements"]:
            e.update(created=None, hasTextLink=False, updated=99)
        b["elements"][3].update({k: {"elementId": i, "mode": "orbit", "fixedPoint": [0.5, 0.5]} for k, i in (("startBinding", "caixa"), ("endBinding", "outra"))})
        out = self.join(self.base, without(self.base, "outra"), b)
        self.assertNotIn("outra", out, "nobody changed it there")
        a = now(now(self.base, "outra", x=400), "seta", points=[[0, 0], [300, 0]], width=300)
        self.assertEqual(self.join(self.base, a, now(b, "seta", 4, strokeColor="#f00"))["seta"]["points"], [[0, 0], [300, 0]])

    def test_without_a_base_all_stays(self):
        out = self.join(None, without(self.base, "outra", "seta"), without(now(self.base, "fala", text="Sai", originalText="Sai"), "seta"))
        self.assertEqual(set(out), {"caixa", "fala", "outra", *self.done.twice})
        self.assertEqual({out[i]["originalText"] for i in ("fala", *self.done.twice)}, {"Sai", "Entra o ator"})

    def test_what_is_over_what(self):
        a, b = copy.deepcopy(self.base), copy.deepcopy(self.base)
        a["elements"].insert(0, rect("fundo", index="aA0V"))
        a["elements"][0]["index"] = "a0"
        b["elements"].append(rect("topo", index="aZ"))
        b = now(b, "caixa", index="aY")
        b["elements"].insert(3, b["elements"].pop(0))
        self.join(self.base, a, b)
        self.assertEqual([e["id"] for e in self.done.scene["elements"]], ["fundo", "fala", "outra", "seta", "caixa", "topo"])

    def test_pictures_and_what_is_not_of_the_elements(self):
        base = scene(rect("foto", type="image", fileId="f1"), appState={"viewBackgroundColor": "#fff", "gridSize": 20}, files={"f1": {"dataURL": "1"}})
        a = {**without(base, "foto"), "files": {}}
        b = copy.deepcopy(base)
        b["elements"].append(rect("foto2", type="image", fileId="f2", index="aZ"))
        b.update(files={"f1": {"dataURL": "1"}, "f2": {"dataURL": "2"}}, appState={"viewBackgroundColor": "#eee", "gridSize": 20, "theme": "dark"}, plugin="x")
        self.join(base, a, b)
        self.assertEqual(self.done.scene["files"], {"f2": {"dataURL": "2"}})
        self.assertEqual((self.done.scene["appState"], self.done.scene["plugin"]), ({"viewBackgroundColor": "#eee", "gridSize": 20, "theme": "dark"}, "x"))

    def test_what_is_told(self):
        mine = now(self.base, "fala", text="Sai", originalText="Sai")
        theirs = without(now(now(self.base, "fala", 3, text="Volta", originalText="Volta"), "outra", x=9), "seta")
        theirs["elements"] += [rect("c1", 0, 900, index="aX", groupIds=["g"]), text("c2", "Peça", "c1", 5, 905, index="aY", groupIds=["g"]), rect("c3", 0, 950, index="aZ", groupIds=["g"])]
        told = board_merge.brought(mine, merge(self.base, mine, theirs))
        self.assertEqual(told, {"came": 1, "changed": 2, "gone": 1, "twice": 1, "kept": 0})

    def test_numbers_as_in_javascript(self):
        for n, said in ((1.0, "1"), (-0.0, "0"), (0.1, "0.1"), (1e-6, "0.000001"), (1.5e-7, "1.5e-7"), (1e21, "1e+21"), (1.25e16, "12500000000000000"), (-12.5, "-12.5"), (123456789.125, "123456789.125"), (1e-5, "0.00001"), (7, "7"), (2.5e25, "2.5e+25"), (100.5, "100.5")):
            self.assertEqual(_number(n), said)


# --------------------------------------------------------------------------- whatever may happen


class Hand:
    """Somebody who draws: what is done to a piece is done to all that Excalidraw takes with it."""

    def __init__(self, dice, base, name):
        self.dice, self.name, self.made = dice, name, 0
        self.scene = copy.deepcopy(base)
        self.said, self.drew = {}, set()

    @property
    def all(self):
        return self.scene["elements"]

    def get(self, i):
        return next((e for e in self.all if e["id"] == i), None)

    def touch(self, e, **changes):
        e.update(changes)
        e["version"] += self.dice.choice((1, 1, 2, 5))
        e["versionNonce"] = self.dice.randrange(1, 2**31)

    def new(self, e, at=None):
        self.made += 1
        e.update(id=f"{self.name}{self.made}", index=None, versionNonce=self.dice.randrange(1, 2**31), version=self.dice.randrange(1, 9))
        self.all.insert(len(self.all) if at is None else at, e)
        self.drew.add(e["id"])
        return e

    def number(self):
        """The order of the pile, written again as Excalidraw does, and only for those out of place."""
        last = ""
        for n, e in enumerate(self.all):
            after = next((o["index"] for o in self.all[n + 1:] if o["index"] and o["index"] > last), None)
            if not e["index"] or e["index"] <= last or (after and e["index"] > after):
                tail = self.dice.choice("GVk")
                e["index"] = f"{last or 'a0'}{tail}" if after is None or f"{last or 'a0'}{tail}" < after else f"{last or 'a0'}0{tail}"
            last = max(last, e["index"])

    def place(self, box):
        for e in self.all:
            if e.get("containerId") == box["id"]:
                if "points" in box:
                    self.touch(e, x=box["x"] + box["width"] / 2, y=box["y"])
                else:
                    self.touch(e, x=box["x"] + 5, y=box["y"] + 5)

    def ends(self):
        for e in self.all:
            if e["type"] != "arrow":
                continue
            s, t = (self.get((e[k] or {}).get("elementId")) for k in ("startBinding", "endBinding"))
            x, y = (s["x"] + s["width"], s["y"] + 7) if s else (e["x"], e["y"])
            last = [t["x"] - x, t["y"] + 9 - y] if t else [e["x"] + e["points"][-1][0] - x, e["y"] + e["points"][-1][1] - y]
            if (x, y, last) != (e["x"], e["y"], e["points"][-1]):
                self.touch(e, x=x, y=y, points=[[0, 0], last], width=abs(last[0]), height=abs(last[1]))
                self.place(e)

    def boxes(self):
        return [e for e in self.all if e["type"] in ("rectangle", "ellipse", "stickynote")]

    def bind(self):
        for e in self.all:
            ties = [{"id": o["id"], "type": o["type"]} for o in self.all if o.get("containerId") == e["id"] or e["id"] in [(o.get(k) or {}).get("elementId") for k in ("startBinding", "endBinding")]]
            if {t["id"] for t in ties} != {t["id"] for t in e["boundElements"] or []}:
                self.touch(e, boundElements=ties)

    def write(self, e):
        words = f"{self.name} {self.dice.randrange(10**6)}" if self.dice.random() < 0.9 else "igual"
        lines = self.dice.choice((1, 2, 3))
        self.touch(e, originalText=words, text=words.replace(" ", "\n") if lines > 1 else words, width=len(words) * 7.3, height=lines * e["fontSize"] * 1.25)
        self.said[e["id"]] = words
        box = self.get(e["containerId"])
        if box and "points" not in box and box["height"] < e["height"] + 10:
            self.touch(box, height=e["height"] + 10)

    def act(self):
        dice, there = self.dice, self.all
        what = dice.choice(("card", "box", "text", "arrow", "move", "move", "move", "paint", "write", "write", "write", "size", "delete", "delete", "group", "order", "larger", "label", "odd", "undo"))
        x, y = dice.randrange(-900, 900), dice.randrange(-900, 900) + 0.25
        if what in ("card", "box"):
            groups = [f"g{self.name}{self.made}"] if what == "card" else []
            for n in range(3 if what == "card" else 1):
                box = self.new(rect("", x, y + 50 * n, groupIds=groups, type=dice.choice(("rectangle", "rectangle", "ellipse"))))
                self.write(self.new(text("", "", box["id"], x + 5, y + 50 * n + 5, groupIds=groups)))
        elif what == "text":
            self.write(self.new(text("", "", None, x, y)))
        elif what == "odd":
            self.new({**rect("", x, y), "type": "stickynote", "baseHeight": 40})
        elif what == "arrow" and len(self.boxes()) > 1:
            s, t = dice.sample(self.boxes(), 2)
            self.new(arrow("", s["id"], dice.choice((t["id"], None)), [[0, 0], [x, y]], s["x"], s["y"]))
        elif there:
            e = dice.choice(there)
            box = self.get(e.get("containerId"))
            if what == "move":
                with_it = [o for o in there if set(o["groupIds"]) & set(e["groupIds"])] or [box or e]
                for o in with_it:
                    if not o.get("containerId") and o["type"] != "arrow":
                        self.touch(o, x=o["x"] + x, y=o["y"] + y)
                        self.place(o)
            elif what == "paint":
                self.touch(e, strokeColor=f"#{dice.randrange(4096):03x}")
            elif what == "write" and e["type"] == "text":
                self.write(e)
            elif what == "larger" and e["type"] == "text":
                self.touch(e, fontSize=e["fontSize"] * 2, width=e["width"] * 2, height=e["height"] * 2)
            elif what == "label" and e["type"] == "arrow" and not any(o.get("containerId") == e["id"] for o in there):
                self.write(self.new(text("", "", e["id"])))
                self.place(e)
            elif what == "size" and e in self.boxes():
                self.touch(e, width=dice.randrange(80, 400), height=dice.randrange(80, 400))
                self.place(e)
            elif what == "delete":
                gone = {o["id"] for o in there if set(o["groupIds"]) & set(e["groupIds"])} or {e["id"]}
                gone |= {o["id"] for o in there if o.get("containerId") in gone}
                there[:] = [o for o in there if o["id"] not in gone]
                self.drew -= gone
                self.said = {i: w for i, w in self.said.items() if i not in gone}
                for o in there:
                    for k in ("startBinding", "endBinding"):
                        if (o.get(k) or {}).get("elementId") in gone:
                            self.touch(o, **{k: None})
            elif what == "group":
                groups = [f"g{self.name}{dice.randrange(10**6)}"] if dice.random() < 0.6 else []
                for o in dice.sample(there, min(3, len(there))):
                    for one in [o, *(t for t in there if t.get("containerId") == o["id"]), *(b for b in there if b["id"] == o.get("containerId"))]:
                        self.touch(one, groupIds=groups)
            elif what == "order":
                there.remove(e)
                there.insert(dice.randrange(len(there) + 1), e)
                self.touch(e, index=None)
            elif what == "undo":
                self.touch(e)
        self.ends()
        self.bind()
        self.number()

    def restate(self):
        """Opened and saved by another Excalidraw, which writes the same in another way."""
        for e in self.all:
            e.update(created=None, updated=self.dice.randrange(10**6))
            for k in ("startBinding", "endBinding"):
                if e.get(k):
                    e[k] = {"elementId": e[k]["elementId"], "mode": "orbit", "fixedPoint": [0.5, 0.5001]}


class TestWhateverHappens(MergeCase):
    maxDiff = 2000

    def nothing_lost(self, base, one, two, out):
        """What somebody drew or wrote is there: by its id and, of the words, wherever they are."""
        words = {e.get("originalText") for e in out.values()}
        was = board_merge.elements(base)
        for hand, other in ((one, two), (two, one)):
            self.assertLessEqual(hand.drew, out.keys())
            for i, said in hand.said.items():
                if i not in was or said != was[i]["originalText"]:
                    self.assertIn(said, words)
            for i in was:
                if hand.get(i) and i not in out:
                    self.assertFalse(board_merge.changed(was[i], hand.get(i)), "changed by one and deleted by the other")
                    self.assertIsNone(other.get(i))
        for i, e in out.items():
            sides = [s for s in (one.get(i), two.get(i)) if s]
            if len(sides) == 1 and i in was and not board_merge.changed(was[i], sides[0]):
                self.assertIn(i, self.done.kept, "it came back without being said")

    def test_drawn_by_two_hands(self):
        for seed in range(PAIRS):
            dice = random.Random(seed)
            start = Hand(dice, scene(), "z")
            for _ in range(dice.randrange(1, 9)):
                start.act()
            one, two = Hand(dice, start.scene, "a"), Hand(dice, start.scene, "b")
            for hand in (one, two):
                for _ in range(dice.randrange(0, 7)):
                    hand.act()
                if dice.random() < 0.3:
                    hand.restate()
            base = None if dice.random() < 0.05 else start.scene
            with self.subTest(seed=seed):
                self.nothing_lost(base, one, two, self.join(base, one.scene, two.scene))

    def test_any_values(self):
        """Values that no program would write together, with versions that often tie."""
        for seed in range(PAIRS):
            dice = random.Random(seed)

            def any_of(i):
                kind = dice.choice(("rectangle", "text", "arrow", "stickynote", "diamond"))
                ref = lambda: dice.choice((None, *"abcdef"))  # noqa: E731
                e = text(i, dice.choice(("um", "dois", "três")), ref()) if kind == "text" else arrow(i, ref(), ref(), [[0, 0], [dice.randrange(9), 5]]) if kind == "arrow" else {**rect(i), "type": kind}
                e.update(x=dice.randrange(3), y=dice.random(), version=dice.randrange(1, 4), versionNonce=dice.randrange(3), groupIds=dice.sample(["g", "h"], dice.randrange(2)),
                         frameId=ref(), width=dice.choice((50, 80)), height=dice.choice((20, 80)))
                return e

            def any_scene():
                there = [any_of(i) for i in dice.sample("abcdef", dice.randrange(7))]
                for e, n in zip(there, sorted(dice.sample(range(10, 40), len(there)))):
                    e["index"] = f"a{n}"
                return {"type": "excalidraw", "elements": there, "appState": {"grid": dice.randrange(3)}, "files": {}}

            with self.subTest(seed=seed):
                self.join(dice.choice((None, any_scene())), any_scene(), any_scene())

    def test_a_pile_out_of_order(self):
        """Without good indexes the order may not be kept by joining again, but no element is lost and the two sides still agree."""
        for seed in range(PAIRS // 10):
            dice = random.Random(seed)
            sides = [scene(*(rect(i, dice.randrange(9), version=dice.randrange(1, 4)) for i in dice.sample("abcdefgh", 5))) for _ in range(3)]
            for side in sides:
                for e in side["elements"]:
                    e["index"] = dice.choice((None, "a1", "a2", "a3"))
            with self.subTest(seed=seed):
                done = merge(*sides)
                self.assertEqual(_text(merge(sides[0], sides[2], sides[1]).scene), _text(done.scene))
                self.assertEqual({e["id"] for e in merge(None, *sides[1:]).scene["elements"]}, {e["id"] for s in sides[1:] for e in s["elements"]})

    def test_a_large_one(self):
        dice = random.Random(1)
        start = Hand(dice, scene(), "z")
        for n in range(300):
            box = start.new(rect("", n * 10, n))
            start.write(start.new(text("", "", box["id"], n * 10 + 5, n + 5)))
        start.bind()
        start.number()
        one, two = Hand(dice, start.scene, "a"), Hand(dice, start.scene, "b")
        for hand in (one, two):
            for _ in range(30):
                hand.act()
        self.nothing_lost(start.scene, one, two, self.join(start.scene, json.loads(json.dumps(one.scene)), two.scene))


if __name__ == "__main__":
    unittest.main()
