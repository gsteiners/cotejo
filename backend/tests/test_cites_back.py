"""Who cites back the author that cites them: by the name, within the limits, and only when it can be known."""

import unittest

from app import db
from app.services.citation_engine import get_citation_universe
from tests import corpus
from tests.corpus import ANA, BENTO, CAMARIM, CARLA, HALE, PALCO, TEATROS
from tests.test_api import client

ROSA, CAIO, LIA, LYLE, TOM, DUO = range(801, 807)  # thinkers
AUTHORS = {ROSA: "Rosa Neves", CAIO: "Caio Dutra", LIA: "Lia Motta", LYLE: "Tito Lauro Lopes", TOM: "Tito Lopes", DUO: "Duda Reis"}
# work -> year, authors
WORKS = {811: (2001, [ROSA]), 812: (2010, [CAIO]), 813: (2012, [CAIO]), 814: (1990, [LIA]), 815: (2015, [LYLE]), 816: (2016, [TOM]), 817: (2018, [ROSA, DUO]), 818: (1985, [CAIO])}
# citing work, the link to the author cited, name, where
CITED = [
    (811, None, "Caio Dutra", "footnotes"), (811, None, "Dutra, Caio", "footnotes"), (811, LIA, "Lia Motta", "footnotes"), (811, None, "Tito L. Lopes", "footnotes"),
    (811, None, "Nina Porto", "footnotes"), (811, CARLA, "Otto Reis", "footnotes"), (811, DUO, "Duda Reis", "footnotes"),
    (812, None, "R. Neves", "footnotes"), (812, None, "Neves, Rosa", "footnotes"), (812, ROSA, "Rosa Neves", "in_text"), (812, ROSA, "Rosa Neves", "reference_list"),
    (813, None, "Davi Rocha", "footnotes"), (814, None, "Davi Rocha", "footnotes"), (818, None, "Davi Rocha", "footnotes"),
    (815, None, "Rosa Neves", "footnotes"), (816, ROSA, "Rosa Neves", "reference_list"), (817, None, "Rosa Neves", "footnotes"),
]


class TestCitesBack(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        corpus.load()

    def setUp(self):
        self.addCleanup(self.forget)
        with db.db_session() as conn:
            conn.executemany("INSERT INTO thinkers (id, name, slug) VALUES (?, ?, ?)", [(i, n, f"v{i}") for i, n in AUTHORS.items()])
            for work, (year, authors) in WORKS.items():
                conn.execute("INSERT INTO works (id, bib_key, title, slug, year) VALUES (?, ?, ?, ?, ?)", (work, f"v{work}", f"Obra {work}", f"v{work}", year))
                conn.executemany("INSERT INTO work_authors (work_id, thinker_id, author_name) VALUES (?, ?, ?)", [(work, a, AUTHORS[a]) for a in authors])
            conn.executemany(
                """INSERT INTO citation_events (citing_work_id, cited_thinker_id, cited_author_name, where_loc, cited_title, cited_kind, stance, page_num, quote_passage, explanation)
                   VALUES (?, ?, ?, ?, 'O ponto', 'work', 'cites', 1, 'Um trecho.', '')""", CITED)
            conn.executemany("INSERT INTO collections VALUES (?, ?, NULL)", [("NEAR", "perto"), ("FAR", "longe")])
            conn.executemany("INSERT INTO collection_works VALUES (?, ?)", [("NEAR", 811), ("NEAR", 813), ("FAR", 812)])

    def forget(self):
        with db.db_session() as conn:
            marks = ",".join(map(str, WORKS))
            conn.execute(f"DELETE FROM citation_events WHERE citing_work_id IN ({marks})")
            for table in ("collection_works", "collections"):
                conn.execute(f"DELETE FROM {table}")
            conn.execute(f"DELETE FROM works WHERE id IN ({marks})")
            conn.execute(f"DELETE FROM thinkers WHERE id IN ({','.join(map(str, AUTHORS))})")

    def get(self, url, status=200):
        r = client().get(url)
        self.assertEqual(r.status_code, status, r.text)
        return r.json()

    def signs(self, author=ROSA, query=""):
        return {n["name"]: n["back"] for n in self.get(f"/api/universe/{author}?{query}")["nodes"]}

    def back(self, source, query="", author=ROSA):
        return self.get(f"/api/ledger/{source}?target_thinker_id={author}&by_name=true&{query}")

    def test_by_the_name_and_not_only_by_the_link(self):
        found = self.signs()
        told = {"thinker_id": CAIO, "events": 2, "listed": 1, "works": 3, "earlier": 1, "outside": False}
        self.assertEqual(found["Caio Dutra"], told, "a name without a link counts, and an initial alone is not enough")
        self.assertEqual(found["Dutra, Caio"], told, "whatever the spelling he is cited by")

    def test_the_way_back_has_the_number_that_was_told(self):
        ledger = self.back(CAIO)
        self.assertEqual((ledger["source"]["name"], ledger["target_name"]), ("Caio Dutra", "Rosa Neves"))
        self.assertEqual((ledger["total_events"], ledger["listed"]), (3, 1))
        self.assertEqual(ledger["answer"], self.signs()["Caio Dutra"])
        self.assertEqual([w["id"] for w in ledger["read"]], [818, 812, 813])
        self.assertEqual(ledger["cited_back"]["events"], 2, "and back again")
        self.assertEqual(self.get(f"/api/ledger/{ROSA}?target_author_name=Caio Dutra")["cited_back"], ledger["answer"])

    def test_who_has_no_work_read_is_not_known(self):
        self.assertIsNone(self.signs()["Nina Porto"])
        self.assertIsNone(self.get(f"/api/ledger/{ROSA}?target_author_name=Nina Porto")["cited_back"])
        self.assertIsNone(self.signs(ANA)["David Hale"], "a work that is here, whose citations were not read, says nothing")

    def test_older_works_could_not_cite(self):
        self.assertEqual(self.signs()["Lia Motta"], {"thinker_id": LIA, "events": 0, "listed": 0, "works": 1, "earlier": 1, "outside": False})
        with db.db_session() as conn:
            conn.execute("UPDATE works SET year = 2001 WHERE id = 814")
        self.assertEqual(self.signs()["Lia Motta"]["earlier"], 0, "of the same year, it could")
        for unknown in (814, 811):  # of theirs, and of the author
            with db.db_session() as conn:
                conn.execute("UPDATE works SET year = 1990 WHERE id = 814")
                conn.execute("UPDATE works SET year = 2001 WHERE id = 811")
                conn.execute("UPDATE works SET year = 0 WHERE id = ?", (unknown,))
            self.assertEqual(self.signs()["Lia Motta"]["earlier"], 0, "an unknown year says nothing")

    def test_a_work_of_the_two_is_no_answer(self):
        self.assertIsNone(self.signs()["Duda Reis"])

    def test_a_name_that_two_may_have(self):
        """`Tito L. Lopes` is who has as many names, and only the bibliography of the other has the author."""
        self.assertEqual((self.signs()["Tito L. Lopes"]["thinker_id"], self.signs()["Tito L. Lopes"]["events"]), (LYLE, 1))
        with db.db_session() as conn:
            conn.execute("UPDATE citation_events SET cited_author_name = 'Tito Lopes' WHERE cited_author_name = 'Tito L. Lopes'")
        found = self.signs()["Tito Lopes"]
        self.assertEqual((found["thinker_id"], found["events"], found["listed"]), (TOM, 0, 1))
        with db.db_session() as conn:
            conn.execute("UPDATE citation_events SET cited_author_name = 'Tito L. Lopes' WHERE cited_author_name = 'Tito Lopes'")
            conn.execute("UPDATE thinkers SET name = 'Tito Luiz Lopes' WHERE id = ?", (TOM,))
            conn.execute("UPDATE work_authors SET author_name = 'Tito Luiz Lopes' WHERE thinker_id = ?", (TOM,))
        self.assertIsNone(self.signs()["Tito L. Lopes"], "it may be either")

    def test_a_link_to_who_is_not_the_one_named(self):
        self.assertIsNone(self.signs()["Otto Reis"], "what is known of Carla Nunes is not of who the citation names")

    def test_not_to_cite_is_not_to_be_out_of_the_filters(self):
        near = self.signs(query="collection=NEAR")["Caio Dutra"]
        self.assertEqual((near["events"], near["listed"], near["works"], near["outside"]), (0, 0, 1, True))
        with db.db_session() as conn:
            conn.execute("DELETE FROM collection_works WHERE work_id = 813")
        self.assertEqual(self.signs(query="collection=NEAR")["Caio Dutra"]["works"], 0, "with no work in the collection it is still known")
        self.assertIsNone(self.signs(query="collection=NEAR")["Lia Motta"], "but who does not cite, and has none there, says nothing there")
        with db.db_session() as conn:
            conn.execute("UPDATE citation_events SET stance = 'criticizes' WHERE citing_work_id = 811")
        self.assertTrue(self.signs(query="stance=criticizes")["Caio Dutra"]["outside"])

    def test_the_way_back_without_a_work_in_the_collection(self):
        with db.db_session() as conn:
            conn.execute("DELETE FROM collection_works WHERE work_id = 813")
        ledger = self.back(CAIO, "collection=NEAR")
        self.assertEqual((ledger["total_events"], ledger["texts"], ledger["read"], ledger["answer"]["outside"]), (0, [], [], True))
        self.assertEqual((ledger["target_name"], ledger["cited_back"]["events"], ledger["memo"]), ("Rosa Neves", 2, None))
        whole = self.back(CAIO)
        self.assertEqual(ledger.keys(), whole.keys(), "the panel counts on all of it")
        plain = self.get(f"/api/ledger/{CAIO}?target_thinker_id={ROSA}&collection=NEAR")
        self.assertEqual((plain.keys(), plain["target_name"]), (whole.keys(), "Rosa Neves"))
        self.assertEqual(self.back(LIA, "collection=NEAR")["answer"], None)
        self.get(f"/api/ledger/999?target_thinker_id={ROSA}&by_name=true", status=404)

    def test_the_panel_has_only_what_the_map_counts(self):
        """A letter or a newspaper under the same name is a primary source, which no map of authors takes."""
        with db.db_session() as conn:
            conn.executemany(
                """INSERT INTO citation_events (citing_work_id, cited_thinker_id, cited_author_name, where_loc, cited_title, cited_kind, stance, page_num, quote_passage, explanation)
                   VALUES (811, ?, ?, 'footnotes', 'Carta', 'letter', 'cites', 1, 'Um trecho.', '')""", [(None, "Nina Porto"), (LIA, "Lia Motta")])
        told = {n["name"]: n["events"] for n in self.get(f"/api/universe/{ROSA}")["nodes"]}
        for name, target in (("Nina Porto", "target_author_name=Nina Porto"), ("Lia Motta", f"target_thinker_id={LIA}")):
            self.assertEqual((told[name], self.get(f"/api/ledger/{ROSA}?{target}")["total_events"]), (1, 1), name)

    def test_comparing_two_says_the_same(self):
        cross = self.get(f"/api/universe/{ROSA}/shared/{CAIO}")["cross_citations"]
        self.assertEqual((cross["a_cites_b_events"], cross["b_cites_a_events"]), (2, 2))

    def test_who_cites_back_is_in_the_list_however_far(self):
        uni = self.get(f"/api/universe/{ROSA}?top_n=1")
        self.assertEqual((uni["summary"]["shown_persons"], uni["summary"]["total_persons"]), (1, 8))
        self.assertEqual({n["name"] for n in uni["nodes"][1:]} | {uni["nodes"][0]["name"]}, {"Caio Dutra", "Dutra, Caio", "Lia Motta", "Tito L. Lopes"} | {uni["nodes"][0]["name"]})
        with db.db_session() as conn:
            self.assertEqual(len(get_citation_universe(conn, ROSA, top_n=1)["nodes"]), 1)

    def test_only_who_asks_gets_it(self):
        with db.db_session() as conn:
            self.assertNotIn("back", get_citation_universe(conn, ROSA)["nodes"][0])

    def test_the_corpus(self):
        self.assertEqual(self.signs(BENTO)["Ana Prado"]["works"], 1)
        self.assertEqual(self.signs(BENTO)["Ana Prado"]["earlier"], 1, f"{PALCO} is older than {TEATROS}")
        self.assertEqual(self.get(f"/api/ledger/{ANA}?target_thinker_id={BENTO}")["cited_back"]["events"], 1)
        self.assertEqual(self.signs(CARLA)["Ana Prado"]["events"], 0, f"{CAMARIM} cites her, and she does not")
        self.assertIsNone(self.get(f"/api/ledger/{CARLA}?target_thinker_id={HALE}")["cited_back"])
