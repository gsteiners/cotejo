"""The dissertation as a score: in which sections each person, term, place, source and work is, from the first to the last."""

from unittest import mock

from app import db
from app.services import dissertation, people, same_people
from tests.test_api import client
from tests.test_dissertation import FILL, REFERENCES, WholeCase

H = "Heading1"


class TestScore(WholeCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(self.separate)

    def separate(self):
        with db.db_session() as conn:
            conn.execute("DELETE FROM same_people")

    def chapters(self, *chapters, notes=()):
        """Each one as a file, so its first heading is that of the chapter."""
        for n, paragraphs in enumerate(chapters, 1):
            self.write(f"{n}.docx", *paragraphs, notes=notes if n == 1 else ())
        self.write("Referências.docx", *REFERENCES)
        self.use()

    def score(self, of="person", notes="false"):
        self.data = self.call(f"/score?of={of}&notes={notes}")
        self.names = {s["key"]: s["name"] for c in self.data["chapters"] for s in c["sections"]}
        return {r["name"]: [(self.names[c["section"]], c["count"]) for c in r["counts"]] for r in self.data["rows"]}

    def row(self, name):
        return next(r for r in self.data["rows"] if r["name"] == name)

    def places(self, of, key, **more):
        r = client().get("/api/dissertation/score/places", params={"of": of, "key": key, **more})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def entry(self, name, kind="term"):
        self.assertEqual(client().post("/api/vocabulary", json={"kind": kind, "name": name, "variants": [name.lower()]}).status_code, 200)

    def test_the_sections_in_the_order_of_reading(self):
        self.chapters(
            [(H, "As estreias"), FILL, (H, "A plateia"), FILL, FILL, (H, "A plateia"), FILL],
            [(H, "Os ensaios"), (H, "O ponto"), FILL, (H, "Por escrever")],
        )
        self.score()
        words = len(dissertation.WORD_RE.findall(FILL[1]))
        self.assertEqual([[(s["name"], s["words"]) for s in c["sections"]] for c in self.data["chapters"]], [
            [("As estreias", words), ("A plateia", 2 * words), ("A plateia", words)],  # two with one title are two
            [("O ponto", words)],  # a heading with nothing under it is of what comes next, and the last, of what came before
        ])
        self.assertEqual(len(self.names), 4)

    def test_what_comes_before_any_heading(self):
        self.chapters([FILL, (H, "A plateia"), "O tenente Barroso riu.", FILL])
        self.assertEqual(self.score(), {"Barroso": [("A plateia", 1)]})
        self.assertEqual(self.data["chapters"][0]["sections"][0]["name"], self.data["chapters"][0]["name"])

    def test_people_by_section(self):
        self.chapters(
            [(H, "As estreias"), "O historiador João Lima escreveu. João Lima riu.", FILL, (H, "A plateia"), "O tenente Barroso leu.", FILL],
            [(H, "Os ensaios"), FILL, "O tenente Barroso voltou com João Lima.", FILL],
        )
        self.assertEqual(self.score(), {"João Lima": [("As estreias", 2), ("Os ensaios", 1)], "Barroso": [("A plateia", 1), ("Os ensaios", 1)]})
        self.assertEqual([(r["name"], r["total"], r["chapters"], r["first"]) for r in self.data["rows"]], [("João Lima", 3, 2, 0), ("Barroso", 2, 2, 1)])
        table = {p["name"]: p["total"] for p in self.call("/people")["people"]}
        self.assertEqual({r["name"]: r["total"] for r in self.data["rows"]}, table, "the two screens count the same")

    def test_in_the_notes_only_when_asked(self):
        self.chapters([(H, "As estreias"), "O tenente Barroso leu.", FILL, (H, "A plateia"), "Um som.^1^", FILL], notes=["O tenente Barroso discordou."])
        self.assertEqual(self.score(), {"Barroso": [("As estreias", 1)]})
        self.assertEqual(self.score(notes="true"), {"Barroso": [("As estreias", 1), ("A plateia", 1)]})
        found = self.places("person", self.row("Barroso")["key"], notes="true", section=self.row("Barroso")["counts"][1]["section"])
        self.assertEqual([(p["note"], p["section"], p["hit"]) for p in found], [(1, "A plateia", "Barroso")])

    def test_without_the_notes_they_are_not_read(self):
        self.chapters([(H, "As estreias"), "O tenente Barroso leu.", FILL])
        with mock.patch.object(people, "_apart", side_effect=AssertionError):
            self.assertEqual(list(self.score()), ["Barroso"])

    def test_who_is_hidden_and_who_was_joined(self):
        self.chapters([(H, "As estreias"), "O poeta Tito Lopes leu. O tenente Barroso riu.", FILL, (H, "A plateia"), "O poeta Tito Lauro Nunes saiu.", FILL])
        self.assertEqual(set(self.score()), {"Tito Lopes", "Barroso", "Tito Lauro Nunes"})
        self.call("/people", "POST", {"name": self.row("Barroso")["key"], "what": "hidden"})
        with db.db_session() as conn:
            same_people.join(conn, "Tito Lopes", "Tito Lauro Nunes", "Tito Lopes")
        self.assertEqual(self.score(), {"Tito Lopes": [("As estreias", 1), ("A plateia", 1)]})
        self.assertEqual(len(self.places("person", self.row("Tito Lopes")["key"])), 2)

    def test_terms_and_places(self):
        for name, kind in (("Palco", "term"), ("Lustre", "term"), ("Recife", "place")):
            self.entry(name, kind)
        self.chapters([(H, "O palco"), "No palco do Recife.^1^", FILL, (H, "A plateia"), "Diante do palco.", FILL], notes=["O palco era outro."])
        self.assertEqual(self.score("term"), {"Palco": [("O palco", 2), ("A plateia", 1)], "Lustre": []})  # the title counts, as in Termos
        self.assertEqual(self.row("Lustre")["total"], 0)
        self.assertEqual(self.score("term", "true")["Palco"], [("O palco", 3), ("A plateia", 1)])
        self.assertEqual(self.score("place"), {"Recife": [("O palco", 1)]})

    def test_sources_and_works(self):
        self.chapters(
            [(H, "As estreias"), "Um (PRADO, 1998, p. 3).^1^", FILL, (H, "A plateia"), "Dois.^2^", FILL],
            [(H, "Os ensaios"), "Três (PRADO, 1998; HALE, 1990).", FILL],
            notes=["Arquivo Nacional. Série Justiça, XM 541, 1861.", "Arquivo Nacional. Série Justiça, XM 542, 1862."],
        )
        self.assertEqual(self.score("work"), {"Maestros do palco": [("As estreias", 1), ("Os ensaios", 1)], "Comedy on Stage": [("Os ensaios", 1)]})
        self.assertEqual({r["name"]: (r["author"], r["year"]) for r in self.data["rows"]}["Maestros do palco"], ("Ana Prado", 1998))
        found = {w["title"]: w["citations"] for w in self.call("/support")["works"] if w["place"] != "source"}
        self.assertEqual({r["name"]: r["total"] for r in self.data["rows"]}, found, "the two screens count the same")
        self.assertEqual(self.score("source"), {"Arquivo Nacional": [("As estreias", 1), ("A plateia", 1)]})
        self.assertEqual([p["note"] for p in self.places("source", self.row("Arquivo Nacional")["key"])], [1, 2])

    def test_the_places_are_in_the_order_of_reading(self):
        self.chapters([(H, "As estreias"), "Barroso saiu,^1^ e o tenente Barroso voltou.", "O tenente Barroso riu.", FILL], notes=["O tenente Barroso discordou."])
        self.score(notes="true")
        self.assertEqual([p["note"] for p in self.places("person", self.row("Barroso")["key"], notes="true")], [0, 1, 0, 0])

    def test_what_is_not_there(self):
        self.chapters([(H, "As estreias"), "O tenente Barroso leu.", FILL])
        for url in ("of=person&key=ninguém", "of=person&key=barroso&section=9|1.docx", "of=term&key=99"):
            self.assertIn("Não encontrei mais", self.call(f"/score/places?{url}", status=404)["detail"])
        self.call("/score?of=code", status=422)

    def test_without_a_folder(self):
        self.assertEqual(self.call("/score"), {"chapters": [], "rows": [], "nameless": 0})
