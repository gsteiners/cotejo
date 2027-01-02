"""The through lines of the dissertation: their passages are found again when Word changed the text, what nothing takes up is pointed out, and a model only
gets what the user agreed to send, and never changes what they said."""

import json
import os
import tempfile
import threading
from http.server import HTTPServer
from pathlib import Path
from unittest import mock

from app import db
from app.services import line_roles, paid_models, through_lines
from tests import files
from tests.corpus import STAGE
from tests.test_ai import FakeModel
from tests.test_api import client
from tests.test_codes import CodeCase
from tests.test_dissertation import FILL, REFERENCES, WholeCase
from tests.test_paid_models import FakeService

OPENING = (
    "Quem pagava o ponto, escondido na sua caixa, e com que dinheiro? O contrato de 1871 não diz, e a pergunta fica aberta por enquanto, "
    "à espera dos livros de contas que a companhia guardou no porão do teatro."
)
TOURS = (
    "As viagens pelo interior duravam de março a agosto, quando o calor esvaziava as salas da capital. Os cenários iam de trem, em três vagões alugados, "
    "e quase sempre faltava um telão na estreia."
)
BOOKS = (
    "Os livros de contas mostram que o contrato do ponto era renovado a cada temporada, com o mesmo valor de um ator de segunda linha, e que ele recebia "
    "no sábado, depois da última sessão, junto com os músicos da orquestra."
)
ANSWER = (
    "Volto à pergunta da abertura: era a bilheteria que pagava o ponto, e o contrato só punha no papel o que todos já sabiam nos corredores do teatro, "
    "mesmo quando o empresário dizia o contrário aos jornais."
)
TICKETS = "O preço do bilhete dobrou em dez anos, e as torrinhas se enchiam nas matinês de domingo, com entrada pela metade e muita gente de pé."


class LineCase(WholeCase):
    def setUp(self):
        super().setUp()
        self.save()
        self.use()

    def forget(self):
        super().forget()
        with db.db_session() as conn:
            for table in ("through_lines", "revision_goals", "dissertation_snapshots"):
                conn.execute(f"DELETE FROM {table}")

    def save(self, one=(OPENING, TOURS), two=(TICKETS, BOOKS), three=(ANSWER,)):
        for n, (name, text) in enumerate((("As companhias", one), ("O dinheiro", two), ("O público", three)), 1):
            self.write(f"{n}.docx", ("Heading1", name), FILL, ("Heading1", f"{n}.1 Uma seção"), *text)

    def term(self, name="contrato"):
        r = client().post("/api/vocabulary", json={"kind": "term", "name": name, "variants": [name]})
        self.assertEqual(r.status_code, 200, r.text)
        with db.db_session() as conn:
            return str(conn.execute("SELECT id FROM vocabulary WHERE name = ?", (name,)).fetchone()[0])

    def add(self, name="O contrato do ponto", status=200, **said):
        found = self.call("/through-lines", "POST", {"name": name, **said}, status)
        return found[-1] if status == 200 else found

    def at(self, text, chapter="1.docx"):
        return {"chapter": chapter, "text": " ".join(text.split()[:12])}

    def mark(self, line, text, role, chapter="1.docx", status=200, **said):
        found = self.call(f"/through-lines/{line['id']}/marks", "POST", {"place": self.at(text, chapter), "role": role, **said}, status)
        return self.only(found, line) if status == 200 else found

    def only(self, found, line):
        return next(x for x in found if x["id"] == line["id"])

    def seen(self, line=None):
        found = self.call("/through-lines/follow", "POST")
        return self.only(found, line) if line else found[0]

    def hows(self, line=None):
        return [(m["role"], m["place"]["how"], m["chapter"]) for m in self.seen(line)["marks"]]

    def rows(self):
        with db.db_session() as conn:
            return [tuple(r) for t in ("through_lines", "through_line_marks") for r in conn.execute(f"SELECT * FROM {t} ORDER BY id")]

    def three(self):
        line = self.add()
        self.mark(line, OPENING, "planted")
        self.mark(line, BOOKS, "developed", "2.docx")
        return self.mark(line, ANSWER, "closed", "3.docx")


class TestLines(LineCase):
    def test_from_the_first_to_the_last(self):
        line = self.add(note=" De onde vinha o dinheiro? ")
        self.assertEqual((line["name"], line["note"], line["anchor"], line["marks"], line["loose"]), ("O contrato do ponto", "De onde vinha o dinheiro?", None, [], None))
        self.mark(line, ANSWER, "closed", "3.docx")
        line = self.mark(line, OPENING, "planted", note="A pergunta")
        self.assertEqual([(m["role"], m["chapter_name"], m["place"]["section"]) for m in line["marks"]], [("planted", "As companhias", "1.1 Uma seção"), ("closed", "O público", "3.1 Uma seção")])
        first = line["marks"][0]
        self.assertEqual((first["note"], first["source"], first["reviewed"], first["ai_reason"], first["place"]["how"]), ("A pergunta", "user", True, "", "here"))
        self.assertTrue(0 < first["share"] < 1)
        line = self.only(self.call(f"/through-lines/marks/{first['id']}", "PATCH", {"role": "developed"}), line)
        self.assertEqual([(m["role"], m["note"]) for m in line["marks"]], [("developed", "A pergunta"), ("closed", "")])
        line = self.only(self.call(f"/through-lines/marks/{first['id']}", "DELETE"), line)
        self.assertEqual(len(line["marks"]), 1)
        line = self.only(self.call(f"/through-lines/{line['id']}", "PATCH", {"name": "O ponto  e o caixa"}), line)
        self.assertEqual((line["name"], line["note"]), ("O ponto e o caixa", "De onde vinha o dinheiro?"))
        self.assertEqual(self.call(f"/through-lines/{line['id']}", "DELETE"), [])
        self.assertEqual(self.rows(), [])  # the marks go with it

    def test_what_is_refused_stores_nothing(self):
        line = self.add()
        before = self.rows()
        self.add("  ", status=422)
        self.mark(line, OPENING, "forgotten", status=422)
        self.assertIn("mudou no Word", self.mark(line, "Isto não está escrito aqui", "planted", status=404)["detail"])
        self.assertIn("vocabulário", self.add(anchor={"kind": "term", "key": "999"}, status=404)["detail"])
        self.assertIn("código", self.add(anchor={"kind": "code", "key": "nada"}, status=404)["detail"])
        self.assertIn("nome", self.add(anchor={"kind": "person", "key": "ninguem"}, status=404)["detail"])
        self.assertIn("Hipótese", self.add(anchor={"kind": "hypothesis", "key": "x"}, status=404)["detail"])
        for method, url in (("PATCH", "/through-lines/77"), ("PATCH", "/through-lines/marks/77"), ("GET", "/through-lines/77/passages")):
            self.call(url, method, {} if method == "PATCH" else None, 404)
        self.assertEqual(self.rows(), before)
        self.forget()
        self.assertIn("Escolha antes a pasta", self.add(status=400)["detail"])

    def test_a_paragraph_has_one_role_in_a_line(self):
        line = self.three()
        before = self.rows()
        self.assertIn("já está neste fio", self.mark(line, OPENING, "resumed", status=400)["detail"])
        last = line["marks"][-1]["id"]
        self.assertIn("já está neste fio", self.call(f"/through-lines/marks/{last}", "PATCH", {"place": self.at(OPENING)}, 400)["detail"])
        self.assertEqual(self.rows(), before)
        self.mark(self.add("Outro"), OPENING, "resumed")  # in another line it may have another

    def test_looking_changes_nothing(self):
        line = self.three()
        before = self.rows()
        self.assertEqual([self.seen(line), self.seen(line)], [line, line])
        self.assertEqual(self.rows(), before)

    def test_the_chapters_are_never_touched(self):
        before = {f.name: f.read_bytes() for f in self.folder.iterdir()}
        self.three()
        self.seen()
        self.assertEqual({f.name: f.read_bytes() for f in self.folder.iterdir()}, before)


class TestText(LineCase):
    """A line with three chapters goes through what the goals go through."""

    def test_another_order_another_chapter_and_another_file(self):
        self.three()
        self.save(one=(TOURS,), two=(BOOKS, TICKETS, OPENING))
        (self.folder / "3.docx").rename(self.folder / "4 - O público.docx")
        self.assertEqual(self.hows(), [("developed", "here", "2.docx"), ("planted", "here", "2.docx"), ("closed", "here", "4 - O público.docx")])

    def test_a_sentence_written_again_asks(self):
        line = self.three()
        self.save(one=(TOURS, f"Ninguém sabia dizer quem sustentava aquele homem. {OPENING.split('? ', 1)[1]}"))
        self.assertEqual(self.hows()[0], ("planted", "like", "1.docx"))
        rows = self.rows()
        mark = self.seen()["marks"][0]
        self.assertEqual(self.rows(), rows)
        self.assertTrue(mark["place"]["before"].startswith("Quem pagava") and mark["place"]["excerpt"].startswith("Ninguém sabia"))
        place = {"chapter": "1.docx", "at": mark["place"]["at"], "text": mark["place"]["excerpt"]}
        self.call(f"/through-lines/marks/{mark['id']}", "PATCH", {"place": place})
        self.assertEqual(self.hows()[0], ("planted", "here", "1.docx"))
        self.assertEqual(self.seen(line)["marks"][0]["role"], "planted")

    def test_what_is_gone_stays_and_gets_another_place(self):
        line = self.three()
        self.save(two=(TICKETS,))
        lost = self.seen()["marks"][1]
        self.assertEqual((lost["role"], lost["place"]["how"], lost["chapter"], lost["share"]), ("developed", "lost", "2.docx", None))
        self.assertTrue(lost["place"]["excerpt"].startswith("Os livros de contas"))
        self.call(f"/through-lines/marks/{lost['id']}", "PATCH", {"place": self.at(TICKETS, "2.docx")})
        self.assertEqual(self.hows(line)[1], ("developed", "here", "2.docx"))
        (self.folder / "2.docx").unlink()
        self.assertEqual(self.hows()[-1], ("developed", "lost", ""))
        self.assertEqual(self.seen()["marks"][-1]["chapter_name"], "O dinheiro")

    def test_a_file_that_cannot_be_read_or_was_taken_out(self):
        self.three()
        before, good = self.rows(), (self.folder / "2.docx").read_bytes()
        (self.folder / "2.docx").write_bytes(b"nada")
        self.assertIn(("developed", "unread", ""), self.hows())
        self.assertEqual(self.rows(), before)
        (self.folder / "2.docx").write_bytes(good)
        self.call(method="PUT", body={"off": ["2.docx"]})
        self.assertIn(("developed", "off", ""), self.hows())
        self.call(method="PUT", body={"off": []})
        self.assertEqual([how for _, how, _ in self.hows()], ["here"] * 3)

    def test_they_go_with_a_folder_that_moved(self):
        self.three()
        old, new = self.folder, self.folder.with_name(self.folder.name + "-nova")
        old.rename(new)
        self.addCleanup(new.rename, old)
        left = self.call(method="PUT", body={"folder": str(new)})["left"]
        self.assertEqual(left, {"folder": str(old), "count": 0, "goals": 0, "lines": 1})
        self.assertEqual(self.call("/through-lines/follow", "POST"), [])
        self.assertIsNone(self.call("/snapshots/bring", "POST", {"folder": str(old), "on": True})["left"])
        self.assertEqual(self.hows(), [("planted", "here", "1.docx"), ("developed", "here", "2.docx"), ("closed", "here", "3.docx")])


class TestLoose(LineCase):
    def loose(self, line=None):
        line = self.seen(line)
        return line["loose"] and [m["role"] for m in line["marks"] if m["id"] in line["loose"]["marks"]]

    def test_planted_and_never_taken_up(self):
        line = self.add()
        self.assertIsNone(self.loose())
        self.mark(line, OPENING, "planted")
        self.assertEqual(self.loose(), ["planted"])
        developed = self.mark(line, BOOKS, "developed", "2.docx")
        self.assertEqual(self.loose(), ["planted", "developed"])
        last = self.mark(line, ANSWER, "resumed", "3.docx")["marks"][-1]
        self.assertIsNone(self.loose())
        self.call(f"/through-lines/marks/{last['id']}", "PATCH", {"role": "closed"})
        self.assertIsNone(self.loose())
        self.call(f"/through-lines/marks/{last['id']}", "PATCH", {"role": "developed"})
        self.assertEqual(len(self.loose()), 3)
        self.call(f"/through-lines/marks/{last['id']}", "DELETE")
        self.assertEqual(self.loose(), ["planted", "developed"])
        self.assertEqual(len(developed["marks"]), 2)

    def test_what_comes_before_takes_nothing_up(self):
        line = self.add()
        self.mark(line, OPENING, "closed")
        self.mark(line, BOOKS, "planted", "2.docx")
        self.assertEqual(self.loose(), ["planted"])

    def test_in_the_same_chapter_only_closing_counts_and_only_after(self):
        self.save(two=(BOOKS, TICKETS))
        line = self.add()
        self.mark(line, BOOKS, "planted", "2.docx")
        second = self.mark(line, TICKETS, "resumed", "2.docx")["marks"][-1]
        self.assertEqual(self.loose(), ["planted"])
        self.call(f"/through-lines/marks/{second['id']}", "PATCH", {"role": "closed"})
        self.assertIsNone(self.loose())
        self.save(two=(TICKETS, BOOKS))
        self.assertEqual(self.loose(), ["planted"])

    def test_when_what_closes_it_is_not_found(self):
        line = self.three()
        self.assertIsNone(self.loose())
        self.save(three=(TICKETS,))
        self.assertEqual(self.loose(), ["planted", "developed"])
        self.assertEqual((self.seen(line)["loose"]["missing"], self.seen(line)["loose"]["suggested"]), (True, False))
        self.save()
        self.assertIsNone(self.loose())


class TestWhere(LineCase):
    """Where what a line is about is in the chapters."""

    def found(self, line):
        return [(i["chapter"], i["excerpt"][:12], i["by"], i["hit"]) for i in self.call(f"/through-lines/{line['id']}/passages")["items"]]

    def test_a_term_also_by_its_notes(self):
        self.write("1.docx", ("Heading1", "As companhias"), FILL, ("Heading1", "1.1 O contrato"), OPENING, "Os contrarregras eram muitos.^1^ Ninguém os contava, nem a folha de pagamento.", notes=["O contrato deles era verbal."])
        key = self.term()
        line = self.add(anchor={"kind": "term", "key": key})
        self.assertEqual(line["anchor"], {"kind": "term", "key": key, "name": "contrato", "gone": False})
        self.assertEqual(self.found(line), [
            ("1.docx", "Quem pagava ", "said", "contrato"), ("1.docx", "Os contrarre", "said", "contrato"), ("2.docx", "Os livros de", "said", "contrato"), ("3.docx", "Volto à perg", "said", "contrato"),
        ])
        self.mark(line, BOOKS, "developed", "2.docx")
        marks = [i["mark"] for i in self.call(f"/through-lines/{line['id']}/passages")["items"]]
        self.assertEqual([bool(m) for m in marks], [False, False, True, False])
        client().delete(f"/api/vocabulary/{key}")
        self.assertEqual(self.seen()["anchor"], {"kind": "term", "key": key, "name": "contrato", "gone": True})
        self.assertEqual((self.found(line), len(self.seen()["marks"])), ([], 1))

    def test_a_person_who_gets_the_whole_name(self):
        pays = "O conselheiro {} pagava em dia, e por isso ninguém faltava aos ensaios da manhã."
        self.save(one=(OPENING, pays.format("José Mota")))
        key = next(p["key"] for p in self.call("/people")["people"] if p["name"] == "José Mota")
        line = self.add(anchor={"kind": "person", "key": key})
        self.assertEqual((line["anchor"]["name"], [f[3] for f in self.found(line)]), ("José Mota", ["José Mota"]))
        self.save(one=(OPENING, pays.format("José Almeida da Mota")))
        self.assertEqual([f[3] for f in self.found(line)], ["José Almeida da Mota"])
        self.assertFalse(self.seen()["anchor"]["gone"])

    def test_a_hypothesis_by_its_passages_and_its_words(self):
        self.write("2.docx", ("Heading1", "O dinheiro"), FILL, "Pagava-se tarde, como se vê em outros lugares (HALE, 1990, p. 9).", BOOKS, *REFERENCES)
        h = client().post("/api/hypotheses", json={"title": "O ponto recebia pelo contrato"}).json()["id"]
        line = self.add(anchor={"kind": "hypothesis", "key": str(h)})
        self.assertNotIn("Pagava-se ta", [f[1] for f in self.found(line)])
        with db.db_session() as conn:
            conn.execute("UPDATE hypotheses SET supporting_evidence_json = ? WHERE id = ?", (json.dumps([{"work_id": STAGE, "printed_page": "9", "quote": ""}]), h))
        found = self.found(line)
        self.assertEqual([f[1:3] for f in found], [("Quem pagava ", "said"), ("Pagava-se ta", "used"), ("Os livros de", "said"), ("Volto à perg", "said")])
        client().patch(f"/api/hypotheses/{h}", json={"title": "O ponto recebia em dia"})
        self.assertEqual(self.seen()["anchor"]["name"], "O ponto recebia em dia")
        client().delete(f"/api/hypotheses/{h}")
        self.assertEqual(self.seen()["anchor"], {"kind": "hypothesis", "key": str(h), "name": "O ponto recebia em dia", "gone": True})
        self.assertEqual(self.found(line), [])
        self.assertIsNone(self.call(f"/through-lines/{line['id']}", "PATCH", {"anchor": None})[0]["anchor"])


class TestCode(CodeCase):
    """A line goes with its code, whatever is done to it, and back."""

    def setUp(self):
        super().setUp()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(self.forget)
        (Path(temp.name) / "1.docx").write_bytes(files.chapter([("Heading1", "As companhias"), FILL, ("", "Os jovens do coro aprendiam com os mais velhos, de ouvido.")]))
        self.call("PUT", "/api/dissertation", {"folder": temp.name})

    def forget(self):
        super().forget()
        with db.db_session() as conn:
            conn.execute("DELETE FROM through_lines")
            conn.execute("DELETE FROM app_settings WHERE key = 'dissertation'")

    def codes(self):
        return [(x["anchor"]["name"], x["anchor"]["gone"]) for x in self.call("POST", "/api/dissertation/through-lines/follow")]

    def test_renamed_deleted_and_undone(self):
        line = self.call("POST", "/api/dissertation/through-lines", {"name": "Os jovens", "anchor": {"kind": "code", "key": "formação/jovens"}})[0]
        items = self.call("GET", f"/api/dissertation/through-lines/{line['id']}/passages")["items"]
        self.assertEqual([(i["hit"], i["by"]) for i in items], [("jovens", "said")])
        r = self.call("POST", "/api/codes/rename", {"key": "formação", "to": "Ofício"})
        self.assertEqual(self.codes(), [("Ofício/jovens", False)])
        self.call("POST", f"/api/codes/undo/{r['undoable']['id']}")
        self.assertEqual(self.codes(), [("formação/jovens", False)])
        r = self.call("GET", "/api/codes")
        self.call("POST", f"/api/codes/redo/{r['redoable']['id']}")
        self.assertEqual(self.codes(), [("Ofício/jovens", False)])
        self.call("POST", "/api/codes/delete", {"keys": ["ofício"]})
        self.assertEqual(self.codes(), [("Ofício/jovens", True)])


class LocalModel(FakeModel):
    """An Ollama that says what the test wants."""

    asked: list = []
    says = ""
    meanwhile = None  # what the user does while it thinks

    def do_POST(self):
        LocalModel.asked.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        if LocalModel.meanwhile:
            LocalModel.meanwhile()
        self.answer({"message": {"content": LocalModel.says}})


class TestSuggestions(LineCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.servers = [HTTPServer(("127.0.0.1", 0), handler) for handler in (LocalModel, FakeService)]
        for server in cls.servers:
            threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.local, cls.paid = (f"http://127.0.0.1:{s.server_port}" for s in cls.servers)

    @classmethod
    def tearDownClass(cls):
        for server in cls.servers:
            server.shutdown()
            server.server_close()

    def setUp(self):
        LocalModel.asked, LocalModel.says, LocalModel.meanwhile = [], "", None
        FakeService.asked, FakeService.refuses, FakeService.text, FakeService.ends = [], [], "", ""
        paid_models._plain.clear()
        for patch in (mock.patch.dict(os.environ, {"COTEJO_AI_URL": self.paid}), mock.patch.object(paid_models, "WAITS", (0, 0))):
            patch.start()
            self.addCleanup(patch.stop)
        super().setUp()
        self.addCleanup(self.settings, llm_provider="none", llm_model="", claude_key="", gemini_key="", openai_key="")
        self.line = self.add(anchor={"kind": "term", "key": self.term()}, note="Quem pagava")

    def settings(self, **changes):
        r = client().post("/api/settings", json=changes)
        self.assertEqual(r.status_code, 200, r.text)

    def use_local(self):
        self.settings(llm_provider="ollama", llm_model="teste", ollama_base_url=self.local)

    def use_paid(self, provider="claude"):
        self.settings(llm_provider=provider, llm_model="modelo", **{f"{provider}_key": "chave-inventada"})

    def look(self):
        return self.call(f"/through-lines/{self.line['id']}/passages")

    def suggest(self, status=200, items=None, model=None):
        seen = self.look()
        places = [{"chapter": i["chapter"], "at": i["at"], "text": i["excerpt"]} for i in (seen["items"] if items is None else items)]
        return self.call(f"/through-lines/{self.line['id']}/suggest", "POST", {"model": model or (seen["ai"] or {"model": "nenhum"})["model"], "places": places}, status)

    def answers(self, *roles):
        """Of each passage in the order of reading; nothing for one that it leaves out."""
        said = json.dumps({"passages": [{"number": n, "role": role, "reason": f"Porque {role}."} for n, role in enumerate(roles, 1) if role]})
        LocalModel.says = FakeService.text = said

    def roles(self):
        return [(m["role"], m["source"], m["reviewed"], m["ai_reason"]) for m in self.seen()["marks"]]

    def asked(self):
        return LocalModel.asked + FakeService.asked

    def test_off_nothing_is_asked_and_the_rest_works(self):
        self.assertEqual((self.look()["ai"], len(self.look()["items"])), (None, 3))
        self.assertIn("desligada", self.suggest(400)["detail"])
        self.mark(self.line, OPENING, "planted")
        self.assertEqual(self.roles(), [("planted", "user", True, "")])
        self.assertEqual(self.asked(), [])

    def test_looking_asks_nothing(self):
        for turn_on in (self.use_local, self.use_paid):
            turn_on()
            self.look()
            self.seen()
        self.assertEqual(self.asked(), [])

    def test_a_model_of_this_computer(self):
        self.use_local()
        self.assertEqual(self.look()["ai"], {"model": "ollama:teste", "name": "teste", "service": ""})
        self.answers("planted", "developed", "closed")
        r = self.suggest()
        self.assertEqual((r["suggested"], r["left_out"], len(r["lines"][0]["marks"])), (3, 0, 3))
        self.assertEqual(self.roles(), [("planted", "ai", False, "Porque planted."), ("developed", "ai", False, "Porque developed."), ("closed", "ai", False, "Porque closed.")])
        (path, body), = LocalModel.asked
        self.assertEqual((path, body["model"], body["format"], FakeService.asked), ("/api/chat", "teste", line_roles.SCHEMA, []))
        self.only_these(body["messages"][-1]["content"])

    def only_these(self, sent):
        """What went is the line, and its three passages with their chapters and sections, and nothing else of the files."""
        self.assertEqual(sent, "\n".join([
            "Thread: O contrato do ponto", "Note of the author: Quem pagava", "",
            "[1] As companhias › 1.1 Uma seção", OPENING, "", "[2] O dinheiro › 2.1 Uma seção", BOOKS, "", "[3] O público › 3.1 Uma seção", ANSWER,
        ]))

    def test_the_paid_ones(self):
        for provider, name in (("claude", "Claude"), ("gemini", "Gemini"), ("openai", "ChatGPT")):
            with self.subTest(provider):
                FakeService.asked = []
                self.use_paid(provider)
                self.assertEqual(self.look()["ai"], {"model": f"{provider}:modelo", "name": "modelo", "service": name})
                self.answers("planted", None, "closed")
                r = self.suggest()
                self.assertEqual((r["suggested"], r["left_out"]), (2, 1))
                (_, _, body), = FakeService.asked
                content = {"claude": lambda: body["messages"][-1]["content"][-1]["text"], "gemini": lambda: body["contents"][-1]["parts"][-1]["text"], "openai": lambda: body["input"][-1]["content"]}[provider]()
                self.only_these(content)
                self.assertNotIn("matinês", json.dumps(body, ensure_ascii=False))
                self.assertNotIn("chave-inventada", json.dumps(body))
                self.call(f"/through-lines/{self.line['id']}/suggestions", "DELETE")
                self.assertEqual(self.roles(), [])
        self.assertEqual(LocalModel.asked, [])

    def test_only_what_the_user_chose_goes(self):
        self.use_paid()
        self.answers("planted", "developed")
        self.suggest(items=self.look()["items"][:2])
        (_, _, body), = FakeService.asked
        self.assertNotIn("Volto à pergunta", json.dumps(body, ensure_ascii=False))
        every = self.call("/goals/paragraphs?q=matines")["items"]
        self.assertIn("não é mais deste fio", self.suggest(404, items=every)["detail"])
        self.assertEqual(len(FakeService.asked), 1)

    def test_a_model_that_was_changed_meanwhile_gets_nothing(self):
        self.use_paid()
        self.assertIn("Nada foi enviado", self.suggest(400, model="ollama:teste")["detail"])
        self.assertEqual(self.asked(), [])

    def test_what_the_user_said_is_never_changed(self):
        self.use_local()
        self.mark(self.line, OPENING, "planted", note="minha")
        self.answers("closed", "developed", "closed")
        r = self.suggest()
        self.assertEqual((r["suggested"], r["left_out"]), (2, 0))
        self.assertIn("(role already given by the author: planted)", LocalModel.asked[0][1]["messages"][-1]["content"])
        self.assertEqual([x[:3] for x in self.roles()], [("planted", "user", True), ("developed", "ai", False), ("closed", "ai", False)])
        first, second, third = self.seen()["marks"]
        self.assertEqual(first["note"], "minha")

        self.call(f"/through-lines/marks/{second['id']}", "PATCH", {"role": "developed"})  # confirmed
        self.call(f"/through-lines/marks/{third['id']}", "PATCH", {"role": "resumed"})  # corrected
        self.assertEqual(self.roles()[1:], [("developed", "ai", True, "Porque developed."), ("resumed", "ai", True, "")])
        before = self.rows()
        self.assertIn("todos estes trechos", self.suggest(400)["detail"])
        self.assertEqual((self.rows(), len(LocalModel.asked)), (before, 1))

    def test_nor_what_they_say_while_it_thinks(self):
        self.use_local()
        self.answers("closed", "closed", "closed")

        def meanwhile():
            with db.db_session() as conn:
                through_lines.mark(conn, self.line["id"], {"place": {"chapter": "2.docx", "at": -1, "text": " ".join(BOOKS.split()[:9]), "section": ""}, "role": "developed"})

        LocalModel.meanwhile = meanwhile
        self.assertEqual(self.suggest()["suggested"], 2)
        self.assertEqual([x[:3] for x in self.roles()], [("closed", "ai", False), ("developed", "user", True), ("closed", "ai", False)])

    def test_asked_again_it_changes_only_its_own(self):
        self.use_local()
        self.answers("planted", "developed", "closed")
        self.suggest()
        ids = [m["id"] for m in self.seen()["marks"]]
        self.answers("planted", "resumed", "closed")
        self.suggest()
        self.assertEqual(([m["id"] for m in self.seen()["marks"]], [x[0] for x in self.roles()]), (ids, ["planted", "resumed", "closed"]))
        self.call(f"/through-lines/marks/{ids[1]}", "DELETE")  # discarded
        self.assertEqual(len(self.roles()), 2)
        self.mark(self.line, ANSWER, "closed", "3.docx")  # the user marks it, and the suggestion that was there goes
        self.assertEqual([x[:3] for x in self.roles()], [("planted", "ai", False), ("closed", "user", True)])

    def test_a_suggestion_neither_opens_nor_closes_a_line(self):
        self.use_local()
        self.mark(self.line, OPENING, "planted")
        self.answers(None, "developed", "closed")
        self.suggest()
        loose = self.seen()["loose"]
        self.assertEqual((len(loose["marks"]), loose["suggested"], loose["missing"]), (1, True, False))
        self.call(f"/through-lines/marks/{self.seen()['marks'][-1]['id']}", "PATCH", {"role": "closed"})
        self.assertIsNone(self.seen()["loose"])

    def test_when_it_fails_nothing_is_stored(self):
        self.use_local()
        for says in ("não sei", "[]", '{"passages": 3}'):
            LocalModel.says = says
            self.assertEqual(self.suggest(400)["detail"], "Não entendi a resposta do Ollama.")
        self.use_paid()
        FakeService.refuses = [(401, {"error": {"message": "x"}}, {})]
        self.assertIn("não aceitou a chave", self.suggest(400)["detail"])
        self.assertEqual(self.roles(), [])

    def test_too_many_at_once(self):
        self.use_local()
        with mock.patch.object(line_roles, "MOST", 2):
            self.assertIn("escolha até 2", self.suggest(400)["detail"])
        self.assertEqual(self.asked(), [])


class TestAnswer(LineCase):
    def test_what_is_of_no_passage_nor_role_is_left_out(self):
        said = line_roles.understood(json.dumps({"passages": [
            {"number": 2, "role": "closed", "reason": " Fecha\n o caso. "}, {"number": 2, "role": "planted", "reason": ""}, {"number": 9, "role": "planted", "reason": ""},
            {"number": 1, "role": "opened", "reason": ""}, {"number": "1", "role": "planted"}, "x", {"number": True, "role": "planted"},
        ]}), 3)
        self.assertEqual(said, [(2, "closed", "Fecha o caso.")])
        long = line_roles.understood(json.dumps({"passages": [{"number": 1, "role": "planted", "reason": "a" * 900}]}), 1)
        self.assertEqual(len(long[0].reason), line_roles.LONGEST_REASON)

    def test_a_long_paragraph_is_cut_around_the_place(self):
        text = "começo " * 300 + "o contrato " + "fim " * 300
        at = text.index("contrato")
        cut = through_lines._cut(text, at, at + 8, 200)
        self.assertTrue(len(cut) <= 202 and "contrato" in cut and cut.startswith("…começo") and cut.endswith("fim…"), cut)
        self.assertTrue(through_lines._cut(text, 0, 0, 200).startswith("começo"))
        self.assertTrue(through_lines._cut(text, len(text), len(text), 200).endswith("fim "))
        self.assertEqual(line_roles.fits(30, True) * 30 <= line_roles.ROOM, True)
