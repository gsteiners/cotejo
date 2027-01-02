"""The dissertation as a whole: the folder it is read from, the people of each chapter, and what each chapter rests on."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import db, language
from app.services import dissertation, manuscript, names, people, same_people, support
from tests import corpus, files
from tests.corpus import PALCO, TEATROS, STAGE
from tests.test_api import client

REFERENCES = [
    ("Heading1", "Referências"),
    ("", "PRADO, Ana. Maestros do palco. Recife: Massangana, 1998."),
    ("", "HALE, David. Comedy on Stage. London: Verso, 1990."),
    ("", "MOTA, Rui da. O camarim. Rio de Janeiro: Vozes, 1970."),
]
FILL = ("", "Este parágrafo só dá tamanho ao capítulo, com palavras comuns que não dizem nada de ninguém e não citam obra alguma. " * 3)


class WholeCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        corpus.load()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.addCleanup(self.forget)
        off = mock.patch.object(manuscript, "zotero_index", return_value=None)
        off.start()
        self.addCleanup(off.stop)

    def forget(self):
        with db.db_session() as conn:
            conn.execute("DELETE FROM app_settings WHERE key = ?", (dissertation.KEY,))
            for table in ("collection_works", "collections", "vocabulary"):
                conn.execute(f"DELETE FROM {table}")

    def write(self, name, *paragraphs, notes=()):
        (self.folder / name).write_bytes(files.chapter([p if isinstance(p, tuple) else ("", p) for p in paragraphs], notes))

    def call(self, url="", method="GET", body=None, status=200):
        r = client().request(method, f"/api/dissertation{url}", json=body)
        self.assertEqual(r.status_code, status, r.text)
        return r.json()

    def use(self):
        return self.call(method="PUT", body={"folder": str(self.folder)})


class TestFolder(WholeCase):
    def names(self, told):
        return [c["name"] for c in told["chapters"]]

    def test_the_files_in_the_order_of_the_chapters(self):
        for name in ("Conclusão", "Capítulo 10", "Capítulo 2", "Introdução", "Referências"):
            self.write(f"{name}.docx", *(REFERENCES if name == "Referências" else [("Heading1", name), FILL]))
        (self.folder / "~$Capítulo 2.docx").write_bytes(b"open in Word")
        told = self.use()
        self.assertEqual([f["name"][:-5] for f in told["files"]], ["Introdução", "Capítulo 2", "Capítulo 10", "Conclusão", "Referências"])
        self.assertEqual((self.names(told), told["references"], told["files"][-1]["chapters"]), (["Introdução", "Capítulo 2", "Capítulo 10", "Conclusão"], 3, 0))
        told = self.call(method="PUT", body={"order": ["Conclusão.docx"], "off": ["Capítulo 2.docx"]})
        self.assertEqual(self.names(told), ["Conclusão", "Introdução", "Capítulo 10"])

    def test_a_folder_that_cannot_be_used(self):
        self.assertIn("Não há nenhum documento", self.call(method="PUT", body={"folder": str(self.folder)}, status=400)["detail"])
        self.assertIn("Não encontrei", self.call(method="PUT", body={"folder": str(self.folder / "x")}, status=400)["detail"])
        self.assertEqual(self.call()["folder"], "")
        self.assertEqual(self.call("/people")["people"], [])

    def test_a_file_that_cannot_be_read_does_not_stop_the_others(self):
        self.write("1.docx", ("Heading1", "Os teatros"), FILL)
        (self.folder / "2.docx").write_bytes(b"nada")
        told = self.call(method="PUT", body={"folder": f'"{self.folder}"'})  # as Windows copies it
        self.assertEqual((self.names(told), bool(told["files"][0]["error"]), bool(told["files"][1]["error"])), (["Os teatros"], False, True))

    def test_it_follows_what_is_saved_and_changes_nothing(self):
        self.write("1.docx", ("Heading1", "Os teatros"), FILL)
        before = (self.folder / "1.docx").read_bytes()
        first = self.use()
        self.assertEqual((self.folder / "1.docx").read_bytes(), before)
        self.assertEqual(self.call()["version"], first["version"])
        self.write("1.docx", ("Heading1", "Os palcos"), FILL, FILL)
        again = self.call()
        self.assertEqual(self.names(again), ["Os palcos"])
        self.assertNotEqual(again["version"], first["version"])

    def test_the_whole_text_in_one_file(self):
        self.write("tudo.docx", ("TOC1", "Introdução 5"), ("Heading1", "Introdução"), FILL, ("Heading1", "Os teatros"), FILL, "Segundo Prado (1998).", *REFERENCES)
        self.assertEqual([(c["name"], c["citations"]) for c in self.use()["chapters"]], [("Introdução", 0), ("Os teatros", 1)])

    def test_what_was_said_of_the_example_stays_there(self):
        self.write("1.docx", ("Heading1", "Os teatros"), FILL)
        example = self.folder / "example"
        example.mkdir()
        shutil.copy(self.folder / "1.docx", example)
        before, dissertation.EXAMPLE = dissertation.EXAMPLE, example
        self.addCleanup(setattr, dissertation, "EXAMPLE", before)
        self.call(method="PUT", body={"folder": str(example)})
        self.assertTrue(self.call()["is_example"])
        for what in ("known", "twice"):
            self.call("/people", "POST", {"name": "Joaquim Nabuco", "what": what})
        self.use()
        with db.db_session() as conn:
            self.assertEqual([dissertation.choices(conn)[what] for what in ("known", "twice")], [[], []])


class PeopleCase(WholeCase):
    def people(self, *chapters, notes=()):
        for n, paragraphs in enumerate(chapters, 1):
            self.write(f"{n}.docx", ("Heading1", f"Capítulo {n}"), *paragraphs, FILL, *REFERENCES, notes=notes)
        self.use()
        return {p["name"]: p for p in self.call("/people")["people"]}


class TestPeople(PeopleCase):
    def test_who_is_a_person(self):
        found = self.people([
            "O general Osório partiu do Rio de Janeiro. O visconde de Taunay ficou. O soldado Zeferino fugiu da Guerra do Paraguai com José Mariano.",
            "Segundo Prado, a Companhia de Fiação do Estado de Minas era pobre (Hale, 1990). O Ministro da Guerra negou.^1^",
        ], notes=["O tenente Barroso discordou."])
        self.assertEqual(set(found), {"Osório", "visconde de Taunay", "Zeferino", "José Mariano", "Ana Prado"})
        self.assertEqual([n for n, p in found.items() if p["is_author"]], ["Ana Prado"])

    def test_introduced_or_not(self):
        found = self.people([
            "O historiador João Lima escreveu. Pedro Alves, tenente do Exército, leu. José Dias (1849-1910) morreu.",
            "Manuel Reis chegou cedo. Para Antônio Souza, o som era outro. Francisco Pinto saiu. O tenente Francisco Pinto voltou.",
        ])
        self.assertEqual({n: (p["told_at"], p["told"]) for n, p in found.items()}, {
            "João Lima": (0, "role"), "Pedro Alves": (0, "after"), "José Dias": (0, "dates"), "Manuel Reis": (-1, ""), "Antônio Souza": (-1, ""), "Francisco Pinto": (1, "role"),
        })

    def test_one_person_by_the_surname_in_other_chapters(self):
        found = self.people(["O general Joaquim Osório partiu."], ["Nada aqui."], ["Osório voltou."], ["Osório ficou."])
        p = found["Joaquim Osório"]
        self.assertEqual((p["total"], sorted(p["counts"].values()), p["first"], [r["at"] for r in p["returns"]]), (3, [1, 1, 1], "1.docx", [1]))
        places = self.call(f"/people/places?key={p['key']}")
        self.assertEqual([(x["chapter"], x["hit"]) for x in places], [("1.docx", "Joaquim Osório"), ("3.docx", "Osório"), ("4.docx", "Osório")])

    def test_what_the_user_says(self):
        self.people(["Manuel Reis chegou. O velho Quincas riu, e Quincas saiu."])
        say = lambda name, what, on=True: self.call("/people", "POST", {"name": name, "what": what, "on": on})
        say("Quincas", "added")
        say("manuel reis", "known")
        data = self.call("/people")
        found = {p["name"]: p for p in data["people"]}
        self.assertEqual((found["Quincas"]["total"], data["added"], bool(found["Manuel Reis"]["known"])), (2, ["Quincas"], True))
        say("manuel reis", "known", False)
        say("quincas", "hidden")
        found = {p["name"]: p for p in self.call("/people")["people"]}
        self.assertEqual((found["Manuel Reis"]["known"], bool(found["Quincas"]["hidden"])), ("", True))
        self.call("/people/places?key=ninguem", status=404)


class TestApart(PeopleCase):
    """Who is only in the notes and in the citations."""

    def cited(self):
        return {p["name"]: p for p in self.call("/people")["cited"]}

    def test_authors_who_are_only_cited(self):
        found = self.people(
            ["O general Joaquim Osório partiu (Prado, 1998, p. 3; Hale, 1990). Segundo Prado, não.^1^ Era cedo (Brasil, 1855)."], ["Nada (Prado, 1998). Outro (Ibidem, p. 4)."],
            notes=["HALE, David. Comedy on Stage. London: Verso, 1990, p. 7."],
        )
        self.assertEqual({n: (p["counts"], p["apart"]) for n, p in found.items()}, {"Joaquim Osório": ({"1.docx": 1}, {}), "Ana Prado": ({"1.docx": 1}, {"1.docx": 1, "2.docx": 2})})
        cited = self.cited()
        self.assertEqual(list(cited), ["David Hale"], "neither who is in the text, nor who is only in the references, nor a country")
        hale = cited["David Hale"]
        self.assertEqual((hale["apart"]["1.docx"], hale["counts"], hale["total"], hale["first"], hale["told_at"], hale["is_author"]), (2, {}, 0, "", -1, True))
        places = self.call(f"/people/places?key={hale['key']}")
        self.assertEqual([(p["apart"], p["note"]) for p in places if p["chapter"] == "1.docx"], [("citation", 0), ("note", 1)])
        self.assertEqual(places[0]["hit"], "(Prado, 1998, p. 3; Hale, 1990)")
        prado = self.call("/people/places?key=ana prado")
        self.assertEqual([p["apart"] for p in prado], ["", "citation", "citation", "citation"], "the text comes first, as `told_at` and `returns` count its places")

    def test_others_count_in_a_note_only_if_the_text_names_them(self):
        found = self.people(
            ["O general Joaquim Osório partiu. O editor José Olímpio ficou. O tenente Barroso riu.^1^"], ["Nada.^1^"],
            notes=["Osório discordou de Manuel Reis. Ver Antônio Barroso e, de novo, Barroso. LIMA, Rui. O palco. Rio de Janeiro: José Olímpio, 1950. O tenente Zeferino morreu em Santos."],
        )
        self.assertEqual({n: p["apart"] for n, p in found.items()}, {"Joaquim Osório": {"1.docx": 1, "2.docx": 1}, "José Olímpio": {}, "Barroso": {}})
        self.assertNotIn("Manuel Reis", self.cited())
        self.assertNotIn("Zeferino", self.cited())

    def test_what_is_not_in_the_references(self):
        """Publishers and cities look like a surname and a year: in a note, somebody must have a given name that is known."""
        self.people(["Um (Barroso, 1990).^1^"], notes=["MELO, Pedro de. O palco. São Paulo: Graal, 1989, p. 5. Universidade de Campinas, 2003. MINISTÉRIO DA CULTURA. Relatório. Rio de Janeiro: Typographia Nacional, 1855."])
        self.assertEqual(set(self.cited()), {"Barroso", "Pedro de Melo"})

    def test_said_not_to_be_a_person(self):
        self.people(["Um (Hale, 1990)."])
        self.call("/people", "POST", {"name": "david hale", "what": "hidden"})
        self.assertEqual(self.cited()["David Hale"]["hidden"], "david hale")

    def test_names_that_the_user_joined(self):
        self.write("1.docx", ("Heading1", "Capítulo 1"), "Um (Hale, 1990). Dois (Stone, 1995).", FILL, *REFERENCES, ("", "STONE, David. More Comedy. London: Verso, 1995."))
        self.use()
        self.assertEqual(set(self.cited()), {"David Hale", "David Stone"})
        with db.db_session() as conn:
            same_people.join(conn, "David Hale", "David Stone", "David Stone")
        self.addCleanup(self.separate)
        self.assertEqual({n: p["apart"] for n, p in self.cited().items()}, {"David Stone": {"1.docx": 2}})

    def separate(self):
        with db.db_session() as conn:
            conn.execute("DELETE FROM same_people")


class TestTwice(PeopleCase):
    """Somebody introduced again a little later."""

    def again(self, *chapters, **more):
        return {n: [(a["first"], a["at"]) for a in p["again"]] for n, p in self.people(*chapters, **more).items() if p["again"]}

    def test_introduced_twice_in_a_chapter(self):
        found = self.people(["O jornalista Pedro Lima escreveu. Lima riu.", "No fim, Pedro Lima, jornalista de Recife, voltou."])["Pedro Lima"]
        self.assertEqual([(a["first"], a["at"]) for a in found["again"]], [(0, 2)])
        places = self.call(f"/people/places?key={found['key']}")
        self.assertEqual([places[i]["hit"] for i in (0, 2)], ["Pedro Lima", "Pedro Lima"])
        self.assertIn("jornalista de Recife", places[2]["after"])

    def test_what_introduces_again(self):
        for text in (
            "José Dias (1849-1910) morreu. José Dias (1849-1910) morreu.",
            "O historiador José Dias leu. O historiador norte-americano José Dias riu.",
            "José Dias, secretário do teatro, leu. O médico José Dias riu.",
            "José Dias, que fugiu do palco, leu. Dias, um dos mais importantes escritores do Recife, riu.",
            "José Dias, filho de Ana, leu. Dias era o antigo ministro da Cultura.",
            "José Dias, nascido em Olinda, leu. Dias, nascido em Olinda, riu.",
        ):
            with self.subTest(text):
                self.assertEqual(self.again([text]), {"José Dias": [(0, 1)]})

    def test_what_does_not(self):
        """Most are from real books: a mistake here blames who did nothing wrong."""
        first = "José Dias, secretário do teatro, leu. "
        for text in (
            "Mota e Dias, cada um no seu palco, enfrentaram a falta de atores.",
            "O general José Dias partiu. O general José Dias voltou.",
            "O secretário Dias partiu. Dom José Dias voltou.",
            "O historiador Dias partiu.",
            "Estavam ali Dias, o general Osório e o resto.",
            "Chegaram Dias, o imperador e o ministro.",
            "Como escreveu Dias, o imperador hesitava diante da plateia.",
            "Depois da morte de Dias, o ator da companhia, Genésio, fechou a cortina.",
            "Sem ser como Dias, muitos outros políticos sonhavam com isso.",
            "O ator escreveu a José Dias. O pai de José Dias riu.",
            "Dias, que riu muito, saiu. Dias, muito cedo, voltou.",
        ):
            with self.subTest(text):
                self.assertEqual(self.again([first + text]), {})

    def test_far_from_each_other(self):
        said = "O jornalista Pedro Lima escreveu."
        self.assertEqual(self.again([said], [said]), {"Pedro Lima": [(0, 1)]}, "another chapter, but near")
        with mock.patch.object(people, "FAR", 50):
            self.assertEqual(self.again([said], [said]), {})
            self.assertEqual(self.again([said, FILL, FILL, said]), {"Pedro Lima": [(0, 1)]}, "far, but in the same chapter")

    def test_what_does_not_introduce_is_no_first_time(self):
        self.assertEqual(self.again(["Mota e José Dias, cada um no seu palco, saíram. Dias, secretário do teatro, riu."]), {})
        self.assertEqual(self.again(["José Dias riu. Depois Dias, que riu de novo, saiu. Dias, secretário do teatro, leu."]), {})

    def test_dismissed(self):
        text = ["O jornalista Pedro Lima escreveu. O jornalista Pedro Lima riu."]
        key = self.people(text)["Pedro Lima"]["key"]
        say = lambda on: self.call("/people", "POST", {"name": key, "what": "twice", "on": on})
        say(True)
        found = self.people(text + ["Nada aqui."])["Pedro Lima"]
        self.assertEqual((found["twice"], len(found["again"]), found["known"]), (key, 1, ""))
        # With a fuller name the key is another, and what was said stays.
        found = self.people(text + ["O velho Pedro Lima Prado morreu."])
        self.assertEqual([(p["key"], p["twice"]) for p in found.values() if p["again"]], [("pedro lima prado", key)])
        say(False)
        self.assertEqual(self.people(text)["Pedro Lima"]["twice"], "")


class TestWords(WholeCase):
    def test_by_chapter(self):
        self.write("1.docx", ("Heading1", "Capítulo 1"), "Os operários de Londres. Um operário.^1^", FILL, notes=["Outro operário."])
        self.write("2.docx", ("Heading1", "Capítulo 2"), "Nada.", FILL)
        self.use()
        r = client().post("/api/vocabulary", json={"kind": "term", "name": "Operário", "variants": ["operário"]})
        self.assertEqual(r.status_code, 200, r.text)
        row = self.call("/words?kind=term")["rows"][0]
        self.assertEqual({k: n for k, n in row["counts"].items() if n}, {"1.docx": 2})
        self.assertEqual(self.call("/words?kind=term&notes=true")["rows"][0]["counts"]["1.docx"], 3)
        self.assertEqual(self.call("/words?kind=place")["rows"], [])
        places = self.call(f"/words/{row['id']}?notes=true")
        self.assertEqual([(g["chapter"], [(p["hit"], p["note"]) for p in g["places"]]) for g in places], [("1.docx", [("operários", 0), ("operário", 0), ("operário", 1)])])


class TestThrough(WholeCase):
    """Who is in the same paragraphs as a word."""

    def through(self, *chapters, notes=(), word="plateia", more="", **said):
        """The chapters by themselves, each with a list of references, and what is told of the word in them."""
        for n, paragraphs in enumerate(chapters, 1):
            self.write(f"{n}.docx", ("Heading1", f"Capítulo {n}"), *paragraphs, FILL, *REFERENCES, notes=notes)
        self.use()
        r = client().post("/api/vocabulary", json={"kind": "term", "name": word, "variants": [word]})
        self.assertEqual(r.status_code, 200, r.text)
        self.id = next(e["id"] for e in self.call("/words?kind=term")["rows"] if e["name"] == word)
        return self.again(more)

    def again(self, more=""):
        self.data = self.call(f"/words/{self.id}/through?{more}")
        return {(r["kind"], r["name"]): r for r in self.data["rows"]}

    def shared(self, found):
        return {name: (r["shared"], r["total"]) for (_, name), r in found.items()}

    def test_who_is_in_the_same_paragraphs(self):
        found = self.through(
            ["O general Joaquim Osório viu a plateia e de novo a plateia. Osório riu.", "A plateia saiu (Prado, 1998, p. 3).", "Osório voltou (Hale, 1990).", "A plateia ficou."],
            ["Nada de Osório aqui."],
        )
        self.assertEqual(self.shared(found), {"Joaquim Osório": (1, 3), "Ana Prado": (1, 1), "Maestros do palco": (1, 1)}, "a paragraph counts once, and Hale is in another")
        self.assertEqual(found["person", "Joaquim Osório"]["all"], {"1.docx": 2, "2.docx": 1})
        self.assertEqual((self.data["paragraphs"], self.data["counts"], self.data["alone"], self.data["of"]), (3, {"1.docx": 3}, 1, 7))

    def test_a_note_counts_with_the_paragraph_that_calls_it(self):
        text = ["A plateia saiu.^1^", "O palco ficou.^2^ Nada mais.^3^"]
        notes = ["HALE, David. Comedy on Stage. London: Verso, 1990, p. 7.", "PRADO, Ana. Maestros do palco. Recife: Massangana, 1998, p. 9. Arquivo Nacional. Série Justiça, 1861.", "Era outra plateia."]
        found = self.through(text, notes=notes)
        self.assertEqual(set(found), {("person", "David Hale"), ("work", "Comedy on Stage")}, "who is cited in a note is with the word of the text, with the option off too")
        self.assertEqual(self.data["paragraphs"], 1)
        found = self.again("notes=true")
        self.assertEqual((self.data["paragraphs"], {k for k, _ in found}), (2, {"person", "work", "source"}))
        self.assertEqual(found["source", "Arquivo Nacional"]["shared"], 1, "one note has the word, and another, of the same paragraph, the source")

    def test_a_heading_is_no_paragraph(self):
        self.through([("Heading1", "A plateia de Ana Prado^1^"), "O palco (Prado, 1998)."], notes=["A plateia (Hale, 1990)."])
        self.assertEqual((self.data["paragraphs"], self.data["outside"], self.data["rows"]), (0, 1, []))
        self.again("notes=true")
        self.assertEqual((self.data["paragraphs"], self.data["outside"]), (0, 2))

    def test_the_main_one(self):
        one, other = "A plateia saiu (Prado, 1998).", "A plateia ficou (Hale, 1990)."
        self.through([one, one, other, "Nada (Hale, 1990)."], [one], [other], ["Nada de ninguém."], ["Nada (Prado, 1998)."])
        main = self.data["main"]
        self.assertEqual((self.data["paragraphs"], self.data["least"], main["key"]), (5, 5, "person:ana prado"))
        self.assertEqual((main["without"], main["neither"]), (["3.docx"], ["4.docx"]))
        prado = self.data["rows"][0]
        self.assertEqual((prado["shared"], prado["counts"], prado["total"]), (3, {"1.docx": 2, "2.docx": 1}, 4))
        self.assertEqual([next(r["kind"] for r in self.data["rows"] if r["key"] == k) for k in main["tied"]], ["work"], "only her book is in as many")

    def test_few_paragraphs_have_no_main_one(self):
        self.through(["A plateia saiu (Prado, 1998)."] * 4)
        self.assertEqual((self.data["paragraphs"], self.data["main"], self.data["rows"][0]["shared"]), (4, None, 4))

    def test_nobody_who_comes_back_is_no_main_one(self):
        self.through(["A plateia (Prado, 1998).", "A plateia (Hale, 1990).", "A plateia.", "A plateia.", "A plateia."])
        self.assertEqual((self.data["paragraphs"], self.data["main"], self.data["alone"]), (5, None, 3))

    def test_who_is_everywhere_says_so(self):
        """With as many paragraphs, the one who is less in the rest comes first."""
        both = "A plateia viu o general Joaquim Osório e o tenente Pedro Alves."
        self.through([both] * 5 + ["Joaquim Osório riu."] * 6)
        self.assertEqual([(r["name"], r["shared"], r["total"]) for r in self.data["rows"]], [("Pedro Alves", 5, 5), ("Joaquim Osório", 5, 11)])
        self.assertEqual(self.data["main"]["tied"], ["person:joaquim osorio"])

    def test_one_chapter(self):
        one = "A plateia saiu (Prado, 1998)."
        self.through([one] * 5, [one], ["Nada."], more="chapter=1.docx")
        row = self.data["rows"][0]
        self.assertEqual((self.data["paragraphs"], row["shared"], row["counts"], row["total"]), (5, 5, {"1.docx": 5}, 6), "the total is always that of the whole dissertation")
        self.assertEqual((self.data["main"]["without"], self.data["main"]["neither"]), ([], []))
        places = self.call(f"/words/{self.id}/through/paragraphs?by={row['key']}&chapter=2.docx")
        self.assertEqual([p["chapter"] for p in places], ["2.docx"])

    def test_who_is_not_a_person(self):
        text = ["A plateia viu Manuel Reis, e saiu (Hale, 1990)."]
        self.assertEqual({k for k, _ in self.through(text)}, {"person", "work"})
        for name in ("manuel reis", "david hale"):
            self.call("/people", "POST", {"name": name, "what": "hidden"})
        self.assertEqual(set(self.again()), {("work", "Comedy on Stage")}, "the work that is cited is still there")

    def test_names_that_the_user_joined(self):
        self.addCleanup(self.separate)
        text = ["A plateia viu o tenente Tito Lopes.", "A plateia viu o tenente Davi Moreira."]
        self.assertEqual(set(self.through(text)), {("person", "Tito Lopes"), ("person", "Davi Moreira")})
        with db.db_session() as conn:
            same_people.join(conn, "Tito Lopes", "Davi Moreira", "Davi Moreira")
        self.assertEqual(self.shared(self.again()), {"Davi Moreira": (2, 2)})

    def separate(self):
        with db.db_session() as conn:
            conn.execute("DELETE FROM same_people")

    def test_of_an_apud_the_work_that_was_read(self):
        found = self.through(["A plateia saiu (Hale, 1990 apud Prado, 1998, p. 3)."])
        self.assertEqual(set(found), {("person", "David Hale"), ("person", "Ana Prado"), ("work", "Maestros do palco")})

    def test_sources_without_a_name_are_counted_apart(self):
        found = self.through(["A plateia saiu.^1^"], notes=["Caixa 7, fl. 2."])
        self.assertEqual((found, self.data["nameless"], self.data["alone"]), ({}, 1, 0))

    def test_the_shared_paragraphs(self):
        self.through(["A plateia saiu cedo.^1^", "Segundo Ana Prado, a plateia ficou.", "Ana Prado riu."], notes=["Ver PRADO, Ana. Maestros do palco. Recife: Massangana, 1998, p. 9."])
        found = self.call(f"/words/{self.id}/through/paragraphs?by=person:ana prado")
        self.assertEqual(len(found), 2)
        first, second = found
        self.assertEqual([(p["text"], p["mark"]) for p in first["pieces"]], [("A ", ""), ("plateia", "word"), (" saiu cedo.", "")])
        self.assertEqual([(n["note"], [p["mark"] for p in n["pieces"] if p["mark"]]) for n in first["notes"]], [(1, ["who"])])
        self.assertEqual([p["text"] for p in second["pieces"] if p["mark"] == "who"], ["Ana Prado"])
        self.assertEqual("".join(p["text"] for p in second["pieces"]), "Segundo Ana Prado, a plateia ficou.")
        self.call(f"/words/{self.id}/through/paragraphs?by=person:ninguem", status=404)
        self.call("/words/999999/through", status=404)

    def test_without_a_folder(self):
        r = client().post("/api/vocabulary", json={"kind": "term", "name": "plateia", "variants": ["plateia"]})
        self.assertEqual(r.status_code, 200, r.text)
        found = self.call(f"/words/{self.call('/words?kind=term')['rows'][0]['id']}/through")
        self.assertEqual((found["paragraphs"], found["rows"], found["main"]), (0, [], None))


class TestSupport(WholeCase):
    def setUp(self):
        super().setUp()
        self.write("1.docx", ("Heading1", "Capítulo 1"), "Um (PRADO, 1998, p. 3). Dois (PRADO, 1998, p. 5). Três, “os maestros do teatro voltavam sempre muito tarde” (HALE, 1990, p. 9).", "Quatro.^1^", FILL,
                   notes=["Arquivo Nacional. Série Justiça, XM 541, 1861."])
        self.write("2.docx", ("Heading1", "Capítulo 2"), "Segundo Rui da Mota (1970), sim. Também (LIMA, 2005) e (MOTA, 1970).", FILL, *REFERENCES)
        self.use()

    def works(self):
        self.data = self.call("/support")
        return {w["author"] or w["title"]: w for w in self.data["works"]}

    def test_the_weight_of_each_work(self):
        found = self.works()
        self.assertEqual({k: (w["place"], w["work_id"], w["citations"], w["quotes"]) for k, w in found.items()}, {
            "Ana Prado": ("here", PALCO, 2, 0), "David Hale": ("here", STAGE, 1, 1), "Bento Lima": ("here", TEATROS, 1, 0), "Rui da Mota": ("missing", None, 2, 0), "Arquivo Nacional": ("source", None, 1, 0),
        })
        self.assertEqual([p["page"] for p in found["Ana Prado"]["places"]], ["p. 3", "p. 5"])
        self.assertEqual(found["Ana Prado"]["places"][0]["hit"], "(PRADO, 1998, p. 3)")
        self.assertEqual([(s["name"], s["citations"], s["works"], s["most"]) for s in self.data["sections"]], [("Capítulo 1", 4, 3, 2), ("Capítulo 2", 3, 2, 2)])

    def test_the_collections_divide_the_whole(self):
        with db.db_session() as conn:
            for key, name, parent in (("R", "corpus", ""), ("A", "Brasil", "R"), ("B", "EUA", "R")):
                conn.execute("INSERT INTO collections (key, name, parent_key) VALUES (?, ?, ?)", (key, name, parent))
            for key, work in (("A", PALCO), ("A", TEATROS), ("B", STAGE), ("B", TEATROS), ("B", 3)):
                conn.execute("INSERT INTO collection_works (collection_key, work_id) VALUES (?, ?)", (key, work))
        found = self.works()
        self.assertEqual((self.data["divide"], {k: w["group"] for k, w in found.items()}), ("R", {"Ana Prado": "A", "David Hale": "B", "Bento Lima": "A+B", "Rui da Mota": "fora", "Arquivo Nacional": "fontes"}))
        self.assertEqual([g["label"] for g in self.data["groups"]], ["Brasil", "Brasil e EUA", "EUA", "Arquivos e jornais", "Fora do Cotejo"])
        self.assertEqual({g["key"]: (g["total"], [w["id"] for w in g["works"]]) for g in self.data["unused"]}, {"A": (2, []), "B": (3, [3])})
        self.call(method="PUT", body={"divide": "gone"})
        self.works()
        self.assertEqual(self.data["divide"], "R")

    def test_where_the_cited_page_is_in_the_file(self):
        self.assertEqual({p["page_num"] for w in self.works().values() for p in w["places"]}, {0})  # no file was read
        with db.db_session() as conn:
            for work, form, printed in ((PALCO, "pdf", ("", "2-3", "4")), (STAGE, "epub", ("9",))):
                doc = db.insert_row(conn, "documents", {"work_id": work, "source": "upload", "path": "p", "format": form, "is_main": 1, "status": "read"})
                self.addCleanup(self.drop, doc)
                for n, label in enumerate(printed, 1):
                    db.insert_row(conn, "pages", {"document_id": doc, "page_num": n, "printed_page": label, "text": ""})
        found = self.works()
        self.assertEqual([(p["page"], p["page_num"]) for p in found["Ana Prado"]["places"]], [("p. 3", 2), ("p. 5", 0)])
        self.assertEqual([p["page_num"] for p in found["David Hale"]["places"]], [0])  # the 9 of an EPUB is no page

    def test_what_was_coded_and_not_used(self):
        with db.db_session() as conn:
            doc = db.insert_row(conn, "documents", {"work_id": STAGE, "source": "upload", "path": "h.pdf", "format": "pdf", "is_main": 0, "status": "read"})
            self.addCleanup(self.drop, doc)
            ids = [db.insert_row(conn, "highlights", {
                "document_id": doc, "zotero_key": f"DISS{n}", "kind": "highlight", "text": text, "page_num": n, "page_label": label, "tags_json": json.dumps(["cod: som/volta"]),
            }) for n, (text, label) in enumerate([("Uma página citada.", "9"), ("Eis que os maestros do teatro voltavam sempre muito tarde, dizia.", "30"), ("Isto ninguém usou ainda.", "31")], 1)]
        found = self.call("/support/codes?code=som")
        self.assertEqual((found["total"], found["used"], [(w["id"], w["used"], w["left"], w["cited"]) for w in found["works"]]), (3, 2, [(STAGE, ids[:2], ids[2:], 1)]))
        found = self.call("/support/codes?code=som&chapter=2.docx")
        self.assertEqual((found["used"], found["works"][0]["cited"]), (0, 0))

    def drop(self, doc):
        with db.db_session() as conn:
            conn.execute("DELETE FROM documents WHERE id = ?", (doc,))


class TestBalance(WholeCase):
    def balance(self, *paragraphs, notes=(), references=REFERENCES):
        """The sections of a chapter, by heading. The balance of the chapter itself is in `self.chapter`."""
        self.write("1.docx", ("Heading1", "Capítulo 1"), *paragraphs, FILL, notes=notes)
        self.write("2.docx", *references)
        self.use()
        self.data = self.call("/support/balance")
        self.assertEqual([c["key"] for c in self.data["chapters"]], ["1.docx"])
        self.chapter = self.data["chapters"][0]
        return self.chapter["sections"]

    def words(self, n):
        return " ".join(["palavra"] * n)

    def years(self, row):
        return [(d["decade"], [w["year"] for w in d["works"]]) for d in row["decades"]]

    def test_sources_against_works(self):
        first, second = self.balance(
            "Um (PRADO, 1998, p. 3). Dois (HALE, 1990).^1^ A lei (BRASIL, 1871) mandava.", ("Heading1", "1.1 Depois"), "Três (PRADO, 1998).^2^",
            notes=["Arquivo Nacional. Série Justiça, XM 541, 1861.", "Arquivo Nacional. Série Justiça, XM 542, 1862."],
        )
        self.assertEqual([(r["name"], r["citations"], r["sources"]) for r in (self.chapter, first, second)], [("Capítulo 1", 6, 3), ("Capítulo 1", 4, 2), ("1.1 Depois", 2, 1)])
        self.assertEqual([(c["citations"], c["source"]) for c in self.chapter["cited"]], [(2, False), (2, True), (1, False), (1, True)])
        self.assertEqual(self.data["lean"], 5)
        known = {w["key"] for w in self.call("/support")["works"]}
        self.assertEqual({c["key"] for c in self.chapter["cited"]}, known, "the screen takes the names of the works from there")

    def test_when_the_works_are_of(self):
        first, second = self.balance(
            "Um (PRADO, 1998), dois (PRADO, 1998), três (MOTA, 1970) e quatro (LIMA, 2005).^1^", ("Heading1", "1.1 Depois"), "Um (PRADO, 1998) e dois (HALE, 1990).",
            notes=["Arquivo Nacional. Série Justiça, XM 541, 1861."],
        )
        self.assertEqual((self.years(first), first["median"], first["dated"]), ([(1970, [1970]), (1990, [1998]), (2000, [2005])], 1998, 3), "a work counts once, and a source does not")
        self.assertEqual((self.years(second), second["median"]), ([(1990, [1990, 1998])], 1994))
        self.assertEqual((self.years(self.chapter), self.chapter["median"], self.chapter["dated"]), ([(1970, [1970]), (1990, [1990, 1998]), (2000, [2005])], 1994, 4), "one cited in two sections counts once in the chapter")

    def test_the_year_is_that_of_the_edition_cited(self):
        other = [("Heading1", "Referências"), ("", "HALE, David. Comedy on Stage. London: Verso, 2004."), ("", "PRADO, Ana. Maestros do palco. Recife: Massangana, 1998.")]
        row = self.balance("Um (HALE, 2004), dois (HALE, 2004).", references=other)[0]
        self.assertEqual([c["key"] for c in row["cited"]], [f"w{STAGE}"])
        self.assertEqual(self.years(row), [(2000, [2004])], "and not 1990, which the record has")

    def test_a_work_without_a_year_is_apart(self):
        row = self.balance("Um (PRADO, 1998).^1^", notes=["MELO, Rita. O ponto e a cortina do teatro. Recife: Palco, s.d., p. 3."])[0]
        self.assertEqual((row["citations"], row["sources"], row["dated"], len(row["undated"]), row["median"]), (2, 0, 1, 1, 1998))
        none = self.balance("Nada.")[0]
        self.assertEqual((none["decades"], none["median"], none["dated"], none["undated"]), ([], 0, 0, []))

    def test_direct_quotation(self):
        text = f"Diz “{self.words(6)}” (PRADO, 1998, p. 3) e um “termo de quatro palavras”."
        long = f"{self.words(12)} (HALE, 1990, p. 9)"
        row = self.balance(text, ("Quote", long), "Fim.^1^", notes=[f"Também “{self.words(30)}” (PRADO, 1998)."])[0]
        fill = len(FILL[1].split())
        self.assertEqual((row["quoted"], row["passages"], row["blocks"]), (18, 2, 1), "nothing of a note, nor a term")
        self.assertEqual(row["words"], 17 + 16 + 1 + fill, "nor the words of the note and of the heading")
        self.assertEqual([(q["words"], q["is_block"], q["work_id"]) for q in row["quotes"]], [(6, False, PALCO), (12, True, STAGE)])
        self.assertEqual(row["quotes"][0]["hit"], f"“{self.words(6)}”")

    def test_paragraphs_of_one_long_quotation(self):
        block = ("Quote", self.words(10))
        cited = ("Quote", f"{self.words(10)} (HALE, 1990, p. 9)")
        for paragraphs, blocks in (((block, cited), 1), ((cited, cited), 2), ((block, "E mais.", block), 2), ((("Quote", f"{self.words(10)}.^1^"), block), 2), ((block, ("Heading1", "1.1 Depois"), block), 2)):
            with self.subTest(blocks=blocks, n=len(paragraphs)):
                self.balance(*paragraphs, notes=["PRADO, Ana. Maestros do palco, p. 3."])
                self.assertEqual(self.chapter["blocks"], blocks)

    def test_too_much_quotation(self):
        for around, much in ((15, False), (14, True)):
            row = self.balance("Abre.", ("Heading1", "1.1 Citada"), f"{self.words(around)} “{self.words(5)}”", ("Heading1", "1.2 Fim"))[1]
            self.assertEqual((row["name"], row["words"], row["quoted"], row["much"]), ("1.1 Citada", around + 5, 5, much))
        self.assertEqual(self.data["much"], 25)

    def runs(self, *paragraphs, notes=()):
        return [[(r["author"], len(r["places"])) for r in s["runs"]] for s in self.balance(*paragraphs, notes=notes)]

    def test_one_author_many_times_in_a_row(self):
        self.assertEqual(self.runs("Um (PRADO, 1998, p. 3). Dois (PRADO, 1998). Três (Ibidem, p. 5). Quatro (HALE, 1990)."), [[("Ana Prado", 3)]])
        places = self.chapter["sections"][0]["runs"][0]["places"]
        self.assertEqual([(p["hit"], p["work_id"]) for p in places], [("(PRADO, 1998, p. 3)", PALCO), ("(PRADO, 1998)", PALCO), ("(Ibidem, p. 5)", PALCO)])
        self.assertEqual(self.runs("Um (PRADO, 1998). Dois (PRADO, 1998). Três (HALE, 1990). Quatro (PRADO, 1998)."), [[]])
        self.assertEqual(self.runs("Um (PRADO, 1998). Dois (PRADO, 1998).", ("Heading1", "1.1 Depois"), "Três (PRADO, 1998)."), [[], []], "each section is apart")
        self.assertEqual(self.data["row"], 3)

    def test_a_note_is_read_where_it_is_called(self):
        source, hale = "Arquivo Nacional. Série Justiça, XM 541, 1861.", "HALE, David. Comedy on Stage. London: Verso, 1990, p. 4."
        text = "Um (PRADO, 1998). Dois (PRADO, 1998).{} Três (PRADO, 1998)."
        self.assertEqual(self.runs(text.format("")), [[("Ana Prado", 3)]])
        for note in (source, hale):
            self.assertEqual(self.runs(text.format("^1^"), notes=[note]), [[]])
        prado = "PRADO, Ana. Maestros do palco. Recife: Massangana, 1998, p. 4."
        self.assertEqual(self.runs("Um (PRADO, 1998).^1^ Dois (PRADO, 1998).", notes=[prado]), [[("Ana Prado", 3)]])
        self.assertEqual([p["note"] for p in self.chapter["sections"][0]["runs"][0]["places"]], [0, 1, 0])

    def test_who_is_the_same_author(self):
        class Nobody:
            may_be = staticmethod(names.compatible)
            shown = staticmethod(lambda name: name)

        ana, jose, silva, both = ["Ana Silva"], ["José Silva"], ["Silva"], ["Ana Silva", "Rui Mota"]
        for cited, found in (
            ([ana, silva, ana], [(["Ana Silva"], 0, 3)]),
            ([ana, silva, jose], []),
            ([ana, silva, jose, jose], [(["José Silva"], 1, 4)]),
            ([ana, both, both], [(["Ana Silva"], 0, 3)]),
            ([both, both, both], [(["Ana Silva", "Rui Mota"], 0, 3)]),
            ([ana, both, both, both], [(["Ana Silva"], 0, 4), (["Rui Mota"], 1, 4)]),
            ([ana, ana, [], ana], []),
        ):
            with self.subTest(cited=cited):
                self.assertEqual(support._runs(Nobody(), cited), found)

    def test_names_that_the_user_joined(self):
        text = "Um (PRADO, 1998). Dois (PRADO, 1998). Três (LIMA, 2005)."
        self.assertEqual(self.runs(text), [[]])
        with db.db_session() as conn:
            same_people.join(conn, "Ana Prado", "Bento Lima", "Ana Prado")
            self.addCleanup(self.separate)
        self.assertEqual(self.runs(text), [[("Ana Prado", 3)]])

    def separate(self):
        with db.db_session() as conn:
            conn.execute("DELETE FROM same_people")

    def test_without_a_folder(self):
        self.assertEqual(self.call("/support/balance")["chapters"], [])


class TestSources(WholeCase):
    """The sources of the chapters against those of the works that were read."""

    CITED = [
        (PALCO, "archive", "Arquivo Nacional", "Arquivo Nacional, Série Justiça, caixa 12"),
        (PALCO, "newspaper", "Jornal do Commercio", "Jornal do Commercio, 3 maio 1910"),
        (TEATROS, "archive", "AN", "AN, Série Justiça, caixa 40"),
        (TEATROS, "archive", "AN", "AN, Série Guerra, caixa 3"),
        (TEATROS, "newspaper", "Jornal do Comércio", "Jornal do Comércio, 5 maio 1911"),
        (PALCO, "newspaper", "Gazeta da Tarde", "Gazeta da Tarde, 1 maio 1890"),
        (TEATROS, "newspaper", "Gazeta da Tarde", "Gazeta da Tarde, 2 maio 1890"),
        (TEATROS, "newspaper", "O Ensaio", "O Ensaio, 2 maio 1890"),
        (TEATROS, "report", "", "Relatório do Ministério da Guerra, 1870"),
        (STAGE, "report", "", "Report of the Secretary of War, 1870"),
    ]

    def setUp(self):
        super().setUp()
        with db.db_session() as conn:
            conn.executemany(
                """INSERT INTO citation_events (citing_work_id, cited_kind, cited_author_name, cited_title, cited_year, stance, engagement_depth, page_num)
                   VALUES (?, ?, ?, ?, 0, 'evidence', 'supporting', 5)""", self.CITED)

    def forget(self):
        super().forget()
        with db.db_session() as conn:
            conn.execute("DELETE FROM citation_events WHERE cited_kind != 'work' OR cited_title LIKE 'Relatório apresentado%'")

    def compare(self, *notes, more="", chapters=()):
        """A chapter with these notes, and others with one each."""
        for n, said in enumerate([notes, *([c] for c in chapters)], 1):
            self.write(f"{n}.docx", ("Heading1", f"Capítulo {n}"), "Foi assim" + "".join(f"^{i}^" for i in range(1, len(said) + 1)) + ".", FILL, notes=said)
        self.use()
        self.data = self.call(f"/support/sources?{more}")
        return {part: {r["label"]: r for r in self.data[part]} for part in ("own", "both", "others")}

    def works(self, row):
        return {w["id"]: len(w["ids"]) for w in row["cited_by"]}

    def test_the_three_parts(self):
        found = self.compare("Arquivo Nacional. Série Justiça, caixa 99, 1861.", "Jornal do Commercio, Rio de Janeiro, 3 jan. 1866, p. 1.", "Arquivo Público Mineiro. Série Teatros, caixa 2.")
        self.assertEqual({k: list(v) for k, v in found.items()}, {"own": ["Arquivo Público Mineiro"], "both": ["Arquivo Nacional", "Jornal do Commercio"], "others": ["Gazeta da Tarde"]})
        self.assertEqual((self.data["read"], self.data["citations"], self.data["nameless"], self.data["total"]), (4, 3, [], 5))
        national, paper = found["both"].values()
        self.assertEqual((national["kind"], self.works(national)), ("Arquivos e coleções", {TEATROS: 2, PALCO: 1}))
        self.assertEqual((paper["kind"], self.works(paper)), ("Jornais e revistas", {PALCO: 1}))
        self.assertEqual(self.works(found["others"]["Gazeta da Tarde"]), {PALCO: 1, TEATROS: 1})
        ids = [i for part in ("both", "others") for r in self.data[part] for w in r["cited_by"] for i in w["ids"]]
        passages = client().post("/api/maps/passages", json={"ids": ids}).json()
        self.assertEqual(len(ids), 6)
        self.assertIn("Gazeta da Tarde", json.dumps(passages, ensure_ascii=False))

    def test_how_deep_they_go_together(self):
        national = self.compare("Arquivo Nacional. Série Justiça, caixa 99.", "Arquivo Nacional. Série Justiça, caixa 12.", "Arquivo Nacional. Série Educação, caixa 1.")["both"]["Arquivo Nacional"]
        self.assertEqual(national["meets"], {"labels": ["Série Justiça", "Caixa 12"], "level": "caixa", "works": 1})
        inside = {x["label"]: (x["depth"], x["at"], self.works(x)) for x in national["inside"]}
        self.assertEqual(inside["Série Justiça"], (1, [0, 1], {PALCO: 1, TEATROS: 1}))
        self.assertEqual((inside["Caixa 12"], inside["Caixa 99"], inside["Série Educação"]), ((2, [1], {PALCO: 1}), (2, [0], {}), (1, [2], {})))

    def test_only_the_archive_in_common(self):
        national = self.compare("Arquivo Nacional. Série Educação, caixa 1.")["both"]["Arquivo Nacional"]
        self.assertEqual(national["meets"], {"labels": [], "level": "arquivo", "works": 2})

    def test_another_spelling_is_never_alone_without_a_warning(self):
        for said, like in (
            ("Gazetta da Tarde, Rio de Janeiro, 1 maio 1890.", "Gazeta da Tarde"), ("Gazeta da Tardo, Rio de Janeiro, 1 maio 1890.", "Gazeta da Tarde"),
            ("Arquivo Nacional do Rio de Janeiro. Série Justiça, caixa 1.", "Arquivo Nacional"),
        ):
            with self.subTest(said):
                found = self.compare(said)
                mine = [r for part in ("own", "both") for r in found[part].values()]
                self.assertEqual(len(mine), 1)
                self.assertTrue(mine[0]["label"] == like or like in [a["label"] for a in mine[0]["alike"]], mine[0])
                if mine[0]["label"] != like:
                    self.assertIn(mine[0]["label"], found["others"][like]["may_be"] if like in found["others"] else [mine[0]["label"]])

    def test_two_spellings_in_the_library(self):
        paper = self.compare("Jornal do Commercio, Rio de Janeiro, 3 jan. 1866, p. 1.")["both"]["Jornal do Commercio"]
        self.assertEqual([(a["label"], self.works(a)) for a in paper["alike"]], [("Jornal do Comércio", {TEATROS: 1})])
        every = self.compare("Jornal do Commercio, Rio de Janeiro, 3 jan. 1866, p. 1.", more="whole=true")["others"]
        self.assertEqual(every["Jornal do Comércio"]["may_be"], ["Jornal do Commercio"], "nothing was joined")
        self.assertEqual((every["O Ensaio"]["may_be"], len(every), self.data["total"]), ([], self.data["total"], len(every)))

    def test_the_documents_of_the_state_by_body(self):
        found = self.compare("BRASIL. Ministério da Guerra. Relatório apresentado à Assembleia Geral. Rio de Janeiro: Typographia Nacional, 1870.")
        self.assertEqual([(r["label"], r["kind"], self.works(r)) for r in found["both"].values()], [("Guerra", "Relatórios", {TEATROS: 1})])
        self.assertNotIn("Guerra", [r["label"] for r in self.data["others"]])
        every = self.compare("BRASIL. Ministério da Guerra. Relatório apresentado à Assembleia Geral. Rio de Janeiro: Typographia Nacional, 1870.", more="whole=true")
        self.assertEqual(self.works(every["others"]["Guerra dos EUA"]), {STAGE: 1}, "another Ministry")

    def test_what_a_work_cites_as_a_book_is_offered(self):
        with db.db_session() as conn:
            conn.execute("DELETE FROM citation_events WHERE cited_kind = 'report'")
            db.insert_row(conn, "citation_events", {
                "citing_work_id": PALCO, "cited_kind": "work", "cited_author_name": "BRASIL", "cited_title": "Relatório apresentado à Assembleia", "cited_year": 1870, "stance": "evidence", "engagement_depth": "supporting",
                "page_num": 5, "origins_json": json.dumps([{"raw": "BRASIL. Ministério da Guerra. Relatório apresentado à Assembleia. Rio de Janeiro, 1870."}]),
            })
        found = self.compare("BRASIL. Ministério da Guerra. Relatório apresentado à Assembleia Geral. Rio de Janeiro: Typographia Nacional, 1870.")
        self.assertEqual([(a["label"], a["as_book"], self.works(a)) for r in found["own"].values() for a in r["alike"]], [("Guerra", True, {PALCO: 1})])

    def test_by_author_and_date(self):
        self.write("1.docx", ("Heading1", "Capítulo 1"), "Um (ARQUIVO NACIONAL, 1861). Dois (JORNAL DO COMMERCIO, 1866). Três (PRADO, 1998).", FILL, *REFERENCES)
        self.use()
        self.data = self.call("/support/sources")
        self.assertEqual(([r["label"] for r in self.data["both"]], self.data["own"], self.data["citations"]), (["Arquivo Nacional", "Jornal do Commercio"], [], 2))

    def test_the_archive_before_a_letter(self):
        letter = "Ofícios do Diretor do Teatro ao Capitão do Porto, 1858, fl. 34."
        for before, where in (
            ("Arquivo Público Mineiro. ", "Arquivo Público Mineiro"), ("Ver Arquivo Nacional, Rio de Janeiro. ", "Arquivo Nacional"),
            ("O Arquivo Público Mineiro tem outras cartas do diretor. ", None), ("", None),
        ):
            with self.subTest(before):
                self.compare(before + letter)
                label = next(r["label"] for part in ("own", "both") for r in self.data[part])
                self.assertEqual(label == where, where is not None, label)

    def test_one_chapter(self):
        notes = "Arquivo Nacional. Série Justiça, caixa 12.", "Arquivo Público Mineiro. Série Teatros, caixa 2."
        found = self.compare(*notes, chapters=["Gazeta da Tarde, Rio de Janeiro, 1 maio 1890."], more="chapter=2.docx")
        self.assertEqual({k: list(v) for k, v in found.items()}, {"own": [], "both": ["Gazeta da Tarde"], "others": []}, "what another chapter cites is not only in the library")
        found = self.compare(*notes, chapters=["Gazeta da Tarde, Rio de Janeiro, 1 maio 1890."])
        self.assertEqual((found["both"]["Gazeta da Tarde"]["counts"], found["own"]["Arquivo Público Mineiro"]["counts"]), ({"2.docx": 1}, {"1.docx": 1}))

    def test_a_source_that_says_nothing_is_counted_apart(self):
        found = self.compare("Arquivo Nacional. Série Justiça, caixa 12.", "Caixa 7, fl. 2.", chapters=["Caixa 7, fl. 2."])
        labels = [r["label"] for part in found.values() for r in part.values()]
        self.assertNotIn("Sem arquivo indicado", labels)
        self.assertEqual(self.data["citations"], sum(r["count"] for part in ("own", "both") for r in self.data[part]) + len(self.data["nameless"]))

    def test_in_english(self):
        self.addCleanup(language.use, "pt")
        portuguese = self.compare("Arquivo Nacional. Série Justiça, caixa 12.", "BRASIL. Ministério da Guerra. Relatório apresentado. Rio de Janeiro, 1870.")
        keys = [[r["key"] for r in self.data[part]] for part in ("own", "both", "others")]
        language.use("en")
        english = self.compare("Arquivo Nacional. Série Justiça, caixa 12.", "BRASIL. Ministério da Guerra. Relatório apresentado. Rio de Janeiro, 1870.")
        self.assertEqual([[r["key"] for r in self.data[part]] for part in ("own", "both", "others")], keys)
        self.assertEqual(([r["kind"] for r in portuguese["both"].values()], [(r["label"], r["kind"]) for r in english["both"].values()]), (["Arquivos e coleções", "Relatórios"], [("Arquivo Nacional", "Archives and collections"), ("War", "Reports")]))

    def test_without_a_folder(self):
        found = self.call("/support/sources")
        self.assertEqual((found["chapters"], found["own"], found["both"], found["citations"]), ([], [], [], 0))


@unittest.skipUnless(dissertation.EXAMPLE.is_dir(), "there are no example chapters here")
class TestExample(WholeCase):
    def test_the_example_shows_something_in_every_part(self):
        told = self.call(method="PUT", body={"folder": str(dissertation.EXAMPLE)})
        self.assertEqual((len(told["chapters"]), [f["error"] for f in told["files"]]), (4, [""] * 5))
        data = self.call("/people")
        found = data["people"]
        self.assertEqual([p["name"] for p in found if p["again"]], [], "two names and `cada um no seu…` introduce nobody")
        self.assertTrue(data["cited"])
        self.assertTrue({"role", "after", ""} <= {p["told"] for p in found})
        self.assertTrue(any(p["returns"] for p in found))
        data = self.call("/support")
        self.assertTrue(any(s["citations"] >= data["lean"] and s["most"] * 2 >= s["citations"] for s in data["sections"]))
        self.assertTrue(any(s["words"] >= 300 and not s["citations"] for s in data["sections"]))

    def test_its_sources_are_in_the_right_part(self):
        self.addCleanup(self.drop_sources)
        with db.db_session() as conn:
            conn.executemany(
                """INSERT INTO citation_events (citing_work_id, cited_kind, cited_author_name, cited_title, cited_year, stance, engagement_depth, page_num)
                   VALUES (?, ?, ?, ?, 0, 'evidence', 'supporting', 5)""",
                [(PALCO, "archive", "Arquivo Nacional", "Arquivo Nacional, Série Justiça, caixa 12"), (TEATROS, "newspaper", "Jornal do Commercio", "Jornal do Commercio, 3 maio 1866")])
        self.call(method="PUT", body={"folder": str(dissertation.EXAMPLE)})
        found = self.call("/support/sources")
        self.assertEqual({r["label"] for r in found["both"]}, {"Arquivo Nacional", "Jornal do Commercio"})
        self.assertEqual(found["citations"], sum(r["count"] for part in ("own", "both") for r in found[part]) + len(found["nameless"]))

    def drop_sources(self):
        with db.db_session() as conn:
            conn.execute("DELETE FROM citation_events WHERE cited_kind != 'work'")


if __name__ == "__main__":
    unittest.main()
