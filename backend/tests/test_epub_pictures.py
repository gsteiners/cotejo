"""The pictures of an EPUB: where each one is in the text, its size and its bytes, over an invented one."""

import struct
import unittest
import zlib

from app import db
from app.services import epub_pictures
from app.services.documents import resolve_document
from app.services.epub import read_epub
from tests import files
from tests.test_api import client
from tests.test_reader import ReaderCase, saved


def png(width: int, height: int) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\0" + bytes(width) for _ in range(height))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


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


if __name__ == "__main__":
    unittest.main()
