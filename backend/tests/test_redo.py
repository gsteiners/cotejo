"""What was undone comes back as it was, in the order in which it went, until something else happens."""

import json

from app import db
from app.services import zotero_write
from tests import corpus
from tests.test_checking import CheckingCase
from tests.test_codes import CodeCase
from tests.test_highlights import HighlightCase
from tests.test_note_edits import CUT
from tests.test_reader import ReaderCase
from tests.test_reviewing import ReviewCase
from tests.test_under import GOOD, OLD, bad


class TestCitations(ReaderCase):
    def state(self):
        """All that a correction may change, but for the order."""
        with db.db_session() as conn:
            notes = [dict(r) for r in conn.execute("SELECT * FROM notes WHERE document_id = ? ORDER BY id", (self.doc,))]
            found = [r[0] for r in conn.execute("SELECT event_id FROM passages_fts WHERE citing_work_id = ? ORDER BY event_id", (self.id,))]
        return sorted(self.work()["citations"], key=lambda c: c["id"]), notes, found

    def redoable(self):
        return self.call("GET", f"/api/works/{self.id}/highlights")["redoable"]

    def undo(self):
        return self.call("POST", f"/api/corrections/{self.work()['undoable']['id']}/undo")

    def redo(self, edit=None, status=200):
        return self.call("POST", f"/api/corrections/{edit or self.redoable()['id']}/redo", status=status)

    def there_and_back(self, *changes):
        """Makes the changes, undoes them all and redoes them all: each step has to be as it was."""
        states = [self.state()]
        for change in changes:
            change()
            states.append(self.state())
        for _ in range(2):  # what was redone is undone as the first time
            for was in states[-2::-1]:
                self.undo()
                self.assertEqual(self.state(), was)
            self.assertIsNone(self.work()["undoable"])
            for now in states[1:]:
                answer = self.redo()
                self.assertEqual(self.state(), now)
                self.assertEqual(answer["redoable"], self.redoable())
            self.assertIsNone(self.redoable())

    def test_every_kind_of_correction(self):
        rocha, prado, lima, nunes = (self.cited(name) for name in ("Elisa Rocha", "Ana Prado", "Bento Lima", "Carla Nunes"))
        url = "/api/citations/{}"
        passage = {"document_id": self.doc, "start": [2, rocha["start_pos"]], "end": [2, rocha["start_pos"] + 19]}
        self.there_and_back(
            lambda: self.call("POST", url.format(prado["id"]) + "/confirm"),
            lambda: self.call("POST", url.format(lima["id"]) + "/reject"),
            lambda: self.call("PATCH", url.format(nunes["id"]), {"cited_work_id": corpus.STAGE}),
            lambda: self.call("POST", url.format(rocha["id"]) + "/split", {"at": [2, rocha["start_pos"] + 22]}),
            lambda: self.call("POST", url.format(rocha["id"]) + "/merge", {"other_id": max(c["id"] for c in self.work()["citations"])}),
            lambda: self.call("PUT", url.format(rocha["id"]) + "/passage", passage),
            lambda: self.call("POST", f"/api/works/{self.id}/citations", {"document_id": self.doc, "start": [1, 0], "end": [1, 20], "cited_author_name": "Eva Luz", "cited_title": "A cena"}),
        )

    def test_notes(self):
        self.read_again(CUT)
        hale = self.cited("David Hale")
        url = f"/api/citations/{hale['id']}/note"
        self.there_and_back(
            lambda: self.call("POST", f"/api/citations/{hale['id']}/confirm"),
            lambda: self.call("PATCH", url, {"join": "before"}),
            lambda: self.call("PATCH", url, {"number": "4", "text": "David Hale, Livro 4 do som, 41."}),
        )

    def test_another_change_ends_it(self):
        prado, lima = self.cited("Ana Prado")["id"], self.cited("Bento Lima")["id"]
        edit = self.call("POST", f"/api/citations/{prado}/confirm")
        self.assertIsNone(edit["redoable"])
        self.assertEqual(self.redo(edit["edit_id"], status=400)["detail"], "Esta correção já está valendo.")
        self.assertEqual(self.undo()["redoable"], {"id": edit["edit_id"], "of": "citations", "action": "confirm", "works": 1})
        self.assertIsNone(self.call("POST", f"/api/citations/{lima}/confirm")["redoable"])
        self.assertIn("Houve outra mudança", self.redo(edit["edit_id"], status=400)["detail"])
        self.undo()
        self.assertNotEqual(self.redoable()["id"], edit["edit_id"])
        self.redo()
        self.assertIsNone(self.redoable(), "the first one does not come back")

    def test_so_does_a_new_reading(self):
        edit = self.call("POST", f"/api/citations/{self.cited('Ana Prado')['id']}/reject")
        self.undo()
        self.read_again()
        self.assertIsNone(self.redoable())
        self.redo(edit["edit_id"], status=400)
        self.assertIn("Ana Prado", self.names())

    def test_made_before_a_reading_and_undone_after(self):
        prado, rocha = self.cited("Ana Prado"), self.cited("Elisa Rocha")
        self.call("POST", f"/api/citations/{prado['id']}/reject")
        self.call("POST", f"/api/citations/{rocha['id']}/confirm")
        self.read_again()
        now = self.state()[0]
        self.undo()
        self.undo()
        self.assertIn("Ana Prado", self.names())
        self.redo()
        self.redo()
        self.assertEqual(self.state()[0], now)

    def test_the_last_one_undone_is_the_first_to_come_back(self):
        """Also when they were not undone in the order in which they were made, as from the list of what was asked in the tablet."""
        first, second = (self.call("POST", f"/api/citations/{self.cited(name)['id']}/reject")["edit_id"] for name in ("Ana Prado", "Bento Lima"))
        self.call("POST", f"/api/corrections/{first}/undo")
        self.call("POST", f"/api/corrections/{second}/undo")
        self.assertIn("Refaça primeiro", self.redo(first, status=400)["detail"])
        self.assertEqual(self.redoable()["id"], second)
        self.redo()
        self.assertEqual(self.redoable()["id"], first)


class TestManyWorks(CheckingCase):
    def setUp(self):
        super().setUp()
        self.other = self.work("THES0001")["id"]
        self.read(self.other, "FILE0021")
        self.ids = [next(c["id"] for c in self.citations(w) if c["cited_author_name"] == "Ana Prado") for w in (self.id, self.other)]
        self.edit = self.call("POST", "/api/cited", {"ids": self.ids, "cited_author_name": "Ana Prado", "cited_title": "O livro certo"})["edit_id"]

    def titles(self):
        return [next(c["cited_title"] for c in self.citations(w) if c["id"] == i) for w, i in zip((self.id, self.other), self.ids)]

    def redoable(self, work):
        return self.call("GET", f"/api/works/{work}/highlights")["redoable"]

    def test_it_comes_back_in_all_of_them(self):
        was = self.titles()
        self.call("POST", f"/api/corrections/{self.edit}/undo")
        self.assertNotEqual(self.titles(), was)
        there = self.redoable(self.other)
        self.assertEqual((there["action"], there["works"]), ("update", 2))
        self.call("POST", f"/api/corrections/{there['id']}/redo")  # from any of the works
        self.assertEqual(self.titles(), was)
        self.assertEqual((self.redoable(self.id), self.redoable(self.other)), (None, None))

    def test_or_in_none(self):
        self.call("POST", f"/api/corrections/{self.edit}/undo")
        was = self.titles()
        self.call("POST", f"/api/citations/{self.ids[1]}/confirm")
        self.assertIsNone(self.redoable(self.id), "the other work changed since")
        self.call("POST", f"/api/corrections/{self.edit}/redo", status=400)
        self.assertEqual(self.titles(), was)

    def test_what_was_undone_later_in_another_work_comes_first(self):
        later = self.call("POST", f"/api/citations/{next(c['id'] for c in self.citations(self.other) if c['id'] != self.ids[1])}/confirm")["edit_id"]
        self.call("POST", f"/api/corrections/{self.edit}/undo")
        self.call("POST", f"/api/corrections/{later}/undo")
        was = self.titles()
        self.assertIn("Refaça primeiro", self.call("POST", f"/api/corrections/{self.edit}/redo", status=400)["detail"])
        self.assertEqual(self.titles(), was, "not by halves")


class TestHighlights(HighlightCase):
    def setUp(self):
        super().setUp()
        self.id = self.work("EDIT0001")["id"]

    def marks(self):
        return self.call("GET", f"/api/works/{self.id}/highlights")

    def state(self):
        """Without our ids, as one that comes back has another."""
        return sorted(({k: v for k, v in h.items() if k not in ("id", "waiting")} for h in self.marks()["items"]), key=lambda h: h["zotero_key"])

    def undo(self):
        return self.call("POST", f"/api/highlight-edits/{self.marks()['undoable']['id']}/undo")

    def redo(self, status=200):
        return self.call("POST", f"/api/highlight-edits/{self.marks()['redoable']['id']}/redo", status=status)

    def ident(self, h):
        return self.shown(h["zotero_key"])["id"]

    def test_every_kind_of_change(self):
        states, made = [self.state()], []
        for change in (
            lambda: made.append(self.mark("FILE0020", "A frase de número 1", comment="um")),
            lambda: made.append(self.mark("FILE0020", "trata do trabalho em cena", codes=["som"])),
            lambda: self.call("PATCH", f"/api/highlights/{made[0]['id']}", {"comment": "outro", "color": "#5fb236"}),
            lambda: self.call("POST", "/api/highlight-codes", {"ids": [m["id"] for m in made], "add": ["luz"], "remove": ["som"]}),
            lambda: self.call("POST", "/api/highlights/essential", {"ids": [made[0]["id"]], "on": True}),
            lambda: self.call("POST", f"/api/works/{self.id}/joins", {"groups": [[m["id"] for m in made]]}),
            lambda: self.call("DELETE", f"/api/highlights/{made[0]['id']}"),
        ):
            change()
            states.append(self.state())
        for _ in range(2):
            for was in states[-2::-1]:
                self.undo()
                self.assertEqual(self.state(), was)
            for now in states[1:]:
                self.redo()
                self.assertEqual(self.state(), now)
            self.assertIsNone(self.marks()["redoable"])
        self.undo()
        self.open()
        self.assertEqual((self.queue()["waiting"], self.queue()["stuck"]), (0, []))
        self.assertEqual(self.api.data(made[0]["zotero_key"])["annotationComment"], "outro")

    def test_one_that_zotero_never_had_is_made_there(self):
        h = self.mark("FILE0020", "A frase de número 1", comment="um")
        self.undo()
        self.redo()
        self.call("DELETE", f"/api/highlights/{self.ident(h)}")
        self.undo()
        self.open()
        self.assertEqual((self.queue()["stuck"], self.queue()["waiting"]), ([], 0), "nothing for the user to choose")
        there = self.api.data(h["zotero_key"])
        self.assertEqual((there["annotationComment"], there.get("deleted")), ("um", None))

    def test_one_that_zotero_has_leaves_the_trash(self):
        self.open()
        h = self.mark("FILE0020", "A frase de número 1", comment="um")
        self.settle()
        self.undo()
        self.settle()
        self.assertTrue(self.api.data(h["zotero_key"])["deleted"])
        self.redo()
        self.settle()
        self.assertEqual((self.api.data(h["zotero_key"]).get("deleted"), self.queue()["stuck"]), (None, []))
        self.undo()
        self.settle()
        self.assertTrue(self.api.data(h["zotero_key"])["deleted"])

    def test_what_came_from_zotero_meanwhile_stays(self):
        h = self.mark("FILE0020", "A frase de número 1", comment="um")
        self.open()
        self.call("PATCH", f"/api/highlights/{h['id']}", {"color": "#5fb236"})
        self.undo()
        self.settle()
        self.api.change(h["zotero_key"], annotationComment="do tablet")
        self.sync()
        self.redo()
        now = self.shown(h["zotero_key"])
        self.assertEqual((now["comment"], now["color"]), ("do tablet", "#5fb236"))

    def test_one_deleted_in_zotero_is_not_brought_back(self):
        a, b = self.mark("FILE0020", "A frase de número 1"), self.mark("FILE0020", "trata do trabalho")
        self.open()
        self.call("POST", "/api/highlight-codes", {"ids": [a["id"], b["id"]], "add": ["luz"]})
        self.undo()
        self.settle()
        self.api.change(a["zotero_key"], deleted=True)
        self.sync()
        self.redo()
        self.assertIsNone(self.shown(a["zotero_key"]))
        self.assertEqual(json.loads(self.shown(b["zotero_key"])["tags_json"]), ["cod: luz"])
        self.call("PATCH", f"/api/highlights/{self.ident(b)}", {"comment": "um"})
        self.undo()
        self.settle()
        self.api.change(b["zotero_key"], deleted=True)
        self.sync()
        self.assertIn("não existe mais", self.redo(status=400)["detail"], "with nothing left to change")

    def test_joining_does_not_delete_without_the_one_that_takes_them_in(self):
        a, b = self.mark("FILE0020", "A frase de número 1"), self.mark("FILE0020", "trata do trabalho")
        self.open()
        self.call("POST", f"/api/works/{self.id}/joins", {"groups": [[a["id"], b["id"]]]})
        self.settle()
        self.undo()
        self.settle()
        self.api.change(a["zotero_key"], deleted=True)
        self.sync()
        self.redo(status=400)
        self.assertIsNotNone(self.shown(b["zotero_key"]))

    def test_citations_and_highlights_come_back_in_one_order(self):
        self.call("POST", f"/api/works/{self.id}/reextract?document_id={self.doc('FILE0020')}")
        citation = self.call("GET", f"/api/works/{self.id}")["citations"][0]["id"]
        self.mark("FILE0020", "A frase de número 1")
        edit = self.call("POST", f"/api/citations/{citation}/confirm")["edit_id"]
        self.call("POST", f"/api/corrections/{edit}/undo")
        self.assertEqual(self.undo()["redoable"]["of"], "highlights")
        self.assertEqual(self.redo()["redoable"], {"id": edit, "of": "citations", "action": "confirm", "works": 1})
        self.assertIsNone(self.mark("FILE0020", "trata do trabalho") and self.marks()["redoable"], "a change in one ends what there was of the other")
        self.call("POST", f"/api/corrections/{edit}/redo", status=400)


class TestReviews(ReviewCase):
    def test_what_was_said_of_the_old_ones(self):
        self.since()
        was = self.standing()
        r = self.call("POST", "/api/highlights/review", {"ids": self.ids(1, 2), "kept": True})
        now = self.standing()
        self.assertEqual(len(r["keys"]), 2)
        self.undo()
        self.assertEqual(self.standing(), was)
        edit = self.call("GET", f"/api/works/{self.id}/highlights")["redoable"]
        self.call("POST", f"/api/highlight-edits/{edit['id']}/redo")
        self.assertEqual(self.standing(), now)


class TestTexts(CheckingCase):
    def test_the_text_of_the_file_again(self):
        def change(content):
            self.z.attach(self.edited, "FILE0020", "attachments:livro.pdf", content)
            self.read()

        def state():
            with db.db_session() as conn:
                return [tuple(r) for r in conn.execute("SELECT zotero_key, said, file_text, edited FROM highlight_texts ORDER BY zotero_key")], self.shown(h["zotero_key"])["text"]

        with db.db_session() as conn:
            conn.execute("DELETE FROM highlight_texts")
        change(OLD)
        h = self.mark("FILE0020", bad("Prado"))
        change(GOOD)
        was = state()
        r = self.call("POST", "/api/highlights/texts", {"ids": [h["id"]]})
        now = state()
        self.assertNotEqual(now, was)
        for _ in range(2):
            self.call("POST", f"/api/highlight-edits/{r['undoable']['id']}/undo")
            self.assertEqual(state(), was)
            self.call("POST", f"/api/highlight-edits/{r['undoable']['id']}/redo")
            self.assertEqual(state(), now)


class TestCodes(CodeCase):
    KEYS = ("NOTE0001", "NOTE0030", "NOTE0031", "OTHR0001")

    def setUp(self):
        super().setUp()
        self.open()

    def state(self):
        self.settle()
        return {k: {n: v for n, v in c.items()} for k, c in self.tree().items()}, {k: self.tags(k) for k in self.KEYS}

    def last(self, which):
        found = self.call("GET", "/api/codes")[which]
        return found and found["id"]

    def undo(self):
        self.call("POST", f"/api/codes/undo/{self.last('undoable')}")

    def redo(self, status=200):
        return self.call("POST", f"/api/codes/redo/{self.last('redoable')}", status=status)

    def test_every_kind_of_change(self):
        states = [self.state()]
        for method, url, body in (
            ("POST", "", {"name": "cena/luz", "color": "#30a46c", "memo": "a da sala"}),
            ("PATCH", "", {"key": "livre", "memo": "outro"}),
            ("POST", "/rename", {"key": "formação", "to": "ofício"}),
            ("POST", "/move", {"keys": ["ofício", "livre"], "to": "cena"}),
            ("POST", "/rename", {"key": "cena/livre", "to": "cena/ofício"}),
            ("POST", "/delete", {"keys": ["cena/ofício"]}),
            ("POST", "", {"name": "ofício"}),
        ):
            self.call(method, f"/api/codes{url}", body)
            states.append(self.state())
        for _ in range(2):
            for was in states[-2::-1]:
                self.undo()
                self.assertEqual(self.state(), was)
            for now in states[1:]:
                self.redo()
                self.assertEqual(self.state(), now)
            self.assertIsNone(self.last("redoable"))
        self.assertEqual(self.queue()["stuck"], [])

    def test_what_was_coded_meanwhile_goes_along(self):
        self.call("POST", "/api/codes/rename", {"key": "livre", "to": "solto"})
        self.undo()
        h = self.mark("FILE0020", "A frase de número 1", codes=["livre"])
        self.redo()
        self.assertEqual(json.loads(self.shown(h["zotero_key"])["tags_json"]), ["cod: solto"])
        self.assertNotIn("livre", self.tree())
        self.undo()
        self.assertEqual(json.loads(self.shown(h["zotero_key"])["tags_json"]), ["cod: livre"])

    def test_another_change_or_a_new_code_ends_it(self):
        for change in (lambda: self.call("POST", "/api/codes", {"name": "novo"}), lambda: self.mark("FILE0020", "A frase de número 1", codes=["formação/nova"])):
            self.call("PATCH", "/api/codes", {"key": "livre", "memo": f"{change}"})
            self.undo()
            edit = self.last("redoable")
            change()
            self.assertIsNone(self.last("redoable"))
            self.assertIn("Houve outra mudança", self.call("POST", f"/api/codes/redo/{edit}", status=400)["detail"])

    def test_a_highlight_is_not_redone_with_the_name_a_code_had(self):
        self.call("POST", "/api/codes/rename", {"key": "livre", "to": "solto"})
        h = self.mark("FILE0020", "A frase de número 1", codes=["solto"])
        work = self.call("GET", f"/api/documents/{h['document_id']}")["work_id"]
        self.call("POST", f"/api/highlight-edits/{self.call('GET', f'/api/works/{work}/highlights')['undoable']['id']}/undo")
        self.undo()
        self.assertIsNone(self.call("GET", f"/api/works/{work}/highlights")["redoable"])

    def test_with_zotero_closed_a_memo_is_redone(self):
        self.call("PATCH", "/api/codes", {"key": "livre", "memo": "outro"})
        self.undo()
        self.settle()
        zotero_write.URL = "http://127.0.0.1:9"
        self.redo()
        self.assertEqual(self.tree()["livre"]["memo"], "outro")
