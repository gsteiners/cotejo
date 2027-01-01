"""Two names of one person: counted as one wherever they are read, by nothing but the user's click, and as they were when separated."""

import unittest
from pathlib import Path

from app import db, language
from app.services import currents, same_people
from app.services.ingestor import ensure_thinker
from app.services.same_people import People
from tests import corpus
from tests.corpus import ANA, SOCIAL
from tests.test_api import client
from tests.test_zotero import ZoteroCase, pdf

TOM, LAURO, ROSA, DUTRA, CAIO = range(901, 906)  # thinkers
AUTHORS = {TOM: "Tito Lopes", LAURO: "Tito Lauro Lopes", ROSA: "Rosa Neves", DUTRA: "Rosa Dutra", CAIO: "Caio Reis"}
# work -> year, authors
WORKS = {911: (2001, [TOM]), 912: (2010, [LAURO]), 913: (2015, [ROSA]), 914: (2016, [DUTRA]), 915: (2018, [CAIO])}
# citing work, the link to the author cited, name, page
CITED = [
    (911, None, "Tito L. Lopes", 1), (911, ROSA, "Rosa Neves", 2),
    (912, TOM, "Tito Lopes", 1), (912, None, "Tito L. Lopes", 2), (912, CAIO, "Caio Reis", 3),
    (913, TOM, "Tito Lopes", 1), (913, LAURO, "Tito Lauro Lopes", 2), (913, None, "Tito L. Lopes", 3), (913, None, "Lopes", 4),
    (914, None, "Rosa Neves", 1), (914, None, "Tito L. Lopes", 2),
    (915, ROSA, "Rosa Neves", 1), (915, DUTRA, "Rosa Dutra", 1), (915, None, "Tito L. Lopes", 1), (915, TOM, "Tito Lopes", 5),
]
#: What nothing here may ever write.
STORED = ("thinkers", "work_authors", "citation_events", "school_members", "school_names", "memos_essays", "citation_edits")


class TestSamePeople(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        corpus.load()

    def setUp(self):
        self.addCleanup(self.forget)
        with db.db_session() as conn:
            conn.executemany("INSERT INTO thinkers (id, name, slug) VALUES (?, ?, ?)", [(i, n, f"s{i}") for i, n in AUTHORS.items()])
            for work, (year, authors) in WORKS.items():
                conn.execute("INSERT INTO works (id, bib_key, title, slug, year, held) VALUES (?, ?, ?, ?, ?, 1)", (work, f"s{work}", f"Obra {work}", f"s{work}", year))
                conn.executemany("INSERT INTO work_authors (work_id, thinker_id, author_name) VALUES (?, ?, ?)", [(work, a, AUTHORS[a]) for a in authors])
            conn.executemany(
                """INSERT INTO citation_events (citing_work_id, cited_thinker_id, cited_author_name, page_num, where_loc, cited_title, cited_kind, stance, quote_passage, explanation)
                   VALUES (?, ?, ?, ?, 'in_text', 'O ponto', 'work', 'cites', 'Um trecho.', '')""", CITED)

    def forget(self):
        with db.db_session() as conn:
            marks, people = ",".join(map(str, WORKS)), ",".join(map(str, AUTHORS))
            conn.execute(f"DELETE FROM citation_events WHERE citing_work_id IN ({marks})")
            conn.execute(f"DELETE FROM works WHERE id IN ({marks})")
            conn.execute(f"DELETE FROM memos_essays WHERE source_thinker_id IN ({people})")
            conn.execute(f"DELETE FROM school_members WHERE thinker_id IN ({people})")
            conn.execute("DELETE FROM school_names")
            conn.execute(f"DELETE FROM thinkers WHERE id IN ({people}) OR id > 1000")
            conn.execute("DELETE FROM same_people")

    def call(self, method, url, body=None, status=200):
        r = client().request(method, url, json=body)
        self.assertEqual(r.status_code, status, r.text)
        return r.json()

    def get(self, url):
        return self.call("GET", url)

    def join(self, a="Tito Lopes", b="Tito Lauro Lopes", shown="Tito Lopes", status=200):
        return self.call("POST", "/api/same-people", {"a": a, "b": b, "shown": shown}, status)

    def separate(self, name, status=200):
        return self.call("DELETE", f"/api/same-people?name={name}", status=status)

    def rows(self, author, query=""):
        return {n["name"]: n for n in self.get(f"/api/universe/{author}?{query}")["nodes"]}

    def stored(self):
        with db.db_session() as conn:
            return {t: [tuple(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY 1, 2")] for t in STORED}

    def everything(self):
        urls = ["/api/universe", "/api/works?samples=false", "/api/coverage", "/api/gaps?whole=true", "/api/currents", f"/api/currents/{SOCIAL}", "/api/currents/people?q=lopes",
                "/api/maps/network", "/api/maps/cross?whole=true", "/api/maps/groups?by=current", "/api/maps/cocitation?by=author&whole=true", "/api/maps/cocitation?by=work&whole=true",
                "/api/ask/choices", f"/api/maps/ages?current={SOCIAL}", f"/api/universe/{TOM}/shared/{ROSA}", f"/api/universe/{TOM}/shared/{LAURO}"]
        for a in AUTHORS:
            urls += [f"/api/universe/{a}", f"/api/authors/{a}", f"/api/works?author_id={a}", *(f"/api/ledger/{a}?target_thinker_id={b}{way}" for b in AUTHORS for way in ("", "&by_name=true"))]
        urls += [f"/api/maps/book/{w}?by=author" for w in WORKS]
        boot = self.get("/api/bootstrap")
        return {**{u: self.get(u) for u in urls}, "authors": boot["authors"], "people": boot["people"]}

    # --- what the user says

    def test_a_name_is_of_one_person_only(self):
        self.assertEqual(self.join(), {"name": "Tito Lopes", "also": ["Tito Lauro Lopes"]})
        self.assertEqual(self.join("Rosa Neves", "Rosa Dutra", "Rosa Dutra"), {"name": "Rosa Dutra", "also": ["Rosa Neves"]})
        found = self.join("Tito Lauro Lopes", "Tito Moura", "Tito Moura")
        self.assertEqual((found["name"], sorted(found["also"])), ("Tito Moura", ["Tito Lauro Lopes", "Tito Lopes"]), "to join one of them is to join all")
        found = self.join("Tito Moura", "Rosa Neves", "Tito Lopes")
        self.assertEqual((found["name"], len(found["also"])), ("Tito Lopes", 4), "and two groups become one")
        with db.db_session() as conn:
            self.assertEqual({r["shown"] for r in conn.execute("SELECT shown FROM same_people")}, {"tito lopes"})

    def test_accents_case_and_particles_do_not_make_another_name(self):
        self.assertIn("mesmo nome", self.join("Tito Lopes", "títo  LOPES", status=400)["detail"])
        self.join("Álvaro Pereira do Monte", "Alvaro Monte", "Alvaro Monte")
        self.assertEqual(self.get("/api/same-people?name=Alvaro Pereira Monte")["name"], "Alvaro Monte")

    def test_what_cannot_be_joined_stores_nothing(self):
        self.join("Tito Lopes", "Lopes", status=400)
        self.join(shown="Caio Reis", status=400)
        self.call("POST", "/api/same-people", {"a": "", "b": "Tito Lopes", "shown": "Tito Lopes"}, 422)
        self.separate("Tito Lopes", 404)
        with db.db_session() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM same_people").fetchone()[0], 0)

    def test_the_works_of_each_are_shown_before(self):
        before = self.stored()
        found = self.get("/api/same-people/compare?a=Tito Lopes&b=Tito Lauro Lopes")
        self.assertEqual([[w["title"] for w in found[k]["here"]] for k in "ab"], [["Obra 911"], ["Obra 912"]])
        self.assertTrue(found["a"]["cited"] and found["b"]["cited"])
        self.assertEqual([p["name"] for p in self.get("/api/same-people?name=Tito Lopes")["near"]], ["Tito Lauro Lopes"])
        self.assertEqual(self.stored(), before)
        self.assertEqual(self.get("/api/bootstrap")["people"], "", "to look is not to join")

    def test_separating_one_of_three(self):
        self.join()
        self.join("Tito Lopes", "Tito Moura", "Tito Moura")
        self.separate("Tito Moura")
        self.assertEqual(self.get("/api/same-people?name=Tito Lopes")["also"], ["Tito Lopes"], "the others stay, under the fullest")
        self.separate("Tito Lopes")
        with db.db_session() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM same_people").fetchone()[0], 0, "one alone is joined to nobody")

    # --- what is read

    def test_separated_everything_is_as_it_was(self):
        with db.db_session() as conn:
            conn.executemany("INSERT INTO school_members (school_id, thinker_id) VALUES (?, ?)", [(SOCIAL, TOM), (SOCIAL, LAURO)])
            conn.execute("INSERT INTO school_names (school_id, name) VALUES (?, 'Rosa Dutra')", (SOCIAL,))
            conn.execute("INSERT INTO memos_essays (kind, source_thinker_id, title, content_markdown, model_used) VALUES ('universe_essay', ?, 't', 'c', 'm')", (LAURO,))
        before, stored = self.everything(), self.stored()
        self.join()
        self.join("Rosa Neves", "Rosa Dutra", "Rosa Dutra")
        self.join("Tito Lauro Lopes", "Tito Lopes", "Tito Lauro Lopes")
        joined = self.everything()
        self.assertEqual(self.stored(), stored, "nothing but the names was written")
        self.assertNotEqual(joined, before)
        self.separate("Tito Lopes")
        self.separate("Rosa Dutra")
        self.assertEqual(self.stored(), stored)
        self.assertEqual(self.everything(), before)

    def test_citations_add_up_in_the_list_and_in_its_panel(self):
        self.assertEqual({n: r["events"] for n, r in self.rows(ROSA).items()}, {"Tito Lopes": 1, "Tito Lauro Lopes": 1, "Tito L. Lopes": 1, "Lopes": 1})
        self.join()
        rows = self.rows(ROSA)
        self.assertEqual({n: r["events"] for n, r in rows.items()}, {"Tito Lopes": 3, "Lopes": 1}, "a surname alone may be of somebody else")
        self.assertEqual((rows["Tito Lopes"]["thinker_id"], rows["Tito Lopes"]["also"]), (TOM, ["Tito Lauro Lopes"]))
        self.assertNotIn("also", rows["Lopes"])
        for target in (f"target_thinker_id={TOM}", f"target_thinker_id={LAURO}", "target_author_name=Tito L. Lopes"):
            ledger = self.get(f"/api/ledger/{ROSA}?{target}")
            self.assertEqual((ledger["target_name"], ledger["total_events"]), ("Tito Lopes", 3), target)

    def test_works_add_up_by_either_record(self):
        self.join()
        for record in (TOM, LAURO):
            page = self.get(f"/api/authors/{record}")
            self.assertEqual((page["id"], page["name"], page["also"], page["alike"]), (TOM, "Tito Lopes", ["Tito Lauro Lopes"], ["Tito L. Lopes"]))
            self.assertEqual([w["id"] for w in page["works"]], [912, 911])
            self.assertEqual(sum(w["citations"] for w in page["cited_in"]), 9)
            self.assertEqual({w["id"] for w in self.get(f"/api/works?author_id={record}")["items"]}, {911, 912})
            self.assertEqual(self.get(f"/api/universe/{record}")["summary"]["texts_held"], 2)
        authors = [a for a in self.get("/api/bootstrap")["authors"] if "Lopes" in a["name"]]
        self.assertEqual(authors, [{"id": TOM, "name": "Tito Lopes", "works": 2, "cites": 5, "cited_by": 4, "ids": [TOM, LAURO]}])
        self.assertEqual([(a["id"], a["cites"]) for a in self.get("/api/universe") if "Lopes" in a["name"]], [(TOM, 5)])

    def test_a_work_signed_by_both_names_counts_once(self):
        with db.db_session() as conn:
            conn.execute("INSERT INTO work_authors (work_id, thinker_id, author_name) VALUES (911, ?, 'Tito Lauro Lopes')", (LAURO,))
        self.join()
        author = next(a for a in self.get("/api/bootstrap")["authors"] if a["id"] == TOM)
        self.assertEqual((author["works"], author["cites"]), (2, 5))
        self.assertEqual(self.get(f"/api/authors/{TOM}")["coauthors"], [], "nobody writes with themself")

    def test_who_cites_themself_by_another_name_does_not_count(self):
        self.assertEqual({n: r["events"] for n, r in self.rows(LAURO).items()}, {"Tito Lopes": 1, "Tito L. Lopes": 1, "Caio Reis": 1})
        self.join()
        self.assertEqual({n: r["events"] for n, r in self.rows(LAURO).items()}, {"Rosa Neves": 1, "Caio Reis": 1})
        self.assertIn("Tito Lopes", self.rows(LAURO, "include_self=true"))
        found = {p["name"]: p for p in self.get("/api/currents/people?q=tito")}
        self.assertEqual({n: (p["works"], p["citations"]) for n, p in found.items()}, {"Tito Lopes": (3, 6)}, "only by the others")
        self.assertTrue(self.get(f"/api/universe/{TOM}/shared/{LAURO}")["same_works"])

    def test_cites_back_by_any_of_the_names(self):
        self.assertEqual(self.rows(CAIO)["Tito Lopes"]["back"]["events"], 0)
        self.join()
        row = self.rows(CAIO)["Tito Lopes"]
        self.assertEqual((row["events"], row["back"]["events"], row["back"]["works"]), (2, 1, 2))
        ledger = self.get(f"/api/ledger/{row['back']['thinker_id']}?target_thinker_id={CAIO}&by_name=true")
        self.assertEqual((ledger["total_events"], ledger["source"]["name"]), (1, "Tito Lopes"))

    def test_two_surnames_are_not_a_pair(self):
        def pairs():
            found = self.get("/api/maps/cocitation?by=author&whole=true")
            return {frozenset(found["cited"][p[k]]["author"] for k in "ab") for p in found["pairs"] if 915 in p["citing"]}
        self.assertIn({"Rosa Neves", "Rosa Dutra"}, pairs())
        self.join("Rosa Neves", "Rosa Dutra", "Rosa Dutra")
        self.assertTrue(pairs())
        self.assertTrue(all(len(p) == 2 and "Rosa Neves" not in p for p in pairs()))
        self.assertFalse({"Rosa Neves", "Rosa Dutra"} & self.rows(DUTRA).keys(), "nor does one cite the other")

    def test_currents_have_the_person_once_with_all_the_works(self):
        with db.db_session() as conn:
            currents.add(conn, SOCIAL, "Tito Lopes")
            self.assertEqual(currents.works(conn)[SOCIAL] & WORKS.keys(), {911})
        self.join(shown="Tito Lauro Lopes")
        with db.db_session() as conn:
            self.assertEqual([m["name"] for m in currents.members(conn, SOCIAL) if "Tito" in m["name"]], ["Tito Lauro Lopes"])
            self.assertEqual(currents.works(conn)[SOCIAL] & WORKS.keys(), {911, 912})
        self.assertTrue({911, 912} <= {n["id"] for n in self.get(f"/api/maps/network?current={SOCIAL}")["nodes"]})
        self.assertEqual([c["id"] for c in self.get(f"/api/authors/{LAURO}")["currents"]], [SOCIAL])
        self.call("DELETE", f"/api/currents/{SOCIAL}/members?name=Tito Lauro Lopes")
        with db.db_session() as conn:
            self.assertEqual(currents.works(conn).get(SOCIAL, set()) & WORKS.keys(), set(), "by whichever of the names")

    def test_coverage_and_the_map_of_a_book(self):
        with db.db_session() as conn:
            document = conn.execute("INSERT INTO documents (work_id, source, path, format, is_main) VALUES (913, 'upload', '', 'pdf', 1)").lastrowid
            conn.execute("INSERT INTO pages (document_id, page_num, text) VALUES (?, 1, 'O ponto.')", (document,))
        self.join()
        found = [a for a in self.get("/api/coverage")["authors"] if "Tito" in a["name"]]
        self.assertEqual([a["name"] for a in found], ["Tito Lopes"])
        labels = [c["label"] for c in self.get("/api/maps/book/913?by=author")["columns"]]
        self.assertEqual(sorted(labels), ["Lopes", "Tito Lopes"])

    # --- what comes along by itself

    def test_only_an_abbreviation_that_can_be_of_nobody_else_comes_along(self):
        self.join()
        with db.db_session() as conn:
            people = People(conn)
            for name, comes in (("Tito L. Lopes", True), ("T. Lauro Lopes", True), ("T. Lopes", False), ("Lopes", False), ("Tito Luiz Lopes", False), ("Tito Lauro Neves Lopes", False)):
                self.assertEqual(people.named(name) is not None, comes, name)
            conn.execute("INSERT INTO thinkers (id, name, slug) VALUES (1001, 'Tito Luiz Lopes', 's1001')")
            people = People(conn)
            self.assertIsNone(people.named("Tito L. Lopes"), "it may be either")
            self.assertIsNotNone(people.named("Tito Lopes"), "but a name the user joined is theirs")
        self.assertIn("Tito L. Lopes", self.rows(ROSA))

    def test_who_writes_does_not_know_of_it(self):
        self.join()
        with db.db_session() as conn:
            self.assertEqual((ensure_thinker(conn, "Tito Lauro Lopes"), ensure_thinker(conn, "Tito Lopes")), (LAURO, TOM))
        for writer in ("ingestor", "citations/store", "citations/identify", "corrections", "note_edits", "zotero_sync"):
            self.assertNotIn("same_people", (Path(same_people.__file__).parent / f"{writer}.py").read_text("utf-8"), writer)

    def test_it_speaks_english(self):
        language.use("en")
        self.addCleanup(language.use, "pt")
        self.assertEqual(self.join("Tito Lopes", "Lopes", status=400)["detail"], "Write the whole name: the surname alone may be that of many people.")


class TestInZotero(ZoteroCase):
    """It goes by the name, so it outlives the records, which come and go with Zotero."""

    def setUp(self):
        super().setUp()
        self.addCleanup(self.alone)
        text = "Como Lopes, Tito Lauro. O palco. Rio de Janeiro: Editora, 1990."
        self.one = self.z.item("PEOP0001", authors=[("Tito", "Lopes")], title="O palco vazio", date="2001", citationKey="lopes2001")
        self.z.attach(self.one, "PEOF0001", "attachments:L/um.pdf", pdf("Actors went to stage, as Hale \\(1990\\) showed."))
        self.two = self.z.item("PEOP0002", authors=[("Tito Lauro", "Lopes")], title="O palco cheio", date="2010", citationKey="lopes2010")
        self.z.attach(self.two, "PEOF0002", "attachments:L/dois.pdf", pdf(text))
        self.bring(items=["PEOP0001", "PEOP0002"])
        self.call("POST", "/api/same-people", {"a": "Tito Lopes", "b": "Tito Lauro Lopes", "shown": "Tito Lopes"})

    def alone(self):
        with db.db_session() as conn:
            conn.execute("DELETE FROM same_people")

    def authors(self):
        return [(a["name"], a["works"]) for a in self.call("GET", "/api/bootstrap")["authors"] if "Lopes" in a["name"] and a["works"]]

    def test_a_name_changed_in_zotero(self):
        self.assertEqual(self.authors(), [("Tito Lopes", 2)])
        self.z.write("UPDATE creators SET firstName = 'Tito L.' WHERE firstName = 'Tito Lauro'")
        self.z.write("UPDATE items SET dateModified = '2028-01-01 00:00:00' WHERE key = 'PEOP0002'")
        self.sync()
        self.assertEqual([p["name"] for p in self.work("PEOP0002")["people"]], ["Tito L. Lopes"])
        self.assertEqual(self.authors(), [("Tito Lopes", 2)])
        before = self.everything()
        self.sync()
        self.assertEqual(self.everything(), before, "the second time changes nothing")

    def test_a_work_deleted_brought_again_and_read_again(self):
        with db.db_session() as conn:
            old = conn.execute("SELECT id FROM thinkers WHERE name = 'Tito Lauro Lopes'").fetchone()[0]
        self.call("POST", "/api/works/delete", {"works": [self.work("PEOP0002")["id"]]})
        with db.db_session() as conn:
            conn.execute("DELETE FROM thinkers WHERE id = ?", (old,))
        self.assertEqual(self.authors(), [("Tito Lopes", 1)])
        self.bring(items=["PEOP0002"])
        self.assertEqual(self.authors(), [("Tito Lopes", 2)])
        self.call("POST", "/api/works/reread", {"works": [self.work("PEOP0001")["id"], self.work("PEOP0002")["id"]]})
        self.wait()
        self.assertEqual(self.authors(), [("Tito Lopes", 2)])
        self.call("DELETE", "/api/same-people?name=Tito Lauro Lopes")
        self.assertEqual(sorted(self.authors()), [("Tito Lauro Lopes", 1), ("Tito Lopes", 1)])


if __name__ == "__main__":
    unittest.main()
