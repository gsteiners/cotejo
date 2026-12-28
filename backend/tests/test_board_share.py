"""What is said of a board between the computer and the devices: whatever each one draws and hears, and in whatever order, all end the same."""

import copy
import itertools
import json
import os
import random
import unittest

from app.services import board_share as share
from app.services.board_merge import _text
from tests.test_board_merge import Hand, any_scene, now, rect, scene, text, without

STORIES = int(os.environ.get("BOARD_PAIRS", 3000)) // 30


class Device:
    """Somebody with a copy. Koofr is `cloud`: what each one wrote, by who did."""

    def __init__(self, who, cloud, dice=None):
        self.who, self.cloud, self.dice = who, cloud, dice
        self.head, self.known, self.clocks, self.made = None, [], {}, 0

    def keep(self, drawing, name="Peça", gone=False):
        now = share.drawn(self.head, self.who, "2026-01-01T00:00:00Z", name, share.lean(drawing)[0], gone)
        if not self.head or not share.same(self.head, now):
            self.head = now
            self.known = share.pruned(self.head, [now, *self.known], self.clocks.values())

    def draw(self, times):
        hand = Hand(self.dice, self.head["scene"], f"{self.who}{self.made}-")
        self.made += 1
        for _ in range(times):
            hand.act()
        self.keep(hand.scene)
        return hand

    def receive(self):
        heads, known = [], list(self.known)
        for who, data in self.cloud.items():
            versions = share.unpacked(share.from_file(data))
            self.clocks[who] = versions[0]["clock"]
            heads.append(versions[0])
            known += versions
        if heads or self.head:
            self.head = share.heard(self.head, known, heads)
            self.known = share.pruned(self.head, known, self.clocks.values())

    def send(self):
        """True if there was something to say."""
        if not self.head or any(share.said(share.unpacked(share.from_file(d))[0]) == share.said(self.head) for d in self.cloud.values()):
            return False
        self.cloud[self.who] = share.to_file(share.packed("k" * 32, self.who, self.known))
        return True

    def sync(self):
        self.receive()
        return self.send()


class ShareCase(unittest.TestCase):
    def devices(self, first, *names):
        cloud = {}
        out = [Device(n, cloud) for n in names]
        out[0].keep(first)
        for d in out:
            d.sync()
        return out

    def all_the_same(self, devices):
        self.assertEqual(len({_text(d.head) for d in devices}), 1)
        self.assertFalse(any(d.sync() for d in devices), "there is always something more to say")

    def ids(self, device):
        return sorted(e["id"] for e in device.head["scene"]["elements"])


class TestShare(ShareCase):
    def setUp(self):
        self.base = scene(rect("caixa"), text("fala", "Entra o ator", "caixa"), rect("outra", 300))

    def test_what_was_deleted_in_one_is_deleted_in_all(self):
        pc, a, b = everyone = self.devices(self.base, "pc", "a", "b")
        a.keep(without(self.base, "outra"))
        b.keep(now(self.base, "caixa", x=9))
        for d in (a, b, pc, a, b):
            d.sync()
        self.assertEqual(self.ids(pc), ["caixa", "fala"])
        self.assertEqual(pc.head["clock"], {"pc": 1, "a": 1, "b": 1})
        self.all_the_same(everyone)

    def test_the_words_of_both(self):
        pc, a = everyone = self.devices(self.base, "pc", "a")
        pc.keep(now(self.base, "fala", 1, text="Sai", originalText="Sai"))
        a.keep(now(self.base, "fala", 2, text="Volta", originalText="Volta"))
        for d in (a, pc, a):
            d.sync()
        self.assertEqual({e["originalText"] for e in pc.head["scene"]["elements"] if e["type"] == "text"}, {"Sai", "Volta"})
        self.all_the_same(everyone)

    def test_a_board_that_is_gone(self):
        pc, a, b = everyone = self.devices(self.base, "pc", "a", "b")
        pc.keep(self.base, gone=True)
        for d in (pc, a, b):
            d.sync()
        self.assertTrue(a.head["gone"] and b.head["gone"])
        self.all_the_same(everyone)
        # One of them did not know of it, and went on drawing.
        pc, a, b = everyone = self.devices(self.base, "pc", "a", "b")
        pc.keep(self.base, gone=True)
        a.keep(now(self.base, "caixa", x=9))
        for d in (pc, a, b, pc, a, b):
            d.sync()
        self.assertFalse(pc.head["gone"])
        self.all_the_same(everyone)
        pc.keep(pc.head["scene"], gone=True)  # and that is what the user wants
        for d in (pc, a, b):
            d.sync()
        self.assertTrue(b.head["gone"])

    def test_two_names(self):
        pc, a = everyone = self.devices(self.base, "pc", "a")
        pc.keep(self.base, "Outra")
        a.keep(now(self.base, "caixa", x=9))
        for d in (pc, a, pc):
            d.sync()
        self.assertEqual((pc.head["name"], pc.head["scene"]["elements"][0]["x"]), ("Outra", 9))
        self.all_the_same(everyone)

    def test_only_written_in_another_way(self):
        [pc] = self.devices(self.base, "pc")
        other = copy.deepcopy(self.base)
        for e in other["elements"]:
            e.update(updated=5, seed=9, created=None)
        pc.keep({**other, "appState": {**other["appState"], "scrollX": 5, "theme": "dark"}, "source": "obsidian"})
        self.assertEqual(pc.head["clock"], {"pc": 1})
        pc.keep({**other, "appState": {"viewBackgroundColor": "#eee"}})
        self.assertEqual(pc.head["clock"], {"pc": 2})

    def test_a_count_that_somebody_heard_is_never_used_again(self):
        self.assertEqual(share.drawn({"clock": {"a": 2, "b": 1}}, "a", "", "", {}, least=7)["clock"], {"a": 8, "b": 1})

    def test_pictures_are_named_and_not_carried(self):
        photo = {"mimeType": "image/jpeg", "id": "f1", "dataURL": "data:image/jpeg;base64,AAAA", "created": 5}
        full = scene(rect("foto", type="image", fileId="f1"), rect("longe", type="image", fileId="f2"), rect("nada", type="image", fileId="f3"), files={"f1": photo, "f9": photo})
        told, pictures = share.lean(full, {"files": {"f1": "old", "f2": "imagem-2"}})
        [name] = pictures
        self.assertRegex(name, share.PICTURE_RE)
        self.assertEqual((told["files"], pictures[name]), ({"f1": name, "f2": "imagem-2"}, {"mimeType": photo["mimeType"], "dataURL": photo["dataURL"]}))

    def test_a_file(self):
        [pc] = self.devices(self.base, "pc")
        first = pc.head
        pc.keep(now(self.base, "caixa", x=9, link="meio \ud83c"))
        data = share.packed("k" * 32, "pc", [pc.head, first])
        self.assertEqual(len(data["elements"]), 4, "each element once")
        self.assertEqual(share.unpacked(share.from_file(share.to_file(data))), [pc.head, first])
        for wrong in ({**data, "format": 2}, {**data, "versions": []}, {**data, "elements": []}, {**data, "elements": [1] * 4}, {}, [], None, {**data, "versions": [{**data["versions"][0], "clock": {"pc": "9"}}]}):
            with self.assertRaises(ValueError):
                share.unpacked(wrong)
        with self.assertRaises(ValueError):
            share.from_file(share.to_file(data)[:50])


class TestWhateverIsHeard(ShareCase):
    def begin(self, dice, *names):
        hand = Hand(dice, scene(), "z")
        for _ in range(dice.randrange(1, 8)):
            hand.act()
        devices = self.devices(hand.scene, *names)
        for d in devices:
            d.dice = dice
        return devices, hand

    def test_long_stories(self):
        for seed in range(STORIES):
            dice = random.Random(seed)
            devices, _ = self.begin(dice, *("pc", "a", "b", "c")[: dice.randrange(2, 5)])
            for _ in range(dice.randrange(4, 14)):
                d = dice.choice(devices)
                dice.choice((lambda: d.draw(dice.randrange(1, 4)), lambda: d.draw(1), d.receive, d.send, d.sync))()
            with self.subTest(seed=seed):
                self.assertLessEqual(max(len(d.known) for d in devices), 2 * len(devices), "what is kept does not grow")
                for _ in range(3):
                    dice.shuffle(devices)
                    for d in devices:
                        d.sync()
                self.all_the_same(devices)

    def test_three_that_changed_the_same_in_every_order(self):
        for seed in range(STORIES // 4):
            for order in itertools.permutations(range(3)):
                dice = random.Random(seed)
                devices, start = self.begin(dice, "pc", "a", "b")
                was = {e["id"]: e.get("originalText") for e in start.scene["elements"]}
                hands = [d.draw(3) for d in devices]
                for _ in range(2):
                    for n in order:
                        devices[n].sync()
                with self.subTest(seed=seed, order=order):
                    self.all_the_same(devices)
                    there = {e["id"]: e.get("originalText") for e in devices[0].head["scene"]["elements"]}
                    for hand in hands:
                        self.assertLessEqual(hand.drew, there.keys())
                        self.assertLessEqual({w for i, w in hand.said.items() if was.get(i) != w}, set(there.values()))


# --------------------------------------------------------------------------- for the reader


def drawn_pairs(count):
    """Drawn versions and what comes of them, for `tests/boards.test.ts` of the reader to do the same."""
    from app.services import board_merge

    for seed in range(count):
        dice = random.Random(seed)
        start = Hand(dice, scene(), "z")
        for _ in range(dice.randrange(1, 9)):
            start.act()
        hands = [Hand(dice, start.scene, name) for name in "abc"]
        for hand in hands:
            for _ in range(dice.randrange(0, 7)):
                hand.act()
            if dice.random() < 0.3:
                hand.restate()
        base = None if dice.random() < 0.05 else start.scene
        a, b, c = (h.scene for h in hands)
        if seed % 3 == 0:
            start.scene, a, b, c = (any_scene(dice) for _ in range(4))
            base = dice.choice((None, start.scene))
        done = board_merge.merge(base, a, b)
        one = share.drawn(None, "pc", "1", "Peça", share.lean(start.scene)[0])
        two, three, four = (share.drawn(one, who, str(n), f"Peça {n % 2}", share.lean(s)[0]) for n, (who, s) in enumerate(zip("abc", (a, b, c))))
        known = [one, two, three, four]
        head = share.heard(two, known, [three, four])
        yield {
            "base": base, "a": a, "b": b, "merged": _text(done.scene), "twice": done.twice, "kept": done.kept,
            "known": share.packed("k" * 32, "pc", known), "head": _text(head), "said": share.said(head),
            "pruned": [share.said(v) for v in share.pruned(head, known, [one["clock"], three["clock"]])],
            "same": share.same(one, two), "packed": _text(share.packed("k" * 32, "pc", [head, one])),
        }


def write_pairs(file, count):
    with open(file, "w", encoding="utf-8") as f:
        json.dump(list(drawn_pairs(count)), f)


if __name__ == "__main__":
    unittest.main()
