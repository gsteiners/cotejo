"""The goals of the revision: what they are tied to is found again when Word changed the text, and when it is not, they stay and say so."""

import tempfile
from pathlib import Path
from unittest import mock

from app import db, language
from app.services import docx, goals
from tests import files
from tests.test_api import client
from tests.test_codes import CodeCase
from tests.test_dissertation import FILL, WholeCase

PROMPTER = (
    "O ponto ficava numa caixa aberta no meio da boca de cena, e dali soprava aos atores o que eles esqueciam. Nenhum cartaz trazia o nome dele. "
    "Nos contratos da companhia, porém, ele ganhava tanto quanto um ator de segunda linha, e mais do que qualquer músico da orquestra, o que diz muito do peso que tinha."
)
TOURS = (
    "As viagens pelo interior duravam de março a agosto, quando o calor esvaziava as salas da capital. Os cenários iam de trem, em três vagões alugados, "
    "e quase sempre faltava um telão na estreia. Os jornais das cidades pequenas reclamavam, mas enchiam colunas inteiras com a chegada dos artistas."
)
TICKETS = (
    "O preço do bilhete dobrou em dez anos. Uma família de costureiras gastava numa noite de gala o que ganhava em duas semanas, e por isso as torrinhas "
    "se enchiam nas matinês de domingo, com entrada pela metade. A imprensa chamava de galinheiro o lugar onde elas se sentavam, e a plateia ria."
)
REHEARSAL = "O ensaio geral era aberto aos críticos."


class GoalCase(WholeCase):
    def setUp(self):
        super().setUp()
        self.save()
        self.use()

    def forget(self):
        super().forget()
        with db.db_session() as conn:
            for table in ("revision_goals", "dissertation_snapshots", "hypotheses"):
                conn.execute(f"DELETE FROM {table}")

    def save(self, one=(PROMPTER, TOURS), two=(TICKETS, REHEARSAL), name="1.docx"):
        self.write(name, ("Heading1", "As companhias"), FILL, ("Heading1", "1.1 Quem sopra"), *one)
        self.write("2.docx", ("Heading1", "O público"), FILL, *two)

    def add(self, title="Citar o contrato", status=200, **said):
        found = self.call("/goals", "POST", {"title": title, **said}, status)
        return max(found, key=lambda g: g["id"]) if status == 200 else found

    def tie(self, text, chapter="1.docx", **said):
        return self.add(place={"chapter": chapter, "text": " ".join(text.split()[:12])}, **said)

    def seen(self):
        """The one goal there is, after looking for it."""
        (goal,) = self.call("/goals/follow", "POST")
        return goal

    def where(self):
        place = self.seen()["place"]
        return place["how"], place["chapter"], place["excerpt"][:20]

    def rows(self):
        with db.db_session() as conn:
            return [tuple(r) for r in conn.execute("SELECT * FROM revision_goals ORDER BY id")]


class TestFindingAgain(GoalCase):
    def test_only_the_beginning_is_kept(self):
        self.save(one=(f"{PROMPTER} Os recibos de 1871 confirmam tudo isto.", TOURS))
        self.tie(PROMPTER)
        kept = self.rows()[0]
        self.assertIn('"opening": "o ponto ficava numa caixa aberta no meio da boca de cena e dali', str(kept))
        self.assertNotIn("confirmam", str(kept))

    def test_what_did_not_change_is_in_its_place_and_looking_changes_nothing(self):
        goal = self.tie(PROMPTER)
        self.assertEqual((goal["chapter"], goal["chapter_name"], goal["place"]["section"], goal["place"]["how"]), ("1.docx", "As companhias", "1.1 Quem sopra", "here"))
        before = self.rows()
        self.assertEqual([self.seen(), self.seen()], [goal, goal])
        self.assertEqual(self.rows(), before)

    def test_another_order_another_file_and_another_chapter(self):
        self.tie(PROMPTER)
        self.save(one=(TOURS, PROMPTER))
        self.assertEqual(self.where(), ("here", "1.docx", PROMPTER[:20]))
        (self.folder / "1.docx").rename(self.folder / "Capítulo 1 - As companhias.docx")
        self.assertEqual(self.where(), ("here", "Capítulo 1 - As companhias.docx", PROMPTER[:20]))
        (self.folder / "Capítulo 1 - As companhias.docx").unlink()
        self.save(one=(TOURS,), two=(TICKETS, PROMPTER))
        goal = self.seen()
        self.assertEqual((goal["place"]["how"], goal["chapter"], goal["chapter_name"]), ("here", "2.docx", "O público"))

    def test_capitals_accents_and_punctuation_are_not_a_change(self):
        self.tie(PROMPTER)
        self.save(one=(PROMPTER.upper().replace(",", " –").replace("É", "E"), TOURS))
        self.assertEqual(self.where()[0], "here")

    def test_a_sentence_written_again(self):
        self.tie(PROMPTER)
        end = PROMPTER.split(". ", 2)[2]
        self.save(one=(TOURS, f"Havia um homem escondido sob o palco que salvava a noite de todos. Nenhum cartaz trazia o nome dele. {end}"))
        goal = self.seen()
        self.assertEqual((goal["place"]["how"], goal["place"]["excerpt"][:9]), ("like", "Havia um "))
        self.assertTrue(goal["place"]["before"].startswith("O ponto ficava"))
        rows = self.rows()
        self.assertEqual(self.seen(), goal)  # it goes on saying so until the user says that it is the same
        self.assertEqual(self.rows(), rows)
        self.call(f"/goals/{goal['id']}", "PATCH", {"place": {"chapter": "1.docx", "at": goal["place"]["at"], "text": goal["place"]["excerpt"]}})
        self.assertEqual(self.where()[0], "here")

    def test_a_sentence_written_again_after_the_beginning(self):
        self.tie(PROMPTER)
        self.save(one=(f"{PROMPTER} Os recibos de 1871 confirmam.", TOURS))
        self.assertEqual(self.where()[0], "here")
        self.save(one=(PROMPTER.split(" Nos contratos")[0], TOURS))
        self.assertEqual(self.where()[0], "here")

    def test_joined_to_the_one_before(self):
        self.tie(PROMPTER)
        self.save(one=(f"{TOURS} {PROMPTER}",))
        self.assertEqual(self.where(), ("like", "1.docx", TOURS[:20]))

    def test_small_changes_are_followed_one_by_one_and_the_first_text_still_counts(self):
        self.tie(TOURS)
        first, second, third = (s.strip() + "." for s in TOURS.rstrip(".").split(". "))
        new_first = "De março a agosto a companhia deixava a capital e percorria as vilas do café, sala por sala."
        new_third = "Nas vilas, a chegada dos artistas rendia colunas inteiras, mesmo quando o espetáculo decepcionava e o público saía antes do fim."
        new_second = "Três vagões de trem levavam telões, roupas e baús, e nem tudo chegava a tempo."
        self.save(one=(PROMPTER, f"{new_first} {second} {third}"))
        self.assertEqual(self.where()[0], "like")
        self.save(one=(PROMPTER, f"{new_first} {second} {new_third}"))
        self.assertEqual(self.where()[0], "like")
        last = f"{new_first} {new_second} {new_third}"
        self.save(one=(PROMPTER, last))
        self.assertEqual(self.where(), ("like", "1.docx", last[:20]))  # nothing of the first day is left in it
        self.save()
        self.assertEqual(self.where(), ("here", "1.docx", first[:20]))
        self.assertNotIn('"now"', str(self.rows()))

    def test_what_is_gone_stays_in_the_list_and_gets_another_place(self):
        goal = self.tie(PROMPTER, note="Ver o arquivo")
        self.save(one=(TOURS,))
        lost = self.seen()
        self.assertEqual((lost["place"]["how"], lost["chapter"], lost["note"], lost["place"]["before"]), ("lost", "1.docx", "Ver o arquivo", goal["place"]["excerpt"]))
        self.assertEqual(lost["place"]["maybe"], [])
        changed = self.call(f"/goals/{goal['id']}", "PATCH", {"title": "Citar o contrato de 1871"})[0]
        self.assertEqual((changed["title"], changed["place"]["how"]), ("Citar o contrato de 1871", "lost"))  # what is not said stays
        at = next(p for p in self.call("/goals/paragraphs?chapter=2.docx&q=galinheiro")["items"])
        self.call(f"/goals/{goal['id']}", "PATCH", {"place": {"chapter": "2.docx", "at": at["at"], "text": at["excerpt"]}})
        self.assertEqual(self.where(), ("here", "2.docx", TICKETS[:20]))
        self.call(f"/goals/{goal['id']}", "PATCH", {"place": None})
        self.assertEqual((self.seen()["place"], self.seen()["chapter"]), (None, "2.docx"))

    def test_little_of_it_is_only_offered(self):
        self.tie(TICKETS, "2.docx")
        self.save(two=("Ir ao teatro pesava no bolso de quem vivia da agulha, e todos sabiam. As torrinhas se enchiam nas matinês de domingo, com gente de pé até no corredor lateral do segundo andar.", REHEARSAL))
        place = self.seen()["place"]
        self.assertEqual((place["how"], [m["excerpt"][:14] for m in place["maybe"]]), ("lost", ["Ir ao teatro p"]))

    def test_of_two_that_could_be_it_none_is_taken(self):
        text = "{} e a companhia pagava aos músicos no sábado, depois da segunda sessão, com o dinheiro da bilheteria contado na frente de todos os que tocavam. {}"
        self.save(one=(text.format("Era costume antigo", "Ninguém assinava nada."), TOURS))
        goal = self.tie("Era costume antigo e a companhia pagava aos músicos")
        self.save(one=(TOURS,), two=(text.format("Em Recife chovia", "Os recibos sumiram."), text.format("Em Santos fazia sol", "Houve greve.")))
        self.assertEqual(self.seen()["place"]["how"], "lost")
        self.assertEqual(len(self.seen()["place"]["maybe"]), 2)
        self.save(one=(text.format("Em Recife chovia", "Os recibos sumiram."),), two=(text.format("Em Santos fazia sol", "Houve greve."),))
        self.assertEqual(self.where()[:2], ("like", "1.docx"))  # the one that is still in the same section
        self.assertEqual(self.seen()["id"], goal["id"])

    def test_the_same_words_in_two_places(self):
        self.save(one=(REHEARSAL, PROMPTER))
        self.tie(REHEARSAL, "2.docx")
        self.assertEqual(self.where()[:2], ("here", "2.docx"))

    def test_a_heading_with_another_number(self):
        goal = self.add(place={"chapter": "1.docx", "section": "1.1 Quem sopra"})
        self.assertTrue(goal["place"]["heading"])
        self.write("1.docx", ("Heading1", "As companhias"), FILL, ("Heading1", "1.1 Os donos"), TOURS, ("Heading1", "1.2 Quem sopra"), PROMPTER)
        self.assertEqual(self.where(), ("here", "1.docx", "1.2 Quem sopra"))
        self.write("1.docx", ("Heading1", "As companhias"), FILL, ("Heading1", "1.1 Os donos"), TOURS, ("Heading1", "1.2 Quem sopra aos atores"), PROMPTER)
        self.assertEqual(self.where()[0], "like")
        self.write("1.docx", ("Heading1", "As companhias"), FILL, ("Heading1", "1.1 Os donos"), TOURS, PROMPTER)
        self.assertEqual(self.where()[0], "lost")

    def test_a_file_that_cannot_be_read_says_nothing_of_the_text(self):
        self.tie(PROMPTER)
        before = self.rows()
        good = (self.folder / "1.docx").read_bytes()
        (self.folder / "1.docx").write_bytes(b"nada")
        self.save_two(PROMPTER.replace("O ponto ficava", "O velho ponto ficava"))  # one that looks like it is not taken meanwhile
        self.assertEqual((self.seen()["place"]["how"], self.seen()["chapter_name"], self.rows()), ("unread", "As companhias", before))
        (self.folder / "1.docx").write_bytes(good)
        self.assertEqual(self.where()[:2], ("here", "1.docx"))

    def save_two(self, *two):
        self.write("2.docx", ("Heading1", "O público"), FILL, *two)

    def test_a_file_taken_out_of_the_chapters(self):
        self.tie(PROMPTER)
        self.add("Rever o título", chapter="1.docx")
        self.call(method="PUT", body={"off": ["1.docx"]})
        found = self.call("/goals/follow", "POST")
        self.assertEqual([(g["title"], g["missing"], (g["place"] or {}).get("how")) for g in found], [("Citar o contrato", "", "off"), ("Rever o título", "off", None)])
        self.call(method="PUT", body={"off": []})
        self.assertEqual([(g["missing"], (g["place"] or {}).get("how")) for g in self.call("/goals/follow", "POST")], [("", None), ("", "here")])


class TestGoals(GoalCase):
    def test_a_chapter_alone_follows_its_title_and_its_file(self):
        self.add(chapter="1.docx")
        (self.folder / "1.docx").rename(self.folder / "3.docx")
        self.assertEqual((self.seen()["chapter"], self.seen()["missing"]), ("3.docx", ""))
        self.write("3.docx", ("Heading1", "As trupes"), FILL)
        self.assertEqual(self.seen()["chapter_name"], "As trupes")
        (self.folder / "3.docx").unlink()
        self.assertEqual((self.seen()["chapter"], self.seen()["chapter_name"], self.seen()["missing"]), ("", "As trupes", "lost"))

    def test_the_order_is_that_of_the_text(self):
        self.tie(TICKETS, "2.docx", title="d")
        self.tie(TOURS, title="c")
        self.tie(PROMPTER, title="b")
        self.add("a")
        self.assertEqual([g["title"] for g in self.call("/goals/follow", "POST")], ["a", "b", "c", "d"])

    def test_states(self):
        goal = self.add()
        self.assertEqual((goal["state"], goal["closed_at"]), ("todo", ""))
        done = self.call(f"/goals/{goal['id']}", "PATCH", {"state": "done"})[0]
        self.assertTrue(done["closed_at"])
        with mock.patch.object(goals, "_stamp", return_value="2030-01-01 00:00:00"):
            self.assertEqual(self.call(f"/goals/{goal['id']}", "PATCH", {"state": "done", "note": " ok "})[0]["closed_at"], done["closed_at"])
        again = self.call(f"/goals/{goal['id']}", "PATCH", {"state": "todo"})[0]
        self.assertEqual((again["state"], again["closed_at"], again["note"]), ("todo", "", "ok"))
        self.call(f"/goals/{goal['id']}", "PATCH", {"state": "x"}, 422)

    def test_what_is_refused_stores_nothing(self):
        self.add("  ", status=422)
        self.assertIn("este capítulo", self.add(chapter="9.docx", status=404)["detail"])
        self.assertIn("mudou no Word", self.add(place={"chapter": "1.docx", "text": "Isto não está escrito aqui"}, status=404)["detail"])
        self.assertIn("esta seção", self.add(place={"chapter": "1.docx", "section": "9. Nada"}, status=404)["detail"])
        self.assertIn("código", self.add(code="não há", status=404)["detail"])
        self.add(hypothesis_id=99, status=404)
        self.assertEqual(self.rows(), [])
        for method, body in (("PATCH", {"title": "x"}), ("DELETE", None)):
            self.assertIn("não existe mais", self.call("/goals/77", method, body, 404)["detail"])
        self.forget()
        self.assertIn("Escolha antes a pasta", self.add(status=400)["detail"])

    def test_deleting_is_only_of_the_user(self):
        a, b = self.add("a"), self.add("b")
        self.assertEqual([g["id"] for g in self.call(f"/goals/{a['id']}", "DELETE")], [b["id"]])

    def test_a_hypothesis(self):
        h = client().post("/api/hypotheses", json={"title": "O ponto mandava"}).json()["id"]
        self.assertEqual(self.add(hypothesis_id=h)["hypothesis"], {"id": h, "title": "O ponto mandava", "gone": False})
        client().patch(f"/api/hypotheses/{h}", json={"title": "O ponto mandava em tudo"})
        self.assertEqual(self.seen()["hypothesis"]["title"], "O ponto mandava em tudo")
        client().delete(f"/api/hypotheses/{h}")
        self.assertEqual(self.seen()["hypothesis"], {"id": h, "title": "O ponto mandava em tudo", "gone": True})
        self.assertIsNone(self.call(f"/goals/{self.seen()['id']}", "PATCH", {"hypothesis_id": None})[0]["hypothesis"])

    def test_from_what_another_screen_shows(self):
        self.write("3.docx", ("Heading1", "Os bastidores"), FILL, "Os contrarregras eram muitos.^1^ Ninguém os contava, e a folha de pagamento também não dizia.", notes=["Ana Prado os contou em 1998, um por um."])
        place = self.call("/goals/place", "POST", {"chapter": "3.docx", "text": "…eram muitos. Ninguém os contava…"})
        self.assertEqual(place["excerpt"][:16], "Os contrarregras")
        self.assertEqual(self.call("/goals/place", "POST", {"chapter": "3.docx", "text": "contou em 1998…"}), place)  # the paragraph that calls the note
        self.call("/goals/place", "POST", {"chapter": "3.docx", "text": "nada disso"}, 404)

    def test_choosing_a_paragraph(self):
        every = self.call("/goals/paragraphs")
        self.assertEqual(every["total"], 9)
        self.assertEqual([p["heading"] for p in every["items"]], [True, False, True, False, False, True, False, False, False])
        self.assertEqual([p["excerpt"][:8] for p in self.call("/goals/paragraphs?q=CENARIO%20trem")["items"]], ["As viage"])
        self.assertEqual(self.call("/goals/paragraphs?chapter=2.docx&q=trem"), {"total": 0, "items": []})

    def test_each_folder_has_its_own_and_they_go_with_one_that_moved(self):
        self.tie(PROMPTER)
        other = self.folder / "outra"
        other.mkdir()
        (other / "1.docx").write_bytes((self.folder / "1.docx").read_bytes())
        self.call(method="PUT", body={"folder": str(other)})
        self.assertEqual(self.call("/goals/follow", "POST"), [])
        self.use()
        self.assertEqual(self.where()[0], "here")
        (other / "1.docx").unlink()
        other.rmdir()
        old, new = self.folder, self.folder.with_name(self.folder.name + "-nova")
        old.rename(new)
        self.addCleanup(new.rename, old)
        left = self.call(method="PUT", body={"folder": str(new)})["left"]
        self.assertEqual(left, {"folder": str(old), "count": 0, "goals": 1, "lines": 0})
        self.assertEqual(self.call("/goals/follow", "POST"), [])
        self.assertIsNone(self.call("/snapshots/bring", "POST", {"folder": str(old), "on": True})["left"])
        self.assertEqual(self.where()[0], "here")

    def test_the_document(self):
        ids = [self.tie(PROMPTER, note="Ver o arquivo.\n\nE o recibo.")["id"], self.add("Rever tudo", state="done")["id"], self.add("Fora")["id"]]
        self.save(one=(TOURS,))

        def taken(title):
            r = client().post("/api/dissertation/goals/export", json={"ids": ids[:2], "title": title})
            self.assertEqual(r.status_code, 200, r.text[:200] if r.status_code != 200 else "")
            return [p.text for p in docx.read(r.content)]

        text = taken("Metas")
        self.assertEqual(text[:5], ["Metas", "Dissertação inteira", "☑ Rever tudo (Feita)", "As companhias", "☐ Citar o contrato (A fazer)"])
        self.assertTrue(text[5].startswith("O ponto ficava") and text[5].endswith("(1.1 Quem sopra; o trecho mudou)"), text[5])
        self.assertEqual(text[6:], ["Ver o arquivo.", "E o recibo."])
        self.addCleanup(language.use, "pt")
        language.use("en")
        self.assertEqual(taken("Goals")[1:3], ["Whole dissertation", "☑ Rever tudo (Done)"])
        self.assertEqual(client().post("/api/dissertation/goals/export", json={"ids": [999], "title": "x"}).status_code, 404)

    def test_the_chapters_are_never_touched(self):
        before = {f.name: f.read_bytes() for f in self.folder.iterdir()}
        goal = self.tie(PROMPTER)
        self.call(f"/goals/{goal['id']}", "PATCH", {"state": "done"})
        self.seen()
        self.assertEqual({f.name: f.read_bytes() for f in self.folder.iterdir()}, before)


class TestCodes(CodeCase):
    """A goal goes with its code, whatever is done to it, and back."""

    def setUp(self):
        super().setUp()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(self.forget)
        (Path(temp.name) / "1.docx").write_bytes(files.chapter([("Heading1", "As companhias"), FILL]))
        self.call("PUT", "/api/dissertation", {"folder": temp.name})

    def forget(self):
        super().forget()
        with db.db_session() as conn:
            conn.execute("DELETE FROM revision_goals")
            conn.execute("DELETE FROM app_settings WHERE key = 'dissertation'")

    def goal(self, code):
        self.call("POST", "/api/dissertation/goals", {"title": code, "code": code})

    def codes(self):
        return {g["title"]: (g["code"]["path"], g["code"]["gone"]) for g in self.call("POST", "/api/dissertation/goals/follow")}

    def test_renamed_joined_deleted_and_undone(self):
        self.goal("formação")
        self.goal("formação/jovens")
        self.goal("livre")
        was = {"formação": ("formação", False), "formação/jovens": ("formação/jovens", False), "livre": ("livre", False)}
        self.assertEqual(self.codes(), was)
        r = self.call("POST", "/api/codes/rename", {"key": "formação", "to": "Ofício"})
        self.assertEqual(self.codes(), {"formação": ("Ofício", False), "formação/jovens": ("Ofício/jovens", False), "livre": ("livre", False)})
        self.goal("ofício")
        self.call("POST", f"/api/codes/undo/{r['undoable']['id']}")
        self.assertEqual(self.codes(), {**was, "ofício": ("formação", False)})
        r = self.call("POST", "/api/codes/rename", {"key": "livre", "to": "formação"})
        self.assertEqual(self.codes()["livre"], ("formação", False))
        self.call("POST", f"/api/codes/undo/{r['undoable']['id']}")
        self.assertEqual(self.codes(), {**was, "ofício": ("formação", False)})  # each to its own, though they were one
        r = self.call("POST", "/api/codes/delete", {"keys": ["livre"]})
        self.assertEqual(self.codes()["livre"], ("livre", True))
        self.call("POST", f"/api/codes/undo/{r['undoable']['id']}")
        self.assertEqual(self.codes()["livre"], ("livre", False))
