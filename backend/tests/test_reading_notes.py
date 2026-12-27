"""The notes of Zotero: how their HTML is cleaned, and the reading note, which is written here and sent there."""

import unittest
from unittest import mock

from app import db
from app.services import note_html, reading_notes, zotero_write
from app.services.note_html import clean, same, wrapped
from tests.test_highlights import HighlightCase
from tests.test_zotero import FOLDER, tree


class TestHtml(unittest.TestCase):
    def test_what_the_editor_knows_stays(self):
        for html in (
            "<h1>O palco</h1>\n<p>Um <strong>dois <em>três</em></strong><br>quatro</p>\n<ul><li>a</li><li><p>b</p><ul><li>c</li></ul></li></ul>\n<ol start=\"3\"><li>d</li></ol>\n<hr>",
            '<blockquote><p>“A frase” <a href="zotero://open-pdf/library/items/FILE0001?page=2&amp;annotation=NOTE0001">(Hale, 1990, p. 2)</a></p></blockquote>',
            '<p>a &lt;b&gt; &amp; <span style="background-color: rgba(255, 212, 0, 0.5)">c</span></p>\n<p></p>\n<p>d</p>',
        ):
            self.assertEqual(clean(html), (html, True))
            self.assertTrue(same(html, wrapped(html)))

    def test_nothing_in_a_note_runs(self):
        html = clean(
            '<p onclick="a()">um<script>alert(1)</script><a href="javascript:a()">dois</a><img src=x onerror="a()"></p><iframe src="http://a"></iframe>'
            '<a href=" JAVASCRIPT:a()">três</a><p style="background-image: url(http://a)">quatro</p><a href="https://a&quot; onclick=&quot;a()">cinco</a>', show=True)
        self.assertEqual(html, ("<p>umdois[imagem]</p>\n<p>três</p>\n<p>quatro</p>\n<p>cinco</p>", False))

    def test_the_same_note_written_by_the_editor_of_zotero(self):
        ours = '<h1>T</h1>\n<ul><li>a</li></ul>\n<p>b <strong>c</strong> <a href="zotero://select/x">d</a> <s>e</s></p>'
        theirs = (
            '<div class="zotero-note znv1"><div data-schema-version="9"><h1>T</h1>\n<ul>\n<li>\n<p>a</p>\n</li>\n</ul>\n<p>b&nbsp; <b>c</b> '
            '<a href="zotero://select/x" rel="noopener noreferrer nofollow">d</a> <span style="text-decoration: line-through">e</span></p>\n<p></p>\n</div></div>')
        self.assertTrue(same(ours, theirs))
        self.assertFalse(same(ours, theirs.replace("<b>c</b>", "c")))
        self.assertFalse(same(ours, None))
        self.assertTrue(same('<p style="color: #ff2020">x</p>', '<p style="color: #ff2020">x</p>\n'))

    def test_what_would_be_lost_locks_the_note(self):
        for html in ('<p>a <span class="citation" data-citation="%7B%7D">(Hale, 1990)</span></p>', "<table><tr><td>a</td></tr></table>", '<p style="text-align: center">a</p>', "<pre>a</pre>", '<p><img src="x"></p>'):
            self.assertFalse(clean(html).whole, html)
        self.assertEqual(clean("<table><tr><td>a<th>b</table>", show=True).html, "<table><tbody><tr><td><p>a</p></td><th><p>b</p></th></tr></tbody></table>")

    def test_a_note_with_no_tags(self):
        self.assertEqual(clean("um<br>dois<p>três<p>quatro"), ("<p>um<br>dois</p>\n<p>três</p>\n<p>quatro</p>", True))
        self.assertEqual(clean(""), ("", True))


class TestReadingNote(HighlightCase):
    def setUp(self):
        super().setUp()
        pause = mock.patch.object(reading_notes, "PAUSE", 0)
        pause.start()
        self.addCleanup(pause.stop)
        self.old = self.z.note("OLDNOTE1", '<div class="zotero-note znv1"><p>Lida <em>antes</em> <img src="x"></p></div>', parent=self.book)
        self.z.note("OLDNOTE2", "<p>De outra obra</p>", parent=self.thesis)
        self.z.note("OLDNOTE3", "<p>Na lixeira</p>", parent=self.book)
        self.z.write("INSERT INTO deletedItems VALUES (?)", self.api.item("OLDNOTE3"))
        self.id = self.work_of("BOOK0001")

    def work_of(self, key):
        with db.db_session() as conn:
            return conn.execute("SELECT id FROM works WHERE zotero_key = ?", (key,)).fetchone()[0]

    def notes(self):
        return self.call("GET", f"/api/works/{self.id}/reading-notes")

    def save(self, html, note=None, status=200):
        return self.call("PUT", f"/api/works/{self.id}/reading-note", {"key": note["key"] if note else "", "revision": note["revision"] if note else 0, "html": html}, status=status)

    def choose(self, note, side, status=200):
        return self.call("POST", f"/api/works/{self.id}/reading-notes/{note['key']}/choose", {"side": side}, status=status)

    def there(self, key):
        return self.api.data(key)

    def sent(self, html="<p>um</p>"):
        """A note that is already in Zotero."""
        self.open()
        note = self.save(html)
        self.settle()
        return self.notes()["mine"]

    def test_the_notes_of_a_work_are_seen(self):
        found = self.notes()
        self.assertEqual((found["in_zotero"], found["error"], found["mine"]), (True, "", None))
        self.assertEqual([(n["key"], n["html"], n["modified"]) for n in found["others"]], [("OLDNOTE1", "<p>Lida <em>antes</em> [imagem]</p>", "2027-01-02 03:04:05")])

    def test_a_note_made_here_arrives_and_goes_on_being_written(self):
        before = self.there("OLDNOTE1")
        note = self.save("<h1>O palco</h1><p>um</p>")
        self.assertEqual((note["revision"], note["waiting"], note["locked"], note["clash"]), (1, True, False, None))
        self.assertEqual(self.queue()["notes"], {"waiting": 1, "stuck": []})
        files_there = tree(FOLDER / "storage")
        self.open()
        there = self.there(note["key"])
        self.assertEqual((there["itemType"], there["parentItem"], there["note"]), ("note", "BOOK0001", '<div data-schema-version="9"><h1>O palco</h1>\n<p>um</p></div>'))
        found = self.notes()
        self.assertEqual((found["mine"]["waiting"], found["mine"]["revision"], [n["key"] for n in found["others"]]), (False, 1, ["OLDNOTE1"]))
        self.save("<h1>O palco</h1><p>um e dois</p>", found["mine"])
        self.settle()
        self.assertIn("um e dois", self.there(note["key"])["note"])
        self.assertEqual(self.there("OLDNOTE1"), before, "no other note is touched")
        self.assertEqual(tree(FOLDER / "storage"), files_there)
        writes = self.api.writes
        self.save("<h1>O palco</h1>\n<p>um e  dois</p><p></p>", self.notes()["mine"])
        self.settle()
        self.assertEqual(self.api.writes, writes, "nothing new was said")

    def tags(self, key):
        return [t["tag"] for t in self.there(key)["tags"]]

    def test_the_tag_goes_with_a_new_note_and_to_those_of_before_it(self):
        note = self.sent()
        self.assertEqual(self.tags(note["key"]), ["_cotejo-nota"])
        self.assertEqual(self.tags("OLDNOTE1"), [])
        self.api.change(note["key"], tags=["lida"])  # as one of before the tag
        with db.db_session() as conn:
            conn.execute("UPDATE reading_notes SET tagged = 0")
        self.assertEqual(self.queue()["notes"], {"waiting": 0, "stuck": []}, "it is not a matter for the user")
        text, writes = self.there(note["key"])["note"], self.api.writes
        self.settle()
        self.assertEqual((sorted(self.tags(note["key"])), self.there(note["key"])["note"]), (["_cotejo-nota", "lida"], text))
        self.settle()
        self.assertEqual(self.api.writes, writes + 1, "once")
        # Taken off there, it is left so until the text changes.
        self.api.change(note["key"], tags=[])
        now = self.notes()["mine"]
        self.settle()
        self.assertEqual((now["key"], self.tags(note["key"])), (note["key"], []))
        self.save("<p>dois</p>", now)
        self.settle()
        self.assertEqual(self.tags(note["key"]), ["_cotejo-nota"])

    def test_the_tag_waits_for_nothing_when_the_note_is_in_the_trash(self):
        note = self.sent()
        self.api.change(note["key"], tags=[], deleted=1)
        with db.db_session() as conn:
            conn.execute("UPDATE reading_notes SET tagged = 0")
        self.settle()
        with db.db_session() as conn:
            self.assertEqual(reading_notes.waiting(conn, now=False), [])
        self.assertEqual(self.tags(note["key"]), [])

    def test_a_note_begun_in_the_tablet_is_written_here_too(self):
        self.z.note("TABLET01", '<div data-schema-version="9"><p>no aparelho</p></div>', tags=["_cotejo-nota"], parent=self.book)
        found = self.notes()
        self.assertEqual((found["mine"]["key"], found["mine"]["html"], found["mine"]["there"]), ("TABLET01", "<p>no aparelho</p>", True))
        self.assertEqual([(n["key"], n["reading"]) for n in found["others"]], [("OLDNOTE1", False)])
        self.open()
        self.save("<p>no aparelho e aqui</p>", found["mine"])
        self.settle()
        self.assertIn("e aqui", self.there("TABLET01")["note"])
        self.assertEqual((self.tags("TABLET01"), self.there("TABLET01")["parentItem"]), (["_cotejo-nota"], "BOOK0001"))

    def test_of_two_the_first_made_counts_and_none_is_lost(self):
        zotero_write.URL = "http://127.0.0.1:9"
        here = self.save("<p>daqui</p>")
        self.z.note("TABLET01", "<p>do aparelho</p>", tags=["_cotejo-nota"], parent=self.book)
        self.z.write("UPDATE items SET dateAdded = '2026-10-01 10:00:00' WHERE key = 'TABLET01'")
        found = self.notes()
        self.assertEqual(found["mine"]["key"], here["key"], "what is being written stays until it is in Zotero")
        self.assertEqual([(n["key"], n["reading"]) for n in found["others"]], [("OLDNOTE1", False), ("TABLET01", True)])
        self.open()
        found = self.notes()
        self.assertEqual(found["mine"]["key"], "TABLET01")
        self.assertEqual({(n["key"], n["reading"]) for n in found["others"]}, {("OLDNOTE1", False), (here["key"], True)})
        self.assertIn("daqui", self.there(here["key"])["note"])

    def test_a_note_that_was_not_made_here_is_not_changed(self):
        self.save("<p>x</p>", {"key": "OLDNOTE1", "revision": 0}, status=400)
        self.save("<p>x</p><img src='x'>", status=400)
        self.save(f"<p>{'x' * 250_000}</p>", status=400)
        with db.db_session() as conn:
            conn.execute("UPDATE works SET zotero_key = '' WHERE id = ?", (self.id,))
        self.assertEqual((self.notes()["in_zotero"], self.notes()["others"]), (False, []))
        self.save("<p>x</p>", status=400)

    def test_what_changed_in_zotero_comes_back(self):
        note = self.sent()
        self.api.change(note["key"], note='<div data-schema-version="9"><p>um</p>\n<p><b>lá</b></p></div>')
        now = self.notes()["mine"]
        self.assertEqual((now["html"], now["revision"], now["waiting"]), ("<p>um</p>\n<p><strong>lá</strong></p>", note["revision"] + 1, False))
        self.save("<p>o de antes</p>", note, status=409)
        self.api.change(note["key"], note="<table><tr><td>a</td></tr></table>")
        locked = self.notes()["mine"]
        self.assertTrue(locked["locked"])
        self.assertIn("<table>", locked["html"])
        self.save("<p>x</p>", locked, status=400)

    def test_two_windows(self):
        note = self.save("<p>um</p>")
        self.save("<p>outra</p>", status=409)
        self.save("<p>dois</p>", note)
        self.save("<p>três</p>", note, status=409)
        self.assertEqual(self.notes()["mine"]["html"], "<p>dois</p>")

    def clash(self):
        note = self.sent()
        zotero_write.URL = "http://127.0.0.1:9"
        self.save("<p>daqui</p>", note)
        self.api.change(note["key"], note="<p>de lá</p>")
        self.open()
        found = self.notes()["mine"]
        self.assertEqual((found["html"], found["clash"]), ("<p>daqui</p>", {"gone": False, "html": "<p>de lá</p>"}))
        self.assertIn("de lá", self.there(note["key"])["note"], "never written over")
        self.assertEqual([(s["key"], s["work_id"]) for s in self.queue()["notes"]["stuck"]], [(note["key"], self.id)])
        return found

    def test_both_sides_changed_and_mine_stays(self):
        self.choose(self.clash(), "mine")
        self.settle()
        now = self.notes()["mine"]
        self.assertEqual((now["html"], now["clash"], now["waiting"]), ("<p>daqui</p>", None, False))
        self.assertIn("daqui", self.there(now["key"])["note"])
        self.choose(now, "mine", status=400)

    def test_both_sides_changed_and_theirs_stays(self):
        now = self.choose(self.clash(), "theirs")["mine"]
        self.assertEqual((now["html"], now["clash"], now["waiting"]), ("<p>de lá</p>", None, False))

    def test_a_clash_is_compared_again(self):
        found = self.clash()
        self.api.change(found["key"], note="<p>mais uma vez</p>")
        self.assertEqual(self.notes()["mine"]["clash"]["html"], "<p>mais uma vez</p>")
        self.api.change(found["key"], note="<p>daqui</p>")
        self.assertEqual((self.notes()["mine"]["clash"], self.notes()["mine"]["waiting"]), (None, False), "both say the same now")

    def test_a_change_there_while_it_is_sent(self):
        note = self.sent()
        self.api.before_write = lambda: self.api.change(note["key"], note="<p>de lá</p>")
        self.save("<p>daqui</p>", note)
        self.settle()
        self.assertEqual(self.notes()["mine"]["clash"], {"gone": False, "html": "<p>de lá</p>"})

    def test_written_while_it_is_sent(self):
        note = self.sent()

        def go_on():
            with db.db_session() as conn:
                reading_notes.save(conn, self.id, note["key"], "<p>três</p>", note["revision"] + 1)

        self.api.before_write = go_on
        self.save("<p>dois</p>", note)
        self.settle()
        self.assertIn("três", self.there(note["key"])["note"])
        self.assertEqual((self.notes()["mine"]["html"], self.notes()["mine"]["waiting"]), ("<p>três</p>", False))

    def test_an_answer_that_was_lost(self):
        """It arrived, and the program did not get to know: what is there is ours, and not a change made in Zotero."""
        note = self.sent()
        zotero_write.URL = "http://127.0.0.1:9"
        now = self.save("<p>dois</p>", note)
        self.settle_closed()
        with db.db_session() as conn:
            conn.execute("UPDATE reading_notes SET sent = mine")
        self.api.change(note["key"], note=wrapped("<p>dois</p>"))
        self.save("<p>três</p>", now)
        self.open()
        self.assertEqual((self.notes()["mine"]["clash"], self.notes()["mine"]["waiting"]), (None, False))
        self.assertIn("três", self.there(note["key"])["note"])

    def settle_closed(self):
        zotero_write.stop_sending()
        for _ in range(100):
            if (thread := zotero_write._thread) is None:
                return
            thread.join(0.02)

    def test_deleted_in_zotero(self):
        note = self.sent()
        self.api.change(note["key"], deleted=1)
        self.assertIsNone(self.notes()["mine"])
        self.save("<p>de novo</p>", note)
        self.settle()
        found = self.notes()["mine"]
        self.assertEqual(found["clash"], {"gone": True, "html": ""})
        self.assertEqual(self.there(note["key"])["deleted"], 1)
        self.choose(found, "mine")
        self.settle()
        now = self.notes()["mine"]
        self.assertNotEqual(now["key"], note["key"])
        self.assertEqual((now["html"], now["waiting"]), ("<p>de novo</p>", False))
        self.assertIn("de novo", self.there(now["key"])["note"])
        self.assertIn("um", self.there(note["key"])["note"])

    def test_deleted_in_zotero_and_let_go(self):
        note = self.sent()
        self.api.change(note["key"], deleted=1)
        self.save("<p>de novo</p>", note)
        self.settle()
        self.assertIsNone(self.choose(note, "theirs")["mine"])
        self.api.change(note["key"], deleted=0)
        self.assertEqual(self.notes()["mine"]["html"], "<p>um</p>", "out of the trash, it is written here again")

    def test_refused_by_zotero(self):
        with db.db_session() as conn:
            conn.execute("UPDATE works SET zotero_key = 'NOTTHERE' WHERE id = ?", (self.id,))
        self.save("<p>um</p>")
        self.open()
        self.assertEqual(self.notes()["mine"]["problem"], "Parent item not found")
        self.assertEqual(self.queue()["notes"]["stuck"][0]["problem"], "Parent item not found")
        self.call("POST", "/api/highlight-queue/retry")
        self.settle()
        self.assertEqual(self.notes()["mine"]["problem"], "Parent item not found")
        self.assertIsNone(self.choose(self.notes()["mine"], "theirs")["mine"])

    def test_the_note_is_found_when_the_work_is_imported_again(self):
        self.save("<p>um</p>")
        self.call("DELETE", f"/api/works/{self.id}")
        self.bring(items=["BOOK0001"])
        self.id = self.work_of("BOOK0001")
        self.assertEqual(self.notes()["mine"]["html"], "<p>um</p>")

    def test_put_under_another_work_in_zotero(self):
        note = self.sent()
        self.z.write("UPDATE itemNotes SET parentItemID = ? WHERE itemID = ?", self.thesis, self.api.item(note["key"]))
        self.assertIsNone(self.notes()["mine"])
        self.id = self.work_of("THES0001")
        self.assertEqual(self.notes()["mine"]["key"], note["key"])

    def test_it_waits_until_the_writing_stops(self):
        self.open()
        with mock.patch.object(reading_notes, "PAUSE", 60):
            self.save("<p>um</p>")
            with db.db_session() as conn:
                self.assertEqual((reading_notes.waiting(conn), len(reading_notes.waiting(conn, now=False))), ([], 1))
            self.assertEqual(zotero_write.send_batch(), 0)
            self.settle_closed()
        self.settle()
        self.assertFalse(self.notes()["mine"]["waiting"])


if __name__ == "__main__":
    unittest.main()
