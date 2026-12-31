"""Who is cited together: in the same note, or on the same page of the text, and never by themselves."""

import unittest

from app import db
from app.services import cocitation
from tests import corpus
from tests.corpus import CAMARIM, PALCO, SOCIAL, TEATROS
from tests.test_api import client
from tests.test_maps import get

BOOK, EPUB = 901, 902  # documents
# work, note or None, page, printed page, author, title, review
CITED = [
    # The same pair in three works; in the first, twice.
    (PALCO, 1, 5, "", "Rosa Neves", "O ponto", "confirmed"),
    (PALCO, 1, 5, "", "Caio Dutra", "A cortina", ""),
    (PALCO, 2, 9, "", "Rosa Neves", "O ponto", ""),
    (PALCO, 2, 9, "", "Dutra, Caio", "O pano", ""),
    (TEATROS, 3, 4, "", "Rosa Neves", "O ponto", ""),
    (TEATROS, 3, 4, "", "Caio Dutra", "A ribalta", ""),
    (CAMARIM, 4, 2, "", "Rosa Neves", "O ponto", ""),
    (CAMARIM, 4, 2, "", "Caio Dutra", "A cortina", ""),
    # Many times in one work: it comes after.
    *((TEATROS, n, 20 + n, "", name, title, "") for n in range(10, 15) for name, title in (("Lia Motta", "Coxias"), ("Ivo Sales", "Plateia"))),
    # Two notes of one page are not together.
    (PALCO, 5, 30, "", "Nina Porto", "Bilheteria", ""),
    (PALCO, 6, 30, "", "Otto Reis", "Camarotes", ""),
    # In the text, those of a page are, but not with those of a note of it.
    (PALCO, None, 30, "", "Zeca Brito", "Bastidores", ""),
    (PALCO, None, 30, "", "Enzo Prata", "Cenário", ""),
    # Ana Prado wrote this one, under any spelling that may be hers. A surname is nobody.
    (PALCO, 7, 40, "", "Ana Prado", "Maestros", ""),
    (PALCO, 7, 40, "", "A. Prado", "Ensaios", ""),
    (PALCO, 7, 40, "", "Tito Lopes", "Figurino", ""),
    (PALCO, 7, 40, "", "Moura", "Programa", ""),
    # Nor is one person cited with himself.
    (CAMARIM, 8, 50, "", "Davi Rocha", "Partituras", ""),
    (CAMARIM, 8, 50, "", "D. Rocha", "Libretos", ""),
]
# In an EPUB a page is a whole chapter.
IN_EPUB = [
    (TEATROS, None, 3, "“Ato”, § 2", "Vera Lins", "Aplausos", ""),
    (TEATROS, None, 3, "“Ato”, § 2", "Hugo Paz", "Vaias", ""),
    (TEATROS, None, 3, "“Ato”, § 9", "Yara Cruz", "Silêncios", ""),
]


class TestCitedTogether(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        corpus.load()

    def setUp(self):
        self.addCleanup(self.forget)
        with db.db_session() as conn:
            conn.execute("INSERT INTO collections VALUES ('TWO', 'duas', NULL), ('NONE', 'vazia', NULL)")
            conn.execute("INSERT INTO collection_works VALUES ('TWO', ?), ('TWO', ?)", (PALCO, TEATROS))
            conn.executemany("INSERT INTO documents (id, work_id, format, source, path) VALUES (?, ?, ?, 'upload', '')", [(BOOK, PALCO, "pdf"), (EPUB, TEATROS, "epub")])
            conn.executemany("INSERT INTO notes (id, document_id, number, text) VALUES (?, ?, ?, '')", [(n, BOOK, str(n)) for n in sorted({r[1] for r in CITED if r[1]})])
            for document, rows in ((BOOK, CITED), (EPUB, IN_EPUB)):
                conn.executemany(
                    """INSERT INTO citation_events (citing_work_id, note_id, page_num, printed_page, cited_author_name, cited_title, review, where_loc, document_id, cited_kind, cited_year, stance, engagement_depth)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'work', 0, 'cites', 'supporting')""",
                    [(*r, "footnotes" if r[1] else "in_text", document) for r in rows])

    def forget(self):
        with db.db_session() as conn:
            conn.execute("DELETE FROM citation_events WHERE document_id IN (?, ?)", (BOOK, EPUB))
            conn.execute("DELETE FROM documents WHERE id IN (?, ?)", (BOOK, EPUB))
            conn.execute("DELETE FROM collection_works")
            conn.execute("DELETE FROM collections")

    def pairs(self, query=""):
        d = get(f"/cocitation?{query}")
        name = [c["title"] or c["author"] for c in d["cited"]]
        return {frozenset((name[p["a"]], name[p["b"]])): p for p in d["pairs"]}, d

    def test_the_number_of_works_comes_before_that_of_notes(self):
        _, d = self.pairs()
        names = [{d["cited"][p[x]]["author"] for x in "ab"} for p in d["pairs"]]
        self.assertEqual(names[:2], [{"Rosa Neves", "Caio Dutra"}, {"Lia Motta", "Ivo Sales"}])
        first, second = d["pairs"][:2]
        self.assertEqual((first["citing"], first["places"], len(first["ids"])), ([PALCO, TEATROS, CAMARIM], 4, 8))
        self.assertEqual((second["citing"], second["places"]), ([TEATROS], 5))
        self.assertEqual((d["shared"], d["total"], d["joining"], d["read"]), (1, len(d["pairs"]), 3, 3))
        self.assertEqual({w["id"] for w in d["works"]}, {PALCO, TEATROS, CAMARIM})
        self.assertEqual(d["reviewed"]["checked"], 1)
        self.assertNotIn("stance", first)

    def test_together_is_in_a_note_or_on_a_page_of_the_text(self):
        found, _ = self.pairs()
        self.assertIn(frozenset({"Zeca Brito", "Enzo Prata"}), found)
        self.assertIn(frozenset({"Vera Lins", "Hugo Paz"}), found)
        for apart in ({"Nina Porto", "Otto Reis"}, {"Nina Porto", "Zeca Brito"}, {"Vera Lins", "Yara Cruz"}):
            self.assertNotIn(frozenset(apart), found)

    def test_nobody_is_cited_together_by_themselves(self):
        d = self.pairs()[1]
        cited = {c["author"] for c in d["cited"]}
        self.assertFalse({"Ana Prado", "A. Prado", "Moura", "Tito Lopes", "Davi Rocha", "D. Rocha"} & cited)

    def test_works_are_told_apart_and_so_are_their_authors(self):
        found, d = self.pairs("by=work")
        self.assertEqual(found[frozenset({"O ponto", "A cortina"})]["citing"], [PALCO, CAMARIM])
        self.assertEqual(found[frozenset({"O ponto", "A ribalta"})]["citing"], [TEATROS])
        self.assertIn(frozenset({"Partituras", "Libretos"}), found, "two works of one author are two works")
        self.assertIn(frozenset({"Figurino", "Programa"}), found, "a work is known by its title, whatever the name")
        self.assertFalse({"Maestros", "Ensaios"} & {c["title"] for c in d["cited"]}, "of who wrote the book")
        get("/cocitation?by=primary", status=422)

    def test_the_filters_and_the_passages(self):
        pair = frozenset({"Rosa Neves", "Caio Dutra"})
        self.assertEqual(self.pairs("collection=TWO")[0][pair]["citing"], [PALCO, TEATROS])
        self.assertEqual(self.pairs(f"current={SOCIAL}")[0][pair]["citing"], [PALCO])
        self.assertEqual(self.pairs("year_from=2006")[0][pair]["citing"], [CAMARIM])
        reviewed, d = self.pairs("reviewed=true")
        self.assertEqual((reviewed, d["read"]), ({}, 3), "one of the two alone is no pair, and the works were read all the same")
        nothing = self.pairs("collection=NONE")[1]
        self.assertEqual((nothing["read"], nothing["total"], nothing["cited"], nothing["works"]), (0, 0, [], []))
        ids = self.pairs()[0][pair]["ids"]
        read = client().post("/api/maps/passages", json={"ids": ids}).json()
        self.assertEqual(([w["id"] for w in read["works"]], sorted(p["id"] for p in read["passages"])), ([PALCO, TEATROS, CAMARIM], sorted(ids)))

    def test_the_reference_list_and_the_primary_sources_stay_out(self):
        before = self.pairs()[1]["total"]
        with db.db_session() as conn:
            conn.execute("UPDATE citation_events SET where_loc = 'reference_list' WHERE cited_author_name = 'Zeca Brito'")
            conn.execute("UPDATE citation_events SET cited_kind = 'newspaper' WHERE cited_author_name = 'Vera Lins'")
        self.assertEqual(self.pairs()[1]["total"], before - 2)

    def test_the_first_ones_or_all_of_them(self):
        with db.db_session() as conn:
            some, whole = (cocitation.together(conn, most=most) for most in (1, None))
        self.assertEqual((len(some["pairs"]), len(some["cited"]), some["total"]), (1, 2, whole["total"]))
        self.assertEqual(some["pairs"][0]["ids"], whole["pairs"][0]["ids"])
        self.assertEqual(len(get("/cocitation?whole=true")["pairs"]), whole["total"])

    def test_the_marked_begin_a_current(self):
        post = lambda url, body: client().post(url, json=body)
        self.assertEqual(post("/api/currents", {"name": "Bastidores", "names": ["Rosa Neves", "  "]}).status_code, 422)
        self.assertNotIn("Bastidores", [c["name"] for c in client().get("/api/currents").json()], "nothing is left halfway")
        made = post("/api/currents", {"name": "Bastidores", "names": ["Rosa Neves", "Caio Dutra", "Dutra, Caio", "Ana Prado"]}).json()
        self.addCleanup(lambda: client().delete(f"/api/currents/{made['id']}"))
        self.assertEqual([(m["name"], bool(m["id"])) for m in made["members"]], [("Ana Prado", True), ("Caio Dutra", False), ("Rosa Neves", False)])
        again = post(f"/api/currents/{made['id']}/members", {"names": ["Rosa Neves", "Lia Motta"]}).json()
        self.assertEqual([m["name"] for m in again["members"]], ["Ana Prado", "Caio Dutra", "Lia Motta", "Rosa Neves"])


if __name__ == "__main__":
    unittest.main()
