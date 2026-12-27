"""The pictures of an EPUB: where each one is in the text, its size and its bytes, over an invented one."""

import json
import struct
import unittest

from app import db
from app.services import epub_address, epub_pictures
from app.services.documents import resolve_document
from app.services.epub import read_epub
from tests import files
from tests.files import png
from tests.test_api import client
from tests.test_reader import ReaderCase, saved


JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF" + bytes(11) + b"\xff\xc2\x00\x11\x08" + struct.pack(">HH", 90, 640) + bytes(20)  # only as much as says its size
SVG = b'<?xml version="1.0"?><svg xmlns="x" width="100%" viewBox="0 0 320.4 200"><path/></svg>'
BODY = """<p><img src="i/capa.png" alt="Capa"/></p><p>Primeiro parágrafo.</p>
<div><img src="i/mapa%20do%20arco.jpg" width="320"/></div><p>Um sinal <img src="i/sinal.png"/> na linha, e fim.</p>
<p>Uma grande <img src="i/capa.png"/> no meio.</p><p><img src="i/letra.png" alt="image"/>ra uma vez.</p>
<p><img src="i/nada.png"/><img src="i/ponto.png"/><img src="i/texto.png"/></p><svg><image xlink:href="i/desenho.svg"/></svg>"""
IMAGES = {"i/capa.png": png(300, 400), "i/mapa do arco.jpg": JPEG, "i/sinal.png": png(30, 20), "i/letra.png": png(40, 40), "i/ponto.png": png(1, 1), "i/texto.png": b"not a picture", "i/desenho.svg": SVG}


class TestPictures(unittest.TestCase):
    def of(self, chapters, **more):
        file = saved(files.epub(chapters, more={**IMAGES, **more.pop("more", {})}, **more), ".epub")
        self.pages = read_epub(file)["pages"]
        return file, [epub_pictures.pictures(file, p.num, p.text) for p in self.pages]

    def test_each_one_is_where_the_book_has_it(self):
        _, found = self.of({"c": BODY, "capa": '<div><img src="i/capa.png"/></div>', "n": "<p>Sem nenhuma.</p>"})
        text = self.pages[0].text
        self.assertEqual([(text[p["at"]:p["at"] + 9], p["width"], p["height"], p["inline"], p["alt"]) for p in found[0]], [
            ("Primeiro ", 300, 400, False, "Capa"),
            ("Um sinal ", 320, 45, False, ""),  # of the height that goes with the width asked for
            (" na linha", 30, 20, True, ""),
            ("ra uma ve", 300, 400, False, ""),  # a large one in a line goes after its paragraph
            ("ra uma ve", 40, 40, True, ""),
            ("", 320, 200, False, ""),
        ])
        self.assertEqual([(p["at"], p["width"]) for p in found[1]], [(0, 300)], "a chapter that is only a picture")
        self.assertEqual(found[2], [])

    def test_the_style_sheet_says_how_wide(self):
        css = b"""@import "outra.css"; /* img { width: 1px } */ img.metade, .outra { width: 50%; } .quadro img { width: 1em } .quadro > img { width: 10em }
            #uma { width: 48px } img { max-width: 100% } @media print { img { width: 9px } } @media screen { .tela { width: 64px } } .forte { width: 80px !important }"""
        cases = {
            'class="metade"': 288, 'class="importada"': 32, 'id="uma" class="metade"': 48, 'class="tela"': 64, 'width="150"': 150, "": 300,
            'style="width: 96px" class="metade"': 96, 'style="width: 96px" class="forte"': 80, 'class="metade" width="150"': 288,
        }
        body = "".join(f'<p><img src="i/capa.png" {said}/></p>' for said in cases)
        body += '<div class="quadro"><img src="i/capa.png"/></div><div class="quadro"><p><img src="i/capa.png"/></p></div>'
        body += '<div style="width: 25%"><img src="i/capa.png" style="width: 100%"/></div><p><img src="i/capa.png" style="width: 100%"/></p>'
        _, [found] = self.of({"c": body + "<p>Fim.</p>"}, head='<link rel="stylesheet" href="livro.css"/>', more={"livro.css": css, "outra.css": b".importada { width: 2em }"})
        self.assertEqual([p["width"] for p in found], [*cases.values(), 160, 16, 144, 576])
        self.assertEqual((found[0]["width"], found[0]["height"]), (288, 384), "the height follows")

    def captions(self, body):
        _, [found] = self.of({"c": body})
        text = self.pages[0].text
        return [p["caption"] and text[slice(*p["caption"])] for p in found]

    def test_the_caption_is_what_the_book_marks_as_one(self):
        image, small = '<img src="i/capa.png"/>', '<img src="i/sinal.png"/>'
        cases = [
            (f'<div class="figure">{image}<p class="figurecaption"><span>1.</span> O palco.</p></div><p>Texto.</p>', ["1. O palco."]),
            (f"<figure>{image}<figcaption><p>O palco.</p><p>Fonte: a autora.</p></figcaption></figure><p>Texto.</p>", ["O palco.\nFonte: a autora."]),
            (f'<p>{image}</p><p class="legenda">O palco.</p><p class="legenda-fonte">Fonte: a autora.</p><p>Texto.</p>', ["O palco.\nFonte: a autora."]),
            (f"<p>{image}</p><p>Figura 3. O palco.</p><p>Texto.</p>", ["Figura 3. O palco."]),  # only its words say it
            (f'<p>{image}</p><p>{image}</p><p class="fig-cap">Os dois palcos.</p>', ["Os dois palcos."] * 2),
            (f'<p>{image}</p><p class="caption">Um.</p><p>{image}</p><p class="caption">Dois.</p>', ["Um.", "Dois."]),
            (f'<p class="caption">Um.</p><p>{image}</p><p class="caption">Dois.</p><p>{image}</p><p>Texto.</p>', ["Um.", "Dois."]),  # those that come before
            (f'<p>Tabela 1. A bilheteria.</p><p>{image}</p><p>Texto.</p>', ["Tabela 1. A bilheteria."]),
            (f'<figure><figcaption>Um.</figcaption>{image}</figure><p class="caption">Outra coisa.</p>', ["Um."]),  # that of its own box
            (f"<p>Texto.</p><p>{image}</p><p>Figurava no palco.</p>", [None]),
            (f'<p>{image}</p><p><span class="small-cap">O palco</span> abriu.</p>', [None]),
            (f"<p>{image}</p><p>Figura 3 {'mostra o palco ' * 50}.</p>", [None]),  # a paragraph that speaks of it
            (f'<p>{small}</p><p class="caption">Um enfeite.</p>', [None]),
            (f"<p>Texto.</p><p>{image}</p>", [None]),
        ]
        for body, expected in cases:
            self.assertEqual(self.captions(body), expected, body)

    def test_a_text_that_is_not_the_one_read_has_none(self):
        file, [found] = self.of({"c": BODY})
        self.assertTrue(found)
        self.assertEqual(epub_pictures.pictures(file, 1, "Outro texto."), [])
        self.assertEqual(epub_pictures.pictures(file, 7, ""), [])
        file.write_bytes(b"not an EPUB")
        self.assertEqual(epub_pictures.pictures(file, 1, self.pages[0].text), [])
        file.unlink()
        self.assertEqual(epub_pictures.pictures(file, 1, self.pages[0].text), [])

    def test_the_size_of_each_kind(self):
        vp8x = b"RIFF\x00\x00\x00\x00WEBPVP8X" + bytes(8) + (799).to_bytes(3, "little") + (599).to_bytes(3, "little")
        self.assertEqual([epub_pictures.size_of(d) for d in (JPEG, SVG, b"GIF89a" + struct.pack("<HH", 7, 9), vp8x, b"", b"\xff\xd8\xff", b"<!-- <a> -->" + SVG, b"<html>" + SVG)],
                         [("jpg", 640, 90), ("svg", 320, 200), ("gif", 7, 9), ("webp", 800, 600), None, None, ("svg", 320, 200), None])


class TestInTheReader(ReaderCase):
    def picture(self, name):
        return client().get(f"/api/documents/{self.doc}/picture", params={"name": name})

    def test_the_page_says_them_and_the_program_gives_their_bytes(self):
        self.assertEqual(self.call("GET", f"/api/documents/{self.doc}/pages/1")["pictures"], [], "a PDF has none")
        self.assertEqual(self.picture("O/i/capa.png").status_code, 404)
        self.become_epub()
        with db.db_session() as conn:
            file = resolve_document(conn, conn.execute("SELECT * FROM documents WHERE id = ?", (self.doc,)).fetchone())
        self.read_again(files.epub({"c": BODY}, more=IMAGES))
        page = self.call("GET", f"/api/documents/{self.doc}/pages/1")
        self.assertEqual({p["name"] for p in page["pictures"]}, {f"O/{n}" for n in IMAGES} - {"O/i/ponto.png", "O/i/texto.png"})
        for name, kind in (("O/i/capa.png", "image/png"), ("O/i/mapa do arco.jpg", "image/jpeg"), ("O/i/desenho.svg", "image/svg+xml")):
            r = self.picture(name)
            self.assertEqual((r.status_code, r.headers["content-type"], r.content), (200, kind, IMAGES[name[2:]]))
            self.assertIn("sandbox", r.headers["content-security-policy"], "a drawing opened alone runs nothing")
        for name in ("O/c.xhtml", "O/i/texto.png", "O/i/nada.png", "../meu_acervo.db"):
            self.assertEqual(self.picture(name).status_code, 400, name)
        file.unlink()
        self.assertEqual(self.picture("O/i/capa.png").status_code, 404)

    def test_what_has_the_caption_has_the_picture(self):
        self.become_epub()
        self.read_again(files.epub({"c": '<p>O teatro abriu cedo.</p><p><img src="i/capa.png"/></p><p class="caption">1. O palco vazio.</p><p>E fechou.</p>', "d": "<p>Mais nada.</p>"}, more=IMAGES))
        text = self.call("GET", f"/api/documents/{self.doc}/pages/1")["text"]

        def passage(words):
            start = text.index(words)
            return {"start": [1, start], "end": [1, start + len(words)]}

        cited = {"document_id": self.doc, "cited_kind": "archive", "cited_author_name": "Museu do Teatro", "cited_title": "O palco vazio"}
        ids = {}
        for words in ("O palco", "O teatro abriu", "E fechou"):
            ids[words] = f"c{self.call('POST', f'/api/works/{self.id}/citations', {**cited, **passage(words)})['changed'][0]['id']}"
        with db.db_session() as conn:
            file = resolve_document(conn, conn.execute("SELECT * FROM documents WHERE id = ?", (self.doc,)).fetchone())
            for n, (kind, words) in enumerate((("highlight", "cedo.\n1. O"), ("underline", "vazio"), ("highlight", "teatro"), ("note", "palco"))):
                at = passage(words)
                cfi = epub_address.section(file, 1).address(text, at["start"][1], at["end"][1]).cfi
                key = f"FIGURA0{n}"
                ids[key] = f"h{conn.execute('INSERT INTO highlights (document_id, zotero_key, kind, text, position_json) VALUES (?, ?, ?, ?, ?)', (self.doc, key, kind, words, json.dumps({'value': cfi}))).lastrowid}"
        found = self.call("POST", "/api/figures", {"ids": [*ids.values(), "h999999", "c999999"]})
        self.assertEqual({k for k, i in ids.items() if i in found}, {"O palco", "FIGURA00", "FIGURA01"})
        self.assertEqual(len(found), 3)
        self.assertEqual([(f["document_id"], [p["name"] for p in f["figures"]]) for f in found.values()], [(self.doc, ["O/i/capa.png"])] * 3)
        self.call("POST", "/api/figures", {"ids": ["x1"]}, 422)
        file.unlink()
        self.assertEqual(self.call("POST", "/api/figures", {"ids": list(ids.values())}), {})


if __name__ == "__main__":
    unittest.main()
