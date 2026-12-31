"""What serves the dissertation: the bridge, the gaps, the excerpts, ABNT, quotations and the review of a chapter."""

import io
import json
import unittest
import zipfile

from app import db
from app.services import abnt, bridge, cited_place, docx, excerpts, manuscript, quotes
from app.services.abnt import Record, person
from app.services.pages import Page, place_of
from tests import corpus, files
from tests.corpus import CAMARIM, PALCO, TEATROS
from tests.test_api import client, sse


def said(record: Record) -> str:
    return "".join({"b": f"*{t}*", "i": f"_{t}_"}.get(s, t) for t, s in abnt.reference(record))


class TestAbnt(unittest.TestCase):
    def test_book(self):
        book = Record("book", "Cultura e sociedade: a educação em Fortaleza", 2019, "PT", [person("Ana Maria de Lima"), person("Bento Souza Filho")],
                      {"place": "Rio de Janeiro ; São Paulo", "publisher": "Vozes", "edition": "2nd ed"})
        self.assertEqual(said(book), "LIMA, Ana Maria de; SOUZA FILHO, Bento. *Cultura e sociedade*: a educação em Fortaleza. 2. ed. Rio de Janeiro: Vozes, 2019.")
        self.assertEqual(abnt.citation(book, "p. 5"), "(Lima; Souza Filho, 2019, p. 5)")
        book.language, book.fields["place"] = "EN", ""
        self.assertIn(". 2nd ed. [_S. l._]: Vozes, 2019.", said(book))

    def test_what_is_not_known_is_said(self):
        self.assertEqual(said(Record("book", "O livro dos teatros", 0)), "O LIVRO dos teatros. [_S. l._]: [_s. n._], [_s. d._].")
        many = Record("book", "Tudo?", 1990, "PT", [person(n) for n in files.AUTHORS[:4]], {"publisher": "X", "place": "Rio"})
        self.assertEqual((said(many), abnt.citation(many)), ("PRADO, Ana _et al._ *Tudo?* Rio: X, 1990.", "(Prado et al., 1990)"))

    def test_article_chapter_and_thesis(self):
        article = Record("journalArticle", "O micro e o global", 2015, "PT", [person("Lima, Henrique")], {"publicationTitle": "Topoi", "volume": "16", "issue": "31", "pages": "571–595", "DOI": "10.1/x"})
        self.assertEqual(said(article), "LIMA, Henrique. O micro e o global. *Topoi*, v. 16, n. 31, p. 571-595, 2015. DOI: 10.1/x.")
        chapter = Record("bookSection", "Os aprendizes", 2000, "PT", [person("Ana Prado"), person("Mary Priore", "editor")], {"bookTitle": "Festas: uma história", "place": "Rio", "publisher": "X", "pages": "1-9"})
        self.assertEqual(said(chapter), "PRADO, Ana. Os aprendizes. _In_: PRIORE, Mary (org.). *Festas*: uma história. Rio: X, 2000. p. 1-9.")
        thesis = Record("thesis", "Carpinteiros", 2011, "PT", [person("Ana Prado")], {"thesisType": "Dissertação", "university": "UFJF", "place": "Juiz de Fora, MG", "numPages": "156"})
        self.assertEqual(said(thesis), "PRADO, Ana. *Carpinteiros*. 2011. 156 f. Dissertação (Mestrado) – UFJF, Juiz de Fora, 2011.")

    def test_letters_tell_works_of_the_same_year_apart(self):
        works = [Record("book", title, 1990, "PT", [person("Ana Prado")]) for title in ("Teatros", "Palco")]
        abnt.tell_apart(works)
        self.assertEqual([abnt.citation(w) for w in works], ["(Prado, 1990b)", "(Prado, 1990a)"])


class TestComparison(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        corpus.load()

    def test_bridge(self):
        with db.db_session() as conn:
            found = bridge.bridge(conn, {PALCO, CAMARIM}, {TEATROS, CAMARIM})
        self.assertEqual([w["id"] for w in found["in_both"]], [CAMARIM])
        self.assertEqual([(s["title"], s["a"], s["b"], len(s["ids"])) for s in found["shared"]], [("Comedy on Stage", 1, 1, 3)])
        self.assertEqual([(p["name"], p["a"], p["b"]) for p in found["authors"]], [("David Hale", 1, 1)])
        self.assertEqual([(e["source"], e["target"], e["from_a"]) for e in found["links"]], [(TEATROS, PALCO, False)])

    def test_bridge_with_only_some_citations(self):
        def compare(query=""):
            r = client().get(f"/api/bridge?a=TESTA&b=TESTB{query}")
            self.assertEqual(r.status_code, 200, r.text)
            return r.json()

        def said(found):
            return [(s["title"], s["a"], s["b"], s["citing"], len(s["ids"])) for s in found["shared"]], [(e["source"], e["target"]) for e in found["links"]], found["a"]["counted"], found["b"]["counted"]

        with db.db_session() as conn:
            conn.executemany("INSERT INTO collections (key, name) VALUES (?, ?)", [("TESTA", "Uma"), ("TESTB", "Outra")])
            conn.executemany("INSERT INTO collection_works (collection_key, work_id) VALUES (?, ?)", [("TESTA", PALCO), ("TESTB", TEATROS)])
            conn.execute("UPDATE citation_events SET review = 'corrected' WHERE stance = 'builds_on' OR (citing_work_id = ? AND stance = 'cites')", (TEATROS,))
        try:
            self.assertEqual(said(compare()), ([("Comedy on Stage", 1, 1, [PALCO, TEATROS], 3)], [(TEATROS, PALCO)], 1, 1))
            found = compare("&reviewed=true")
            self.assertEqual(said(found), ([("Comedy on Stage", 1, 1, [PALCO, TEATROS], 2)], [(TEATROS, PALCO)], 1, 1))
            self.assertEqual(found["reviewed"], {"citations": 3, "checked": 3})
            self.assertEqual(said(compare("&stance=builds_on")), ([], [(TEATROS, PALCO)], 1, 1))
            found = compare("&stance=criticizes")
            self.assertEqual((said(found), found["b"]["read"]), (([], [], 1, 0), 1), "it was read, but nothing in it is so")
            self.assertEqual(said(compare("&reviewed=true&code=nenhum")), ([], [], 0, 0))
            self.assertEqual([(w["id"], w["in_a"]) for w in found["works"]], [(PALCO, True), (TEATROS, False)])
        finally:
            with db.db_session() as conn:
                conn.execute("DELETE FROM collection_works WHERE collection_key LIKE 'TEST_'")
                conn.execute("DELETE FROM collections WHERE key LIKE 'TEST_'")
                conn.execute("UPDATE citation_events SET review = ''")

    def test_the_same_work_written_in_two_ways_is_one_gap(self):
        def cite(conn, work, author, title, year, source):
            conn.execute("INSERT INTO cited_sources (id, key, kind, author, title, year) VALUES (?, ?, 'work', ?, ?, ?)", (source, f"k{source}", author, title, year))
            return db.insert_row(conn, "citation_events", {"citing_work_id": work, "cited_author_name": author, "cited_title": title, "cited_year": year, "cited_source_id": source})

        with db.db_session() as conn:
            self.assertEqual(bridge.gaps(conn)["total"], 0, "what is in the library is not missing")
            ids = [
                cite(conn, PALCO, "Joaquim Nabuco", "Um estadista do Império: Nabuco de Araújo", 0, 90001), cite(conn, TEATROS, "J. Nabuco", "Um estadista do Império", 1897, 90002),
                cite(conn, TEATROS, "Joaquim Nabuco", "Minha formação", 1900, 90003),
            ]
            try:
                self.assertEqual([(s["title"], s["year"], s["works"], s["ids"]) for s in bridge.gaps(conn)["sources"]], [("Um estadista do Império", 1897, 2, ids[:2])])
            finally:
                conn.rollback()

    def test_the_addresses_answer(self):
        self.assertEqual(client().get("/api/bridge?a=NO&b=NONE").json()["shared"], [])
        self.assertEqual(client().get("/api/gaps").status_code, 200)


class TestQuotes(unittest.TestCase):
    PAGES = [
        Page(1, "O pagamento de maestros pobres foi a regra em todos\nos teatros do Império, dizia o ministro.", "10"),
        Page(2, "Os aprendizes ensaiavam cedo, e a disciplina em cena era dura para quem nunca tinha visto o som.\nO pagamento de maestros pobres foi a regra em toda parte.", "11"),
    ]

    def find(self, quote, page=""):
        return quotes.Text(self.PAGES).find(quote, page)

    def test_equal_words(self):
        m = self.find("Pagamento de maestros pobres foi a regra em todos os teatros do Imperio")
        self.assertEqual((m.differences, m.start[0], m.original.split()[-1]), ([], 1, "Império"))
        self.assertIsNone(self.find("Nada disto está escrito em nenhuma das páginas da obra"))

    def test_a_changed_word_and_a_missing_one(self):
        m = self.find("Os aprendizes ensaiavam tarde, e a disciplina cena era dura")
        self.assertEqual([(d.yours, d.original) for d in m.differences], [("tarde", "cedo"), ("", "em")])

    def test_what_was_left_out_or_put_in(self):
        m = self.find("Os aprendizes [maestros] ensaiavam cedo [...] para quem nunca tinha visto o som")
        self.assertEqual((m.differences, m.start[0]), ([], 2))

    def test_the_page_cited_decides_between_equal_passages(self):
        self.assertEqual([self.find("pagamento de maestros pobres foi a regra", p).start[0] for p in ("p. 11", "p. 10")], [2, 1])

    def test_pages(self):
        self.assertEqual([quotes.pages_of(p) for p in ("p. 45", "145-7", "")], [["45"], ["145", "146", "147"], []])


REFERENCES = [
    ("Heading1", "REFERÊNCIAS"),
    ("", "LIMA, Bento. Teatros e ofícios. Rio de Janeiro: Vozes, 2005."),
    ("", "MELO, Iara. O som. Recife: Massangana, 1990."),
    ("", "Paz, Joana. A terra. Recife: Massangana, 1991"),
    ("", "ARQUIVO NACIONAL. Guia de fundos. Rio de Janeiro: Arquivo Nacional, 1999."),
]


class TestDocx(unittest.TestCase):
    def test_reads_the_text_and_not_what_was_deleted(self):
        ps = docx.read(files.chapter([("TOC1", "1 Os teatros 5"), ("Heading1", "1 Os teatros"), ("", "Um texto ~cortado~com nota.^1^"), ("Quote", "Recuado.")], ["A nota."]))
        self.assertEqual([(p.kind, p.text, p.section, p.note) for p in ps], [
            ("contents", "1 Os teatros 5", "", 0), ("heading", "1 Os teatros", "1 Os teatros", 0), ("", "Um texto com nota.", "1 Os teatros", 0),
            ("quote", "Recuado.", "1 Os teatros", 0), ("", "A nota.", "1 Os teatros", 1),
        ])
        self.assertEqual(ps[2].calls, [(18, 1)])
        for bad in (b"nada", files.epub({"c": "<p>x</p>"})):
            self.assertRaises(ValueError, docx.read, bad)

    def test_what_is_written_can_be_read(self):
        content = docx.write([("title", [("Título & <mais>", "")]), ("quote", [("um\x0b ", ""), ("dois", "b")])])
        self.assertEqual([(p.kind, p.text) for p in docx.read(content)], [("heading", "Título & <mais>"), ("quote", "um dois")])


class TestReview(unittest.TestCase):
    """A chapter against its list of references and against a book that was read."""

    @classmethod
    def setUpClass(cls):
        corpus.load()
        with db.db_session() as conn:
            conn.execute("INSERT INTO works (id, bib_key, title, slug, year) VALUES (77, 'rocha2001', 'Os maestros do palco', 'rocha2001', 2001)")
            conn.execute("INSERT INTO work_authors (work_id, author_name) VALUES (77, 'Elisa Rocha')")
            doc = db.insert_row(conn, "documents", {"work_id": 77, "source": "upload", "path": "x.pdf", "format": "pdf", "is_main": 1, "status": "read"})
            for n, text in enumerate(["Os maestros ensaiavam cedo e raramente voltavam para casa.", "A disciplina em cena era dura para todos eles."], 1):
                conn.execute("INSERT INTO pages (document_id, page_num, text, printed_page, body_end, layout) VALUES (?, ?, ?, ?, ?, x'')", (doc, n, text, str(n + 20), len(text)))

    @classmethod
    def tearDownClass(cls):
        with db.db_session() as conn:
            conn.execute("DELETE FROM works WHERE id = 77")

    def review(self, *texts, references=REFERENCES, notes=()):
        with db.db_session() as conn:
            return manuscript.review(conn, files.chapter([("Heading1", "1 Os teatros"), *(t if isinstance(t, tuple) else ("", t) for t in texts), *references], notes))

    def titles(self, found, *kinds):
        return [f["title"] for f in found["findings"] if f["kind"] in kinds]

    def test_references_and_citations(self):
        found = self.review("Segundo Lima (2005), sim (Melo, 1989, p. 3; Rocha, 2001). Também Leal (1998) e o Arquivo Nacional (1999). Em Paris (1990), não.")
        self.assertEqual(self.titles(found, "other_year"), ["Melo, 1989"])
        missing = [f for f in found["findings"] if f["kind"] == "no_reference"]
        self.assertEqual([(f["title"], f["work_id"], abnt.plain(f["suggestion"])) for f in missing], [("Rocha, 2001", 77, "ROCHA, Elisa. Os maestros do palco. [S. l.]: [s. n.], 2001.")])
        self.assertEqual(self.titles(found, "maybe_reference")[:1], ["Leal, 1998"])
        self.assertEqual([t[:4] for t in self.titles(found, "not_cited")], ["MELO", "Paz,"])

    def test_the_whole_name_of_an_author_in_the_sentence(self):
        listed = [*REFERENCES[:1], ("", "MONTE, Álvaro Pereira do. A cidade. Rio de Janeiro: Vozes, 2001."), *REFERENCES[1:]]
        found = self.review("Segundo Álvaro Pereira do Monte (2001, p. 5), sim. Em Corrientes, e Bento Lima (2005, p. 3) diz. A Batalha de Tsushima (1905) não é.", references=listed)
        self.assertEqual(self.titles(found, "no_reference", "maybe_reference", "other_year"), [])
        self.assertFalse([t for t in self.titles(found, "not_cited") if t[:4] in ("NASC", "LIMA")])

    def test_the_form_of_the_references(self):
        found = {f["title"][:4]: f["detail"] for f in self.review("Texto.")["findings"] if f["kind"] == "reference_format"}
        self.assertEqual(set(found), {"Paz,", "ARQU"})
        self.assertIn("ordem", found["ARQU"])
        self.assertIn("maiúsculas", found["Paz,"])
        self.assertIn("ponto final", found["Paz,"])

    def test_the_form_of_the_citations(self):
        def better(text):
            places = [p for f in self.review(text)["findings"] if f["kind"] == "citation_format" for p in f["places"]]
            return places[0]["better"] if places else None

        for wrong, right in (
            ("(LIMA, 2005, p.4)", "(Lima, 2005, p. 4)"), ("(Lima 2005: 4)", "(Lima, 2005, p. 4)"), ("(Lima & Melo, 2005)", "(Lima; Melo, 2005)"), ("(Lima et al, 2005, pp. 4-5)", "(Lima et al., 2005, p. 4-5)"),
            ("(Lima, 2005, p. 4)", None), ("(Lima, 2005; Melo, 1990, p. 7)", None), ("(IBGE, 1990)", None),
        ):
            self.assertEqual(better(f"Texto {wrong}."), right, wrong)

    def test_direct_quotations(self):
        found = self.review(
            "Diz que “os maestros ensaiavam cedo e raramente voltavam para casa” (Rocha, 2001, p. 21).",
            "Diz que “os maestros ensaiavam tarde e raramente voltavam para casa” (Rocha, 2001, p. 21).",
            "Rocha (2001, p. 30) diz que “a disciplina em cena era dura para todos”.",
            "E ainda: “a disciplina era dura para todos eles” (Rocha, 2001).",
            "Ninguém sabe quem disse que “o som é a pátria dos que não têm nenhuma”.",
            ("Quote", "A disciplina em cena era dura para todos eles (Rocha, 2001, p. 22)."),
        )
        self.assertEqual([(q["status"], q["page"]) for q in found["quotes"]], [("same", "21"), ("words", "21"), ("page", "22"), ("words", "22"), ("same", "22")])
        self.assertEqual(found["quotes"][1]["differences"], [{"yours": "tarde", "original": "cedo", "slight": False}])
        no_page = next(f for f in found["findings"] if f["kind"] == "no_page")
        self.assertIn("p. 22", no_page["detail"])
        self.assertEqual([f["places"][0]["hit"] for f in found["findings"] if f["kind"] == "no_source"], ["“o som é a pátria dos que não têm nenhuma”"])

    def test_apud(self):
        found = self.review("Dizia que “os maestros ensaiavam cedo e raramente voltavam” (Rocha, 2001 apud Lima, 2005, p. 9).")
        apud = next(f for f in found["findings"] if f["kind"] == "apud")
        self.assertEqual((apud["work_id"], apud["page_num"]), (77, 1))
        self.assertIn("p. 21", apud["detail"])
        self.assertEqual(self.titles(found, "no_reference"), [], "only the work that was read goes in the list")

    def test_notes(self):
        notes = ["LIMA, Bento. Teatros e ofícios. Rio de Janeiro: Vozes, 2005, p. 4.", "Ibidem, p. 8.", "DIAS, Fábio. O sertão. Salvador: Edufba, 1980, p. 4."]
        found = self.review("Um.^1^ Dois “os teatros do sul eram muitos”.^2^ Três.^3^", notes=notes)
        self.assertEqual(self.titles(found, "no_reference"), ["Fábio Dias, O sertão"])
        self.assertNotIn("LIMA", " ".join(self.titles(found, "not_cited")))
        self.assertEqual(self.titles(found, "no_page", "no_source"), [])

    QUOTE = "“os maestros ensaiavam cedo e raramente voltavam para casa”"

    def page(self, text, *notes):
        """The page the Reviewer takes from what is cited after a quotation, or None when it says that there is none."""
        found = self.review(f"Um texto {self.QUOTE}{text}", notes=notes)
        self.assertEqual(len(found["quotes"]), 1, (text, notes))
        warned = bool(self.titles(found, "no_page"))
        said = found["quotes"][0]["cited_page"]
        self.assertEqual(warned, not said, (text, notes, said))
        return said or None

    def test_the_page_in_a_note(self):
        for note, page in {
            "Rocha, Os maestros do palco, p. 45.": "45", "Rocha, Os maestros do palco, p.45.": "45", "Rocha, Os maestros do palco, pp. 45-47.": "45-47", "Rocha, Os maestros do palco, 45-7.": "45-7",
            "Rocha, Os maestros do palco, fl. 34v.": "34v", "Rocha, Os maestros do palco, pp. 103ss.": "103ss", "Rocha, Os maestros do palco, p. 59L.": "59L", "Rocha, Os maestros do palco, p. C7.": "C7",
            "Rocha, Os maestros do palco, cap. 3.": "cap. 3", "Rocha, Os maestros do palco, cap. 3, p. 45.": "45", "Rocha, Os maestros do palco, p. xii.": "xii", "Rocha, Os maestros do palco, 1024.": "1024",
            "Rocha, 2001, 112.": "112", "ROCHA, Elisa. Os maestros do palco. Rio de Janeiro: Vozes, 2001, p. 1865.": "1865", "Rocha, Os maestros do palco, v. 2, p. 45.": "45",
            "MARX, Karl. O capital. São Paulo: Boitempo, 2013, p. 88.": "88", "LEAL, Rui. Os capitães do palco. Rio de Janeiro: Vozes, 1998, p. 12.": "12", "PINTO, Ana. O palco vazio. Rio de Janeiro: Vozes, 1998, p. 214.": "214",
            "PICCOLO, Ana. O palco vazio. Rio de Janeiro: Vozes, 1998, p. 7.": "7", "CHUDACOFF, Howard. Children at Play. New York: NYU Press, 2007, p. 15.": "15",
        }.items():
            self.assertEqual(self.page(".^1^", note), page, note)

    def test_a_note_without_a_page(self):
        for note in (
            "Rocha, 2001.", "Rocha, 2001", "SOUZA, 2004.", "ROCHA, Elisa. Os maestros do palco. Rio de Janeiro: Vozes, 2001.", "MARX, Karl. O capital. São Paulo: Boitempo, 2013.",
            "LEAL, Rui. Os capitães do palco. Rio de Janeiro: Vozes, 1998.", "PINTO, Ana. O palco vazio. Rio de Janeiro: Vozes, 1998.", "CHUDACOFF, Howard. Children at Play. New York: NYU Press, 2007.",
            "Rocha, Os maestros do palco, 1864-1924.", "Rocha, Os maestros do palco, v. 2.",
        ):
            self.assertIsNone(self.page(".^1^", note), note)

    def test_the_page_in_the_text(self):
        for cited, page in {
            "(Rocha, 2001)": None, "(Rocha, 2001, p. 45)": "p. 45", "(Rocha, 2001: 45)": "45", "(Rocha, 2001a, p. 45-47)": "p. 45-47", "(Rocha, 2001, cap. 3)": "cap. 3", "(Rocha, 2001; Melo, 1990, p. 9)": None,
            "(Rocha, 2001, v. 2, p. 45)": "p. 45", "(Rocha, 2001, v. 2)": None, "(Rocha, 2001, 2003)": None, "(Rocha, 2001; Pinto, 2004, p. 9)": None, "(Rocha, 2001, fl. 34v)": "fl. 34v",
            "(Dias, 1980 apud Rocha, 2001, p. 21)": "p. 21",
        }.items():
            self.assertEqual(self.page(f" {cited}."), page, cited)
        for before, page in {"Rocha (2001)": None, "Rocha (2001, p. 45)": "p. 45"}.items():
            found = self.review(f"{before} diz que {self.QUOTE}.")
            self.assertEqual((found["quotes"][0]["cited_page"] or None, bool(self.titles(found, "no_page"))), (page, not page), before)
        for ibid, page in {"(Ibid., p. 9)": "p. 9", "(Idem, 2009, p. 5)": "p. 5"}.items():
            found = self.review("Segundo Rocha (2001, p. 3), sim.", f"Diz {self.QUOTE} {ibid}.")
            self.assertEqual(found["quotes"][0]["cited_page"], page, ibid)

    def test_the_page_that_is_sought(self):
        def status(note):
            quote = self.review(f"Um texto {self.QUOTE}.^1^", notes=[note])["quotes"][0]
            return quote["status"], quote["page"]

        whole = "ROCHA, Elisa. Os maestros do palco. São Paulo: Boitempo, 2001"
        self.assertEqual([status(f"{whole}, {page}.") for page in ("p. 21", "p. 30", "cap. 3")], [("same", "21"), ("page", "21"), ("same", "21")], "a chapter is not a wrong page")
        self.assertEqual(status(f"{whole}."), ("same", "21"), "nor is the year")

    def test_author_and_year_in_a_note_is_one_citation(self):
        def cited(*notes, text="Um.^1^"):
            found = self.review(text, notes=notes)
            return found["counts"]["citations"], sorted(t[:4] for t in self.titles(found, "not_cited")), self.titles(found, "no_reference", "maybe_reference", "unclear_note", "other_year")

        rest = ["ARQU", "Paz,"]
        for note in ("LIMA, 2005, p. 45.", "Lima, 2005, p. 45.", "Ver LIMA (2005, p. 45).", "(LIMA, 2005, p. 45)", "LIMA, Bento. Teatros e ofícios. Rio de Janeiro: VOZES, 2005, p. 45."):
            self.assertEqual(cited(note), (1, sorted([*rest, "MELO"]), []), note)
        for note in ("LIMA, 2005, p. 45; MELO, 1990, p. 9.", "LIMA, 2005, p. 45, e também MELO, 1990, p. 9.", "Lima, 2005, p. 45, e também Melo, 1990, p. 9."):
            self.assertEqual(cited(note), (2, rest, []), note)
        self.assertEqual(cited("LIMA, 2005, p. 4.", "Ibidem, p. 8.", text="Um.^1^ Dois.^2^")[0], 2)
        listed = [*REFERENCES[:2], ("", "LIMA, Bento. O camarim. Rio de Janeiro: Vozes, 2005a."), ("", "LIMA, Bento. O palco. Rio de Janeiro: Vozes, 2005b.")]
        self.assertEqual(self.titles(self.review("Um.^1^", references=listed[:1] + listed[2:], notes=["LIMA, 2005b, p. 4."]), "not_cited"), ["LIMA, Bento. O camarim. Rio de Janeiro: Vozes, 2005a."])

    def test_a_chapter_on_the_sources_is_not_the_list(self):
        found = self.review(("Heading1", "Fontes"), "As fontes deste capítulo foram lidas no arquivo e dizem muito pouco sobre os maestros (Lima, 2005).", references=[])
        self.assertEqual((found["counts"]["references"], found["counts"]["citations"]), (0, 1))
        self.assertEqual(self.titles(found, "no_reference"), ["Lima, 2005"])

    def test_what_was_dismissed_stays_so_when_the_chapter_changes(self):
        def send(text):
            r = client().post("/api/manuscripts", files={"file": ("cap 1.docx", files.chapter([("", text)]))})
            self.assertEqual(r.status_code, 200, r.text)
            return r.json()

        first = send("Um texto (Dias, 1980).")
        key = first["findings"][0]["key"]
        self.assertEqual(client().post(f"/api/manuscripts/{first['id']}/dismiss", json={"key": key}).json(), [key])
        again = send("Outro começo. Um texto (Dias, 1980) maior.")
        self.assertEqual((again["id"], again["dismissed"], again["findings"][0]["key"]), (first["id"], [key], key))
        self.assertEqual(client().post(f"/api/manuscripts/{first['id']}/dismiss", json={"key": key, "dismissed": False}).json(), [])
        self.assertEqual([m["name"] for m in client().get("/api/manuscripts").json()], ["cap 1.docx"])
        client().delete(f"/api/manuscripts/{first['id']}")
        self.assertEqual(client().get(f"/api/manuscripts/{first['id']}").status_code, 404)
        self.assertEqual(client().post("/api/manuscripts", files={"file": ("a.docx", b"nada")}).status_code, 400)


class TestCitedPlace(unittest.TestCase):
    """From a citation to the page it says, in the work it cites; and a claim against the page it names."""

    TEXTS = {n: f"Página {n}. Os maestros do sul ensaiavam cedo, e o palco era frio na estação das chuvas." for n in range(1, 9)}

    @classmethod
    def setUpClass(cls):
        corpus.load()
        with db.db_session() as conn:
            for work, title, year, author, format in (
                (80, "Os maestros do palco", 2001, "Elisa M. Rocha", "pdf"), (81, "O camarim vazio", 1995, "Elisa M. Rocha", "epub"), (82, "O palco e a cidade", 2010, "Rui Leal", "pdf"), (83, "Sem números", 2011, "Ana Leal", "pdf"),
            ):
                conn.execute("INSERT INTO works (id, bib_key, title, slug, year) VALUES (?, ?, ?, ?, ?)", (work, f"k{work}", title, f"k{work}", year))
                conn.execute("INSERT INTO work_authors (work_id, author_name) VALUES (?, ?)", (work, author))
                doc = db.insert_row(conn, "documents", {"work_id": work, "source": "upload", "path": f"{work}.{format}", "format": format, "is_main": 1, "status": "read"})
                # The first is in Roman numbers and the number of the fifth was not read.
                printed = {1: "xii", 5: ""} if work != 83 else {n: "" for n in cls.TEXTS}
                for n, text in cls.TEXTS.items():
                    conn.execute("INSERT INTO pages (document_id, page_num, text, printed_page, body_end, layout) VALUES (?, ?, ?, ?, ?, x'')", (doc, n, text, printed.get(n, str(n + 40)), len(text)))
                conn.execute("UPDATE works SET full_text = ? WHERE id = ?", (" ".join(cls.TEXTS.values()), work))
                db.rebuild_fts(conn, work)
            cls.citing = conn.execute("SELECT id FROM documents WHERE work_id = 82").fetchone()[0]

    @classmethod
    def tearDownClass(cls):
        with db.db_session() as conn:
            conn.execute("DELETE FROM works WHERE id BETWEEN 80 AND 83")
            conn.execute("DELETE FROM works_fts WHERE work_id BETWEEN 80 AND 83")

    def cite(self, conn, note, raw=None, cited=80, author="Elisa M. Rocha", **more):
        note_id = db.insert_row(conn, "notes", {"document_id": self.citing, "number": "1", "text": note, "kind": "footnote"}) if note else None
        raw = [note] if raw is None else raw
        return db.insert_row(conn, "citation_events", {
            "citing_work_id": 82, "cited_work_id": cited, "cited_author_name": author, "cited_title": "X", "document_id": self.citing, "note_id": note_id, "where_loc": "footnotes" if note else "in_text",
            "origins_json": json.dumps([{"page": 1, "pos": 0, "note": "1" if note else "", "raw": r[:200]} for r in raw]), **more,
        })

    def lead(self, *args, **more):
        with db.db_session() as conn:
            found = cited_place.of(conn, self.cite(conn, *args, **more))
            conn.rollback()
        return found["page"], found["page_num"], " ".join(found["remarks"])

    WHOLE = "ROCHA, Elisa. Os maestros do palco. Rio de Janeiro: Vozes, 2001"

    def test_the_page_of_a_note(self):
        for note, page, at in ((f"{self.WHOLE}, p. 43.", "43", 3), (f"{self.WHOLE}, pp. 43-44.", "43-44", 3), ("Rocha, Os maestros do palco, 48.", "48", 8), (f"{self.WHOLE}, p. xii.", "xii", 1), ("ROCHA, 2001, p. 43.", "p. 43", 3)):
            self.assertEqual(self.lead(note), (page, at, f"Na p. {page.replace('p. ', '')}, a que esta citação indica."), note)
        self.assertEqual(self.lead(f"{self.WHOLE}, p. 45.")[1], 5, "between 44 and 46, though its number was not read")
        self.assertEqual(self.lead(f"{self.WHOLE}, pp. 40-43."), ("40-43", 2, "Não reconheci a p. 40 neste arquivo. A primeira que encontrei, da p. 40-43, é a p. 42."))
        long = f"Sobre os maestros e os ensaios de cada companhia, {'e sobre tudo o mais que se diz deles, ' * 5}ver {self.WHOLE}, p. 43."
        self.assertGreater(long.index("p. 43"), 200)
        self.assertEqual(self.lead(long)[1], 3, "what is kept of a long reference ends before its page")
        two = "ROCHA, 2001, p. 43, e também LEAL, 2010, p. 47."
        self.assertEqual(self.lead(two, ["Rocha, 2001"])[1], 3)
        self.assertEqual(self.lead(two, ["Leal, 2010"], cited=82, author="Rui Leal")[1], 7)
        self.assertEqual(self.lead(f"{self.WHOLE}, p. 43.", [""])[1], 3, "one that the user made")

    def test_the_page_in_the_text(self):
        text = "2001, p. 44). O resto"
        with db.db_session() as conn:
            conn.execute("UPDATE pages SET text = ? WHERE document_id = ? AND page_num = 1", (text, self.citing))
        try:
            self.assertEqual(self.lead("", ["Rocha, 2001"])[:2], ("p. 44", 4))
            self.assertEqual(self.lead("", ["Rocha, 1999"])[:2], ("", 0), "the text there is another now")
        finally:
            with db.db_session() as conn:
                conn.execute("UPDATE pages SET text = ? WHERE document_id = ? AND page_num = 1", (self.TEXTS[1], self.citing))

    def test_when_there_is_no_page_to_go_to(self):
        for args, more, page, why in (
            ((f"{self.WHOLE}.",), {}, "", "Não encontrei uma página"), ((f"{self.WHOLE}, cap. 3.",), {}, "cap. 3", "“cap. 3” não é uma página"), ((f"{self.WHOLE}, p. 300.",), {}, "300", "Não encontrei a p. 300 neste arquivo, que vai da p. 42 à p. 48."),
            (("ROCHA, Elisa. O camarim vazio. Recife: Massangana, 1995, p. 43.",), {"cited": 81}, "43", "Um EPUB não tem"), (("LEAL, Ana. Sem números. Recife: Massangana, 2011, p. 43.",), {"cited": 83, "author": "Ana Leal"}, "43", "não diz o número impresso"),
            ((f"{self.WHOLE}, p. 43.",), {"where_loc": "reference_list"}, "", "Não encontrei uma página"),
        ):
            said, at, remark = self.lead(*args, **more)
            self.assertEqual((said, at), (page, 0), args)
            self.assertIn(why, remark)
        for id in (0, 10 ** 9):
            self.assertEqual(client().get(f"/api/citations/{id}/place").status_code, 404)

    def test_another_edition(self):
        warning = "A citação é da edição de 1987, e a do acervo é de 2001: a página pode não ser a mesma."
        self.assertIn(warning, self.lead(f"{self.WHOLE[:-4]}1987, p. 43.")[2])
        self.assertNotIn("edição", self.lead(f"{self.WHOLE}, p. 43.")[2])
        with db.db_session() as conn:
            self.cite(conn, f"{self.WHOLE[:-4]}1987, p. 41.")
            self.assertIn(warning, " ".join(cited_place.of(conn, self.cite(conn, "ROCHA, op. cit., p. 43."))["remarks"]), "another citation says which it is")
            conn.rollback()

    def test_the_places_of_the_numbers(self):
        printed = {"10": 3, "11": 4, "14": 7, "20": 9, "xii": 1}
        self.assertEqual([place_of(printed, p) for p in ("p. 11", "pp. 9-11", "12", "pp. 12-14", "17", "p. xii", "cap. 11", "30", "")], [4, 3, 5, 5, 0, 1, 0, 0, 0])

    def ask(self, **where):
        r = client().post("/api/ask/stream", json={"kind": "claim", "text": "Segundo Rocha, os maestros ensaiavam cedo no palco", **where})
        return (r.status_code, r.json()["detail"]) if r.status_code != 200 else sse(r.text)[-1]

    def test_a_claim_on_an_author(self):
        answer = self.ask(author="Rocha, Elisa M.", page="43")
        self.assertEqual([(p["work_id"], p["page_num"], p["printed_page"]) for p in answer["passages"] if p.get("indicated")], [(80, 3, "43")])
        self.assertEqual((answer["passages"][0]["quote"], answer["only"]), (self.TEXTS[3], "Elisa M. Rocha"))
        self.assertEqual({p["work_id"] for p in answer["passages"]} - {80, 81}, set())
        self.assertEqual(answer["remarks"], ["O camarim vazio: Um EPUB não tem as páginas impressas, e não sei onde fica a p. 43."])
        self.assertEqual([p["page_num"] for p in self.ask(work_id=80, page="43-44")["passages"] if p.get("indicated")], [3, 4])
        self.assertEqual({p["work_id"] for p in self.ask(author="Rocha")["passages"]}, {80, 81}, "a surname that only one has")
        self.assertEqual({p["work_id"] for p in self.ask(work_id=82, collection="NADA")["passages"]}, {82}, "what is chosen wins over the focus")
        self.assertEqual([(p["page_num"], p["printed_page"]) for p in self.ask(work_id=80, page="45")["passages"] if p.get("indicated")], [(5, "45")], "its number was not read")
        self.assertIn("A primeira que encontrei", self.ask(work_id=80, page="40-43")["remarks"][0])
        self.assertIn("vai da p. 42", self.ask(work_id=80, page="99")["remarks"][0])

    def test_a_claim_that_cannot_be_looked_for(self):
        for where, why in (({"author": "Ninguém"}, "nenhuma obra de Ninguém"), ({"author": "Leal"}, "mais de um autor"), ({"page": "43"}, "escolha também"), ({"work_id": 80, "page": "cap. 3"}, "como um número"), ({"work_id": 9999}, "não encontrada")):
            status, said = self.ask(**where)
            self.assertEqual(status, 400, where)
            self.assertIn(why, said)

    def test_what_can_be_chosen(self):
        found = client().get("/api/ask/choices").json()
        self.assertLessEqual({"Elisa M. Rocha", "Rui Leal"}, set(found["authors"]))
        self.assertEqual([w["id"] for w in client().get("/api/ask/choices?author=Elisa%20M.%20Rocha").json()["works"]], [81, 80])
        self.assertEqual(client().get("/api/ask/choices?author=Leal").json()["works"], [])


class TestExcerpts(unittest.TestCase):
    """The passages and highlights of a book, to choose and to export."""

    @classmethod
    def setUpClass(cls):
        corpus.load()
        with db.db_session() as conn:
            conn.execute("INSERT INTO works (id, bib_key, title, slug, year, venue) VALUES (78, 'reis1988', 'O camarim', 'reis1988', 1988, 'Vozes')")
            conn.execute("INSERT INTO work_authors (work_id, author_name) VALUES (78, 'Gilda Reis')")
            doc = db.insert_row(conn, "documents", {"work_id": 78, "source": "upload", "path": "y.pdf", "format": "pdf", "is_main": 1, "status": "read"})
            text = "No camarim, os aprendizes trabalhavam dez horas. A chuva caía sobre o pátio vazio."
            conn.execute("INSERT INTO pages (document_id, page_num, text, printed_page, body_end, layout) VALUES (?, 3, ?, '41', ?, x'')", (doc, text, len(text)))
            conn.execute("UPDATE works SET full_text = ? WHERE id = 78", (text,))
            for n, (said_there, comment, page, label) in enumerate([("os aprendizes trabalhavam dez horas", "", 3, "3"), ("fim", "Rever a conta", 9, "9")]):
                db.insert_row(conn, "highlights", {"document_id": doc, "zotero_key": f"HX{n}", "kind": "highlight", "text": said_there, "comment": comment, "page_num": page, "page_label": label})
            for author in ("David Hale", "Ana Prado"):
                db.insert_row(conn, "citation_events", {"citing_work_id": 78, "cited_author_name": author, "cited_title": "X", "page_num": 3, "printed_page": "41", "quote_passage": "Os aprendizes trabalhavam dez horas. " * 8})
            db.rebuild_fts(conn, 78)

    @classmethod
    def tearDownClass(cls):
        with db.db_session() as conn:
            conn.execute("DELETE FROM works WHERE id = 78")
            conn.execute("DELETE FROM works_fts WHERE work_id = 78")
            conn.execute("DELETE FROM passages_fts WHERE citing_work_id = 78")

    def collect(self, query):
        r = client().get(f"/api/excerpts?{query}").json()
        return [(i["id"][0], excerpts.page_label({**i, "in_flow": False}), i["cites"]) for g in r["groups"] for i in g["items"]]

    def test_by_work_and_by_theme(self):
        # A page nobody numbered is given as what it is: the count of the file.
        self.assertEqual(self.collect("work_id=78&passages=false"), [("h", "p. 41", ""), ("h", "p. 9 do PDF", "")])
        self.assertEqual(self.collect("q=aprendiz horas"), [("h", "p. 41", ""), ("c", "p. 41", "David Hale, X; Ana Prado, X")])
        self.assertEqual(self.collect("q=conta rever"), [("h", "p. 9 do PDF", "")], "the comments count too")
        self.assertEqual(client().get("/api/excerpts").status_code, 400)

    def test_export(self):
        found = client().get("/api/excerpts?work_id=78").json()
        ids = [i["id"] for g in found["groups"] for i in g["items"]]
        r = client().post("/api/excerpts/export", json={"title": "Fichamento", "ids": ids})
        self.assertEqual(r.headers["content-type"], docx.MIME)
        self.assertIsNone(zipfile.ZipFile(io.BytesIO(r.content)).testzip())
        texts = [(p.kind, p.text) for p in docx.read(r.content)]
        self.assertEqual(texts[:2], [("heading", "Fichamento"), ("", "REIS, Gilda. O camarim. [S. l.]: Vozes, 1988.")])
        self.assertIn(("", "“os aprendizes trabalhavam dez horas” (Reis, 1988, p. 41)."), texts)
        self.assertIn(("", "Comentário: Rever a conta"), texts)
        self.assertTrue(any(k == "quote" and t.endswith("(Reis, 1988, p. 41).") for k, t in texts))
        self.assertEqual([excerpts._inside(t) for t in ("“Um” e “dois”", "“Um”")], ["‘Um’ e ‘dois’", "Um"])
        for ids, status in ((["h999999"], 404), (["x1"], 400)):
            self.assertEqual(client().post("/api/excerpts/export", json={"title": "T", "ids": ids}).status_code, status)

    def test_cards(self):
        with db.db_session() as conn:
            ids = [r[0] for r in conn.execute("SELECT h.id FROM highlights h JOIN documents d ON d.id = h.document_id WHERE d.work_id = 78 ORDER BY h.page_num")]
            conn.execute("UPDATE highlights SET tags_json = ?, color = '#ffd400' WHERE id = ?", ('["cod: som/palco", "ler"]', ids[0]))
            silent = db.insert_row(conn, "highlights", {"document_id": conn.execute("SELECT id FROM documents WHERE work_id = 78").fetchone()[0], "zotero_key": "HX9", "kind": "ink", "page_num": 4})
        r = client().post("/api/excerpts/cards", json={"ids": [ids[1], silent, ids[0]]}).json()
        self.assertEqual((r["left"], [(w["title"], w["author"], w["year"]) for w in r["works"]]), (1, [("O camarim", "Gilda Reis", 1988)]))
        first, second = r["works"][0]["items"]
        self.assertEqual(first, {
            "highlight": "HX0", "file": "", "page": 3, "id": ids[0], "area": None, "text": "os aprendizes trabalhavam dez horas", "comment": "", "color": "#ffd400", "codes": ["som/palco"],
            "said": "(Reis, 1988, p. 41)", "embedded": False,
        })
        self.assertEqual((second["comment"], second["said"]), ("Rever a conta", "(Reis, 1988, p. 9 do PDF)"))
        for ids, status in (([silent], 404), ([], 422), (list(range(301)), 422)):
            self.assertEqual(client().post("/api/excerpts/cards", json={"ids": ids}).status_code, status)
        with db.db_session() as conn:
            conn.execute("DELETE FROM highlights WHERE id = ?", (silent,))

    def test_a_question_also_finds_pages_that_cite_nothing(self):
        answer = sse(client().post("/api/ask/stream", json={"text": "chuva no pátio vazio"}).text)[-1]
        self.assertEqual([(p["event_id"], p["work_id"], p["page_num"], p["printed_page"]) for p in answer["passages"]], [(None, 78, 3, "41")])
        self.assertIn("A chuva caía", answer["passages"][0]["quote"])
        client().delete("/api/ask/history")


if __name__ == "__main__":
    unittest.main()
