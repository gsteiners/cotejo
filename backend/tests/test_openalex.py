"""The import from OpenAlex, against a server of this computer that answers in its place: what is asked, where the key goes, and what is said when it fails."""

import json
import logging
import os
import threading
import time
import unittest
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from app import db, language
from app.services import ingestor
from tests import corpus
from tests.test_api import client

KEY = "chave-secreta-123"
DROP, SLOW = "drop", "slow"  # instead of a status: the connection is closed with no answer, or the answer takes too long


def work(number: int, title: str, author: str = "Ana Cordeiro") -> dict:
    return {
        "id": f"https://openalex.org/W{number}", "display_name": title, "publication_year": 1990, "cited_by_count": number,
        "authorships": [{"author": {"display_name": author}}], "primary_location": None, "abstract_inverted_index": {"Um": [0], "palco": [1]},
    }


AUTHOR = {"id": "https://openalex.org/A7", "display_name": "Ana Cordeiro", "affiliations": [{"institution": {"display_name": "Escola de Teatro"}}]}
WORKS = [work(n, f"Peça de ensaio número {n}") for n in (104, 103, 102, 101)]


class FakeOpenAlex(BaseHTTPRequestHandler):
    """`refusals` says, by the beginning of what is asked (`authors`, `works`, `cites:W104`), with what it is refused: (status, body, headers)."""

    asked: list = []
    refusals: dict = {}
    found: bool = True

    def do_GET(self):
        url = urlsplit(self.path)
        asked = {k: v[0] for k, v in parse_qs(url.query).items()}
        FakeOpenAlex.asked.append({"path": self.path, "key": self.headers.get("Authorization"), **asked})
        cites = asked.get("filter", "").startswith("cites:")
        what = asked["filter"] if cites else url.path.strip("/")
        status, body, headers = self.refusals.get(what) or (200, None, {})
        if status == DROP:
            return self.connection.close()
        if status == SLOW:
            time.sleep(0.6)
            status = 200
        if status == 200 and body is None:
            number = int(what[7:]) if cites else 0
            rows = [work(number + 1000, f"Estudo sobre a peça {number}", "Rui Falcão")] if cites else WORKS if what == "works" else [AUTHOR]
            body = {"results": rows if self.found else []}
        try:
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body.encode() if isinstance(body, str) else json.dumps(body).encode())
        except OSError:
            pass  # who asked has gone

    def log_message(self, *_):
        pass


class TestOpenAlex(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeOpenAlex)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(cls.server.shutdown)

    def setUp(self):
        corpus.load()
        FakeOpenAlex.asked, FakeOpenAlex.refusals, FakeOpenAlex.found = [], {}, True
        address = mock.patch.dict(os.environ, {"COTEJO_OPENALEX_URL": f"http://127.0.0.1:{self.server.server_port}"})
        address.start()
        self.addCleanup(address.stop)
        self.addCleanup(self.clean)
        self.addCleanup(language.use, "pt")
        self.addCleanup(self.settings, openalex_key="", language="pt")
        self.settings(openalex_key="", language="pt")

    def clean(self):
        """Takes out what was imported, as the other tests share the database."""
        with db.db_session() as conn:
            conn.execute("DELETE FROM citation_events WHERE explanation = 'OpenAlex'")
            conn.execute("DELETE FROM works WHERE openalex_id != ''")
            conn.execute("DELETE FROM thinkers WHERE id > ?", (len(corpus.AUTHORS),))
            db.rebuild_fts(conn)

    def settings(self, **changes) -> dict:
        r = client().post("/api/settings", json=changes)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def ask(self, status=200, **more) -> dict:
        r = client().post("/api/ingest/openalex", json={"query": "Ana Cordeiro", **more})
        self.assertEqual(r.status_code, status, r.text)
        self.assertNotIn(KEY, r.text)
        return r.json()

    def refuse(self, *what, status, body="", **headers):
        FakeOpenAlex.refusals = {w: (status, body, {k.replace("_", "-"): v for k, v in headers.items()}) for w in what}

    def count(self, where: str) -> int:
        with db.db_session() as conn:
            return conn.execute(f"SELECT COUNT(*) FROM {where}").fetchone()[0]

    def in_both(self, ask) -> tuple:
        said = []
        for spoken in ("pt", "en"):
            self.settings(language=spoken)
            said.append(ask())
        return tuple(said)

    # ------------------------------------------------------------------ what is asked, and the key

    def test_an_author_with_and_without_a_key(self):
        for key in ("", KEY):
            with self.subTest(key=key):
                self.clean()
                self.settings(openalex_key=key)
                FakeOpenAlex.asked = []
                r = self.ask()
                self.assertEqual((r["thinker_name"], r["works_added"], r["citing_searched"], r["citing_edges_added"], r["problem"]), ("Ana Cordeiro", 4, 3, 3, ""))
                self.assertEqual([a.get("filter") for a in FakeOpenAlex.asked], [None, "author.id:A7", "cites:W104", "cites:W103", "cites:W102"])
                self.assertEqual({a["key"] for a in FakeOpenAlex.asked}, {f"Bearer {key}" if key else None})
                self.assertFalse([a for a in FakeOpenAlex.asked if KEY in a["path"] or "mailto" in a["path"] or "api_key" in a["path"]])
                self.assertEqual(self.count("works WHERE openalex_id LIKE 'W%'"), 7)
                self.assertEqual(self.count("citation_events WHERE explanation = 'OpenAlex'"), 3)

    def test_a_topic_with_and_without_a_key(self):
        for key in ("", KEY):
            with self.subTest(key=key):
                self.clean()
                self.settings(openalex_key=key)
                FakeOpenAlex.asked = []
                r = self.ask(query="teatro", entity_type="topic")
                self.assertEqual((r["thinker_name"], r["works_added"], r["citing_searched"], r["problem"]), ("teatro", 4, 0, ""))
                self.assertEqual([(a["search"], a["key"]) for a in FakeOpenAlex.asked], [("teatro", f"Bearer {key}" if key else None)])

    def test_who_cites_is_not_looked_for_when_not_asked(self):
        r = self.ask(harvest_citations=False)
        self.assertEqual((r["works_added"], r["citing_searched"], r["problem"], len(FakeOpenAlex.asked)), (4, 0, "", 2))

    def test_importing_again_changes_nothing(self):
        self.ask()
        before = self.count("works"), self.count("citation_events")
        r = self.ask()
        self.assertEqual((r["works_added"], r["citing_edges_added"], r["citing_searched"]), (0, 0, 3))
        self.assertEqual((self.count("works"), self.count("citation_events")), before)

    def test_the_page_only_gets_whether_there_is_a_key(self):
        self.assertEqual(self.settings(openalex_key=f" {KEY} ")["openalex_key"], "1")
        r = client().get("/api/settings")
        self.assertEqual(r.json()["openalex_key"], "1")
        self.assertNotIn(KEY, r.text + client().get("/api/bootstrap").text)
        self.assertNotIn("openalex_email", r.json())
        self.assertEqual(self.settings(language="pt")["openalex_key"], "1")  # what is not sent stays
        self.assertEqual(self.settings(openalex_key="")["openalex_key"], "")

    def test_the_key_is_in_no_log_and_no_error(self):
        self.settings(openalex_key=KEY)
        echo = json.dumps({"error": f"Invalid key {KEY}", "message": KEY})
        for status in (200, 401, 403, 429, 500, 404, DROP):
            with self.subTest(status=status), self.assertLogs(level=logging.DEBUG) as logs:
                self.refuse("works", status=status, body=None if status == 200 else echo)
                self.ask(200 if status == 200 else 400)
                self.assertNotIn(KEY, "\n".join(logs.output))

    def test_a_key_that_does_not_fit_in_a_header(self):
        for key in ("segredo com espaço", "segredo\nquebrado", "segredó"):
            with self.subTest(key=key):
                self.settings(openalex_key=key)
                said = self.ask(400)["detail"]
                self.assertIn("não aceitou a chave", said)
                self.assertNotIn("segred", said)
        self.assertEqual(FakeOpenAlex.asked, [])

    def test_the_address_when_there_is_no_other(self):
        for value in ({}, {"COTEJO_OPENALEX_URL": ""}):
            with mock.patch.dict(os.environ, value):
                if not value:
                    del os.environ["COTEJO_OPENALEX_URL"]
                self.assertEqual(ingestor.openalex_url(), "https://api.openalex.org")

    # ------------------------------------------------------------------ each refusal

    def refused(self, **how) -> tuple:
        self.refuse("authors", **how)
        before = self.count("works"), self.count("thinkers")
        said = self.in_both(lambda: self.ask(400)["detail"])
        self.assertEqual((self.count("works"), self.count("thinkers")), before)
        return said

    def test_the_key_is_refused(self):
        self.settings(openalex_key=KEY)
        for status in (401, 403):
            with self.subTest(status=status):
                self.assertEqual(self.refused(status=status), (
                    "O OpenAlex não aceitou a chave. Confira-a nas configurações, e se o e-mail da sua conta no OpenAlex já foi confirmado.",
                    "OpenAlex did not accept the key. Check it in the settings, and whether the e-mail of your OpenAlex account was confirmed.",
                ))

    def test_refused_without_a_key(self):
        self.assertEqual(self.refused(status=403), (
            "O OpenAlex recusou o pedido sem chave. Cadastre uma chave gratuita nas configurações.",
            "OpenAlex refused the request without a key. Add a free key in the settings.",
        ))

    def test_the_limit_of_the_day(self):
        daily = json.dumps({"reason": "daily_budget"})
        pt, en = self.refused(status=429, body=daily, X_RateLimit_Reset="7200", Retry_After="7200")
        self.assertRegex(pt, r"^O limite diário do OpenAlex sem chave acabou\. Ele volta (amanhã )?às \d\d:\d\d\. Com uma chave gratuita, cadastrada nas configurações, ele é dez vezes maior\.$")
        self.assertRegex(en, r"^The daily limit of OpenAlex without a key has run out\. It is back (tomorrow )?at \d\d:\d\d\. With a free key, added in the settings, it is ten times higher\.$")
        # Nothing says when, nor why: it is that of the day.
        self.assertIn("Tente de novo amanhã. Com uma chave", self.refused(status=429)[0])
        self.settings(openalex_key=KEY)
        self.assertEqual(self.refused(status=429, body=daily), (
            "O limite diário do OpenAlex acabou. Tente de novo amanhã.", "The daily limit of OpenAlex has run out. Try again tomorrow.",
        ))

    def test_when_the_limit_is_back(self):
        at = datetime(2027, 1, 1, 22, 30, 15)
        self.assertEqual(ingestor._back_at(3600, at), "Ele volta às 23:31.")
        self.assertEqual(ingestor._back_at(7200, at), "Ele volta amanhã às 00:31.")

    def test_too_many_requests_at_once_is_not_the_limit_of_the_day(self):
        busy = ("O OpenAlex está ocupado. Tente de novo daqui a pouco.", "OpenAlex is busy. Try again in a little while.")
        self.assertEqual(self.refused(status=429, body=json.dumps({"reason": "requests_per_second"}), X_RateLimit_Reset="40000", Retry_After="1"), busy)
        self.assertEqual(self.refused(status=429, X_RateLimit_Reset="40000", Retry_After="1"), busy)

    def test_the_service_or_the_internet_fails(self):
        self.assertEqual(self.refused(status=503), ("O OpenAlex está com problemas (erro 503). Tente de novo mais tarde.", "OpenAlex is having problems (error 503). Try again later."))
        self.assertEqual(self.refused(status=404), ("O OpenAlex respondeu com o erro 404. Tente de novo mais tarde.", "OpenAlex answered with error 404. Try again later."))
        self.assertEqual(self.refused(status=DROP), ("Não consegui falar com o OpenAlex. Confira a internet.", "I could not reach OpenAlex. Check the internet connection."))
        for body in ("<html>", "[]", '{"results": null}', '{"results": [{}]}'):
            with self.subTest(body=body):
                self.assertEqual(self.refused(status=200, body=body), ("Não entendi a resposta do OpenAlex. Tente de novo mais tarde.", "I did not understand the answer of OpenAlex. Try again later."))
        with mock.patch.object(ingestor, "OPENALEX_TIMEOUT", 0.2):
            self.assertEqual(self.refused(status=SLOW), ("O OpenAlex demorou demais para responder. Tente de novo daqui a pouco.", "OpenAlex took too long to answer. Try again in a little while."))

    def test_the_author_is_known_and_the_works_do_not_come(self):
        before = self.count("thinkers")
        self.refuse("works", status=500)
        self.assertIn("erro 500", self.ask(400)["detail"])
        self.assertEqual(self.count("thinkers"), before)

    def test_nobody_has_that_name(self):
        FakeOpenAlex.found = False
        self.assertEqual(self.in_both(lambda: self.ask(400, query="Zulmira")["detail"]), ("Nenhum autor encontrado no OpenAlex para “Zulmira”.", "No author found in OpenAlex for “Zulmira”."))

    # ------------------------------------------------------------------ the works came, and not all of those that cite them

    def partly(self, *what, **how) -> tuple:
        def once():
            self.clean()
            FakeOpenAlex.asked = []
            self.refuse(*what, **how)
            r = self.ask()
            self.assertEqual((r["works_added"], self.count("works WHERE openalex_id IN ('W101', 'W102', 'W103', 'W104')")), (4, 4))
            return r
        return self.in_both(once)

    def test_nobody_that_cites_them_came(self):
        pt, en = self.partly("cites:W104", "cites:W103", "cites:W102", status=500)
        self.assertEqual((pt["citing_searched"], pt["citing_edges_added"]), (0, 0))
        self.assertEqual(pt["problem"], "As obras foram importadas, mas não consegui saber quem as cita. O OpenAlex está com problemas (erro 500). Tente de novo mais tarde.")
        self.assertEqual(en["problem"], "The works were imported, but I could not find out who cites them. OpenAlex is having problems (error 500). Try again later.")

    def test_one_of_the_searches_fails_and_the_others_go_on(self):
        pt, en = self.partly("cites:W103", status=500)
        self.assertEqual((pt["citing_searched"], pt["citing_edges_added"], len(FakeOpenAlex.asked)), (2, 2, 5))
        self.assertEqual(pt["problem"], "As obras foram importadas, mas só consegui saber quem cita 2 das 3 mais citadas. O OpenAlex está com problemas (erro 500). Tente de novo mais tarde.")
        self.assertEqual(en["problem"], "The works were imported, but I could only find out who cites 2 of the 3 most cited. OpenAlex is having problems (error 500). Try again later.")

    def test_what_would_fail_again_is_not_asked_again(self):
        self.settings(openalex_key=KEY)
        for how, portuguese, english in (
            ({"status": 429}, "O limite diário do OpenAlex acabou. Tente de novo amanhã.", "The daily limit of OpenAlex has run out. Try again tomorrow."),
            ({"status": 401}, "O OpenAlex não aceitou a chave. Confira-a", "OpenAlex did not accept the key. Check it"),
            ({"status": DROP}, "Não consegui falar com o OpenAlex. Confira a internet.", "I could not reach OpenAlex. Check the internet connection."),
        ):
            with self.subTest(**how):
                pt, en = self.partly("cites:W103", **how)
                self.assertEqual((pt["citing_searched"], pt["citing_edges_added"], len(FakeOpenAlex.asked)), (1, 1, 4))
                self.assertIn(f"só consegui saber quem cita 1 das 3 mais citadas. {portuguese}", pt["problem"])
                self.assertIn(f"I could only find out who cites 1 of the 3 most cited. {english}", en["problem"])


if __name__ == "__main__":
    unittest.main()
