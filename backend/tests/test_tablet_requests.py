"""The corrections asked in the tablet, written as `src/requests.ts` of the reader writes them. Its test has the same shapes."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import db
from app.services import note_edits, tablet
from app.services.pages import load_pages, passage_text
from tests import corpus, files
from tests.test_note_edits import book
from tests.test_reader import ReaderCase


class TestRequests(ReaderCase):
    def setUp(self):
        super().setUp()
        change = mock.patch.object(tablet, "KNOWN", Path(tempfile.mkdtemp(dir=db.DATA_DIR)) / "tablet.json")
        change.start()
        self.addCleanup(change.stop)
        with db.db_session() as conn:
            conn.execute("UPDATE documents SET zotero_key = 'ATTACH01' WHERE id = ?", (self.doc,))
            self.rows = {r["cited_author_name"]: dict(r) for r in conn.execute("SELECT * FROM citation_events WHERE citing_work_id = ?", (self.id,))}
        self.turn = 0

    def test_those_of_an_epub_are_applied_too(self):
        self.become_epub()
        with db.db_session() as conn:
            conn.execute("UPDATE documents SET zotero_key = 'ATTACH01' WHERE id = ?", (self.doc,))
            self.rows = {r["cited_author_name"]: dict(r) for r in conn.execute("SELECT * FROM citation_events WHERE citing_work_id = ?", (self.id,))}
        moved = self.move("Ana Prado", 2)
        got = self.bring(moved, self.ask("confirm", "Bento Lima"), self.ask("reject", "Carla Nunes"))
        self.assertEqual([i["state"] for i in got["items"]], ["ready"] * 3)
        self.assertEqual(self.apply()["applied"], 3)
        self.assertEqual((self.cited("Ana Prado")["quote_passage"], self.review("Bento Lima")), (moved["passage"]["text"], "confirmed"))
        self.assertNotIn("Carla Nunes", self.names())

    def name(self, author):
        """A citation as it was when the package was made, which is when the test began."""
        r = self.rows[author]
        cited = {"author": r["cited_author_name"], "title": r["cited_title"], "year": r["cited_year"], "kind": r["cited_kind"], "key": r["cited_zotero_key"], "work": r["cited_work_id"]}
        return {"origins": json.loads(r["origins_json"]), "page": r["page_num"], "printed": r["printed_page"], "cited": cited, "review": r["review"], "quote": r["quote_passage"][:300], "n": 0}

    def ask(self, what, *authors, cited=None, **more):
        self.turn += 1
        cited = cited and {"year": 0, "kind": "work", "key": "", "work": None, **cited}
        about = {"title": "Os maestros do palco", "attachment": "ATTACH01", "size": 1}
        return {"book": "abc", "id": f"ASKED{self.turn:03}", "at": f"2026-03-01T10:00:{self.turn:02}.000Z", "about": about, "what": what, "of": [self.name(a) for a in authors], "sent": True, **({"cited": cited} if cited else {}), **more}

    def move(self, author, by, **more):
        """The passage begins `by` letters later than in the package, as the handles of the tablet do it."""
        r = self.rows[author]
        start, end = [r["start_page"], r["start_pos"] + by], [r["end_page"], r["end_pos"]]
        with db.db_session() as conn:
            text = passage_text(load_pages(conn, r["document_id"], start[0], end[0]), tuple(start), tuple(end))
        self.assertNotEqual(text, r["quote_passage"])
        return self.ask("resize", author, passage={"start": start, "end": end, "text": text, "was": r["quote_passage"], "printed": "1"}, **more)

    def bring(self, *requests, at=None, status=200):
        self.turn += 1
        renoted = [r for r in requests if r["what"] == "note"]
        said = {"requests": [r for r in requests if r not in renoted], **({"renoted": renoted} if renoted else {})}
        return self.call("POST", "/api/tablet/requests", {"format": 1, "at": at or f"2026-03-01T11:00:{self.turn:02}Z", **said}, status=status)

    def apply(self):
        return self.call("POST", "/api/tablet/requests/apply")

    def choose(self, request, side, status=200):
        return self.call("POST", f"/api/tablet/requests/{request['id']}/choose", {"side": side}, status=status)

    def outcomes(self):
        with db.db_session() as conn:
            return {r["id"]: r["outcome"] for r in conn.execute("SELECT id, outcome FROM tablet_requests WHERE work_id = ?", (self.id,))}

    def review(self, author):
        return self.cited(author)["review"]

    def test_ten_corrections_arrive_and_one_is_undone(self):
        others = ["Ana Prado", "Bento Lima", "Carla Nunes", "Elisa Rocha", "Fábio Dias"]
        rest = [a for a in self.rows if a not in others]
        requests = [
            self.ask("confirm", "Ana Prado"), self.ask("reject", "Bento Lima"), self.ask("update", "Carla Nunes", cited={"author": "x", "title": "Comedy on Stage", "work": corpus.STAGE}),
            self.ask("update", "Elisa Rocha", cited={"author": "Eva Luz", "title": "A terra", "year": 2001, "key": "ZOTERO01"}),
            self.ask("update", "Fábio Dias", cited={"author": "Arquivo", "title": "Ofício 3", "kind": "archive"}), *(self.ask("confirm", a) for a in rest),
        ]
        self.assertEqual(len(requests), 10)
        got = self.bring(*requests)
        self.assertEqual((len(got["items"]), {i["state"] for i in got["items"]}, got["done"]), (10, {"ready"}, []))
        self.assertEqual(self.call("GET", "/api/tablet")["asked"], 10)
        self.assertEqual({c["review"] for c in self.work()["citations"]}, {""}, "nothing changes before the user says so")

        got = self.apply()
        self.assertEqual((got["applied"], got["items"], len(got["done"])), (10, [], 10))
        self.assertEqual(self.call("GET", "/api/tablet")["asked"], 0)
        now = self.work()["citations"]
        self.assertEqual((len(now), {c["review"] for c in now}), (9, {"confirmed", "corrected"}))
        hale = self.cited("David Hale")
        self.assertEqual((hale["cited_work_id"], hale["cited_title"], hale["cited_thinker_id"]), (corpus.STAGE, "Comedy on Stage", corpus.HALE))
        self.assertEqual((self.cited("Eva Luz")["cited_zotero_key"], self.cited("Arquivo")["cited_kind"]), ("ZOTERO01", "archive"))

        # The tablet says all again until a package tells it that they were dealt with.
        self.assertEqual(self.bring(*requests)["items"], [])
        lima = next(d for d in got["done"] if d["what"] == "reject")
        self.assertEqual((lima["was"]["author"], lima["now"]), ("Bento Lima", None))
        self.call("POST", f"/api/corrections/{lima['edit_id']}/undo")
        self.assertEqual(self.review("Bento Lima"), "")
        got = self.bring(*requests)
        self.assertEqual((got["items"], len(got["done"])), ([], 9), "what was undone here does not come back")

    def test_they_are_found_after_a_new_reading(self):
        requests = [self.ask("confirm", "Ana Prado"), self.ask("reject", "Bento Lima"), self.ask("update", "Elisa Rocha", cited={"author": "Eva Luz", "title": "A terra"})]
        self.read_again(files.book("Uma frase nova no começo do livro.", first_page=True))
        with db.db_session() as conn:
            conn.execute("UPDATE documents SET zotero_key = 'ATTACH01' WHERE id = ?", (self.doc,))
        self.bring(*requests)
        self.assertEqual(self.apply()["applied"], 3)
        self.assertEqual((self.review("Ana Prado"), self.review("Eva Luz"), "Bento Lima" in self.names()), ("confirmed", "corrected", False))

    def test_one_that_does_not_fit_waits_for_the_user(self):
        prado, lima, rocha, dias = (self.cited(a)["id"] for a in ("Ana Prado", "Bento Lima", "Elisa Rocha", "Fábio Dias"))
        self.call("PATCH", f"/api/citations/{prado}", {"cited_author_name": "Ana P. Prado", "cited_title": "Outro livro"})
        self.call("POST", f"/api/citations/{lima}/confirm")
        self.call("POST", f"/api/citations/{rocha}/reject")
        self.call("POST", f"/api/citations/{dias}/confirm")
        ana, bento, elisa, fabio, gone = (
            self.ask("confirm", "Ana Prado"), self.ask("reject", "Bento Lima"), self.ask("confirm", "Elisa Rocha"), self.ask("confirm", "Fábio Dias"), self.ask("reject", "Elisa Rocha"),
        )
        got = self.bring(ana, bento, elisa, fabio)
        self.assertEqual([(i["id"], i["state"], i["missing"], [r["author"] for r in i["changed"]]) for i in got["items"]], [
            (ana["id"], "choose", 0, ["Ana P. Prado"]), (bento["id"], "choose", 0, ["Bento Lima"]), (elisa["id"], "choose", 1, []),
        ])
        self.assertEqual(self.outcomes(), {fabio["id"]: "same"}, "it was already so")
        got = self.apply()
        self.assertEqual((got["applied"], len(got["items"])), (0, 3))
        self.assertEqual(len(self.names()), 9)

        self.choose(ana, "tablet")
        self.assertEqual((self.review("Ana Prado"), self.cited("Ana Prado")["id"]), ("corrected", prado))
        self.choose(bento, "here")
        self.assertEqual(self.review("Bento Lima"), "confirmed")
        self.assertIn("não está mais aqui", self.choose(elisa, "tablet", status=400)["detail"])
        self.assertEqual(self.choose(elisa, "here")["items"], [])
        self.assertIn("já foi resolvida", self.choose(elisa, "here", status=400)["detail"])
        self.assertEqual({k: v for k, v in self.outcomes().items() if v != "same"}, {ana["id"]: "applied", bento["id"]: "refused", elisa["id"]: "refused"})
        self.assertEqual(self.bring(gone)["items"], [], "it was rejected here too")

    def test_many_at_once_are_one_correction(self):
        some = ["Ana Prado", "Bento Lima", "Carla Nunes"]
        r = self.ask("update", *some, cited={"author": "Eva Luz", "title": "A terra"})
        self.call("POST", f"/api/citations/{self.cited('Bento Lima')['id']}/confirm")
        [item] = self.bring(r)["items"]
        self.assertEqual((item["state"], item["count"], item["fits"], item["changed_count"]), ("choose", 3, 2, 1))
        [done] = self.choose(r, "here")["done"]
        self.assertEqual((done["count"], self.names().count("Eva Luz"), self.review("Bento Lima")), (2, 2, "confirmed"))
        self.call("POST", f"/api/corrections/{done['edit_id']}/undo")
        self.assertEqual(self.names(), sorted(files.AUTHORS))
        again = self.ask("update", *some, cited={"author": "Eva Luz", "title": "A terra"})
        self.bring(again)
        self.choose(again, "tablet")
        self.assertEqual(self.names().count("Eva Luz"), 3)

    def test_what_was_taken_back_there_is_undone_here(self):
        first, never = self.ask("reject", "Ana Prado"), self.ask("reject", "Bento Lima")
        self.bring(first)
        self.apply()
        self.assertNotIn("Ana Prado", self.names())
        # The user changed their mind: it is a citation, and of another work.
        then = self.ask("update", "Ana Prado", cited={"author": "Eva Luz", "title": "A terra"})
        back = {**first, "withdrawn": True}
        got = self.bring(then, back, {**never, "withdrawn": True})
        self.assertEqual([(i["id"], i["state"]) for i in got["items"]][0], (back["id"], "undo"))
        self.assertEqual(self.call("GET", "/api/tablet")["asked"], 2)
        got = self.apply()
        self.assertEqual((got["applied"], got["items"], [d["now"]["author"] for d in got["done"]]), (2, [], ["Eva Luz"]))
        self.assertEqual(self.outcomes(), {first["id"]: "withdrawn", never["id"]: "withdrawn", then["id"]: "applied"})
        self.assertIn("Bento Lima", self.names())
        # Corrected again here, it cannot be undone from there.
        c = self.cited("Eva Luz")
        self.call("PATCH", f"/api/citations/{c['id']}", {"cited_author_name": "Eva da Luz"})
        back = {**then, "withdrawn": True}
        self.bring(back)
        [item] = self.apply()["items"]
        self.assertEqual((item["state"], "corrigida de novo" in item["problem"]), ("choose", True))
        self.assertIn("corrigida de novo", self.choose(back, "tablet", status=400)["detail"])
        self.assertEqual(self.choose(back, "here")["items"], [])
        self.assertIn("Eva da Luz", self.names())

    def test_a_passage_changes_apart_from_the_work(self):
        moved, other = self.move("Ana Prado", 3), self.ask("update", "Ana Prado", cited={"author": "Eva Luz", "title": "A terra"})
        was, text = moved["passage"]["was"], moved["passage"]["text"]
        [item] = self.bring(moved)["items"]
        self.assertEqual((item["state"], item["passage"]), ("ready", {"was": was, "text": text}))
        got = self.apply()
        self.assertEqual((got["applied"], got["done"][0]["what"], got["done"][0]["now"]["quote_passage"]), (1, "resize", text))
        c = self.cited("Ana Prado")
        self.assertEqual((c["quote_passage"], c["start_pos"], c["review"]), (text, moved["passage"]["start"][1], "corrected"))
        # The tablet still has the package of before: what it says of the work fits all the same.
        self.assertEqual([i["state"] for i in self.bring(moved, other)["items"]], ["ready"])
        self.apply()
        self.assertEqual(self.cited("Eva Luz")["quote_passage"], text)
        # And the passage goes back although the work was corrected after it. Then another one comes in its place.
        again = self.move("Ana Prado", 5)
        self.bring({**moved, "withdrawn": True}, other, again)
        got = self.apply()
        self.assertEqual((got["applied"], got["items"]), (2, []))
        c = self.cited("Eva Luz")
        self.assertEqual((c["quote_passage"], c["cited_title"]), (again["passage"]["text"], "A terra"))
        self.bring({**again, "withdrawn": True}, other)
        self.apply()
        self.assertEqual(self.cited("Eva Luz")["quote_passage"], was)

    def renote(self, author, **wish):
        return self.ask("note", author, note={**wish, "was": self.rows[author]["note_text"]})

    def test_a_note_changes_apart_from_the_work_and_the_passage(self):
        note, moved, yes = self.renote("Ana Prado", number="1", text="Ana  Prado, O livro certo"), self.move("Ana Prado", 3), self.ask("confirm", "Ana Prado")
        got = self.bring(yes, moved, note)
        self.assertEqual({(i["what"], i["state"]) for i in got["items"]}, {("note", "ready"), ("resize", "ready"), ("confirm", "ready")})
        [item] = [i for i in got["items"] if i["what"] == "note"]
        self.assertEqual((item["was"]["note_text"], item["note"]), (self.rows["Ana Prado"]["note_text"], {"number": "1", "text": "Ana Prado, O livro certo"}))
        self.assertEqual(self.apply()["applied"], 3)
        c = self.cited("Ana Prado")
        self.assertEqual((c["note_text"], c["quote_passage"], c["review"]), ("[1] Ana Prado, O livro certo", moved["passage"]["text"], "corrected"))
        self.assertEqual(self.bring(yes, moved, note)["items"], [])
        # What is said later of the work still finds the citation as the package had it.
        self.assertEqual([i["state"] for i in self.bring(self.ask("confirm", "Bento Lima"), note)["items"]], ["ready"])

    def test_a_note_joined_there_is_joined_here_and_taken_back(self):
        joined = self.renote("David Hale", join="after")
        got = self.bring(joined)
        self.assertEqual((got["items"][0]["state"], got["items"][0]["note"]), ("ready", {"join": "after"}))
        got = self.apply()
        self.assertEqual((got["done"][0]["what"], "Elisa Rocha" in got["done"][0]["now"]["note_text"]), ("note", True))
        self.assertEqual(self.cited("Elisa Rocha")["note_id"], self.cited("David Hale")["note_id"])
        self.bring({**joined, "withdrawn": True})
        self.apply()
        self.assertEqual(self.cited("David Hale")["note_text"], self.rows["David Hale"]["note_text"])
        self.assertNotEqual(self.cited("Elisa Rocha")["note_id"], self.cited("David Hale")["note_id"])

    def test_a_note_that_changed_here_is_for_the_user_to_choose(self):
        self.call("PATCH", f"/api/citations/{self.rows['David Hale']['id']}/note", {"number": "4", "text": "O que está aqui"})
        note, same = self.renote("David Hale", number="4", text="O que veio de lá"), self.renote("David Hale", number="4", text="O que está aqui")
        self.assertEqual(self.bring(same)["items"], [], "it is already so")
        [item] = self.bring(note)["items"]
        self.assertEqual((item["state"], item["changed"][0]["note_text"]), ("choose", "[4] O que está aqui"))
        self.assertEqual(self.choose(note, "tablet")["items"], [])
        self.assertEqual(self.cited("David Hale")["note_text"], "[4] O que veio de lá")

    def notes(self):
        with db.db_session() as conn:
            return {n["number"]: n for n in note_edits.notes_of(conn, self.doc)}

    def drag(self, author, begins, ends, number, more=None):
        """The note goes from some words of the notes to others, as the handles of the tablet leave it: its number, if it was taken, is not in its text."""
        with db.db_session() as conn:
            pages = load_pages(conn, self.doc)
            page = pages[next(iter(self.notes().values()))["start_page"] - 1]
            a = page.text.index(begins)
            start, end = (page.num, a), (page.num, page.text.index(ends, a) + len(ends))
            return self.renote(author, **{"number": number, "text": note_edits.words(pages, start, end), "start": start, "end": end, **(more or {})})

    def test_a_note_dragged_there_has_its_place_here(self):
        was = self.notes()
        note = self.drag("David Hale", "David Hale", "Elisa Rocha,", "4")
        got = self.bring(note)
        self.assertEqual((got["items"][0]["state"], got["items"][0]["note"]), ("ready", {"number": "4", "text": note["note"]["text"]}))
        self.assertEqual(self.apply()["applied"], 1)
        now, hale = self.notes(), self.cited("David Hale")
        self.assertEqual((hale["note_text"], hale["note_id"], hale["review"]), (f"[4] {note['note']['text']}", now["4"]["id"], ""))
        self.assertTrue(now["4"]["text"].endswith("Elisa Rocha,"))
        self.assertEqual([now["4"]["end_page"], now["4"]["end_pos"]], list(note["note"]["end"]))
        # The one that began inside it is of it now, as when it is dragged here.
        self.assertEqual((list(now), self.cited("Elisa Rocha")["note_id"]), ([n for n in was if n != "5"], now["4"]["id"]))
        self.assertEqual(self.bring(note)["items"], [])
        self.read_again()
        self.assertEqual((self.notes()["4"]["text"], "5" in self.notes()), (note["note"]["text"], False), "it lasts")
        with db.db_session() as conn:
            conn.execute("UPDATE documents SET zotero_key = 'ATTACH01' WHERE id = ?", (self.doc,))
        self.bring({**note, "withdrawn": True})
        self.apply()
        self.assertEqual({k: n["text"] for k, n in self.notes().items()}, {k: n["text"] for k, n in was.items()})

    def test_the_number_typed_there_counts_and_lasts(self):
        note = self.drag("David Hale", "David Hale", "(Rio", "44")
        self.bring(note)
        self.apply()
        for _ in range(2):
            now = self.notes()
            self.assertEqual((self.cited("David Hale")["note_text"], now["44"]["text"], "4" in now), (f"[44] {note['note']['text']}", note["note"]["text"], False))
            self.assertEqual([now["44"]["end_page"], now["44"]["end_pos"]], list(note["note"]["end"]))
            self.read_again()

    def test_a_number_read_there_tells_which_note_it_is(self):
        """The beginning of the note was dragged up to where another one begins, with its number."""
        note = self.drag("David Hale", "Carla Nunes", "1984), 40.", "3")
        self.bring(note)
        self.apply()
        now = self.notes()
        self.assertEqual((now["3"]["text"], "4" in now, self.cited("David Hale")["note_id"], self.cited("Carla Nunes")["note_id"]), (note["note"]["text"], False, now["3"]["id"], now["3"]["id"]))

    def test_a_note_inside_another_is_taken_out_of_it(self):
        self.read_again(book({5: ["5. Elisa Rocha, Livro 5 do som (Rio: Editora, 1985), 50. 6. Fábio Dias,", "Livro 6 do som (Rio: Editora, 1986), 60."], 6: []}))
        with db.db_session() as conn:
            self.rows = {r["cited_author_name"]: dict(r) for r in conn.execute("SELECT * FROM citation_events WHERE citing_work_id = ?", (self.id,))}
        self.assertNotIn("6", self.notes())
        self.bring(self.drag("Fábio Dias", "Fábio Dias", "1986), 60.", "6"))
        self.assertEqual(self.apply()["applied"], 1)
        now = self.notes()
        self.assertEqual((now["5"]["text"], now["6"]["text"]), ("Elisa Rocha, Livro 5 do som (Rio: Editora, 1985), 50.", "Fábio Dias, Livro 6 do som (Rio: Editora, 1986), 60."))
        self.assertEqual((self.cited("Elisa Rocha")["note_id"], self.cited("Fábio Dias")["note_id"]), (now["5"]["id"], now["6"]["id"]))

    def test_a_place_that_does_not_say_the_same_here_gives_only_its_words(self):
        was = self.notes()
        for more in ({"text": "David Hale, O que se lia lá"}, {"end": [900, 3]}, {"start": [0, 0]}, {"end": [1, 0]}):
            note = self.drag("David Hale", "David Hale", "(Rio", "4", {"text": "David Hale, O que se lia lá", **more})
            self.bring(note)
            self.assertEqual(self.apply()["applied"], 1)
            now = self.notes()
            self.assertEqual((now["4"]["text"], now["4"]["end_pos"], list(now)), ("David Hale, O que se lia lá", was["4"]["end_pos"], list(was)), more)
            self.bring({**note, "withdrawn": True})
            self.apply()
        self.assertEqual(self.notes(), was)

    def test_a_correction_of_a_note_says_what_is_wanted(self):
        self.bring(self.renote("David Hale", number="4"), status=400)
        self.bring({**self.renote("David Hale", number="4", text="x"), "of": []}, status=400)

    def test_a_passage_and_a_rejection_come_together(self):
        moved, no = self.move("Ana Prado", 3), self.ask("reject", "Ana Prado")
        self.bring(no, moved)
        self.assertEqual(self.apply()["applied"], 2)
        self.assertNotIn("Ana Prado", self.names())
        self.assertEqual(self.bring(no, moved)["items"], [])

    def test_a_passage_that_changed_here_is_for_the_user_to_choose(self):
        moved, r = self.move("Ana Prado", 3), self.rows["Ana Prado"]
        self.call("PUT", f"/api/citations/{r['id']}/passage", {"document_id": r["document_id"], "start": [r["start_page"], r["start_pos"] + 6], "end": [r["end_page"], r["end_pos"]]})
        [item] = self.bring(moved, self.ask("confirm", "Ana Prado"))["items"]
        self.assertEqual((item["what"], item["state"], len(item["changed"])), ("resize", "choose", 1), "the other is already so: who changed it has looked at it")
        self.assertEqual(self.choose(moved, "tablet")["items"], [])
        self.assertEqual(self.cited("Ana Prado")["quote_passage"], moved["passage"]["text"])

    def test_a_passage_is_found_where_the_text_is_now(self):
        moved, lost = self.move("Carla Nunes", 3), self.move("Bento Lima", 3)
        lost["passage"]["text"] = "Nada disto está no livro que foi lido."
        self.read_again(files.book("Uma frase nova no começo do livro.", first_page=True))
        with db.db_session() as conn:
            conn.execute("UPDATE documents SET zotero_key = 'ATTACH01' WHERE id = ?", (self.doc,))
        self.bring(moved, lost)
        got = self.apply()
        self.assertEqual((got["applied"], [(i["what"], i["state"]) for i in got["items"]]), (1, [("resize", "choose")]))
        self.assertIn("Não encontrei este trecho", got["items"][0]["problem"])
        self.assertEqual(self.cited("Carla Nunes")["quote_passage"], moved["passage"]["text"])
        self.bring({**moved, "passage": None}, status=400)

    def create(self, author, made, title="A terra", by=0, **more):
        """A citation of another work, made in the tablet over the passage of one that is here, `by` letters after its beginning."""
        r = self.rows["Ana Prado"]
        start, end = [r["start_page"], r["start_pos"] + by], [r["end_page"], r["end_pos"]]
        with db.db_session() as conn:
            text = passage_text(load_pages(conn, r["document_id"], start[0], end[0]), tuple(start), tuple(end))
        cited = {"author": author, "title": title, "year": 2001, "kind": "work", "key": "", "work": None}
        return self.ask("create", made=made, passage={"start": start, "end": end, "text": text, "was": "", "printed": "11"}, **{"cited": cited, **more})

    def test_a_citation_made_there_is_made_here(self):
        new, known = self.create("Eva Luz", -7, by=3), self.create("x", -8, title="Comedy on Stage", cited={"author": "x", "title": "Comedy on Stage", "work": corpus.STAGE})
        got = self.bring(new, known)
        self.assertEqual([(i["what"], i["state"], i["count"], i["was"]["author"], i["was"]["printed_page"]) for i in got["items"]], [("create", "ready", 1, "Eva Luz", "11"), ("create", "ready", 1, "x", "11")])
        got = self.apply()
        self.assertEqual((got["applied"], got["items"], {(d["what"], d["count"]) for d in got["done"]}), (2, [], {("create", 1)}))
        c, prado = self.cited("Eva Luz"), self.cited("Ana Prado")
        self.assertEqual((c["quote_passage"], c["review"], c["start_pos"], c["note_id"]), (new["passage"]["text"], "created", new["passage"]["start"][1], prado["note_id"]))
        self.assertEqual(self.cited("David Hale")["cited_thinker_id"], corpus.HALE)
        self.assertEqual(len(self.names()), 12)
        self.assertEqual((self.bring(new, known)["items"], len(self.names())), ([], 12), "it is not made twice")
        # It is not of the tablet alone any more: a new reading keeps it, and what is said of it there finds it.
        self.read_again(files.book("Uma frase nova no começo do livro.", first_page=True))
        with db.db_session() as conn:
            conn.execute("UPDATE documents SET zotero_key = 'ATTACH01' WHERE id = ?", (self.doc,))
            self.rows = {r["cited_author_name"]: dict(r) for r in conn.execute("SELECT * FROM citation_events WHERE citing_work_id = ?", (self.id,))}
        self.assertEqual([i["state"] for i in self.bring(new, known, self.ask("reject", "Eva Luz"))["items"]], ["ready"])
        self.apply()
        self.assertNotIn("Eva Luz", self.names())

    def test_one_made_there_changes_there_and_goes_away(self):
        first = self.create("Eva Luz", -7)
        self.bring(first)
        self.apply()
        back, then = {**first, "withdrawn": True}, self.create("Eva da Luz", -7, by=3)
        self.assertEqual([i["state"] for i in self.bring(back, then)["items"]], ["undo", "ready"])
        self.assertEqual((self.apply()["items"], "Eva Luz" in self.names(), self.cited("Eva da Luz")["quote_passage"]), ([], False, then["passage"]["text"]))
        # The same again, as after undoing there: what is about to be undone does not count as being here.
        same = self.create("Eva da Luz", -7, by=3)
        self.bring(back, {**then, "withdrawn": True}, same)
        self.assertEqual((self.apply()["items"], self.names().count("Eva da Luz")), ([], 1))
        self.bring(back, {**then, "withdrawn": True}, {**same, "withdrawn": True})
        self.apply()
        self.assertEqual(self.names(), sorted(files.AUTHORS))

    def test_one_made_there_that_changed_on_both_sides_is_for_the_user_to_choose(self):
        for side, name, count in (("tablet", "Eva da Luz", 11), ("here", "Eva L.", 11)):
            made = -20 - count - len(side)
            first = self.create("Eva Luz", made)
            self.bring(first)
            self.apply()
            self.call("PATCH", f"/api/citations/{self.cited('Eva Luz')['id']}", {"cited_author_name": "Eva L.", "cited_title": "A terra"})
            back, then = {**first, "withdrawn": True}, self.create("Eva da Luz", made, by=3)
            self.bring(back, then)
            got = self.apply()
            self.assertEqual([(i["id"], i["state"], [c["author"] for c in i["changed"]]) for i in got["items"]], [(then["id"], "choose", ["Eva L."])], "one question, and not two citations")
            self.assertEqual(self.choose(then, side)["items"], [])
            self.assertEqual((self.cited(name)["review"], len(self.names())), ("created", count))
            self.assertEqual((self.bring(back, then)["items"], self.call("GET", "/api/tablet")["asked"]), ([], 0))
            self.call("POST", f"/api/citations/{self.cited(name)['id']}/reject")

    def test_one_made_there_and_rejected_here_may_come_back(self):
        first = self.create("Eva Luz", -7)
        self.bring(first)
        self.apply()
        self.call("POST", f"/api/citations/{self.cited('Eva Luz')['id']}/reject")
        self.assertEqual(self.bring(first)["items"], [])
        then = self.create("Eva da Luz", -7)
        self.bring({**first, "withdrawn": True}, then)
        [item] = self.apply()["items"]
        self.assertEqual((item["state"], item["missing"]), ("choose", 1))
        self.assertEqual(self.choose(then, "tablet")["items"], [])
        self.assertEqual(self.names().count("Eva da Luz"), 1)

    def test_one_made_there_that_the_program_found_too_is_confirmed(self):
        r = self.rows["Ana Prado"]
        own = self.create("Ana Prado", -7, cited={"author": "Ana Prado", "title": r["cited_title"], "year": r["cited_year"]})
        self.bring(own)
        self.apply()
        self.assertEqual((self.names().count("Ana Prado"), self.review("Ana Prado")), (1, "confirmed"))

    def test_one_made_there_needs_its_passage(self):
        lost = self.create("Eva Luz", -7)
        lost["passage"]["text"] = "Nada disto está no livro que foi lido."
        self.bring(lost)
        [item] = self.apply()["items"]
        self.assertEqual((item["state"], "Crie a citação aqui" in item["problem"]), ("choose", True))
        self.assertEqual(self.choose(lost, "here")["items"], [])
        for wrong in ({"passage": None}, {"cited": None}, {"made": None}, {"of": [self.name("Ana Prado")]}):
            self.bring({**lost, **wrong}, status=400)

    def test_only_the_last_file_counts_and_what_is_not_one_is_refused(self):
        r = self.ask("confirm", "Ana Prado")
        self.assertEqual(len(self.bring(r, at="2026-04-01T00:00:00Z")["items"]), 1)
        self.assertEqual(len(self.bring(at="2026-03-01T00:00:00Z")["items"]), 1, "an older one")
        self.assertEqual(self.bring(at="2026-05-01T00:00:00Z")["items"], [])
        self.call("POST", "/api/tablet/requests", {"a": 1}, status=400)
        self.call("POST", "/api/tablet/requests", {"format": 2, "requests": []}, status=400)
        self.bring({**r, "what": "update"}, at="2026-06-01T00:00:00Z", status=400)
        [item] = self.bring({**r, "about": {**r["about"], "attachment": "ANOTHER1"}}, at="2026-06-01T00:00:00Z")["items"]
        self.assertEqual((item["state"], self.apply()["applied"]), ("nowhere", 0))
        self.choose(r, "tablet", status=400)

    def test_one_reference_with_two_works_is_two_citations(self):
        c = self.cited("Ana Prado")
        self.call("POST", f"/api/citations/{c['id']}/split", {})
        with db.db_session() as conn:
            conn.execute("UPDATE citation_events SET review = '' WHERE citing_work_id = ?", (self.id,))
            conn.execute("DELETE FROM citation_edits WHERE work_id = ?", (self.id,))
        twins = self.ask("reject", "Ana Prado"), self.ask("confirm", "Ana Prado")
        self.bring(*twins)
        self.assertEqual(self.apply()["applied"], 2)
        self.assertEqual((self.names().count("Ana Prado"), self.review("Ana Prado")), (1, "confirmed"))


if __name__ == "__main__":
    unittest.main()
