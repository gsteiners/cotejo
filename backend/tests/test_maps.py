"""The maps: over the invented corpus, and over a small book read from its file."""

import unittest
from unittest import mock

from app import db
from app.services import excerpts, maps, primary_sources
from tests import corpus, files
from tests.corpus import ANA, CAMARIM, ATLANTIC, PALCO, HALE, TEATROS, STAGE, SOCIAL
from tests.test_api import client
from tests.test_citations import footnoted
from tests.test_reader import ReaderCase


def get(url, status=200):
    r = client().get(f"/api/maps{url}")
    assert r.status_code == status, r.text
    return r.json()


class TestLibrary(unittest.TestCase):
    """Who cites whom, how old it is and what several works share."""

    @classmethod
    def setUpClass(cls):
        corpus.load()

    def setUp(self):
        with db.db_session() as conn:
            conn.executemany("INSERT INTO collections VALUES (?, ?, ?)", [("TOP", "corpus", None), ("SUB", "cultura", "TOP")])
            conn.executemany("INSERT INTO collection_works VALUES (?, ?)", [("TOP", CAMARIM), ("SUB", PALCO), ("SUB", STAGE)])
        self.addCleanup(self.forget)

    def forget(self):
        with db.db_session() as conn:
            conn.execute("DELETE FROM collection_works")
            conn.execute("DELETE FROM collections")

    def edges(self, query=""):
        return {(e["source"], e["target"]): len(e["ids"]) for e in get(f"/network{query}")["edges"]}

    def test_network(self):
        net = get("/network")
        self.assertEqual({(n["id"], n["cites"], n["cited_by"], n["was_read"]) for n in net["nodes"]}, {(PALCO, 1, 2, 1), (TEATROS, 2, 0, 1), (CAMARIM, 1, 0, 1), (STAGE, 0, 2, 0)})
        self.assertEqual(self.edges(), {(PALCO, STAGE): 2, (TEATROS, STAGE): 1, (TEATROS, PALCO): 1, (CAMARIM, PALCO): 1})
        self.assertEqual(next(e["stances"] for e in net["edges"] if (e["source"], e["target"]) == (PALCO, STAGE)), {"builds_on": 1, "criticizes": 1})

    def test_filters(self):
        f = get("/filters")
        self.assertEqual([(c["name"], c["level"], c["works"]) for c in f["collections"]], [("corpus", 0, 3), ("cultura", 1, 2)])
        self.assertEqual((f["years"], len(f["currents"])), ([1990, 2011], 2))
        self.assertEqual(self.edges("?collection=TOP"), {(PALCO, STAGE): 2, (CAMARIM, PALCO): 1})  # with the collections inside it
        self.assertEqual(self.edges("?collection=SUB"), {(PALCO, STAGE): 2})
        self.assertEqual(self.edges("?year_from=1998"), {(TEATROS, PALCO): 1, (CAMARIM, PALCO): 1})
        self.assertEqual([n["id"] for n in get(f"/network?current={SOCIAL}")["nodes"]], [PALCO])  # through the current inside it
        self.assertEqual([n["id"] for n in get(f"/network?current={ATLANTIC}&collection=SUB")["nodes"]], [STAGE])
        self.assertEqual(get("/network?collection=NONE")["nodes"], [])

    def test_ages(self):
        with db.db_session() as conn:
            conn.execute("UPDATE works SET year = 0 WHERE id = ?", (CAMARIM,))
            conn.execute("UPDATE citation_events SET cited_year = 2030 WHERE citing_work_id = ? AND cited_work_id = ?", (TEATROS, PALCO))
        try:
            ages = get("/ages")
        finally:
            with db.db_session() as conn:
                conn.execute("UPDATE works SET year = 2011 WHERE id = ?", (CAMARIM,))
                conn.execute("UPDATE citation_events SET cited_year = 1998 WHERE citing_work_id = ? AND cited_work_id = ?", (TEATROS, PALCO))
        rows = {w["id"]: w for w in ages["works"]}
        # A work cited twice counts once; a year after that of the work is shown, but does not count.
        self.assertEqual([(y["year"], y["sources"], len(y["ids"])) for y in rows[PALCO]["years"]], [(1990, 1, 2)])
        self.assertEqual((rows[TEATROS]["median"], rows[TEATROS]["sources"], [y["year"] for y in rows[TEATROS]["years"]]), (1990, 1, [1990, 2030]))
        self.assertEqual([w["id"] for w in ages["undated"]], [CAMARIM])

    def test_cross_readings(self):
        found = get("/cross")
        self.assertEqual([(s["title"], s["works"], len(s["ids"])) for s in found["sources"]], [("Comedy on Stage", 2, 3), ("Maestros do palco", 2, 2)])
        self.assertEqual([s["title"] for s in get("/cross?q=hale+stage")["sources"]], ["Comedy on Stage"])
        self.assertEqual(get("/cross?collection=SUB")["total"], 0)  # only one work of it cites

    def test_only_what_was_checked_or_has_a_stance(self):
        def shown(query):
            net = get(f"/network?{query}")
            self.assertEqual(net["reviewed"]["citations"], sum(len(e["ids"]) for e in net["edges"]))
            return {(e["source"], e["target"]): e["stances"] for e in net["edges"]}, net["reviewed"]["checked"]

        with db.db_session() as conn:
            conn.execute("UPDATE citation_events SET review = 'confirmed' WHERE citing_work_id = ?", (PALCO,))
        try:
            self.assertEqual(shown("reviewed=true"), ({(PALCO, STAGE): {"builds_on": 1, "criticizes": 1}}, 2))
            self.assertEqual({n["id"] for n in get("/network?reviewed=true")["nodes"]}, {PALCO, STAGE})
            self.assertEqual(shown("stance=builds_on"), ({(PALCO, STAGE): {"builds_on": 1}, (TEATROS, PALCO): {"builds_on": 1}}, 1))
            self.assertEqual(shown("stance=builds_on&reviewed=true"), ({(PALCO, STAGE): {"builds_on": 1}}, 1))
            self.assertEqual(shown("stance=builds_on&year_from=2000"), ({}, 0), "Palco is not among the works from 2000 on")
            self.assertEqual(shown("stance=&reviewed=false"), shown(""))
            self.assertEqual(get("/cross?stance=cites")["total"], 0, "of the two that cite each source, only one does so")
        finally:
            with db.db_session() as conn:
                conn.execute("UPDATE citation_events SET review = '' WHERE citing_work_id = ?", (PALCO,))
        self.assertEqual(shown("reviewed=true"), ({}, 0))
        get("/network?stance=praises", 422)

    def test_all_the_rows_to_take_away(self):
        with mock.patch.object(maps, "MOST", 1):
            some, whole = get("/cross"), get("/cross?whole=true")
        self.assertEqual((some["total"], len(some["sources"]), whole["total"], len(whole["sources"])), (2, 1, 2, 2))
        self.assertEqual([s["citing"] for s in whole["sources"]], [[PALCO, TEATROS], [TEATROS, CAMARIM]])
        self.assertEqual({w["id"] for w in whole["works"]}, {PALCO, TEATROS, CAMARIM})

    def test_passages(self):
        ids = next(s["ids"] for s in get("/cross")["sources"])
        r = client().post("/api/maps/passages", json={"ids": [*ids, 9999]}).json()
        self.assertEqual(([w["id"] for w in r["works"]], [p["page_num"] for p in r["passages"]]), ([PALCO, TEATROS], [12, 40, 7]))
        self.assertEqual(client().post("/api/maps/passages", json={"ids": [1] * 501}).status_code, 422)

    def test_focus_without_a_file(self):
        start = get(f"/focus?work_id={PALCO}")["event_id"]
        f = get(f"/focus/{start}")
        self.assertEqual((f["work"]["id"], f["centre"]["page_num"], [p["page_num"] for p in f["same"]], f["note"], f["paragraph"]), (PALCO, 12, [40], [], []))
        self.assertEqual([(w["id"], len(w["ids"])) for w in f["elsewhere"]], [(TEATROS, 1)])
        self.assertEqual(get(f"/focus?work_id={STAGE}")["event_id"], 0)

    def test_what_does_not_exist(self):
        for url in ("/focus/9999", "/focus?work_id=9999", "/book/9999"):
            self.assertTrue(get(url, 404)["detail"], url)
        self.assertEqual(get(f"/book/{STAGE}")["chapters"], [])


class TestBook(ReaderCase):
    """What depends on where each citation is."""

    def map(self, **params):
        return get(f"/book/{self.id}?" + "&".join(f"{k}={v}" for k, v in params.items()))

    def rows(self, m):
        return [(c["title"], c["count"]) for c in m["chapters"]]

    def test_an_outline_that_tells_nothing_gives_way_to_pages(self):
        m = self.map()  # the outline puts all of the text in one chapter
        self.assertEqual((m["split"], m["splits"], m["total"]), ("paginas", ["1", "paginas"], 10))
        self.assertEqual(self.rows(m), [("p. 11 a 11", 3), ("p. 12 a 12", 3), ("p. 13 a 13", 3), ("p. 14 a 14", 1)])
        self.assertEqual(sorted((c["row"], len(c["ids"])) for c in m["cells"]), [(0, 1)] * 3 + [(1, 1)] * 3 + [(2, 1)] * 3 + [(3, 1)])
        self.assertEqual(self.rows(self.map(split="1")), [("Os maestros", 10)])

    def test_chapters_and_columns(self):
        body = [[f"{t} do livro", "Uma frase do texto que trata do trabalho", f"em cena, como mostrou Prado.^{2 * n + 1}^", "Outra frase do mesmo texto que trata das", f"viagens, segundo {files.AUTHORS[n].split()[-1]}.^{2 * n + 2}^", ["O palco era longe.", "Ninguém voltou.", "Era outro teatro.", "Faltava gente.", "O resto é sabido.", "Fim."][n]] for n, t in enumerate(["Um", "Dois", "Três", "Quatro", "Cinco", "Seis"])]
        notes = ["Notas"]
        for n in range(6):
            notes += [f"{2 * n + 1}. Ana Prado, Livro 1 do som (Rio: Editora, 1981), {n + 5}.", f"{2 * n + 2}. {files.AUTHORS[n]}, Obra {n} do teatro (Rio: Editora, {1990 + n}), 3."]
        self.read_again(files.pdf_pages([*body, notes], [(1, "Parte I", 1), (2, "1 &#8220;Um&#8221;", 1), (2, "2 Dois", 2), (2, "3 Três", 3), (1, "Parte II", 4), (2, "4 Quatro", 4), (2, "5 Cinco", 5), (2, "6 Seis", 6), (1, "Notas", 7)]))
        m = self.map()
        # The parts are too few, so it goes down to the chapters; the page with the name of a part has nothing and is left out.
        self.assertEqual((m["split"], self.rows(m)), ("2", [("1 “Um”", 2), ("2 Dois", 2), ("3 Três", 2), ("4 Quatro", 2), ("5 Cinco", 2), ("6 Seis", 2)]))
        self.assertEqual((m["columns"][0]["label"], m["columns"][0]["count"], m["all_columns"]), ("Ana Prado", 7, 6))
        self.assertEqual([len(c["ids"]) for c in m["cells"] if c["column"] == 0], [2, 1, 1, 1, 1, 1])
        by_work = self.map(by="work")
        self.assertEqual([(c["label"], c["year"], c["count"]) for c in by_work["columns"]][:2], [("Livro 1 do som", 1981, 6), ("Obra 0 do teatro", 1990, 1)])
        self.assertEqual(self.map(by="primary")["cells"], [])

    def test_focus_ties_the_note_the_paragraph_and_the_book(self):
        text = [
            "    O primeiro parágrafo trata do trabalho dos maestros em cena nos teatros",
            "da cidade, como mostrou Prado,^1^ e também das viagens mais longas, que",
            "outros autores estudaram depois dela.^2^ O assunto não acaba aqui.",
            "    O segundo parágrafo já é outro assunto, o da jornada em cena, que foi",
            "tratado muito depois e não tem nota nenhuma.",
        ]
        notes = ["1 Ana Prado, A jornada na cidade (Rio: Editora, 1981), 10; Bento Lima, Teatros do sul (Rio: Editora, 1982), 4.", "2 Carla Nunes, Viagens longas (Rio: Editora, 1983), 7."]
        rest = footnoted()[1:]
        rest[0][0][0] = f"    {rest[0][0][0]}"
        rest[0][1][0] = "3 Ana Prado, A jornada na cidade (Rio: Editora, 1981), 20."
        self.read_again(files.footnoted_pdf([(text, notes), *rest]))
        citations = self.work()["citations"]
        first = next(c for c in citations if c["cited_title"] == "A jornada na cidade")
        f = get(f"/focus/{first['id']}")
        self.assertEqual([[c["cited_title"] for c in f[k]] for k in ("note", "paragraph", "same")], [["Teatros do sul"], ["Viagens longas"], ["A jornada na cidade"]])
        self.assertEqual(f["centre"]["cited_author_name"], "Ana Prado")


class TestSources(unittest.TestCase):
    """The tree of primary sources, from the text of the notes."""

    def path(self, kind, name, text, year=0):
        return [f"{s.level}: {s.label}" for s in primary_sources.path_of(kind, name, text, year)][1:]

    def test_the_steps_of_a_source(self):
        self.assertEqual(self.path("archive", "Arquivo Nacional", "Arquivo Nacional, Série Justiça, maço XM-657, caixa 12.")[:2], ["arquivo: Arquivo Nacional", "série: Série Justiça"])
        self.assertEqual(self.path("archive", "AN", "AN, Série Justiça. XVIIM, 23.")[:2], ["arquivo: Arquivo Nacional", "série: Série Justiça"])
        self.assertEqual(self.path("newspaper", "Jornal do Commercio", "Jornal do Commercio, 23 de novembro de 1910, p. 2."), ["título: Jornal do Commercio", "ano: 1910"])
        self.assertEqual(self.path("letter", "John Gudgel", "John Gudgel to F.P. Blair, May 15, 1862."), ["título: John Gudgel"])

    def test_pictures_and_diaries_stay_with_those_of_their_kind(self):
        self.assertEqual(self.path("photograph", "Ana Prado", "Camarins do teatro"), ["título: Fotografias", "título: Ana Prado", "título: Camarins do teatro"])
        self.assertEqual(self.path("map", "Ana Prado", "Planta do teatro, Biblioteca Nacional"), ["título: Mapas e plantas", "arquivo: Biblioteca Nacional", "título: Ana Prado", "título: Planta do teatro, Biblioteca Nacional"])
        self.assertEqual(self.path("painting", "Biblioteca Nacional", ""), ["título: Pinturas", "arquivo: Biblioteca Nacional"])
        self.assertEqual(self.path("diary", "Rui Lemos", "Diary of a Prompter"), ["título: Rui Lemos", "título: Diary of a Prompter"])
        self.assertEqual([primary_sources.path_of(k, "Rui Lemos", "Cena")[0].label for k in ("photograph", "map", "painting", "image", "diary")], ["Imagens"] * 4 + ["Diários e memórias"])
        self.assertEqual(primary_sources.institution(primary_sources.path_of("photograph", "Ana Prado", "Cena")), "Ana Prado")
        self.assertEqual(primary_sources.institution(primary_sources.path_of("diary", "Rui Lemos", "Diário")), "Rui Lemos")
        known = {"cited_kind": "diary", "cited_author_name": "Rui Lemos", "cited_title": "Diário de um ponto: 1901", "cited_year": 1920}
        self.assertEqual(excerpts.cited_as(known), "Rui Lemos, Diário de um ponto (1920)")

    def rows(self, *notes):
        return [{"id": n, "citing_work_id": work, "cited_kind": kind, "cited_author_name": name, "cited_title": text, "cited_year": 0, "review": "", "raw": text} for n, (work, kind, name, text) in enumerate(notes, 1)]

    def test_the_tree_counts_each_source_in_all_that_is_above_it(self):
        tree = primary_sources.tree(self.rows(
            (1, "archive", "Arquivo Nacional", "Arquivo Nacional, Série Justiça, caixa 12."),
            (2, "archive", "AN", "AN, Série Justiça, caixa 12."),
            (2, "archive", "AN", "AN, Série Guerra, caixa 3."),
            (2, "newspaper", "Jornal do Commercio", "Jornal do Commercio, 3 maio 1910."),
        ))
        archives, papers = tree
        national = archives["children"][0]
        self.assertEqual((national["label"], national["count"], national["works"]), ("Arquivo Nacional", 3, [(2, 2), (1, 1)]))
        justice = next(c for c in national["children"] if c["label"] == "Série Justiça")
        self.assertEqual(sorted(primary_sources.ids_under(justice)), [1, 2])
        self.assertEqual((papers["count"], papers["children"][0]["label"]), (1, "Jornal do Commercio"))

    def test_a_name_that_names_nothing_is_not_one_source(self):
        tree = primary_sources.tree(self.rows(
            (1, "archive", "The Papers", "in The Papers of Ana Prado"),
            (2, "archive", "The Papers", "The Papers of Rui Lemos"),
            (1, "archive", "Prado Papers", "Prado Papers, box 2"),
            (1, "archive", "Arquivo Nacional", "Arquivo Nacional, Fundo Miscellaneous Papers, caixa 2"),
            (1, "archive", "", "caixa 7, fl. 2"),
            (1, "letter", "Carta", "Carta a Ana Prado"),
            (1, "letter", "Page", "Page to Ana Prado"),
            (1, "report", "Relatório", "Relatório, 1860"),
            (1, "newspaper", "The State", "The State, 3 maio 1910"),
            (1, "diary", "Rui Lemos", "His Diary"),
        ))

        def flat(nodes):
            return {k: v for n in nodes for k, v in {n["label"]: n["vague"], **flat(n["children"])}.items()}

        found = flat(tree)
        self.assertEqual({k for k, v in found.items() if v}, {"Sem arquivo indicado", "The Papers", "Carta", "Outros relatórios", "Relatório"})
        self.assertLessEqual({"Prado Papers", "Miscellaneous Papers", "Caixa 7", "Page", "The State", "His Diary"}, set(found))

    def test_the_reports_of_another_country_are_apart(self):
        told = [primary_sources.path_of("report", "", said)[1].label for said in ("Relatório do Ministério da Guerra, 1870", "Report of the Secretary of War, 1870")]
        self.assertEqual(told, ["Guerra", "Guerra dos EUA"])

    def test_a_number_or_a_box_in_two_spellings_is_one(self):
        same = primary_sources._same
        for one, other in (("Decreto n. 2.040", "Decreto n. 2040"), ("III M 703", "IIIM-703"), ("IG1 12", "IG 1 12"), ("O Globo", "Globo")):
            self.assertEqual(same(one), same(other), one)
        self.assertNotEqual(same("III M 703"), same("III M 704"))
        self.assertNotEqual(same("Decreto n. 2.040"), same("Decreto n. 2.041"))

    def test_a_document_of_the_state(self):
        def labels(text, year=0):
            return [s.label for s in primary_sources.of_official(text, year)][:2]

        self.assertEqual(labels("BRASIL. Ministério da Guerra. Relatório apresentado à Assembleia Geral. Rio de Janeiro, 1870."), ["Relatórios", "Guerra"])
        self.assertEqual(labels("UNITED STATES. War Department. Report of the Secretary of War. Washington, 1862."), ["Relatórios", "Guerra dos EUA"])
        self.assertEqual(labels("BRASIL. Comissão dos Teatros. Plano da cena. Recife, 1870."), ["Documentos oficiais", "Comissão dos Teatros"])
        law = primary_sources.path_of("law", "", "Decreto n. 2.040, de 28 de setembro de 1871", 1871)
        self.assertEqual(labels("BRASIL. Decreto n. 2.040, de 28 de setembro de 1871.")[0], law[0].label)
        for not_one in ("BRASIL, Assis. O palco. Recife, 1900.", "BANCO DO BRASIL. Relatório. Rio, 1900.", "PRADO, Ana: U.S. Theatre in the South. New York, 1990."):
            self.assertIsNone(primary_sources.STATE_RE.search(not_one), not_one)

    def test_names_that_may_be_of_one_source(self):
        papers = ("Gazeta da Tarde", "Gazeta da Manhã", "Jornal do Theatro", "O Ensaio", "Recife Stage Herald", "El Nacional")
        tree = primary_sources.tree(self.rows(*((1, "newspaper", n, f"{n}, 3 maio 1910") for n in papers), (1, "archive", "Arquivo Nacional", "Arquivo Nacional, caixa 2")))
        names = primary_sources.Names([n for n, _, depth in primary_sources.places(tree, vague=False) if not depth])

        def like(kind, name):
            there = primary_sources.tree(self.rows((1, kind, name, f"{name}, 3 maio 1910")))
            return [n["label"] for n in names.like(there[0]["children"][0])]

        self.assertEqual(like("newspaper", "Gazetta da Tarde"), ["Gazeta da Tarde"])
        self.assertEqual(like("newspaper", "Jornal do Teatro"), ["Jornal do Theatro"])
        self.assertEqual(like("newspaper", "Stage Herald"), ["Recife Stage Herald"])
        self.assertEqual(like("newspaper", "A Cortina"), [])
        self.assertEqual(like("archive", "Arquivo Nacional"), ["Arquivo Nacional"], "`El Nacional` is not it")

    def test_through_the_api(self):
        corpus.load()
        with db.db_session() as conn:
            for work, box in ((PALCO, 12), (TEATROS, 12), (TEATROS, 40)):
                conn.execute("""INSERT INTO citation_events (citing_work_id, cited_author_name, cited_title, cited_year, cited_kind, stance, engagement_depth, page_num)
                                VALUES (?, 'Arquivo Nacional', ?, 0, 'archive', 'evidence', 'supporting', 5)""", (work, f"Arquivo Nacional, Série Justiça, caixa {box}"))
        try:
            found, shared, columns = get("/sources"), get("/cross?kind=primary&q=caixa+12"), get(f"/book/{TEATROS}?by=primary")
            net = get("/network")
        finally:
            with db.db_session() as conn:
                conn.execute("DELETE FROM citation_events WHERE cited_kind = 'archive'")
        self.assertEqual((found["total"], [w["id"] for w in found["works"]], found["tree"][0]["children"][0]["label"]), (3, [PALCO, TEATROS], "Arquivo Nacional"))
        self.assertEqual([(s["title"], s["works"], len(s["ids"])) for s in shared["sources"]], [("Caixa 12", 2, 2)])
        self.assertEqual(columns["total"], 2)
        self.assertEqual(len(net["edges"]), 4)


if __name__ == "__main__":
    unittest.main()
