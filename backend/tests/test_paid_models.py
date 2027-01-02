"""Claude, Gemini and ChatGPT: what each is asked, what is understood of its answers, and that nothing goes to one that was not chosen."""

import json
import os
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

from app import db
from app.services import ai_queue, ai_reader, llm_provider, paid_models
from app.services.llm_provider import AIDeclined, AIError, AIUnavailable, Model
from tests import files
from tests.test_ai import source
from tests.test_api import client, sse
from tests.test_citations import footnoted
from tests.test_reader import ReaderCase

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20
SOURCES = json.dumps({"sources": []})


class FakeService(BaseHTTPRequestHandler):
    """The three in one, told apart by their paths."""

    asked: list = []  # (path, headers, body)
    text = "Hale mostra [1]."
    refuses: list = []  # (status, body, headers), one for each of the next answers
    ends = ""  # how it says that it stopped, when not in the usual way

    def answer(self, content, status=200, headers=(), kind="application/json"):
        body = content if isinstance(content, bytes) else json.dumps(content).encode()
        self.send_response(status)
        for name, value in (("Content-Type", kind), ("Content-Length", str(len(body))), *dict(headers).items()):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        FakeService.asked.append((self.path, dict(self.headers), None))
        if FakeService.refuses:
            status, body, headers = FakeService.refuses.pop(0)
            return self.answer(body, status, headers)
        if self.path.startswith("/v1beta"):
            both = ["generateContent", "countTokens"]
            return self.answer({"models": [
                {"name": "models/gemini-helium", "displayName": "Gemini Helium", "supportedGenerationMethods": both},
                {"name": "models/gemini-3.8-flash-tts", "supportedGenerationMethods": both}, {"name": "models/gemini-embedding-2", "supportedGenerationMethods": ["embedContent"]},
            ]})
        if "x-api-key" in {k.lower() for k in self.headers}:
            return self.answer({"data": [
                {"id": "claude-novo", "display_name": "Claude Novo", "capabilities": {"image_input": {"supported": True}}},
                {"id": "claude-cego", "display_name": "Claude Cego", "capabilities": {"image_input": {"supported": False}}}, {"id": "claude-outro", "capabilities": None},
            ]})
        names = ("gpt-6.3-astra", "gpt-6-luna", "gpt-image-2.6-flare", "gpt-4", "gpt-4o", "gpt-4o-2024-08-06", "gpt-realtime-2.1", "o3", "whisper-1", "text-embedding-3-small")
        self.answer({"data": [{"id": n} for n in names]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeService.asked.append((self.path, dict(self.headers), body))
        if FakeService.refuses:
            status, said, headers = FakeService.refuses.pop(0)
            return self.answer(said, status, headers)
        text, ends = FakeService.text, FakeService.ends
        half = len(text) // 2
        if self.path.startswith("/v1beta"):
            def piece(t, **more):
                return {"candidates": [{"content": {"role": "model", "parts": [{"text": "penso", "thought": True}, {"text": t}]}, **more}]}
            whole, events = piece(text, finishReason=ends or "STOP"), [piece(text[:half]), piece(text[half:], finishReason=ends or "STOP")]
        elif self.path == "/v1/messages":
            whole = {"content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": text}], "stop_reason": ends or "end_turn"}
            events = [
                {"type": "message_start", "message": {}}, *({"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": t}} for t in (text[:half], text[half:])),
                {"type": "message_delta", "delta": {"stop_reason": ends or "end_turn"}}, {"type": "message_stop"},
            ]
        else:
            end = {"status": "incomplete", "incomplete_details": {"reason": ends}} if ends else {"status": "completed", "incomplete_details": None}
            whole = {**end, "output": [{"type": "reasoning"}, {"type": "message", "content": [{"type": "output_text", "text": text}]}]}
            events = [
                {"type": "response.created", "response": {}}, *({"type": "response.output_text.delta", "delta": t} for t in (text[:half], text[half:])),
                {"type": "response.incomplete" if ends else "response.completed", "response": end},
            ]
        if body.get("stream") or "alt=sse" in self.path:
            return self.answer("".join(f"event: x\r\ndata: {json.dumps(e)}\r\n\r\n" for e in events).encode(), kind="text/event-stream")
        self.answer(whole)

    def log_message(self, *_):
        pass


class PaidCase(ReaderCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), FakeService)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        FakeService.asked, FakeService.refuses, FakeService.text, FakeService.ends = [], [], "Hale mostra [1].", ""
        paid_models._plain.clear()
        for patch in (mock.patch.dict(os.environ, {"COTEJO_AI_URL": f"http://127.0.0.1:{self.server.server_port}"}), mock.patch.object(paid_models, "WAITS", (0, 0))):
            patch.start()
            self.addCleanup(patch.stop)
        super().setUp()
        self.addCleanup(self.settings, llm_provider="none", llm_model="", vision_provider="same", vision_model="", ai_review="", claude_key="", gemini_key="", openai_key="")

    def settings(self, status=200, **changes):
        return self.call("POST", "/api/settings", changes, status)


class TestAsking(PaidCase):
    """Each service by itself, with the settings as a dictionary."""

    def cfg(self, provider, **more):
        return {**llm_provider.DEFAULTS, "llm_provider": provider, "llm_model": "modelo", paid_models.SERVICES[provider].key: "chave-inventada", **more}

    def json(self, provider, pictures=()):
        FakeService.text = SOURCES
        return llm_provider.ask_json(self.cfg(provider), ai_reader.messages("Costa, op. cit.", pictures), ai_reader.SCHEMA)

    def test_a_note_in_the_form_of_each(self):
        for provider in paid_models.SERVICES:
            self.assertEqual(self.json(provider, ["iVBOR"]), SOURCES)
        (claude, claude_headers, a), (gemini, gemini_headers, b), (openai, openai_headers, c) = FakeService.asked
        self.assertEqual((claude, claude_headers["x-api-key"], claude_headers["anthropic-version"]), ("/v1/messages", "chave-inventada", "2026-10-21"))
        self.assertTrue(a["system"].startswith("You read one note"))
        self.assertEqual([m["role"] for m in a["messages"]], ["user", "assistant"] * 3 + ["user"])
        self.assertEqual([p["type"] for p in a["messages"][-1]["content"]], ["image", "text"])
        self.assertEqual(a["messages"][-1]["content"][0]["source"], {"type": "base64", "media_type": "image/png", "data": "iVBOR"})
        self.assertEqual(sum("cache_control" in p for m in a["messages"] for p in m["content"]), 1)
        self.assertNotIn("temperature", a)
        self.assertEqual((a["output_config"]["effort"], a["output_config"]["format"]["type"]), ("low", "json_schema"))

        self.assertEqual((gemini, gemini_headers["x-goog-api-key"]), ("/v1beta/models/modelo:generateContent", "chave-inventada"))
        self.assertEqual([m["role"] for m in b["contents"]], ["user", "model"] * 3 + ["user"])
        self.assertEqual(b["contents"][-1]["parts"][0], {"inlineData": {"mimeType": "image/png", "data": "iVBOR"}})

        self.assertEqual((openai, openai_headers["Authorization"], c["store"]), ("/v1/responses", "Bearer chave-inventada", False))
        self.assertEqual(c["input"][-1]["content"][0]["image_url"], "data:image/png;base64,iVBOR")
        for schema in (a["output_config"]["format"]["schema"], b["generationConfig"]["responseFormat"]["text"]["schema"], c["text"]["format"]["schema"]):
            self.assertIs(schema["additionalProperties"], False)
            self.assertIs(schema["properties"]["sources"]["items"]["additionalProperties"], False)
        self.assertNotIn("additionalProperties", ai_reader.SCHEMA)

    def test_a_model_that_does_not_know_of_effort_is_asked_without_it(self):
        FakeService.refuses = [(400, {"error": {"message": "This model does not support the effort parameter."}}, {})]
        self.json("claude")
        self.json("claude")
        self.assertEqual(["effort" in b["output_config"] for _, _, b in FakeService.asked], [True, False, False])

    def test_one_that_is_busy_is_asked_again(self):
        FakeService.refuses = [(429, {"error": {"message": "Rate limit. See your plan and billing details."}}, {"retry-after": "0"}), (529, {"error": {"message": "Overloaded"}}, {})]
        self.assertEqual(self.json("gemini"), SOURCES)
        self.assertEqual(len(FakeService.asked), 3)

    def test_it_says_what_went_wrong(self):
        for provider, status, message, said, kind, times in (
            ("openai", 401, "Incorrect API key provided: chave-*****tada", "O ChatGPT não aceitou a chave. Confira-a nas configurações.", AIUnavailable, 1),
            ("gemini", 400, "API key not valid. [API_KEY_INVALID]", "O Gemini não aceitou a chave. Confira-a nas configurações.", AIUnavailable, 1),
            ("claude", 400, "Your credit balance is too low to access the API.", "A conta do Claude está sem crédito ou chegou ao limite de gastos.", AIUnavailable, 1),
            ("claude", 400, "You have reached your specified API usage limits.", "A conta do Claude está sem crédito ou chegou ao limite de gastos.", AIUnavailable, 1),
            ("openai", 429, "credit_balance_exhausted", "A conta do ChatGPT está sem crédito ou chegou ao limite de gastos.", AIUnavailable, 1),
            ("claude", 404, "model: modelo", "O Claude não tem o modelo modelo.", AIUnavailable, 1),
            ("claude", 529, "Overloaded", "O Claude está ocupado ou recebeu pedidos demais. Tente de novo daqui a pouco.", AIUnavailable, 3),
            ("claude", 400, "messages: too long", "O Claude recusou o pedido: messages: too long", AIError, 1),
        ):
            FakeService.asked, FakeService.refuses = [], [(status, {"error": {"message": message}}, {})] * times
            with self.subTest(said), self.assertRaises(AIError) as told:
                self.json(provider)
            self.assertEqual((str(told.exception), type(told.exception), len(FakeService.asked)), (said, kind, times))
        with mock.patch.dict(os.environ, {"COTEJO_AI_URL": "http://127.0.0.1:9"}), self.assertRaises(AIUnavailable) as told:
            self.json("claude")
        self.assertEqual(str(told.exception), "Não consegui falar com o Claude. Confira a internet.")

    def test_a_key_that_cannot_go_in_a_header(self):
        with self.assertRaises(AIUnavailable) as told:
            llm_provider.ask_json(self.cfg("claude", claude_key="chave—torta"), ai_reader.messages("x"), ai_reader.SCHEMA)
        self.assertNotIn("torta", str(told.exception))
        self.assertEqual(FakeService.asked, [])

    def test_one_that_would_rather_not_answer(self):
        for provider, ends in (("claude", "refusal"), ("gemini", "RECITATION"), ("openai", "content_filter")):
            FakeService.ends = ends
            with self.subTest(provider):
                with self.assertRaises(AIDeclined):
                    self.json(provider)
                self.assertEqual(llm_provider.read_picture(self.cfg(provider), Model(provider, "modelo"), "Leia", PNG, 100), "", "a page without this reader")

    def test_an_answer_that_was_cut(self):
        for provider, ends in (("claude", "max_tokens"), ("gemini", "MAX_TOKENS"), ("openai", "max_output_tokens")):
            FakeService.ends = ends
            with self.subTest(provider):
                with self.assertRaises(AIError):
                    self.json(provider)
                self.assertEqual(llm_provider.read_picture(self.cfg(provider), Model(provider, "modelo"), "Leia", PNG, 100), "")

    def test_which_model_is_for_what(self):
        cfg = self.cfg("claude", vision_model="visor")
        text, pictures = (lambda **more: llm_provider.model_for({**cfg, **more})), (lambda **more: llm_provider.model_for({**cfg, **more}, pictures=True))
        self.assertEqual((text(), pictures()), (Model("claude", "modelo"),) * 2)
        self.assertEqual(pictures(vision_provider="ollama"), Model("ollama", "visor"))
        self.assertIsNone(pictures(vision_provider="none"))
        self.assertIsNone(pictures(vision_provider="gemini"), "it has no key")
        self.assertIsNone(text(claude_key=""))
        self.assertIsNone(pictures(llm_provider="none"))
        self.assertEqual(pictures(llm_provider="none", vision_provider="gemini", gemini_key="x"), Model("gemini", "visor"))
        for model in (Model("ollama", "qwen3-vl:8b"), Model("claude", "claude-novo")):
            self.assertEqual(llm_provider.model_named(str(model)), model)
        self.assertEqual(llm_provider.model_named("qwen3-vl:8b"), Model("ollama", "qwen3-vl:8b"), "as it was kept before there were others")

    def test_ollama_is_opened_for_whichever_uses_it(self):
        with mock.patch.object(llm_provider.ollama, "open_at", return_value=True) as opened:
            cfg = self.cfg("claude", ollama_start="1", vision_model="visor")
            self.assertFalse(llm_provider.wake(cfg))
            opened.assert_not_called()
            self.assertTrue(llm_provider.wake({**cfg, "vision_provider": "ollama"}))


class TestSettings(PaidCase):
    def test_the_keys_never_come_back(self):
        said = self.settings(llm_provider="claude", llm_model="claude-novo", claude_key="chave-inventada", gemini_key="outra-chave")
        self.assertEqual((said["claude_key"], said["gemini_key"], said["openai_key"]), ("1", "1", ""))
        self.assertNotIn("chave", json.dumps(self.call("GET", "/api/settings")))
        self.assertEqual(self.settings(claude_key="", llm_provider="none")["claude_key"], "")

    def test_a_service_without_a_key_is_not_chosen(self):
        for part in ("llm", "vision"):
            said = self.settings(400, **{f"{part}_provider": "gemini", f"{part}_model": "gemini-helium"})
            self.assertEqual(said["detail"], "Falta a chave do Gemini, nas configurações.")
        self.assertEqual(self.call("GET", "/api/settings")["llm_provider"], "none")
        self.settings(422, llm_provider="outro")

    def end_the_queue(self):
        """It may still be waiting for the Ollama that is not there, and the next test would not have one of its own."""
        thread = ai_queue._thread
        ai_queue.stop()
        if thread:
            thread.join(10)
        ai_queue._stopping.clear()

    def test_going_to_a_service_does_not_take_the_review_along(self):
        self.addCleanup(self.end_the_queue)
        self.settings(llm_provider="ollama", llm_model="teste", ollama_base_url="http://127.0.0.1:9", ai_review="1")
        self.assertEqual(self.settings(llm_provider="claude", llm_model="claude-novo", claude_key="x")["ai_review"], "")
        self.settings(llm_provider="ollama", llm_model="teste", ai_review="1")
        self.assertEqual(self.settings(vision_provider="gemini", vision_model="visor", gemini_key="y")["ai_review"], "", "the pictures alone are paid too")
        with mock.patch.object(ai_queue, "start"):
            self.settings(ai_review="1")
            self.assertEqual(self.settings(vision_model="outro")["ai_review"], "1", "the user said so to that service")
        self.assertEqual(FakeService.asked, [])

    def test_the_service_chosen_while_a_note_is_taken_gets_nothing(self):
        """The queue asked whether the review was on, and only then to whom: between the two the user could go to a paid service, which turns it off."""
        self.read_again(files.footnoted_pdf(footnoted()))
        with db.db_session() as conn:
            conn.execute("UPDATE notes SET ai_read = 0")
            before = {**llm_provider.get_settings(conn), "llm_provider": "ollama", "llm_model": "teste", "ai_review": "1"}
        after = {**before, "llm_provider": "claude", "llm_model": "claude-novo", "claude_key": "x", "ai_review": ""}
        with mock.patch.object(ai_queue, "get_settings", side_effect=[before, after, after]):
            self.assertEqual(ai_queue._next()["cfg"]["llm_provider"], "ollama")

    def test_the_models_of_a_key(self):
        def names(provider, **more):
            return [(m["name"], m["sees"]) for m in self.call("POST", "/api/ai/models", {"provider": provider, **more})]
        self.assertEqual(names("claude"), [], "nothing is asked without a key")
        self.assertEqual(FakeService.asked, [])
        self.assertEqual(names("claude", key=" digitada "), [("claude-novo", True), ("claude-cego", False), ("claude-outro", True)])
        self.assertEqual({k.lower(): v for k, v in FakeService.asked[0][1].items()}["x-api-key"], "digitada")
        self.assertEqual(names("gemini", key="x"), [("gemini-helium", True)])
        self.settings(openai_key="guardada")
        self.assertEqual([n for n, _ in names("openai")], ["gpt-6.3-astra", "gpt-6-luna", "gpt-4o", "o3"])
        self.assertFalse(any("guardada" in path or "digitada" in path for path, _, _ in FakeService.asked), "a key is never in an address")
        FakeService.refuses = [(401, {"error": {"message": "invalid x-api-key"}}, {})]
        self.assertIn("não aceitou a chave", self.call("POST", "/api/ai/models", {"provider": "claude", "key": "x"}, 400)["detail"])


class TestQuestion(PaidCase):
    def ask(self):
        with mock.patch("app.services.ask.find_passages", return_value=[{"title": "Livro", "year": 1980, "page_num": 1, "printed_page": "1", "cited": [], "quote": "trecho", "work_id": 1}]):
            return sse(client().post("/api/ask/stream", json={"kind": "question", "text": "maestros"}).text)

    def test_the_answer_comes_in_pieces_from_each(self):
        for provider in paid_models.SERVICES:
            self.settings(**{"llm_provider": provider, "llm_model": "modelo", f"{provider}_key": "x"})
            events = self.ask()
            self.assertEqual("".join(e["delta"] for e in events if e["type"] == "text_delta"), "Hale mostra [1].")
            self.assertEqual((events[-1]["text"], events[-1]["model_used"]), ("Hale mostra [1].", f"{provider}:modelo"))
        self.assertEqual([p for p, _, _ in FakeService.asked], ["/v1/messages", "/v1beta/models/modelo:streamGenerateContent?alt=sse", "/v1/responses"])

    def test_a_failure_is_told_and_the_passages_still_come(self):
        self.settings(llm_provider="claude", llm_model="modelo", claude_key="x")
        FakeService.refuses = [(401, {"error": {"message": "invalid"}}, {})]
        events = self.ask()
        self.assertEqual([e["detail"] for e in events if e.get("status") == "error"], ["O Claude não aceitou a chave. Confira-a nas configurações."])
        self.assertTrue(events[-1]["passages"])
        FakeService.ends = "refusal"
        self.assertEqual([e["detail"] for e in self.ask() if e.get("status") == "error"], ["O Claude não quis responder a este pedido."])


class TestReview(PaidCase):
    """The notes go to the model of the texts, and the pictures of the damaged ones to that of the pictures."""

    def setUp(self):
        super().setUp()
        with db.db_session() as conn:
            conn.execute("DELETE FROM ai_answers")
        pages = footnoted()
        pages[0][1][0] = "1 Bento Li1na, Livr0s d0 som anti9o (Rio: Editora, 1981), 10."
        self.read_again(files.footnoted_pdf(pages))
        FakeService.text = json.dumps({"sources": [source("Bento Lima", "Livros do som antigo", 1981)]})

    def review(self, **more):
        self.settings(llm_provider="claude", llm_model="modelo", claude_key="x", ai_review="1", **more)
        for _ in range(600):
            state = self.call("GET", "/api/ai")
            if not state["running"]:
                return state
            time.sleep(0.02)
        self.fail("the queue did not end")

    def test_each_to_its_own(self):
        with mock.patch.object(ai_queue.readers.busy, "is_set", return_value=True):  # the graphics card is not theirs
            state = self.review(vision_provider="gemini", vision_model="visor", gemini_key="y")
        self.assertEqual((state["waiting"], state["problem"]), (0, ""))
        pictures = [b for p, _, b in FakeService.asked if p == "/v1beta/models/visor:generateContent"]
        self.assertEqual(len(pictures), 1)
        self.assertIn("inlineData", pictures[0]["contents"][-1]["parts"][0])
        notes = [b for p, _, b in FakeService.asked if p == "/v1/messages"]
        self.assertGreater(len(notes), 10)
        self.assertFalse(any(part["type"] == "image" for b in notes for m in b["messages"] for part in m["content"]))
        with db.db_session() as conn:
            self.assertEqual({r["model"] for r in conn.execute("SELECT DISTINCT model FROM ai_answers")}, {"claude:modelo"})

    def test_without_one_for_the_pictures_none_goes(self):
        self.assertEqual(self.review(vision_provider="none")["waiting"], 0)
        self.assertEqual({p for p, _, _ in FakeService.asked}, {"/v1/messages"})

    def test_notes_it_would_rather_not_read_do_not_stop_the_others(self):
        FakeService.ends = "refusal"
        state = self.review(vision_provider="none")
        self.assertEqual((state["waiting"], state["problem"]), (0, ""))
        self.assertGreater(len(FakeService.asked), 10)

    def test_without_credit_it_stops_at_the_first(self):
        FakeService.refuses = [(402, {"error": {"message": "billing"}}, {})]
        state = self.review(vision_provider="none")
        self.assertEqual((state["problem"], len(FakeService.asked)), ("A conta do Claude está sem crédito ou chegou ao limite de gastos.", 1))
        self.assertGreater(state["waiting"], 0)


if __name__ == "__main__":
    unittest.main()
