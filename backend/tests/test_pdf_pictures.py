"""The figures of a PDF, found by their captions, over invented pages."""

import json
import unittest

import pymupdf

from app import db
from app.services import pdf_pictures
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
        address = f"/api/documents/{self.doc}/pages/4/figure?at={figure['caption'][0]}&width=800"
        with pymupdf.open(stream=client().get(address).content) as drawn:
            wide, tall = drawn[0].rect.br
        self.assertAlmostEqual(wide / tall, figure["width"] / figure["height"], delta=0.02)
        self.call("GET", f"/api/documents/{self.doc}/pages/1/figure?at=0", status=400)


if __name__ == "__main__":
    unittest.main()
