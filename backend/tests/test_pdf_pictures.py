"""The figures of a PDF, found by their captions, over invented pages."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pymupdf

from app import db
from app.services import documents, pdf_pictures, reviewing, tablet
from app.services.pdf import read_pdf
from tests import files
from tests.test_api import client
from tests.test_reader import ReaderCase, saved

LINE = "O pano de boca subia devagar, e a plateia do teatro esperava em silencio pela primeira cena."
CAPTION = "Figura 1. O palco do teatro visto da plateia, em 1860."


def text(page, y, lines=6, x=50):
    for n in range(lines):
        page.insert_text((x, y + 13 * n), LINE[:80], fontsize=9)


def book() -> bytes:
    """An image, a drawing, a scan, a drawing on its side with its caption, and what only looks like a caption."""
    doc = pymupdf.open()
    new = lambda: doc.new_page(width=420, height=600)
    image = files.png(300, 200)

    page = new()  # 1: two strips of one image, and another image far from them
    text(page, 60)
    page.insert_image(pymupdf.Rect(60, 200, 360, 300), stream=image, keep_proportion=False)
    page.insert_image(pymupdf.Rect(60, 300, 360, 400), stream=image, keep_proportion=False)
    page.insert_text((60, 420), CAPTION, fontsize=8)
    page.insert_text((60, 430), "Acervo da Sociedade Dramatica.", fontsize=8)
    text(page, 460, 5)
    page.insert_image(pymupdf.Rect(180, 540, 240, 590), stream=image, keep_proportion=False)

    page = new()  # 2: a chart, under its title
    text(page, 60)
    page.insert_text((60, 160), "Grafico 2", fontsize=9)
    page.insert_text((60, 172), "Entradas vendidas por ano", fontsize=9)
    page.draw_rect(pymupdf.Rect(80, 200, 330, 380), width=1)
    page.draw_line((80, 380), (330, 210), width=1)
    page.insert_text((100, 396), "1850", fontsize=8)
    page.insert_text((300, 396), "1860", fontsize=8)
    page.insert_text((62, 300), "50", fontsize=8)  # so little ink that only the words say it is of the chart
    page.insert_text((60, 420), "Fonte: livro de contas do teatro.", fontsize=8)
    text(page, 450)

    drawn = new()  # 3: page 1 as a scan, with its text over the picture
    drawn.insert_image(drawn.rect, stream=doc[0].get_pixmap(dpi=100).tobytes("png"))
    text(drawn, 60)
    drawn.insert_text((60, 420), CAPTION, fontsize=8, render_mode=3)
    text(drawn, 460, 5)

    page = new()  # 4: on its side, read upwards
    page.draw_rect(pymupdf.Rect(80, 100, 300, 500), width=1)
    page.draw_line((80, 100), (300, 500), width=1)
    page.insert_text((330, 480), "Mapa 3. Os teatros da cidade em 1860, segundo a planta da Camara.", fontsize=8, rotate=90)

    page = new()  # 5: a paragraph that begins with the name of a figure, and a table
    text(page, 60)
    page.insert_text((50, 60 + 13 * 6), "Figura 1 mostra o palco do teatro, como ele era antes do incendio de 1866.", fontsize=9)
    page.insert_text((50, 200), "Tabela 1. Atores da companhia", fontsize=9)
    page.draw_rect(pymupdf.Rect(50, 215, 300, 330), width=1)

    page = new()  # 6: a list
    for n in range(8):
        page.insert_text((50, 100 + 40 * n), f"Figura {n + 1}. O palco do teatro {'.' * 40} {20 + n}", fontsize=9)
        page.draw_rect(pymupdf.Rect(50, 105 + 40 * n, 370, 106 + 40 * n))
    return doc.tobytes()


class TestFigures(ReaderCase):
    def setUp(self):
        super().setUp()
        self.file = saved(book(), ".pdf")
        self.pages = read_pdf(self.file)["pages"]

    def of(self, num):
        page = self.pages[num - 1]
        return [(page.text[slice(*f["caption"])], [round(v) for v in f["box"]], f["turn"]) for f in pdf_pictures.pictures(self.file, page)]

    def near(self, box, expected, by=4):
        self.assertTrue(all(abs(a - b) <= by for a, b in zip(box, expected)), (box, expected))

    def test_an_image_of_the_file(self):
        [(caption, box, turn)] = self.of(1)
        self.assertEqual((caption, turn), (CAPTION + "\nAcervo da Sociedade Dramatica.", 0))
        self.near(box, [60, 200, 360, 400], 1)

    def test_a_chart_drawn_under_its_title(self):
        [(caption, box, _)] = self.of(2)
        self.assertEqual(caption, "Grafico 2\nEntradas vendidas por ano")
        self.near(box, [62, 200, 330, 396])

    def test_a_scan(self):
        [(caption, box, _)] = self.of(3)
        self.assertEqual(caption, CAPTION)
        self.near(box, [60, 200, 360, 400])

    def test_one_on_its_side(self):
        [(caption, box, turn)] = self.of(4)
        self.assertEqual((caption[:7], turn), ("Mapa 3.", 1))
        self.near(box, [80, 100, 300, 500])

    def test_what_is_no_caption_of_a_figure(self):
        self.assertEqual((self.of(5), self.of(6)), ([], []))

    def test_what_has_the_caption_has_the_figure(self):
        self.read_again(book())

        def passage(num, words):
            text = self.call("GET", f"/api/documents/{self.doc}/pages/{num}")["text"]
            return {"start": [num, text.index(words)], "end": [num, text.index(words) + len(words)]}

        cited = {"document_id": self.doc, "cited_kind": "archive", "cited_author_name": "Museu do Teatro", "cited_title": "O palco"}
        cite = lambda *where: f"c{self.call('POST', f'/api/works/{self.id}/citations', {**cited, **passage(*where)})['changed'][0]['id']}"
        ids = [cite(1, "visto da plateia"), cite(4, "Os teatros da cidade"), cite(1, "a plateia do teatro"), cite(5, "Figura 1 mostra")]
        text = self.call("GET", f"/api/documents/{self.doc}/pages/1")["text"]
        through = {**cited, "start": [1, text.index("O pano")], "end": [1, len(text)]}
        ids.append(f"c{self.call('POST', f'/api/works/{self.id}/citations', through)['changed'][0]['id']}")  # it goes through the caption, and is not about it
        at = json.dumps({"pageIndex": 1, "rects": [[58, 426, 200, 437]]})  # as Zotero writes it, from the foot of the page
        with db.db_session() as conn:
            ids.append(f"h{conn.execute('INSERT INTO highlights (document_id, zotero_key, kind, text, page_num, position_json) VALUES (?, ?, ?, ?, ?, ?)', (self.doc, 'GRAFICO2', 'highlight', 'Entradas vendidas por ano', 2, at)).lastrowid}")
        found = self.call("POST", "/api/figures", {"ids": ids})
        self.assertEqual({i: [f["page"] for f in v["figures"]] for i, v in found.items()}, {ids[0]: [1], ids[1]: [4], ids[5]: [2]})

        figure = found[ids[1]]["figures"][0]
        self.assertGreater(figure["width"], figure["height"], "it is shown so that it can be read")
        picture = client().get(f"/api/documents/{self.doc}/pages/4/figure", params={"box": figure["box"], "turn": figure["turn"], "width": 800})
        with pymupdf.open(stream=picture.content) as drawn:
            wide, tall = drawn[0].rect.br
        self.assertAlmostEqual(wide / tall, figure["width"] / figure["height"], delta=0.02)
        self.call("GET", f"/api/documents/{self.doc}/pages/1/figure?box=1&box=2", status=422)

    def test_the_user_says_where_the_figure_is(self):
        self.read_again(book())

        def passage(num, words, upto=None):
            text = self.call("GET", f"/api/documents/{self.doc}/pages/{num}")["text"]
            return {"start": [num, text.index(words)], "end": [num, text.index(upto or words) + len(upto or words)]}

        def cite(*where):
            cited = {"document_id": self.doc, "cited_kind": "archive", "cited_author_name": "Museu do Teatro", "cited_title": "O palco"}
            return f"c{self.call('POST', f'/api/works/{self.id}/citations', {**cited, **passage(*where)})['changed'][0]['id']}"

        def shown(item):
            found = self.call("POST", "/api/figures", {"ids": [item]}).get(item)
            return found and [(f["page"], f["box"], bool(f["part"]), f["automatic"]) for f in found["figures"]]

        def say(item, status=200, **more):
            return self.call("PUT", "/api/figures", {"id": item, **more}, status)

        # One that the program found: moved, taken off, drawn again, and as it was. What cites the same caption follows.
        whole, part = cite(1, CAPTION), cite(1, "visto da plateia")
        first = shown(whole)
        self.assertEqual(first[0][2:], (False, False))
        caption = [1, self.call("POST", "/api/figures", {"ids": [whole]})[whole]["figures"][0]["caption"][0]]
        say(whole, caption=caption, area={"page": 1, "box": [100, 200, 9999, 300]})
        self.assertEqual((shown(whole), shown(part)), ([(1, [100, 200, 420, 300], True, True)],) * 2)
        left = say(part, caption=caption)
        self.assertEqual((left[part]["figures"], left[part]["left_out"], shown(whole)), ([], caption, []))
        say(whole, area={"page": 2, "box": [10, 10, 60, 60]})  # it goes to the caption, and not to the passage alone
        self.assertEqual(shown(part), [(2, [10, 10, 60, 60], True, True)])
        say(whole, caption=caption, automatic=True)
        self.assertEqual((shown(whole), shown(part)), (first, first))

        say(whole, caption=caption, more=True, area={"page": 2, "box": [10, 10, 60, 60]})  # and what the program found is the first part
        self.assertEqual([(p, own) for p, _, own, _ in shown(part)], [(1, True), (2, True)])
        self.assertEqual(shown(part)[0][1], first[0][1])
        say(whole, caption=caption, automatic=True)
        self.assertEqual(shown(whole), first)

        # A table, which is not looked for: only what is mostly the same passage has it.
        table, title, page = cite(5, "Tabela 1. Atores da companhia"), cite(5, "Tabela 1. Atores"), cite(5, "O pano", "Atores da companhia")
        self.assertEqual((shown(table), say(table, automatic=True)), (None, {}))
        say(table, area={"page": 5, "box": [50, 215, 300, 330]})
        self.assertEqual((shown(table), shown(title), shown(page)), ([(5, [50, 215, 300, 330], True, False)],) * 2 + (None,))
        # It goes on in the next page, and one of its parts is moved and then taken off.
        at = [5, passage(5, "Tabela 1.")["start"][1]]
        say(table, caption=at, more=True, area={"page": 6, "box": [50, 60, 300, 90]})
        parts = [f["part"] for f in say(table, caption=at, more=True, area={"page": 6, "box": [50, 90, 300, 120]})[table]["figures"]]
        parts = [f["part"] for f in say(table, caption=at, part=parts[1], area={"page": 6, "box": [50, 60, 300, 95]})[table]["figures"]]
        self.assertEqual([(p, b[1:4:2]) for p, b, *_ in shown(title)], [(5, [215, 330]), (6, [60, 95]), (6, [90, 120])])
        parts = [f["part"] for f in say(table, caption=at, part=parts[1])[table]["figures"]]
        self.assertEqual([p for p, *_ in shown(table)], [5, 6])
        say(table, 400, caption=at, part=999999)
        say(table, caption=at, part=parts[1])
        # The text of the page is a little off after a new reading, and then has it no more.
        with db.db_session() as conn:
            conn.execute("UPDATE figure_areas SET start_pos = start_pos - 7, end_pos = end_pos - 7")
        self.assertEqual(len(shown(table)), 1)
        self.assertEqual(say(table, caption=at), {})
        with db.db_session() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM figure_areas").fetchone()[0], 0)

        # One on its side is read as its caption.
        side = cite(4, "Os teatros da cidade")
        begins = self.call("POST", "/api/figures", {"ids": [side]})[side]["figures"][0]["caption"][0]
        self.assertEqual(say(side, caption=[4, begins], area={"page": 4, "box": [80, 100, 300, 300]})[side]["figures"][0]["turn"], 1)

        say(table, 400, area={"page": 5, "box": [50, 215, 55, 330]})
        say(table, 400, area={"page": 99, "box": [50, 215, 300, 330]})
        say(table, 400, caption=[5, 3], area={"page": 5, "box": [50, 215, 300, 330]})
        say("c999999", 400, area={"page": 5, "box": [50, 215, 300, 330]})


class TestDrawnInTheTablet(ReaderCase):
    """What the tablet writes in `figures`, beside its requests."""

    def setUp(self):
        super().setUp()
        change = mock.patch.object(tablet, "KNOWN", Path(tempfile.mkdtemp(dir=db.DATA_DIR)) / "tablet.json")
        change.start()
        self.addCleanup(change.stop)
        self.read_again(book())
        with db.db_session() as conn:
            self.about = {"title": "O palco", "attachment": "", "size": documents.size_of(conn.execute("SELECT * FROM documents WHERE id = ?", (self.doc,)).fetchone())}

    def cite(self, num, words):
        text = self.text(num)
        cited = {"document_id": self.doc, "cited_kind": "archive", "cited_author_name": "Museu do Teatro", "cited_title": "O palco"}
        where = {"start": [num, text.index(words)], "end": [num, text.index(words) + len(words)]}
        return f"c{self.call('POST', f'/api/works/{self.id}/citations', {**cited, **where})['changed'][0]['id']}"

    def text(self, num):
        return self.call("GET", f"/api/documents/{self.doc}/pages/{num}")["text"]

    def shown(self, item):
        found = self.call("POST", "/api/figures", {"ids": [item]}).get(item)
        return found and [(f["page"], f["box"], f["automatic"]) for f in found["figures"]]

    def said(self, num, words, areas, at, **more):
        start = self.text(num).index(words)
        return {"about": self.about, "caption": [[num, start], [num, start + len(words)]], "text": words, "areas": areas and [{"page": p, "box": b} for p, b in areas], "at": f"2099-01-01T{at}:00.000Z", **more}

    def say(self, *figures, status=200):
        return self.call("POST", "/api/tablet/requests", {"format": 1, "at": "2099-01-02T00:00:00Z", "requests": [], "figures": figures}, status)

    def take(self):
        done = self.call("POST", "/api/tablet/requests/apply")
        return done["framed"], done["unplaced"]

    def waits(self):
        now = self.call("GET", "/api/tablet")
        return now["figures"], now["figures_nowhere"]

    def test_of_the_two_sides_the_last_one_counts(self):
        item, words = self.cite(1, CAPTION), CAPTION + "\nAcervo da Sociedade Dramatica."
        first = self.shown(item)
        self.assertEqual(self.say(self.said(1, words, [(1, [10, 10, 9999, 90]), (2, [20, 20, 80, 80])], "10:00"))["figures"], 1)
        self.assertEqual((self.shown(item), self.waits()), (first, (1, 0)), "bringing it changes nothing")
        self.assertEqual((self.take(), self.waits()), ((1, 0), (0, 0)))
        self.assertEqual(self.shown(item), [(1, [10, 10, 420, 90], True), (2, [20, 20, 80, 80], True)])

        caption = [1, self.text(1).index(CAPTION)]
        with mock.patch.object(reviewing, "moment", return_value="2099-01-01T11:00:00.000Z"):
            self.call("PUT", "/api/figures", {"id": item, "caption": caption, "area": {"page": 1, "box": [50, 50, 100, 100]}})
        # The tablet says it all again, until a package tells it that it was heard.
        self.say(self.said(1, words, [(1, [10, 10, 90, 90])], "10:00"))
        self.assertEqual((self.take(), self.shown(item)[0][1]), ((0, 0), [50, 50, 100, 100]))
        self.say(self.said(1, words, [], "12:00"))
        self.assertEqual((self.take(), self.shown(item)), ((1, 0), []))
        self.say(self.said(1, words, None, "13:00"))
        self.assertEqual((self.take(), self.shown(item)), ((1, 0), first))
        # The clock of this computer is behind that of the tablet, and what is done here now is still the last word.
        self.call("PUT", "/api/figures", {"id": item, "caption": caption, "area": {"page": 1, "box": [50, 50, 100, 100]}})
        self.assertEqual((self.take(), self.shown(item)[0][1]), ((0, 0), [50, 50, 100, 100]))

    def test_a_passage_that_is_no_caption(self):
        words = "Tabela 1. Atores da companhia"
        item = self.cite(5, words)
        self.say(self.said(5, words, [(5, [50, 215, 300, 330])], "10:00", alone=True))
        self.assertEqual((self.take(), self.shown(item)), ((1, 0), [(5, [50, 215, 300, 330], False)]))
        self.say(self.said(5, words, [], "11:00", alone=True))
        self.assertEqual((self.take(), self.shown(item), self.waits()), ((1, 0), None, (0, 0)))

    def test_one_on_its_side_is_read_as_its_caption(self):
        item = self.cite(4, "Os teatros da cidade")
        found = self.call("POST", "/api/figures", {"ids": [item]})[item]["figures"][0]
        self.say(self.said(4, self.text(4)[slice(*found["caption"])], [(4, [80, 100, 300, 300])], "10:00"))
        self.take()
        self.assertEqual(self.call("POST", "/api/figures", {"ids": [item]})[item]["figures"][0]["turn"], found["turn"])

    def test_it_is_put_where_its_caption_is_now(self):
        words = "Tabela 1. Atores da companhia"
        item, moved = self.cite(5, words), self.said(5, words, [(5, [50, 215, 300, 330])], "10:00", alone=True)
        moved["caption"] = [[n, at - 7] for n, at in moved["caption"]]
        gone = {**self.said(5, words, [(5, [50, 215, 300, 330])], "10:01"), "text": "Tabela 9. Outra coisa"}
        away = {**moved, "about": {**self.about, "attachment": "ELSEWHER"}}
        self.assertEqual(self.say(moved, gone, away)["figures_nowhere"], 1)
        self.assertEqual((self.waits(), self.take(), self.waits()), ((2, 1), (1, 1), (0, 1)))
        self.assertEqual(self.shown(item), [(5, [50, 215, 300, 330], False)])

    def test_one_that_is_not_as_it_should_is_refused(self):
        good = self.said(1, CAPTION, [(1, [10, 10, 90, 90])], "10:00")
        for bad in ({"at": "ontem"}, {"areas": [{"page": 1, "box": [1, 2, 3]}]}, {"text": ""}):
            self.say({**good, **bad}, status=400)


if __name__ == "__main__":
    unittest.main()
