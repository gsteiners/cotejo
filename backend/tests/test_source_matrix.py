"""The primary sources against works and groups of works: what a row counts is what the tree counts."""

import unittest

from app import db
from app.services import groups, source_matrix
from tests import corpus
from tests.corpus import CAMARIM, PALCO, SOCIAL, TEATROS
from tests.test_maps import get

NATIONAL = "arquivos e colecoes/arquivo nacional"
JUSTICE = f"{NATIONAL}/serie justica"
CITED = [
    (PALCO, "archive", "Arquivo Nacional", "Arquivo Nacional, Série Justiça, caixa 12", "confirmed"),
    (PALCO, "newspaper", "Jornal do Commercio", "Jornal do Commercio, 3 maio 1910", ""),
    (TEATROS, "archive", "AN", "AN, Série Justiça, caixa 40", ""),
    (TEATROS, "archive", "AN", "AN, Série Guerra, caixa 3", ""),
    (TEATROS, "newspaper", "O Jornal do Commercio", "O Jornal do Commercio, 5 maio 1911", ""),
    (TEATROS, "newspaper", "Gazeta da Tarde", "Gazeta da Tarde, 1 maio 1890", ""),
    (TEATROS, "archive", "", "caixa 7, fl. 2", ""),  # nobody says of which archive
    (CAMARIM, "archive", "Halsted Papers", "Halsted Papers, box 4", ""),  # nor of these, but they have a name
    (TEATROS, "archive", "Halsted Papers", "Halsted Papers, box 9", ""),
    (CAMARIM, "archive", "The Papers", "The Papers of Ana Prado", ""),  # a name that names nothing
    (TEATROS, "archive", "The Papers", "The Papers of Rui Lemos", ""),
]


class TestSourceMatrix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        corpus.load()

    def setUp(self):
        self.addCleanup(self.forget)
        with db.db_session() as conn:
            conn.executemany("INSERT INTO collections VALUES (?, ?, ?)", [("ALL", "projeto", None), ("STAGE", "1 palco", "ALL"), ("HOUSE", "2 casas", "ALL"), ("EMPTY", "vazia", None)])
            conn.executemany("INSERT INTO collection_works VALUES (?, ?)", [("STAGE", PALCO), ("HOUSE", TEATROS), ("ALL", CAMARIM)])
            conn.executemany(
                """INSERT INTO citation_events (citing_work_id, cited_kind, cited_author_name, cited_title, cited_year, stance, engagement_depth, page_num, review)
                   VALUES (?, ?, ?, ?, 0, 'evidence', 'supporting', 5, ?)""", CITED)

    def forget(self):
        with db.db_session() as conn:
            conn.execute("DELETE FROM citation_events WHERE cited_kind != 'work'")
            conn.execute("DELETE FROM collection_works")
            conn.execute("DELETE FROM collections")

    def matrix(self, query=""):
        return get(f"/source-matrix?{query}")

    def table(self, m):
        return {r["key"]: {m["columns"][c["column"]]["key"]: len(c["ids"]) for c in r["cells"]} for r in m["rows"]}

    def test_what_two_works_cite_comes_first_and_the_rest_is_asked_for(self):
        m = self.matrix()
        a, b, c = str(PALCO), str(TEATROS), str(CAMARIM)
        papers = "arquivos e colecoes/sem arquivo indicado/halsted papers"
        self.assertEqual(self.table(m), {NATIONAL: {a: 1, b: 2}, JUSTICE: {a: 1, b: 1}, "jornais e revistas/jornal do commercio": {a: 1, b: 1}, papers: {b: 1, c: 1}})
        self.assertEqual([(r["label"], r["depth"], r["works"], r["count"]) for r in m["rows"][:2]], [("Arquivo Nacional", 0, 2, 3), ("Série Justiça", 1, 2, 2)])
        self.assertEqual((m["shared"], m["total"], len(m["works"]), m["read"], m["reviewed"]), (3, 4, 3, 3, {"citations": 7, "checked": 1}))
        every = self.table(self.matrix("single=true"))
        self.assertEqual((every[f"{NATIONAL}/serie guerra"], every["jornais e revistas/gazeta da tarde"], len(every)), ({b: 1}, {b: 1}, 6))

    def test_a_vague_label_is_no_row_and_is_counted(self):
        m = self.matrix("single=true")
        self.assertFalse({"Sem arquivo indicado", "The Papers"} & {r["label"] for r in m["rows"]})
        self.assertNotIn("The Papers", [s["title"] for s in get("/cross?kind=primary")["sources"]])
        self.assertEqual((m["vague"], m["citations"]), (3, 11), "the box of no archive and `The Papers`; those with a name have a row")
        self.assertEqual(sum(r["count"] for r in m["rows"] if not r["depth"]) + m["vague"], m["citations"])

    def test_the_share_is_of_all_the_sources_of_the_column(self):
        m = self.matrix()
        at = {c["key"]: (n, c["count"]) for n, c in enumerate(m["columns"])}
        n, count = at[str(TEATROS)]
        self.assertEqual(count, 7, "also the vague one, and those that no other work cites")
        self.assertEqual(next(c["share"] for c in m["rows"][0]["cells"] if c["column"] == n), round(2 / 7, 4))

    def test_every_row_adds_up_to_the_tree(self):
        def flat(nodes):
            return {k: v for n in nodes for k, v in {n["key"]: n, **flat(n["children"])}.items()}

        for limit in ("", "&reviewed=true", "&collection=HOUSE", "&collection=ALL", "&year_from=1998", f"&current={SOCIAL}", "&stance=criticizes"):
            tree = get(f"/sources?{limit}")
            nodes = flat(tree["tree"])
            for by in ("work", "collection", "current"):
                m = self.matrix(f"by={by}&single=true{limit}")
                self.assertEqual(m["citations"], tree["total"])
                for r in m["rows"]:
                    with self.subTest(limit=limit, by=by, row=r["key"]):
                        ids = [i for c in r["cells"] for i in c["ids"]]
                        self.assertEqual((len(ids), r["count"], r["works"]), (nodes[r["key"]]["count"], nodes[r["key"]]["count"], len(nodes[r["key"]]["works"])))
                        self.assertEqual({p["id"] for p in get_passages(ids)}, set(ids))

    def test_the_collections_open_where_they_divide_the_works(self):
        m = self.matrix("by=collection")
        self.assertEqual((m["level"], [(c["key"], c["label"], c["count"]) for c in m["columns"]]), ("projeto", [("STAGE", "1 palco", 2), ("HOUSE", "2 casas", 7), ("", "Só em projeto", 2)]))
        with db.db_session() as conn:
            conn.execute("DELETE FROM collection_works WHERE work_id = ?", (CAMARIM,))
        self.assertEqual([(c["key"], c["label"]) for c in self.matrix("by=collection")["columns"]][-1], ("fora", "Fora de projeto"), "it is in no collection, and not only in that one")
        self.assertEqual([c["label"] for c in self.matrix("by=collection&collection=HOUSE")["columns"]], ["Só em 2 casas"])
        nothing = self.matrix("by=collection&collection=EMPTY")
        self.assertEqual((nothing["citations"], nothing["columns"], nothing["rows"], nothing["read"]), (0, [], [], 0))

    def test_the_level_is_looked_for_inside_the_collection_that_was_chosen(self):
        with db.db_session() as conn:
            conn.execute("INSERT INTO collections VALUES ('ROOT', 'tudo', NULL)")
            conn.execute("UPDATE collections SET parent_key = 'ROOT' WHERE key = 'ALL'")
            works = {PALCO, TEATROS, CAMARIM}
            self.assertEqual([groups.divisions(conn, works, inside)[1] for inside in ("", "ROOT", "ALL", "HOUSE", "EMPTY")], ["ALL", "ALL", "ALL", "HOUSE", "EMPTY"])
            self.assertEqual({o["key"] for o in groups.divisions(conn, works)[0]}, {"", "ROOT", "ALL"})
            self.assertEqual({o["key"] for o in groups.divisions(conn, works, "ALL")[0]}, {"ALL"})

    def test_a_work_is_in_the_current_of_who_wrote_it(self):
        m = self.matrix("by=current")
        none = next(c for c in m["columns"] if not c["key"])
        self.assertEqual((none["label"], sum(len(c["works"]) for c in m["columns"]) >= len(m["works"])), ("Sem corrente", True))
        mine = next(c for c in m["columns"] if PALCO in c["works"])
        self.assertNotEqual(mine["key"], "")

    def test_the_first_rows_or_all_of_them(self):
        with db.db_session() as conn:
            some, whole = (source_matrix.across(conn, single=True, most=most) for most in (1, None))
        self.assertEqual([r["key"] for r in some["rows"]], [NATIONAL, *(r["key"] for r in whole["rows"] if r["key"].startswith(f"{NATIONAL}/"))], "one that is there comes with all that is inside it")
        self.assertEqual((some["total"], sum(not r["depth"] for r in whole["rows"])), (4, 4))
        self.assertEqual(len(self.matrix("single=true&whole=true")["rows"]), len(whole["rows"]))

    def test_columns_that_do_not_exist_are_refused(self):
        get("/source-matrix?by=editora", status=422)


def get_passages(ids):
    from tests.test_api import client
    r = client().post("/api/maps/passages", json={"ids": ids})
    assert r.status_code == 200, r.text
    return r.json()["passages"]


if __name__ == "__main__":
    unittest.main()
