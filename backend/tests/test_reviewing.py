"""Going over the highlights made before the readings of now."""

import json
import tempfile
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from app import db
from app.services import highlights, reviewing, tablet
from tests.test_highlights import HighlightCase

DAY = "2026-12-01"  # those of the fake Zotero are of November


class ReviewCase(HighlightCase):
    def setUp(self):
        super().setUp()
        self.livro = self.z.item("PLAY0001", title="Peças", date="1999")
        self.file = self.z.attach(self.livro, "FILE0030", "attachments:pecas.pdf", b"%PDF-1.4")
        for n in range(1, 6):
            self.z.highlight(self.file, f"OLDMARK{n}", f"cena {n}", n)
        self.bring(items=["PLAY0001"])
        self.id = self.work("PLAY0001")["id"]

    def since(self, day=DAY, status=200):
        return self.call("PUT", "/api/old-highlights", {"since": day}, status=status)

    def marks(self):
        return {h["zotero_key"]: h for h in self.call("GET", f"/api/works/{self.id}/highlights")["items"]}

    def standing(self):
        return {k: h["review"] for k, h in self.marks().items()}

    def left(self):
        return self.call("GET", "/api/old-highlights")["works"].get(str(self.id))

    def ids(self, *numbers):
        marks = self.marks()
        return [marks[f"OLDMARK{n}"]["id"] for n in numbers]

    def undo(self):
        return self.call("POST", f"/api/highlight-edits/{self.call('GET', f'/api/works/{self.id}/highlights')['undoable']['id']}/undo")


class TestOldAndNew(ReviewCase):
    def test_nothing_is_told_apart_until_the_day_is_chosen(self):
        self.assertEqual(set(self.standing().values()), {""})
        self.assertEqual(self.call("GET", "/api/old-highlights"), {"since": "", "works": {}, "looking": 0})
        self.assertEqual(self.since()["works"][str(self.id)], {"todo": 5, "inside": 0})
        self.assertEqual(set(self.standing().values()), {"todo"})
        self.assertEqual(self.since(None)["works"], {})
        self.since((date.today() + timedelta(days=1)).isoformat(), status=400)

    def test_the_day_parts_the_old_from_the_new(self):
        self.z.write("UPDATE items SET dateAdded = '2026-12-05 10:00:00' WHERE key = 'OLDMARK5'")
        self.since()
        self.assertEqual(self.standing()["OLDMARK5"], "todo", "Zotero never makes an earlier day later")
        with db.db_session() as conn:
            conn.execute("DELETE FROM highlight_reviews")
        self.assertEqual(self.since()["works"][str(self.id)]["todo"], 4, "the days are read again in Zotero")
        self.assertEqual(self.standing()["OLDMARK5"], "new")

    def test_one_made_here_is_new(self):
        self.since()
        h = self.mark("FILE0020", "como mostrou Prado", essential=True)
        self.assertEqual((h["review"], h["tags"]), ("new", ["essencial"]))
        self.open()
        self.z.write("UPDATE items SET dateAdded = '2099-01-01 10:00:00' WHERE key = ?", h["zotero_key"])  # it was sent long after
        self.sync()
        with db.db_session() as conn:
            self.assertEqual(highlights.of_work(conn, self.work("EDIT0001")["id"], [h["zotero_key"]])[0]["review"], "new")
            self.assertLess(conn.execute("SELECT added_at FROM highlight_reviews WHERE zotero_key = ?", (h["zotero_key"],)).fetchone()[0], "2099", "the day is that of here")

    def test_a_code_a_comment_the_essential_ones_and_those_to_keep_were_gone_over(self):
        self.since()
        a, b, c, d = self.ids(1, 2, 3, 4)
        self.call("POST", "/api/highlight-codes", {"ids": [a], "add": ["cena"]})
        self.call("PATCH", f"/api/highlights/{b}", {"comment": "sim"})
        self.call("POST", "/api/highlights/essential", {"ids": [c], "on": True})
        self.assertEqual(self.call("POST", "/api/highlights/review", {"ids": [d], "kept": True})["changed"][0]["review"], "done")
        self.assertEqual(self.left(), {"todo": 1, "inside": 0})
        waiting = self.queue()["waiting"]
        self.assertEqual(waiting, 3, "keeping one as it is tells nothing to Zotero")
        before = self.standing()
        self.open()
        self.assertEqual(self.sync()["updated"], [])
        self.assertEqual(self.standing(), before)
        self.assertIn("essencial", self.api.tags(self.api.item("OLDMARK3")))
        self.call("DELETE", f"/api/works/{self.id}")
        self.bring(items=["PLAY0001"])
        self.id = self.work("PLAY0001")["id"]
        self.assertEqual(self.standing(), before, "it is another day, and the work was brought again")

    def test_every_way_out_is_undone(self):
        self.since()
        one = self.ids(1)
        for url, body in (("essential", {"ids": one, "on": True}), ("review", {"ids": one, "kept": True}), ("delete", {"ids": self.ids(1, 2, 3)})):
            self.call("POST", f"/api/highlights/{url}", body)
            self.assertNotEqual(self.left()["todo"], 5, url)
            self.undo()
            self.assertEqual(self.left()["todo"], 5, url)
        self.assertEqual(self.queue()["waiting"], 0)

    def test_the_mark_of_an_essential_one_goes_and_comes_whatever_its_capitals(self):
        self.z.highlight(self.file, "TAGGED01", "cena final", 9, tags=["Essencial", "outra"])
        self.sync()
        h = self.marks()["TAGGED01"]
        same = self.call("POST", "/api/highlights/essential", {"ids": [h["id"]], "on": True})
        self.assertIsNone(same["undoable"], "it already was")
        self.assertEqual(self.call("POST", "/api/highlights/essential", {"ids": [h["id"]], "on": False})["changed"][0]["tags"], ["outra"])

    def test_many_deleted_go_to_the_trash_of_zotero(self):
        self.open()
        r = self.call("POST", "/api/highlights/delete", {"ids": self.ids(1, 2, 3)})
        self.assertEqual((r["changed"], len(r["keys"]), r["undoable"]["action"]), ([], 3, "delete"))
        self.settle()
        self.assertTrue(all(self.api.row(f"OLDMARK{n}")["deleted"] for n in (1, 2, 3)))
        self.assertFalse(self.api.row("OLDMARK4")["deleted"])
        self.assertEqual(len(self.undo()["changed"]), 3)
        self.settle()
        self.assertFalse(self.api.row("OLDMARK1")["deleted"])

    def test_many_must_be_of_one_work(self):
        self.call("POST", "/api/highlights/delete", {"ids": [*self.ids(1), self.shown("NOTE0001")["id"]]}, status=400)
        self.assertEqual(len(self.marks()), 5)

    def test_one_to_keep_does_not_stop_the_work_from_being_closed(self):
        self.since()
        self.call("POST", "/api/highlights/review", {"ids": self.ids(1, 2), "kept": True})
        self.assertEqual(self.call("GET", f"/api/works/{self.id}/checking")["closing"]["uncoded"], self.ids(3, 4, 5))


class TestInsideThePdf(ReviewCase):
    def setUp(self):
        super().setUp()
        for n in (1, 2):
            self.z.highlight(self.file, f"INSIDE0{n}", f"fala {n}", n, embedded=1, position={"pageIndex": n, "rects": [[n, 2, 3, 4]]})
        self.sync()

    def import_there(self, key, new, **changes):
        """What Zotero does when asked to import the annotations of a file."""
        item = self.api.item(key)
        page, text, position = self.z.conn.execute("SELECT sortIndex, text, position FROM itemAnnotations WHERE itemID = ?", (item,)).fetchone()
        for table in ("itemAnnotations", "items"):
            self.z.write(f"DELETE FROM {table} WHERE itemID = ?", item)
        now = self.z.highlight(self.file, new, changes.get("text", text), int(page), position=changes.get("position") or json.loads(position))
        self.z.write("UPDATE items SET dateAdded = '2026-12-30 10:00:00' WHERE itemID = ?", now)

    def test_they_are_apart_and_old_once_zotero_imports_them(self):
        self.since()
        self.assertEqual(self.left(), {"todo": 5, "inside": 2})
        self.call("POST", "/api/highlights/review", {"ids": [self.marks()["INSIDE01"]["id"]], "kept": True}, status=400)
        self.import_there("INSIDE01", "IMPORT01")
        self.import_there("INSIDE02", "IMPORT02", position={"pageIndex": 2, "rects": [[2.01, 2, 3, 4]]})
        new = self.z.highlight(self.file, "READNOW1", "outra fala", 1, position={"pageIndex": 1, "rects": [[50, 60, 70, 80]]})
        self.z.write("UPDATE items SET dateAdded = '2026-12-30 11:00:00' WHERE itemID = ?", new)
        self.sync()
        standing = self.standing()
        self.assertEqual([standing[k] for k in ("IMPORT01", "IMPORT02", "READNOW1")], ["todo", "todo", "new"])
        self.assertEqual(self.left(), {"todo": 7, "inside": 0})

    def test_it_is_noticed_also_before_the_day_is_chosen(self):
        self.import_there("INSIDE01", "IMPORT01")
        self.sync()
        self.since()
        self.assertEqual(self.standing()["IMPORT01"], "todo")

    def test_one_that_passed_for_new_can_be_sent_to_be_gone_over(self):
        new = self.z.highlight(self.file, "READNOW1", "outra fala", 1, position={"pageIndex": 1, "rects": [[50, 60, 70, 80]]})
        self.z.write("UPDATE items SET dateAdded = '2026-12-30 11:00:00' WHERE itemID = ?", new)
        self.sync()
        self.since()
        ids = [self.marks()["READNOW1"]["id"]]
        self.assertEqual(self.standing()["READNOW1"], "new")
        self.assertEqual(self.call("POST", "/api/highlights/review", {"ids": ids, "kept": False})["changed"][0]["review"], "todo")
        self.call("POST", "/api/highlights/review", {"ids": ids, "kept": True})
        self.assertEqual(self.standing()["READNOW1"], "done")
        self.undo()
        self.undo()
        self.assertEqual(self.standing()["READNOW1"], "new")


class TestDay(ReviewCase):
    def test_the_day_begins_here_and_not_in_utc(self):
        self.since()
        with db.db_session() as conn:
            limit = reviewing.limit(conn)
        self.assertRegex(limit, r"^2026-1[12]-\d\d \d\d:\d\d:00$")
        row = {"embedded": 0, "old": 0, "kept": 0, "comment": "", "tags_json": "[]"}
        self.assertEqual(reviewing.standing({**row, "added_at": limit}, limit), "new")
        self.assertEqual(reviewing.standing({**row, "added_at": "2026-01-01 00:00:00"}, limit), "todo")


class TestSaidInTheTablet(ReviewCase):
    """What the tablet writes in `kept`, beside its requests."""

    def setUp(self):
        super().setUp()
        change = mock.patch.object(tablet, "KNOWN", Path(tempfile.mkdtemp(dir=db.DATA_DIR)) / "tablet.json")
        change.start()
        self.addCleanup(change.stop)
        self.since()

    def say(self, **kept):
        """`OLDMARK1=(True, "10:00")`: what, and when."""
        said = [{"book": "abc", "key": key, "kept": what, "at": f"2099-01-01T{at}:00.000Z"} for key, (what, at) in kept.items()]
        return self.call("POST", "/api/tablet/requests", {"format": 1, "at": "2099-01-02T00:00:00Z", "requests": [], "kept": said})

    def take(self):
        return self.call("POST", "/api/tablet/requests/apply")["reviewed"]

    def test_they_are_kept_and_undone_together(self):
        self.assertEqual(self.say(OLDMARK1=(True, "10:00"), OLDMARK2=(True, "10:01"), OLDMARK3=(False, "10:02"), GONEAWAY=(True, "10:03"))["kept"], 4)
        self.assertEqual((self.left()["todo"], self.call("GET", "/api/tablet")["kept"]), (5, 4), "bringing them changes nothing")
        self.assertEqual((self.take(), self.left()["todo"]), (2, 3))
        self.assertEqual((self.take(), self.call("GET", "/api/tablet")["kept"]), (0, 0))
        self.undo()
        self.assertEqual(self.left()["todo"], 5)

    def test_of_the_two_sides_the_last_one_counts(self):
        self.say(OLDMARK1=(True, "10:00"), OLDMARK2=(True, "10:00"))
        self.take()
        with mock.patch.object(reviewing, "moment", return_value="2099-01-01T11:00:00.000Z"):
            self.call("POST", "/api/highlights/review", {"ids": self.ids(1), "kept": False})
        # The tablet says it all again, until a package tells it that it was heard.
        self.assertEqual(self.say(OLDMARK1=(True, "10:00"), OLDMARK2=(True, "10:00"))["kept"], 0)
        self.assertEqual((self.take(), self.standing()["OLDMARK1"]), (0, "todo"))
        self.say(OLDMARK1=(True, "12:00"), OLDMARK2=(False, "12:00"))
        self.assertEqual((self.take(), self.standing()["OLDMARK1"], self.standing()["OLDMARK2"]), (2, "done", "todo"))

    def test_one_that_is_not_as_it_should_is_refused(self):
        said = {"format": 1, "at": "2099-01-02T00:00:00Z", "requests": [], "kept": [{"key": "OLDMARK1", "kept": True, "at": "ontem"}]}
        self.call("POST", "/api/tablet/requests", said, status=400)
