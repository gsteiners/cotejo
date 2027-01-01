"""Correcting a word of a scanned PDF from the Reader: from a place in the text that the work has to the words of the copy, and what waits for the next exchange."""

import json
import unittest

from app import db
from app.services.ocr import doubts
from app.services.pages import load_pages
from tests.test_exchange import ExchangeCase


class CorrectInReaderTest(ExchangeCase):
    def page(self, num=1):
        with db.db_session() as conn:
            return load_pages(conn, self.doc, num, num)[0]

    def select(self, first: int, last: int = None, num=1, status=200) -> dict:
        """What comes of the words from `first` to `last` of the text that the Reader shows."""
        words = self.page(num).words
        return self.call("GET", f"/api/works/{self.id}/ocr/words?page={num}&start={words[first].start}&end={words[first if last is None else last].end}", status=status)

    def say(self, chosen: dict, text: str, num=1) -> dict:
        return self.call("POST", f"/api/works/{self.id}/ocr/fixes", {"page": num, "boxes": [w["box"] for w in chosen["words"]], "text": text})

    def waiting(self) -> list:
        return [(f["page_num"], f["was"], f["text"]) for f in self.now_waiting()["waiting"]]

    def now_waiting(self) -> dict:
        return self.call("GET", f"/api/works/{self.id}/ocr/fixes")

    def test_each_word_of_the_text_of_before_finds_its_own(self):
        copy = [w["text"] for w in self.call("GET", f"/api/works/{self.id}/ocr/pages/1")["words"]]
        each = [[w["text"] for w in self.select(n)["words"]] for n in range(len(self.page().words))]  # the letters are others, and the boxes were measured in another way
        self.assertEqual([t for some in each for t in some], copy, "each one once, and in its order")
        self.assertEqual({len(some) for some in each}, {1, 2}, "there two words may be one, as when the number of a note between them was lost")
        self.assertEqual([w["text"] for w in self.select(2, 5)["words"]], copy[2:6])

    def test_corrected_read_and_found(self):
        self.assertEqual(self.now_waiting(), {"offered": True, "in_place": False, "waiting": []})
        before = self.page().text
        self.say(self.select(3), "ribalta")
        self.assertEqual(self.select(3)["words"][0]["text"], "ribalta")
        self.assertEqual(self.page().text, before, "the text of the screen waits")
        self.assertEqual([t for *_, t in self.waiting()], ["ribalta"])
        self.exchange()
        self.assertEqual(self.now_waiting(), {"offered": True, "in_place": True, "waiting": []})
        self.assertEqual(self.page().text.split()[3], "ribalta")
        # Now the text of the work is that of the copy, and the next ones wait again, and no other.
        with db.db_session() as conn:
            conn.execute("UPDATE ocr_fixes SET at = '2000-01-01 00:00:00'")
        self.assertEqual(self.select(3)["words"][0]["text"], "ribalta")
        for n in range(5, 15):
            self.say(self.select(n), f"coxia{n}")
        right = self.select(20)
        self.say(right, right["words"][0]["text"])  # that it is right changes nothing there
        self.assertEqual([t for *_, t in self.waiting()], [f"coxia{n}" for n in range(5, 15)])
        self.exchange()
        self.assertEqual((self.waiting(), self.page().text.split()[5:15]), ([], [f"coxia{n}" for n in range(5, 15)]))
        self.exchange(back=True)
        self.assertEqual(len(self.waiting()), 11, "the original has none of them")

    def test_taking_one_back(self):
        fix = self.say(self.select(3), "ribalta")["fix"]
        self.assertEqual(self.select(3)["words"][0]["fix"], fix)
        self.call("DELETE", f"/api/works/{self.id}/ocr/fixes/{fix}")
        self.assertEqual((self.waiting(), self.select(3)["words"][0]["fix"]), ([], None))

    def test_what_cannot_be(self):
        with db.db_session() as conn:
            conn.execute("UPDATE ocr_jobs SET asked_json = '[2]', done_json = '[2]'")
        self.assertEqual(self.select(3), {"redone": False, "words": []})
        self.assertTrue(self.select(3, num=2)["redone"])
        self.assertEqual(self.call("GET", f"/api/works/{self.id}/ocr/words?page=2&start=900000&end=900001")["words"], [])
        self.call("GET", f"/api/works/{self.id}/ocr/words?page=99&start=0&end=1", status=400)
        many, doubts.MANY = doubts.MANY, 2
        self.addCleanup(setattr, doubts, "MANY", many)
        self.assertIn("longo demais", self.select(1, 5, num=2, status=400)["detail"])

    def test_without_a_copy(self):
        self.call("DELETE", f"/api/works/{self.id}/ocr")
        digest = self.document()["sha256"]
        for scanned, offered in ((None, False), (1, True), (0, False)):
            with db.db_session() as conn:
                conn.execute("DELETE FROM text_quality")
                if scanned is not None:
                    db.insert_row(conn, "text_quality", {"sha256": digest, "version": 1, "scanned": scanned, "score": 0.9, "pages_json": json.dumps([[1, 0.9, False, 50, 50]])})
            self.assertEqual(self.now_waiting(), {"offered": offered, "in_place": False, "waiting": []})
        self.select(3, status=400)


if __name__ == "__main__":
    unittest.main()
