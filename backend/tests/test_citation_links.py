"""Cards of citations, and the names by which they are found again after the work is read."""

from unittest import mock
from urllib.parse import urlencode

from app import db
from app.services import citation_links, excerpts
from tests import files
from tests.test_reader import ReaderCase

FILE = "PALC2222"


class TestCitationLinks(ReaderCase):
    def setUp(self):
        super().setUp()
        with db.db_session() as conn:
            conn.execute("UPDATE documents SET zotero_key = ? WHERE work_id = ?", (FILE, self.id))
        self.addCleanup(self._not_in_zotero)

    def _not_in_zotero(self):
        with db.db_session() as conn:
            conn.execute("UPDATE documents SET zotero_key = '' WHERE work_id = ?", (self.id,))

    def named(self):
        with db.db_session() as conn:
            return {r["id"]: citation_links.name_of(r) for r in conn.execute("SELECT * FROM citation_events WHERE citing_work_id = ?", (self.id,))}

    def follow(self, name, file=FILE, status=200):
        return self.call("GET", f"/api/citation-links?{urlencode({'name': name, 'file': file})}", status=status)

    def card(self, c):
        return self.call("POST", "/api/excerpts/cards", {"citations": [c["id"]]})["works"][0]["items"][0]

    def test_the_card(self):
        c = self.cited("David Hale")
        card = self.card(c)
        self.assertEqual((card["highlight"], card["file"], card["page"], card["id"], card["text"]), ("", FILE, c["page_num"], c["id"], c["quote_passage"]))
        self.assertIn("Hale", card["cites"])
        self.assertRegex(card["citation"], citation_links.NAME)
        self.assertRegex(card["said"], r"^\(.+\)$")
        self.call("POST", "/api/excerpts/cards", {}, status=422)

    def test_what_has_no_author_is_known_by_its_title(self):
        said = {"cited_kind": "photograph", "cited_author_name": "", "cited_title": "O palco vazio", "cited_year": 1901}
        self.assertEqual(excerpts.cited_as(said), "O palco vazio (1901)")
        self.assertEqual(excerpts.cited_as({**said, "cited_kind": "work", "cited_author_name": "Prado", "cited_title": "Prado (1901)"}), "Prado (1901)")

    def test_one_that_is_not_in_zotero(self):
        c = self.cited("David Hale")
        self._not_in_zotero()
        self.call("POST", "/api/excerpts/cards", {"citations": [c["id"]]}, status=404)

    def test_each_name_finds_its_own(self):
        names = self.named()
        self.assertGreater(len(names), 5)
        self.assertEqual({i: self.follow(n)["citation"] for i, n in names.items()}, {i: i for i in names})

    def test_it_is_found_after_another_reading_and_a_correction(self):
        c = self.cited("David Hale")
        name = self.card(c)["citation"]
        self.read_again(files.book(first_page=True))
        now = self.cited("David Hale")
        self.assertEqual(now["page_num"], c["page_num"] + 1)
        self.assertEqual(self.follow(name)["citation"], now["id"])
        self.call("PATCH", f"/api/citations/{now['id']}", {"cited_author_name": "Outra Pessoa", "cited_title": "Outro livro", "cited_year": 1970, "cited_kind": "work", "everywhere": False})
        self.assertEqual(self.follow(name)["citation"], self.cited("Outra Pessoa")["id"])

    def test_the_reference_was_read_in_another_way(self):
        c = self.cited("David Hale")
        page, pos, _, note = self.card(c)["citation"].split(".", 3)
        self.assertEqual(self.follow(f"{page}.{int(pos) + 9}.00000000.{note}")["citation"], c["id"], "by the number of its note")
        self.assertIsNone(self.follow(f"{int(page) + 7}.{pos}.00000000.{note}")["citation"], "in a page far from there it is another")
        self.assertIsNone(self.follow("nada")["citation"])
        self.follow("nada", "OUTR2222", status=404)

    def test_the_link_is_opened_in_a_tab_of_its_own(self):
        name = self.card(self.cited("David Hale"))["citation"]
        with mock.patch("app.routes.reader.webbrowser.open", return_value=True) as opened:
            self.call("POST", "/api/highlight-links/open", {"citation": name, "file": FILE, "page": 2})
            self.call("POST", "/api/highlight-links/open", {"citation": name, "highlight": "ABCD2345", "file": FILE}, status=422)
            self.call("POST", "/api/highlight-links/open", {"file": FILE}, status=422)
        self.assertIn(f"#/leitor?citacao={name}&arquivo={FILE}&p=2&aqui=1", opened.call_args.args[0])
