"""The user corrects a note: one cut in two, one with another inside it, one read wrong. The citations go along, and it lasts."""

from app import db
from app.services import checking
from app.services.pages import load_pages
from tests import files
from tests.test_reader import ReaderCase

FOURTH = ["4. Correio do Palco,", "1 Suplemento 1962, em David Hale, Livro 4 do som (Rio: Editora, 1984), 40."]
WHOLE = "Correio do Palco, 1 Suplemento 1962, em David Hale, Livro 4 do som (Rio: Editora, 1984), 40."


def book(changed=None, extra=""):
    """The book of `files.py`, with other lines for some notes."""
    body = [["Os maestros do palco"], ["12 Os maestros"], ["Os maestros 13"], ["14 Os maestros"]]
    notes = ["Notas"]
    for n in range(1, 11):
        name = files.AUTHORS[n - 1]
        body[(n - 1) // 3] += [f"A frase de número {n} trata do trabalho em cena,", f"como mostrou {name.split()[-1]}.^{n}^"]
        notes += (changed or {}).get(n, [f"{n}. {name}, Livro {n} do som (Rio: Editora, {1980 + n}), {n}0."])
    if extra:
        body[0].insert(1, extra)
    return files.pdf_pages([*body, notes], files.OUTLINE)


CUT = book({4: FOURTH})


class TestNotes(ReaderCase):
    def setUp(self):
        super().setUp()
        self.passage = self.hale()["quote_passage"]  # as it is when the note is read right
        self.read_again(CUT)

    def notes(self):
        with db.db_session() as conn:
            return [dict(r) for r in conn.execute("SELECT n.* FROM notes n JOIN documents d ON d.id = n.document_id WHERE d.work_id = ? ORDER BY start_page, start_pos", (self.id,))]

    def numbers(self):
        return [n["number"] for n in self.notes()]

    def correct(self, c, status=200, **wish):
        return self.call("PATCH", f"/api/citations/{c['id']}/note", wish, status)

    def undo(self, edit, status=200):
        return self.call("POST", f"/api/corrections/{edit['edit_id']}/undo", status=status)

    def place(self, begins, ends):
        """What is between two words of the notes, as the screen says it."""
        note = self.notes()[0]
        with db.db_session() as conn:
            text = load_pages(conn, note["document_id"], note["start_page"], note["start_page"])[0].text
        a = text.index(begins)
        return {"document_id": note["document_id"], "start": [note["start_page"], a], "end": [note["start_page"], text.index(ends, a) + len(ends)]}

    def hale(self):
        return self.cited("David Hale")

    def assert_whole(self, reviewed=""):
        self.assertEqual(self.numbers(), [str(n) for n in range(1, 11)])
        fourth, c = self.notes()[3], self.hale()
        self.assertEqual((fourth["text"], c["note_id"], c["note_text"], c["review"]), (WHOLE, fourth["id"], f"[4] {WHOLE}", reviewed))
        self.assertEqual((c["quote_passage"], c["start_page"], c["end_page"]), (self.passage, 1, 2))
        self.assertTrue(c["explanation"].startswith("Nota 4 · "))
        self.assertNotIn("chamada não encontrada", c["explanation"])

    def test_a_note_cut_in_two_is_joined_and_undone(self):
        c = self.hale()
        self.assertEqual((self.numbers()[3:6], c["note_text"][:6], c["start_page"]), (["4", "1", "5"], "[1] Su", 0))
        was, before = self.notes(), dict(c)
        edit = self.correct(c, join="before")
        self.assertEqual((edit["undoable"]["action"], [r["id"] for r in edit["changed"]]), ("note", [c["id"]]))
        self.assert_whole()
        self.undo(edit)
        self.assertEqual([{**n, "ai_read": 0} for n in was], self.notes())
        self.assertEqual(self.hale(), before)

    def test_a_date_that_begins_a_line_cuts_no_note(self):
        """Where the numbers of the next notes are, as the day of one may be that of a note."""
        for date in ("1 January 1962, em", "5 de março de 1962, em", "5 May", "4 out. 1962, em", "1º de maio de 1962, em"):
            end = "1962, em David Hale" if date == "5 May" else "David Hale"
            self.read_again(book({4: ["4. Correio do Palco,", date, f"{end}, Livro 4 do som (Rio: Editora, 1984), 40."]}))
            self.assertEqual(self.numbers(), [str(n) for n in range(1, 11)], date)
            self.assertTrue(self.notes()[3]["text"].startswith("Correio do Palco, " + date), date)
            self.assertGreater(self.notes()[3]["marker_page"], 0, date)

    def test_a_note_may_begin_with_a_month(self):
        self.read_again(book({n: [f"{n} March {1900 + n}, carta de {files.AUTHORS[n - 1]}, Livro {n} do som (Rio: Editora, {1980 + n}), {n}0."] for n in range(1, 11)}))
        self.assertEqual(self.numbers(), [str(n) for n in range(1, 11)])

    def test_it_is_found_by_the_search(self):
        self.correct(self.hale(), join="before")
        with db.db_session() as conn:
            self.assertEqual([r[0] for r in conn.execute("SELECT event_id FROM passages_fts WHERE passages_fts MATCH 'correio'")], [self.hale()["id"]])

    def test_it_lasts_when_the_work_is_read_again(self):
        edit = self.correct(self.hale(), join="before")
        for _ in range(2):
            self.read_again()
            self.assert_whole()
        self.undo(edit)
        self.assertEqual((self.numbers()[3:6], self.hale()["note_text"][:6], self.hale()["start_page"]), (["4", "1", "5"], "[1] Su", 0))
        self.read_again()
        self.assertEqual((self.numbers()[3:6], len(self.names())), (["4", "1", "5"], 10))

    def test_and_so_does_what_was_said_of_the_citation_then(self):
        edit = self.correct(self.hale(), join="before")
        later = self.call("PATCH", f"/api/citations/{self.hale()['id']}", {"cited_title": "Livro quarto", "cited_author_name": "David Hale"})
        self.undo(edit, status=400)
        self.read_again()
        self.assertEqual((len(self.names()), self.hale()["cited_title"]), (10, "Livro quarto"))
        self.assert_whole(reviewed="corrected")
        self.undo(later)
        self.assert_whole()
        self.undo(edit)
        self.assertEqual((len(self.names()), self.numbers()[3:5], self.hale()["note_text"][:6], self.hale()["note_id"]), (10, ["4", "1"], "[1] Su", self.notes()[4]["id"]))

    def test_nothing_is_done_to_a_note_that_is_read_right_later(self):
        edit = self.correct(self.hale(), join="before")
        right = book({4: ["4. Correio do Palco, 1 Suplemento 1962, em", "David Hale, Livro 4 do som (Rio: Editora, 1984), 40."]})
        self.read_again(right)
        self.assertEqual((self.numbers(), self.notes()[3]["text"]), ([str(n) for n in range(1, 11)], WHOLE))
        self.undo(edit)
        self.assertEqual((self.numbers(), self.notes()[3]["text"], len(self.names())), ([str(n) for n in range(1, 11)], WHOLE, 10))
        self.read_again(CUT)
        self.assertEqual(self.numbers()[3:5], ["4", "1"])

    def test_a_note_marked_on_the_page(self):
        edit = self.correct(self.hale(), passage=self.place("4. Correio", "1984), 40."))
        self.assert_whole()
        self.read_again()
        self.assert_whole()
        self.read_again(book({4: FOURTH}, extra="Uma frase nova no começo do livro, que não há antes."))
        self.assert_whole()
        self.undo(edit)
        self.assertEqual((self.numbers()[3:5], self.hale()["note_text"][:6]), (["4", "1"], "[1] Su"))

    def test_a_note_that_was_inside_another(self):
        # Two notes read as one: the first of them is said to have the second in it.
        self.read_again(book({5: ["5. Elisa Rocha, Livro 5 do som (Rio: Editora, 1985), 50. 6. Fábio Dias,", "Livro 6 do som (Rio: Editora, 1986), 60."], 6: []}))
        self.assertNotIn("6", self.numbers())
        c = self.cited("Fábio Dias")
        self.assertEqual(c["note_text"][:4], "[5] ")
        edit = self.correct(c, passage=self.place("6. Fábio", "1986), 60."))
        for _ in range(2):
            self.assertEqual(self.numbers(), [str(n) for n in range(1, 11)])
            fifth, sixth = self.notes()[4:6]
            self.assertEqual((fifth["text"], sixth["text"]), ("Elisa Rocha, Livro 5 do som (Rio: Editora, 1985), 50.", "Fábio Dias, Livro 6 do som (Rio: Editora, 1986), 60."))
            c, other = self.cited("Fábio Dias"), self.cited("Elisa Rocha")
            self.assertEqual((c["note_id"], other["note_id"]), (sixth["id"], fifth["id"]))
            self.assertEqual(c["quote_passage"], "A frase de número 6 trata do trabalho em cena, como mostrou Dias.", "the marker is the 6 between those of the notes beside it")
            self.assertIn("número 5", other["quote_passage"])
            self.read_again()
        self.undo(edit)
        self.assertNotIn("6", self.numbers())
        self.assertEqual({self.cited("Fábio Dias")["note_id"], self.cited("Elisa Rocha")["note_id"]}, {self.notes()[4]["id"]})

    def test_a_number_and_a_text_typed(self):
        c = self.cited("Bento Lima")
        edit = self.correct(c, number=" 2 ", text="Bento Lima, Livro 2 do som\n(Rio: Editora, 1982), 22.")
        self.assertEqual(edit["changed"][0]["note_text"], "[2] Bento Lima, Livro 2 do som (Rio: Editora, 1982), 22.")
        self.read_again()
        self.assertEqual((self.cited("Bento Lima")["note_text"][-3:], self.notes()[1]["text"][-3:]), ("22.", "22."))
        self.correct(self.cited("Bento Lima"), status=400, number="2", text="Bento Lima, Livro 2 do som (Rio: Editora, 1982), 22.")
        self.correct(self.cited("Bento Lima"), status=400, number="", text="x")
        joined = self.correct(self.cited("Bento Lima"), join="after")
        self.assertEqual(self.notes()[1]["text"], "Bento Lima, Livro 2 do som (Rio: Editora, 1982), 22. 3. Carla Nunes, Livro 3 do som (Rio: Editora, 1983), 30.")
        self.assertEqual(self.cited("Carla Nunes")["note_id"], self.notes()[1]["id"])
        self.undo(joined)
        self.undo(edit)
        self.assertEqual((self.numbers()[:5], self.notes()[1]["text"][-3:], self.cited("Carla Nunes")["note_text"][:4]), (["1", "2", "3", "4", "1"], "20.", "[3] "))

    def test_what_cannot_be_done(self):
        self.correct(self.cited("Ana Prado"), status=400, join="before")
        self.correct(self.cited("Joana Paz"), status=400, join="after")
        self.correct(self.cited("Ana Prado"), status=400, passage={"document_id": self.doc, "start": [9, 0], "end": [9, 5]})
        self.assertEqual(self.numbers()[:6], ["1", "2", "3", "4", "1", "5"])

    def test_a_scan_whose_text_was_done_again(self):
        self.read_again(files.retold(CUT, lambda w: w.replace("som", "s0m").replace("cena", "ccna")))
        c = self.hale()
        self.assertEqual(self.numbers()[3:5], ["4", "1"])
        edits = [self.correct(c, join="before"), self.correct(self.cited("Bento Lima"), passage=self.place("2. Bento", "1982)"))]
        self.read_again(CUT)
        self.assert_whole()
        self.assertEqual(self.notes()[1]["text"], "Bento Lima, Livro 2 do som (Rio: Editora, 1982)")
        self.assertEqual(len(self.names()), 10)
        for edit in edits[::-1]:
            self.undo(edit)
        self.assertEqual((self.numbers()[3:5], self.hale()["note_text"][:6], self.notes()[1]["text"][-3:]), (["4", "1"], "[1] Su", "20."))

    def test_a_comment_that_was_a_piece_of_a_note(self):
        self.read_again(book({4: ["4. David Hale, Livro 4 do som (Rio: Editora, 1984), 40. Lido em", "1 Suplemento 1962, depois da estreia."]}))
        with db.db_session() as conn:
            piece = next(n for n in self.notes() if n["number"] == "1" and n["text"].startswith("Suplemento"))
            checking.set_comment(conn, self.id, piece["id"], True)
        edit = self.correct(self.hale(), join="after")
        with db.db_session() as conn:
            self.assertEqual(checking.lost(conn, self.id)["comments"], [])
        self.undo(edit)
        with db.db_session() as conn:
            self.assertEqual(checking.lost(conn, self.id)["comments"], [])
            self.assertEqual(len(checking._comments(conn, self.id)), 1)
