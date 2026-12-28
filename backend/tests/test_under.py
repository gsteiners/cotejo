"""The text of the highlights, brought up to date after that of the PDF was done again."""

import json
import unittest

from app import db
from app.services import highlights, under, zotero_write
from app.services.pages import Page, highlight_text, hyphened, with_hyphens
from app.services.pdf import read_pdf
from tests import files
from tests.test_checking import CheckingCase
from tests.test_reader import saved

GOOD = files.book()
OLD = files.retold(GOOD)
SAID = "como mostrou {}"
KEPT = ("position_json", "page_num", "page_label", "kind", "color", "comment", "tags_json")


def bad(name):
    return files.misread(SAID.format(name))


class TestHyphens(unittest.TestCase):
    """At the end of a line, a hyphen of the word and one that only splits it look the same."""

    def said(self, *texts):
        pairs = hyphened(texts)
        page = with_hyphens(Page(1, texts[-1]), pairs)
        self.assertEqual(len(page.text), len(texts[-1]), "every place is where it was")
        return highlight_text([page], (1, 0), (1, len(page.text)))

    def test_the_book_tells_them_apart(self):
        book = "A nineteenth-century child, in a theatre of the Afro-Brazilian stage. O pano levantou-se e a cena tornou-se longa."
        self.assertEqual(self.said(book, "the nineteenth-\ncentury the-\natre"), "the nineteenth-century theatre")
        self.assertEqual(self.said(book, "an Afro-\nBrazilian stage"), "an Afro-Brazilian stage", "and no space comes before a capital")
        self.assertEqual(self.said(book, "a mid-nineteenth-\ncentury stage"), "a mid-nineteenth-century stage", "in a longer word too")
        self.assertEqual(self.said(book, "a sala tornou\xad\nse escura"), "a sala tornou-se escura")
        self.assertEqual(self.said("Nothing says it.", "the nineteenth-\ncentury child"), "the nineteenthcentury child", "without the book, as always")

    def test_a_word_that_the_book_writes_in_both_ways(self):
        self.assertEqual(self.said("footlights, footlights and once foot-lights", "the foot-\nlights"), "the footlights")
        self.assertEqual(self.said("foot-lights, foot-lights and once footlights", "the foot-\nlights"), "the foot-lights")

    def test_a_word_split_at_the_end_of_a_line_says_nothing(self):
        self.assertEqual(hyphened(["the the-\natre and nineteenth-\ncentury", "well-known"]), {("well", "known")})

    def test_a_hyphen_written_again_in_the_next_line(self):
        self.assertEqual(self.said("um ensaio pré-guerra", "no teatro pré-\n-guerra, 1840 - 1850"), "no teatro pré-guerra, 1840 - 1850")


class TestText(unittest.TestCase):
    def test_a_space_inside_a_word_is_not_brought(self):
        for said, text, expected in (
            ("took measures that", "took mea sures that", "took measures that"),
            ("ao pro gresso da cena", "ao progresso da cena", "ao progresso da cena"),
            ("o pro gresso, the definition of", "o progresso, the defi nition of", "o progresso, the definition of"),
            ("fora.3 The first act", "fora. The fi rst act", "fora. The first act"),
            ("o pano sube", "o pano sobe", "o pano sobe"),
        ):
            self.assertEqual(under._closed_up(said, text), expected)

    def test_what_is_only_a_detail(self):
        def told(said, text, numbers="", noted=None):
            return under._told(said, text, under.Under(text, numbers or text), noted)

        self.assertEqual(told("a cena do decreto no 80,3 em Lima", "a cena do decreto nº 80, em Lima", "a cena do decreto nº 80,3 em Lima"), (True, ""))
        self.assertEqual(told("s o pano subia devagar,", "o pano subia devagar"), (True, ""), "a letter of the word beside")
        self.assertEqual(told("o pano subia", "a orquestra tocava"), (False, "unknown"))
        self.assertEqual(told("the burdu epnon stage", "the burden upon stage"), (False, ""), "Zotero mixed up the letters")
        note = {"edited": 0, "said": "o p4no subia"}
        self.assertEqual(told("o p4no subia", "o pano subia", noted=note), (False, ""))
        self.assertEqual(told("o p4no subia mesmo", "o pano subia", noted=note), (False, "edited"), "changed after that was noted")
        self.assertEqual(told("o p4no subia", "o pano subia", noted={**note, "edited": 1}), (False, "edited"))
        self.assertEqual(told("o p4no subia", "o pano subia e a plateia inteira esperava em silêncio", noted=note), (False, "length"))

    def test_a_word_is_not_cut_because_of_one_letter(self):
        text = "As opiniões começaram a mudar. The rights—can be"
        cut = lambda words, said: (lambda a, b: text[a:b])(*highlights._trimmed(text, text.index(words), text.index(words) + len(words), said))
        self.assertEqual(cut("opiniões começaram", "s opiniões começaram"), "opiniões começaram")
        self.assertEqual(cut("começaram a mudar.", "ç0meç4r4m 4 m r."), "começaram a mudar.")
        self.assertEqual(cut("The rights—can", "The rights"), "The rights")
        self.assertEqual(cut("rights—can be", "can be"), "can be")
        self.assertEqual(cut("a mudar.", "a mudar"), "a mudar")


class TestUpdate(CheckingCase):
    def setUp(self):
        super().setUp()
        with db.db_session() as conn:
            conn.execute("DELETE FROM highlight_texts")
        self.change(OLD)

    def change(self, content):
        self.z.attach(self.edited, "FILE0020", "attachments:livro.pdf", content)
        self.read()

    def stale(self):
        return self.call("GET", f"/api/works/{self.id}/highlight-texts")

    def update(self, *marks, status=200):
        return self.call("POST", "/api/highlights/texts", {"ids": [m["id"] for m in marks]}, status=status)

    def undo(self, answer):
        return self.call("POST", f"/api/highlight-edits/{answer['undoable']['id']}/undo")

    def noted(self):
        with db.db_session() as conn:
            return {r["zotero_key"]: (r["said"], r["edited"]) for r in conn.execute("SELECT * FROM highlight_texts")}

    def edit(self, h, text):
        with db.db_session() as conn:
            conn.execute("UPDATE highlights SET text = ? WHERE id = ?", (text, h["id"]))

    def test_which_have_another_text(self):
        old = self.mark("FILE0020", bad("Prado"), color="#5fb236")
        right = self.mark("FILE0020", bad("Lima"))
        hand = self.mark("FILE0020", bad("Nunes"))
        self.edit(right, SAID.format("Lima"))
        self.edit(hand, "como mostrou, enfim, Nunes")
        self.assertEqual([c["id"] for c in self.stale()["changed"]], [right["id"], hand["id"]], "before the file changes only these say something else")
        self.assertEqual({c["doubt"] for c in self.stale()["changed"]}, {"unknown"})
        self.change(GOOD)
        found = self.stale()
        self.assertEqual({c["id"]: (c["doubt"], c["small"]) for c in found["changed"]}, {old["id"]: ("", False), hand["id"]: ("edited", False)})
        self.assertEqual(found["same"], 1)
        self.assertEqual(found["changed"][0], {
            "id": old["id"], "page_num": 1, "color": "#5fb236", "small": False, "doubt": "", "was": [[bad("Prado"), False]], "now": [[SAID.format("Prado"), False]],
        })
        self.assertEqual(self.stale(), found, "asked again")

    def test_what_is_left_out(self):
        crop = self.call("POST", f"/api/documents/{self.doc('FILE0020')}/crops", {"page": 1, "box": [40, 40, 200, 120], "color": "#ffd400"})["changed"][0]
        inside, nothing, empty = (self.mark("FILE0020", bad(name)) for name in ("Prado", "Lima", "Nunes"))
        with db.db_session() as conn:
            conn.execute("UPDATE highlights SET embedded = 1 WHERE id = ?", (inside["id"],))
            conn.execute("UPDATE highlights SET position_json = ? WHERE id = ?", (json.dumps({"pageIndex": 0, "rects": [[300, 20, 380, 30]]}), nothing["id"]))
        self.edit(empty, "")
        self.change(GOOD)
        self.assertEqual(self.stale()["changed"], [], "nor one with nothing under it")
        texts = {k: self.shown(k)["text"] for k in (crop["zotero_key"], inside["zotero_key"], nothing["zotero_key"])}
        r = self.update(crop, nothing)
        self.assertEqual({k: self.shown(k)["text"] for k in texts}, texts)
        self.assertNotEqual((r["undoable"] or {}).get("action"), "text", "there is nothing to undo")
        self.assertIn("dentro do arquivo PDF", self.update(inside, status=400)["detail"])
        self.assertIn("não existe mais", self.update({"id": 999999}, status=400)["detail"])
        unread = self.call("GET", f"/api/works/{self.work('BOOK0001')['id']}/highlight-texts")
        self.assertEqual(unread["changed"], [])

    def test_only_the_text_and_the_order_change_and_one_undo_takes_all_back(self):
        self.open()
        marks = [self.mark("FILE0020", bad(name), comment=f"nota {name}", codes=["som"], color="#a28ae5") for name in ("Prado", "Lima")]
        marks.append(self.mark("FILE0020", bad("Hale"), num=2))
        self.settle()
        self.change(GOOD)
        before = {m["zotero_key"]: dict(self.shown(m["zotero_key"])) for m in marks}
        noted = self.noted()
        self.assertEqual(set(noted), set(before))
        zotero_write.URL = "http://127.0.0.1:9"  # so that what waits can be seen
        done = self.update(*marks)
        self.assertEqual((done["undoable"]["action"], len(done["changed"])), ("text", 3))
        with db.db_session() as conn:
            pages = {p.num: p for p in highlights.load_pages(conn, self.doc("FILE0020"))}
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM highlight_edits WHERE action = 'text'").fetchone()[0], 1)
            queued = {q["zotero_key"]: q for q in conn.execute("SELECT * FROM highlight_queue")}
        self.assertEqual(set(queued), set(before))
        for (key, was), name in zip(before.items(), ("Prado", "Lima", "Hale")):
            now = dict(self.shown(key))
            self.assertEqual(now["text"], SAID.format(name))
            self.assertEqual({k: v for k, v in now.items() if k not in ("text", "sort_index")}, {k: v for k, v in was.items() if k not in ("text", "sort_index")})
            page = pages[now["page_num"]]
            self.assertEqual(now["sort_index"], highlights._placed(page, page.text.index(now["text"]), json.loads(now["position_json"]))["sort_index"])
            base, mine = json.loads(queued[key]["base_json"]), json.loads(queued[key]["mine_json"])
            self.assertEqual((base["text"], mine["text"], {k: mine[k] for k in KEPT}), (was["text"], now["text"], {k: was[k] for k in KEPT}))
        self.assertEqual((self.noted(), self.stale()["changed"]), ({}, []))
        zotero_write.URL = self.api.url
        self.settle()
        for key, was in before.items():
            self.assertEqual((self.api.data(key)["annotationText"], json.loads(self.api.data(key)["annotationPosition"])), (self.shown(key)["text"], json.loads(was["position_json"])))
        self.undo(done)
        self.settle()
        self.assertEqual({key: dict(self.shown(key)) for key in before}, before)
        self.assertEqual({key: self.api.data(key)["annotationText"] for key in before}, {key: was["text"] for key, was in before.items()})
        self.assertEqual((self.noted(), len(self.stale()["changed"])), (noted, 3))

    def test_one_changed_by_hand_is_for_the_user_to_decide_and_is_known_after_the_undo(self):
        hand = self.mark("FILE0020", bad("Prado"))
        self.edit(hand, "como mostrou, enfim, Prado")
        self.change(GOOD)
        self.assertEqual([c["doubt"] for c in self.stale()["changed"]], ["edited"])
        done = self.update(hand)
        self.assertEqual((self.shown(hand["zotero_key"])["text"], self.noted()), (SAID.format("Prado"), {}))
        self.undo(done)
        self.assertEqual(self.shown(hand["zotero_key"])["text"], "como mostrou, enfim, Prado")
        self.assertEqual([c["doubt"] for c in self.stale()["changed"]], ["edited"])

    def test_what_zotero_changed_later_is_worth_more_than_the_old_text(self):
        self.open()
        moved, gone, painted = (self.mark("FILE0020", bad(name)) for name in ("Prado", "Lima", "Nunes"))
        self.settle()
        self.change(GOOD)
        done = self.update(moved, gone, painted)
        self.settle()
        there = json.dumps({"pageIndex": 0, "rects": [[40, 500, 90, 512]]}, separators=(",", ":"))
        self.api.change(moved["zotero_key"], annotationText="outro trecho", annotationPosition=there)
        self.api.change(gone["zotero_key"], deleted=True)
        self.api.change(painted["zotero_key"], annotationColor="#ff6666")
        self.sync()
        self.undo(done)
        self.settle()
        row = self.shown(moved["zotero_key"])
        self.assertEqual((row["text"], row["position_json"]), ("outro trecho", there))
        self.assertIsNone(self.shown(gone["zotero_key"]))
        self.assertEqual((self.shown(painted["zotero_key"])["text"], self.shown(painted["zotero_key"])["color"]), (painted["text"], "#ff6666"))
        self.assertEqual(self.queue()["stuck"], [])

    def test_a_passage_changed_on_both_sides_waits_for_a_choice(self):
        self.open()
        h = self.mark("FILE0020", bad("Prado"))
        self.settle()
        self.change(GOOD)
        self.api.change(h["zotero_key"], annotationText="mudado no Zotero")
        self.update(h)
        self.settle()
        (stuck,) = self.queue()["stuck"]
        self.assertEqual((stuck["clashes"], stuck["mine"]["text"], stuck["theirs"]["text"]), (["passage"], SAID.format("Prado"), "mudado no Zotero"))
        self.call("POST", f"/api/highlight-queue/{h['zotero_key']}/choose", {"side": "theirs"})
        self.settle()
        self.assertEqual((self.shown(h["zotero_key"])["text"], [c["doubt"] for c in self.stale()["changed"]]), ("mudado no Zotero", ["unknown"]), "it is not changed again by itself")

    def test_a_change_given_up_leaves_what_was_known(self):
        h = self.mark("FILE0020", bad("Prado"))
        self.edit(h, "escrito por mim")
        self.change(GOOD)
        with db.db_session() as conn:
            conn.execute("DELETE FROM highlight_queue")
        self.update(h)
        self.call("DELETE", f"/api/highlight-queue/{h['zotero_key']}")
        self.assertEqual((self.shown(h["zotero_key"])["text"], self.noted()), ("escrito por mim", {h["zotero_key"]: ("escrito por mim", 1)}))

    def test_a_closed_work_stays_closed(self):
        self.open()
        h = self.mark("FILE0020", bad("Prado"), codes=["som"])
        self.settle()
        for c in self.citations():
            if c["note_text"].startswith("[1]"):
                self.call("POST", f"/api/citations/{c['id']}/confirm")
        self.call("PUT", f"/api/works/{self.id}/closed", {"closed": True})
        self.change(GOOD)
        done = self.update(h)
        self.settle()
        self.assertEqual((self.closing()["reopened"], bool(self.closing()["closed_at"])), ("", True))
        self.undo(done)
        self.settle()
        self.assertEqual(self.closing()["reopened"], "")

    def test_a_compound_at_the_end_of_a_line(self):
        lines = [["A nineteenth-century stage was", "small, and the nineteenth-", "century child saw it all."]]
        content = files.pdf_pages(lines)
        self.assertIn("nineteenth-\ncentury", read_pdf(saved(content, ".pdf"))["pages"][0].text)
        self.change(files.retold(content))
        text = self.page("FILE0020")["text"]
        a, b = text.index("\n") + 1, len(text.rstrip())
        h = self.call("POST", f"/api/documents/{self.doc('FILE0020')}/highlights", {"start": [1, a], "end": [1, b], "color": "#ffd400"})["changed"][0]
        self.change(content)
        self.update(h)
        self.assertEqual(self.shown(h["zotero_key"])["text"], "small, and the nineteenth-century child saw it all.")
        new = self.call("POST", f"/api/documents/{self.doc('FILE0020')}/highlights", {"start": [1, a], "end": [1, b], "color": "#ffd400"})["changed"][0]
        self.assertEqual((new["text"], self.stale()["changed"]), ("small, and the nineteenth-century child saw it all.", []), "one made now says the same")


if __name__ == "__main__":
    unittest.main()
