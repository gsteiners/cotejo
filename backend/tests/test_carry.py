"""What the user did over the old text of a scan goes to the new one, by the place in the page: the old text here has hardly a letter in its place."""

import json
import re
import unittest
from collections import Counter

import pymupdf

from app import db
from app.services import ai_review, carry, corrections, reviewing
from app.services.ai_reader import key_of
from app.services.pages import passage_text
from app.services.pdf import read_pdf
from tests import files
from tests.test_checking import CheckingCase
from tests.test_citations import LONG, WORDS
from tests.test_pdf_pictures import CAPTION
from tests.test_pdf_pictures import book as pictured
from tests.test_reader import ReaderCase, saved

GOOD = files.book()
OLD = files.retold(GOOD)


def said(n):
    """The passage of a note of `files.book`, in the good text."""
    return f"A frase de número {n} trata do trabalho em cena, como mostrou {files.AUTHORS[n - 1].split()[-1]}."


def note(n):
    return f"[{n}] {files.AUTHORS[n - 1]}, Livro {n} do som (Rio: Editora, {1980 + n}), {n}0."


def blind(*lines):
    """The good text, in which a new reading saw nothing in some lines, given by their page and how they begin."""
    doc = pymupdf.open(stream=GOOD, filetype="pdf")
    for num, words in lines:
        r = doc[num - 1].search_for(words)[0]
        doc[num - 1].add_redact_annot(pymupdf.Rect(0, r.y0 + 3, 420, r.y1 - 3))
        doc[num - 1].apply_redactions()
    return doc.tobytes()


def over_picture(pdf, read=files.misread):
    """The same as `files.retold`, with the pictures and the drawings of the pages."""
    doc, there = pymupdf.open(stream=pdf, filetype="pdf"), pymupdf.open(stream=files.retold(pdf, read), filetype="pdf")
    for page, text in zip(doc, there):
        page.add_redact_annot(page.rect)
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
        page.show_pdf_page(page.rect, there, text.number)
    return doc.tobytes()


class TestOver(unittest.TestCase):
    """The places alone, from one text to another."""

    def pair(self, good, read=files.misread, **more):
        self.new = read_pdf(saved(files.pdf_pages(good, **more), ".pdf"))["pages"]
        self.old = read_pdf(saved(files.retold(files.pdf_pages(good, **more), read), ".pdf"))["pages"]
        return carry.over(self.old, self.new)

    TEXT = [["O pano subia devagar, e a plateia", "esperava em silêncio pela cena de aber-", 'tura. Depois, "tudo" seguiu como antes', "na casa que o público enchia."], ["O maestro chegou atrasado naquela", "noite, e ninguém na sala reparou", "nele. A orquestra começou sozinha."]]

    def carried(self, over, words, upto=None):
        """What is, in the new text, where the old one has what a bad reading makes of these words."""
        def at(word, after=0):
            return next((p.num, i) for p in self.old if (i := p.text.find(files.misread(word), after)) >= 0)

        start, (num, last) = at(words), at(upto or words)
        place = over.place(start, (num, last + len(upto or words)))
        return place and passage_text(self.new, *place)

    def test_passages(self):
        over = self.pair(self.TEXT)
        for words, upto in (("subia devagar", None), ("silêncio", "tura"), ("plateia", "público"), ("casa que", "noite"), ("esperava", "sozinha")):
            whole = " ".join(" ".join(p) for p in self.TEXT).replace("aber- tura", "abertura")
            expected = whole[whole.index(words):whole.index("abertura" if upto == "tura" else upto or words) + len("abertura" if upto == "tura" else upto or words)]
            self.assertEqual(self.carried(over, words, upto), expected)

    def test_the_signs_at_the_ends(self):
        over = self.pair(self.TEXT)
        self.assertEqual(self.carried(over, "devagar"), "devagar", "without the comma, as it was")
        self.assertEqual(self.carried(over, "devagar,"), "devagar,")
        self.assertEqual(self.carried(over, "tudo"), "tudo")

    def test_a_place_that_nothing_was_read_in(self):
        over = self.pair(self.TEXT)
        self.assertIsNone(over.place((1, 5), (1, 5)))
        self.assertIsNone(over.place((9, 0), (9, 5)))
        self.new = read_pdf(saved(files.retold(files.pdf_pages(self.TEXT), lambda w: "" if w in ("esperava", "em", "silêncio", "pela", "cena", "de", "aber-") else w), ".pdf"))["pages"]
        self.assertIsNone(self.carried(carry.over(self.old, self.new), "silêncio"))

    def test_words_joined_or_cut_by_the_bad_reading(self):
        # One old word where there are two now, and signs that are in only one of them.
        over = self.pair(self.TEXT, lambda w: files.misread(w).replace(",", ";;"))
        self.assertEqual(over.place((1, 0), (1, 1)), ((1, 0), (1, 1)))
        a = self.old[0].text.index(files.misread("devagar"))
        self.assertEqual(passage_text(self.new, *over.place((1, a), (1, a + len("devagar;;")))), "devagar,")

    def test_another_picture_is_not_the_same_page(self):
        old = read_pdf(saved(OLD, ".pdf"))["pages"]
        for other in (files.book(first_page=True), files.long_book(5)):
            self.assertIsNone(carry.over(old, read_pdf(saved(other, ".pdf"))["pages"]))
        one_more = carry.over(old, read_pdf(saved(files.book("Uma frase nova no começo do livro."), ".pdf"))["pages"])
        self.assertIsNone(one_more.place((1, 25), (1, 60)), "in the page where everything moved, nobody knows by the place")
        self.assertIsNotNone(one_more.place((2, 25), (2, 60)))
        self.assertIsNone(carry.over(old, old), "nothing changed")
        self.assertIsNone(carry.over([], old))
        turned = read_pdf(saved(files.pdf_pages(self.TEXT, rotation=90), ".pdf"))["pages"]
        self.assertIsNone(carry.over(read_pdf(saved(files.pdf_pages(self.TEXT), ".pdf"))["pages"], turned))


class CarryCase(ReaderCase):
    def setUp(self):
        super().setUp()
        self.read_again(OLD)

    def of(self, n):
        """The citations of a note, by its number, which the old text has too. In it the first of each page has more than its sentence."""
        return [c for c in self.work()["citations"] if c["note_text"].startswith(f"[{n}]")]

    def one(self, n):
        found = self.of(n)
        self.assertEqual(len(found), 1, [c["note_text"] for c in found])
        return found[0]

    def undo(self, edit):
        return self.call("POST", f"/api/corrections/{edit['edit_id']}/undo")

    def tally(self, **other):
        """How many citations there are of each note: one, but where a test says something else (`n3=2`)."""
        expected = {str(n): 1 for n in range(1, 11)} | {k[1:]: v for k, v in other.items()}
        self.assertEqual(Counter(re.match(r"\[(\d+)\]", c["note_text"])[1] for c in self.work()["citations"]), {k: v for k, v in expected.items() if v})

    def settled(self, c, passage, n):
        """That a citation is whole in the new text."""
        self.assertEqual((c["quote_passage"], re.sub(r"(?<=\.)\d+", "", self.shown(c))), (passage, passage))
        self.assertEqual((c["note_text"], bool(c["note_id"])), (note(n), True))
        self.assertIn("Livro", json.loads(self.row(c["id"])["origins_json"])[0]["raw"])

    def row(self, event_id):
        with db.db_session() as conn:
            return dict(conn.execute("SELECT * FROM citation_events WHERE id = ?", (event_id,)).fetchone())


class TestCitations(CarryCase):
    def test_the_old_text_is_as_bad_as_it_should_be(self):
        c = self.one(1)
        self.assertNotEqual(corrections.fold(c["quote_passage"]), corrections.fold(said(1)))
        old, new = json.loads(self.row(c["id"])["origins_json"])[0], {"page": 5, "pos": 0, "note": "1", "raw": note(1)[4:]}
        self.assertEqual(corrections.how_alike(old, new, c), 0, "by the letters it would be another")

    def test_confirmed_and_corrected(self):
        one, two = self.one(3), self.one(2)
        first = self.call("POST", f"/api/citations/{one['id']}/confirm")
        second = self.call("PATCH", f"/api/citations/{two['id']}", {"cited_author_name": "Bento Lima", "cited_title": "Livro 2 do som", "cited_year": 1982})
        self.read_again(GOOD)
        self.tally()
        now = self.one(3), self.one(2)
        self.assertEqual([(c["id"], c["review"]) for c in now], [(one["id"], "confirmed"), (two["id"], "corrected")])
        for n, c in zip((3, 2), now):
            self.settled(c, said(n), n)
        self.assertEqual(self.row(two["id"])["context_after"][:17], "A frase de número")
        # The text in which they were made is gone, and what they give back is of the new one.
        for edit, c, n in ((second, two, 2), (first, one, 3)):
            back = self.undo(edit)["changed"][0]
            self.assertEqual((back["id"], back["review"], back["cited_author_name"]), (c["id"], "", files.AUTHORS[n - 1]))
            self.settled(back, said(n), n)
        before = self.names()
        self.read_again()
        self.assertEqual((self.names(), before), (sorted(files.AUTHORS),) * 2)

    def test_a_later_reading_changes_nothing_more(self):
        self.call("POST", f"/api/citations/{self.one(3)['id']}/confirm")
        self.call("POST", f"/api/citations/{self.one(2)['id']}/reject")
        self.read_again(GOOD)
        keep = ("id", "quote_passage", "start_pos", "end_pos", "note_text", "review")
        before = {c["note_text"]: [c[k] for k in keep[1:]] for c in self.work()["citations"]}
        self.read_again()
        self.assertEqual({c["note_text"]: [c[k] for k in keep[1:]] for c in self.work()["citations"]}, before)
        self.read_again(OLD)  # and back, as when the user puts the first file again
        self.tally(n2=0)
        self.assertEqual(corrections.fold(self.one(3)["quote_passage"]), corrections.fold(files.misread(said(3))))

    def test_resized(self):
        c, url = self.one(5), "/api/citations/{}/passage"
        text = self.call("GET", f"/api/documents/{self.doc}/pages/2")["text"]
        end = text.index(files.misread("trata"), text.index("6")) + len("trata")
        edit = self.call("PUT", url.format(c["id"]), {"document_id": self.doc, "start": [2, c["start_pos"]], "end": [2, end]})
        self.read_again(GOOD)
        self.tally()
        self.settled(self.one(5), said(5) + " A frase de número 6 trata", 5)
        self.settled(self.undo(edit)["changed"][0], said(5), 5)

    def test_split_and_merged(self):
        c = self.one(5)
        text = self.call("GET", f"/api/documents/{self.doc}/pages/2")["text"]
        split = self.call("POST", f"/api/citations/{c['id']}/split", {"at": [2, text.index(files.misread("trata"), c["start_pos"])]})
        self.assertEqual(len(split["changed"]), 2)
        merged = self.call("POST", f"/api/citations/{self.one(2)['id']}/merge", {"other_id": self.one(3)["id"]})
        self.read_again(GOOD)
        self.tally(n5=2, n3=0)
        self.assertEqual([x["quote_passage"] for x in self.of(5)], ["A frase de número 5", "trata do trabalho em cena, como mostrou Rocha."])
        both = self.of(2)[0]
        self.assertEqual((both["quote_passage"], both["note_text"]), (f"{said(2)} {said(3)}", f"{note(2)}\n{note(3)}"))
        self.assertEqual([o["note"] for o in json.loads(self.row(both["id"])["origins_json"])], ["2", "3"])
        self.assertEqual({r["quote_passage"] for r in self.undo(merged)["changed"]}, {said(2), said(3)})
        self.settled(self.undo(split)["changed"][0], said(5), 5)
        self.tally()
        self.read_again()
        self.assertEqual(self.names(), sorted(files.AUTHORS))

    def test_rejected_does_not_come_back(self):
        c = self.one(3)
        edit = self.call("POST", f"/api/citations/{c['id']}/reject")
        self.read_again(GOOD)
        self.tally(n3=0)
        self.read_again()
        self.tally(n3=0)
        back = self.undo(edit)["changed"][0]
        self.assertEqual((back["id"], back["cited_author_name"], back["review"]), (c["id"], "Carla Nunes", ""))
        self.settled(back, said(3), 3)
        self.tally()

    def test_created_and_then_found_by_the_program(self):
        c, other = self.one(5), self.one(8)
        with db.db_session() as conn:  # as if the program had missed them in the bad text
            conn.execute("DELETE FROM citation_events WHERE id IN (?, ?)", (c["id"], other["id"]))
        body = {"cited_author_name": "Elisa Rocha", "cited_title": "Livro 5"}
        first = self.call("POST", f"/api/works/{self.id}/citations", {**body, "document_id": self.doc, "start": [2, c["start_pos"]], "end": [2, c["end_pos"]]})
        second = self.call("POST", f"/api/notes/{other['note_id']}/citations", {"cited_author_name": "Hugo Leal", "cited_title": "Livro 8"})
        self.read_again(GOOD)
        self.tally()
        for n, edit in ((5, first), (8, second)):
            now = self.one(n)
            self.assertEqual((now["id"], now["review"], now["cited_title"]), (edit["changed"][0]["id"], "created", f"Livro {n}"))
            self.settled(now, said(n), n)
            self.assertEqual(self.undo(edit)["removed"], [now["id"]])

    def test_created_where_the_old_text_had_no_note(self):
        # The number that calls the note was not seen before, and now it is.
        self.read_again(files.retold(GOOD, lambda w: "" if w in ("4", "4.") else files.misread(w)))
        self.assertEqual(self.of(4), [])
        text = self.call("GET", f"/api/documents/{self.doc}/pages/2")["text"]
        start, end = text.index(files.misread("frase")) - 2, text.index(files.misread("Hale.")) + 5
        new = self.call("POST", f"/api/works/{self.id}/citations", {"document_id": self.doc, "start": [2, start], "end": [2, end], "cited_author_name": "David Hale", "cited_title": "Livro 4"})["changed"][0]
        self.read_again(GOOD)
        self.tally()
        self.assertEqual((self.one(4)["id"], self.one(4)["review"]), (new["id"], "created"))

    def test_a_source_and_the_work_it_is_quoted_in(self):
        """They are two citations of one reference, and each correction is of one of them."""
        notes = [f"{n} SILVA, Ana. Livro {n} do som. Rio: Editora, {1980 + n} apud LIMA, Rui. Teatro {n}. Recife: Porto, {1990 + n}, p. 3." for n in range(1, 25)]
        good = files.footnoted_pdf([([f"{WORDS[(p * 5 + i) % len(WORDS)].capitalize()} {LONG} {WORDS[(p + i) % len(WORDS)]}" + (f" e nisto.^{p + 1}^" if i == 3 else "") for i in range(8)], [notes[p]]) for p in range(24)])
        titles = lambda: sorted(c["cited_title"] for c in self.of(7))
        for old in (good, files.retold(good, lambda w: w if w == "apud" else files.misread(w))):
            for chosen, other in ((0, "Teatro 7"), (1, "Livro 7 do som")):
                self.read_again(old)
                found = self.of(7)
                self.assertEqual([bool(self.row(c["id"])["via_source_id"]) for c in found], [True, False])
                edit = self.call("POST", f"/api/citations/{found[chosen]['id']}/reject")
                self.read_again(good)
                self.assertEqual(titles(), [other])
                self.undo(edit)
                self.assertEqual(titles(), ["Livro 7 do som", "Teatro 7"])

    def test_one_correction_in_many_citations(self):
        with db.db_session() as conn:
            conn.execute("UPDATE citation_events SET cited_author_name = 'X', cited_title = 'Y', cited_year = 0 WHERE citing_work_id = ? AND page_num = 2", (self.id,))
        ids = [self.one(n)["id"] for n in (4, 5, 6)]
        edit = self.call("POST", "/api/cited", {"ids": ids, "cited_author_name": "Certo", "cited_title": "Livro", "cited_year": 1990})
        self.read_again(GOOD)
        self.tally()
        self.assertEqual([self.one(n)["cited_author_name"] for n in (4, 5, 6)], ["Certo"] * 3)
        self.undo(edit)
        self.assertEqual(self.names(), sorted(files.AUTHORS))

    def test_a_chain_of_corrections_is_undone_in_order(self):
        c = self.one(9)
        first = self.call("POST", f"/api/citations/{c['id']}/confirm")
        second = self.call("PATCH", f"/api/citations/{c['id']}", {"stance": "criticizes"})
        third = self.call("POST", f"/api/citations/{c['id']}/reject")
        self.read_again(GOOD)
        self.tally(n9=0)
        for edit, review, stance in ((third, "corrected", "criticizes"), (second, "confirmed", c["stance"]), (first, "", "builds_on")):  # what nobody had touched is what the program reads now: “como mostrou”
            back = self.undo(edit)["changed"][0]
            self.assertEqual((back["id"], back["review"], back["stance"]), (c["id"], review, stance))
            self.settled(back, said(9), 9)
        self.tally()

    def test_the_new_text_is_in_another_file_of_the_work(self):
        c, gone, first = self.one(2), self.one(3), self.doc
        edit = self.call("POST", f"/api/citations/{c['id']}/confirm")
        self.call("POST", f"/api/citations/{gone['id']}/reject")
        with db.db_session() as conn:
            row = dict(conn.execute("SELECT * FROM documents WHERE id = ?", (first,)).fetchone())
            file = db.DATA_DIR / row["path"]
            other = file.with_name(f"outro_{file.name}")
            other.write_bytes(GOOD)
            self.addCleanup(other.unlink, missing_ok=True)
            del row["id"]
            self.doc = db.insert_row(conn, "documents", {**row, "is_main": 0, "path": other.relative_to(db.DATA_DIR).as_posix(), "status": "pending", "sha256": ""})
        self.call("POST", f"/api/works/{self.id}/reextract?document_id={self.doc}")
        self.tally(n3=0)
        self.assertEqual((self.one(2)["id"], self.one(2)["document_id"], self.one(2)["review"]), (c["id"], self.doc, "confirmed"))
        self.settled(self.one(2), said(2), 2)
        self.settled(self.undo(edit)["changed"][0], said(2), 2)

    def test_what_has_no_place_in_the_new_text_is_kept_and_seen(self):
        c, gone = self.one(5), self.one(6)
        for x in (c, gone):
            self.call("PATCH", f"/api/citations/{x['id']}", {"cited_author_name": "Alguém", "cited_title": f"Livro {x['id']}"})
        # The new reading saw nothing in the line of note 6, neither in the text nor in the note.
        self.read_again(blind((2, "A frase de número 6"), (2, "como mostrou Dias"), (5, "6. F")))
        now = {x["id"]: x for x in self.work()["citations"]}
        self.assertEqual(now[c["id"]]["quote_passage"], said(5))
        lost = now[gone["id"]]
        self.assertEqual((lost["start_page"], lost["quote_passage"], lost["review"], lost["note_text"]), (0, gone["quote_passage"], "corrected", gone["note_text"]), "as it was, without a place")

    def test_another_edition_is_looked_for_by_its_words_as_always(self):
        self.read_again(GOOD)
        rocha, lima = self.one(5), self.one(2)
        self.call("POST", f"/api/citations/{rocha['id']}/confirm")
        self.call("POST", f"/api/citations/{lima['id']}/reject")
        for content in (files.book("Uma frase nova no começo do livro."), files.book("Uma frase nova no começo do livro.", first_page=True)):
            self.read_again(content)
            self.tally(n2=0)
            self.assertEqual((self.one(5)["id"], self.shown(self.one(5))), (rocha["id"], said(5)))
        # And with a bad text of other pages, nothing of it is found, and nothing is lost.
        self.read_again(OLD)
        kept = next(c for c in self.work()["citations"] if c["id"] == rocha["id"])
        self.assertEqual((kept["start_page"], kept["quote_passage"], kept["note_text"]), (0, said(5), note(5)))


class TestFiguresOver(CarryCase):
    def setUp(self):
        super().setUp()
        self.read_again(over_picture(pictured()))

    def text(self, num):
        return self.call("GET", f"/api/documents/{self.doc}/pages/{num}")["text"]

    def cite(self, num, words):
        at = self.text(num).index(words)
        return f"c{self.call('POST', f'/api/works/{self.id}/citations', {'document_id': self.doc, 'cited_kind': 'archive', 'cited_author_name': 'Museu', 'cited_title': 'O palco', 'start': [num, at], 'end': [num, at + len(words)]})['changed'][0]['id']}"

    def figures(self, item):
        found = self.call("POST", "/api/figures", {"ids": [item]}).get(item)
        return found and [(f["page"], f["box"], f["automatic"]) for f in found["figures"]]

    def say(self, item, **more):
        return self.call("PUT", "/api/figures", {"id": item, **more})

    def lost(self):
        return self.call("GET", f"/api/works/{self.id}/checking")["lost"]

    def rows(self, table):
        with db.db_session() as conn:
            return [dict(r) for r in conn.execute(f"SELECT * FROM {table} WHERE document_id = ? ORDER BY id", (self.doc,))]

    def test_captions(self):
        bad = files.misread
        known = self.cite(1, bad("Figura 1. O palco"))  # its label is not one in the old text, so the program finds no figure
        table = self.cite(5, bad("Tabela 1. Atores da companhia"))
        side = self.cite(4, bad("Os teatros da cidade"))
        self.assertIsNone(self.figures(known))
        self.say(known, area={"page": 1, "box": [70, 210, 350, 390]})
        self.say(table, area={"page": 5, "box": [50, 215, 300, 330]})
        at = [5, self.text(5).index(bad("Tabela 1."))]
        self.say(table, caption=at, more=True, area={"page": 6, "box": [50, 60, 300, 90]})
        self.say(side, area={"page": 4, "box": [80, 100, 300, 300]})
        self.say(side)  # drawn and taken off: only the date stays
        dates = {d["at"] for d in self.rows("figure_dates")}
        self.read_again(pictured())
        self.assertEqual(self.lost()["figures"], [])
        self.assertEqual(self.figures(table), [(5, [50, 215, 300, 330], False), (6, [50, 60, 300, 90], False)])
        self.assertEqual([a["text"] for a in self.rows("figure_areas") if a["start_page"] == 5], ["Tabela 1. Atores da companhia"] * 2)
        self.assertEqual({d["at"] for d in self.rows("figure_dates")}, dates)
        self.assertTrue(all(d["text"] in self.text(d["start_page"]) for d in self.rows("figure_dates")))

    def test_one_that_was_no_caption_and_now_is(self):
        words = files.misread(CAPTION)
        item = self.cite(1, words)
        self.say(item, area={"page": 1, "box": [70, 210, 350, 390]})
        self.assertEqual([a["labelled"] for a in self.rows("figure_areas")], [0])
        self.read_again(pictured())
        self.assertEqual([(a["labelled"], a["text"]) for a in self.rows("figure_areas")], [(1, CAPTION + "\nAcervo da Sociedade Dramatica.")])
        self.assertEqual(self.figures(item), [(1, [70, 210, 350, 390], True)], "in the place of the one that the program finds now, and not beside it")
        self.assertEqual([d["text"] for d in self.rows("figure_dates")], [CAPTION + "\nAcervo da Sociedade Dramatica."])

    def test_taken_off(self):
        self.read_again(over_picture(pictured(), lambda w: w if w in ("Figura", "1.") else files.misread(w)))
        item = self.cite(1, "Figura 1. " + files.misread("O palco do teatro"))
        first = self.figures(item)
        self.assertEqual(len(first), 1)
        self.say(item, caption=[1, self.text(1).index("Figura 1.")])
        self.assertEqual(self.figures(item), [])
        self.read_again(pictured())
        self.assertEqual((self.figures(item), len(self.rows("figure_areas"))), ([], 1), "it stays off")

    def test_one_whose_caption_is_gone_is_shown_until_the_user_sees_to_it(self):
        words = files.misread("Tabela 1. Atores da companhia")
        self.say(self.cite(5, words), area={"page": 5, "box": [50, 215, 300, 330]})
        self.read_again(over_picture(pictured(), lambda w: "" if w in ("Tabela", "Atores", "companhia") else w))
        lost = self.lost()["figures"]
        self.assertEqual([(f["page"], f["text"], f["drawn"]) for f in lost], [(5, words, True)])
        left = self.call("POST", f"/api/works/{self.id}/checking/forget", {"figures": lost[0]["ids"]})
        self.assertEqual((left["lost"]["figures"], self.rows("figure_areas")), ([], []))
        self.assertEqual([d["text"] for d in self.rows("figure_dates")], [words], "the tablet is told that this was the last word")


class TestNotesOver(CarryCase):
    def note_id(self, n):
        with db.db_session() as conn:
            return conn.execute("SELECT id FROM notes WHERE document_id = ? AND number = ?", (self.doc, str(n))).fetchone()[0]

    def keys(self, table):
        with db.db_session() as conn:
            return [r[0] for r in conn.execute(f"SELECT key FROM {table} WHERE work_id = ?", (self.id,))]

    def comment(self, n):
        return self.call("PUT", f"/api/works/{self.id}/notes/{self.note_id(n)}/comment", {"is_comment": True})

    def test_a_note_that_is_only_a_comment(self):
        self.comment(4)
        self.assertNotIn("davidhale", self.keys("comment_notes")[0])
        self.read_again(GOOD)
        self.assertEqual([k[:11] for k in self.keys("comment_notes")], ["4|davidhale"])
        self.assertEqual(self.call("GET", f"/api/works/{self.id}/checking")["lost"], {"figures": [], "comments": []})

    def test_one_that_is_gone(self):
        self.comment(4)
        key = self.keys("comment_notes")[0]
        self.read_again(blind((5, "4. David")))
        self.assertEqual(self.call("GET", f"/api/works/{self.id}/checking")["lost"]["comments"], [{"key": key, "number": "4"}])
        self.assertEqual(self.call("POST", f"/api/works/{self.id}/checking/forget", {"comments": [key]})["lost"]["comments"], [])
        self.assertEqual(self.keys("comment_notes"), [])

    def test_a_suggestion_that_was_dismissed(self):
        bad = files.misread
        old = {"number": "2", "text": bad(note(2)[4:])}
        with db.db_session() as conn:
            conn.execute("INSERT INTO ai_dismissed (work_id, key) VALUES (?, ?)", (self.id, ai_review._dismissal(old, {"cited_author_name": "Dora Alves", "cited_title": "Papéis avu1sos"})))
        self.read_again(GOOD)
        new = {"number": "2", "text": note(2)[4:]}
        self.assertEqual(self.keys("ai_dismissed"), [ai_review._dismissal(new, {"cited_author_name": "Dora Alves", "cited_title": "Papéis avu1sos"})])
        with db.db_session() as conn:
            opinions = ai_review._Opinions(conn, self.id)
        self.assertTrue(opinions._is_dismissed(new, {"cited_author_name": "Dora Alves", "cited_title": "Papéis avulsos"}), "a letter of the title was wrong")
        self.assertFalse(opinions._is_dismissed(new, {"cited_author_name": "Rui Sá", "cited_title": "Papéis avulsos"}))
        self.assertTrue(key_of(new["text"]))


class TestHighlights(CheckingCase):
    """Those of Zotero, which do not change, and the closed works."""

    def setUp(self):
        super().setUp()
        with db.db_session() as conn:
            conn.execute("DELETE FROM highlight_texts")

    def change(self, content):
        self.z.attach(self.edited, "FILE0020", "attachments:livro.pdf", content)
        self.read()

    def noted(self):
        with db.db_session() as conn:
            return {r["zotero_key"]: (r["file_text"], r["edited"]) for r in conn.execute("SELECT * FROM highlight_texts")}

    def edit(self, h, text):
        with db.db_session() as conn:
            conn.execute("UPDATE highlights SET text = ? WHERE id = ?", (text, h["id"]))

    def test_a_closed_work_does_not_open_because_the_text_got_better(self):
        self.change(OLD)
        self.open()
        self.mark("FILE0020", files.misread("como mostrou Prado"), codes=["som"])
        self.settle()
        for c in self.citations():
            if c["note_text"].startswith("[1]"):
                self.call("POST", f"/api/citations/{c['id']}/confirm")
        self.call("PUT", f"/api/works/{self.id}/closed", {"closed": True})
        self.change(GOOD)
        self.assertEqual((self.closing()["reopened"], bool(self.closing()["closed_at"])), ("", True))
        one = next(c for c in self.citations() if c["note_text"].startswith("[1]"))
        self.call("PATCH", f"/api/citations/{one['id']}", {"cited_title": "Outro"})
        self.assertEqual(self.closing()["reopened"], "1 citação mudou")

    def test_which_texts_were_changed_by_hand(self):
        self.change(OLD)
        same, mine, right = (self.mark("FILE0020", files.misread(f"como mostrou {name}")) for name in ("Prado", "Lima", "Nunes"))
        far = self.mark("FILE0020", files.misread("como mostrou Hale"), num=2)
        self.edit(mine, "como mostrou o Lima")
        self.edit(right, "como mostrou Nunes")
        self.assertEqual(self.noted(), {})
        self.change(GOOD)
        old = files.misread("como mostrou Lima")
        found = self.noted()
        self.assertEqual({k: v[1] for k, v in found.items()}, {same["zotero_key"]: 0, mine["zotero_key"]: 1, far["zotero_key"]: 0}, "one that says what the new text says needs nothing")
        self.assertEqual(corrections.fold(found[mine["zotero_key"]][0]), corrections.fold(old))
        # Another reading, better still: what was noted stays, as the text now under them never was that of these highlights.
        self.change(files.retold(GOOD, lambda w: w.replace("mostrou", "m0strou")))
        self.assertEqual({k: v for k, v in self.noted().items() if k in found}, found)
        with db.db_session() as conn:
            reviewing.note_moved(conn, mine["zotero_key"], "OTHERKEY")
        self.assertEqual(self.noted()["OTHERKEY"], found[mine["zotero_key"]])


if __name__ == "__main__":
    unittest.main()
