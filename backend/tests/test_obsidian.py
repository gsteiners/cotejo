"""The note of a work in Obsidian, in a vault made for the tests."""

import json
import re
import shutil
import unittest
from pathlib import Path
from unittest import mock

import pymupdf

from app import db, language
from app.services import highlights, markdown, note_html, obsidian, reading_notes
from tests.test_highlights import HighlightCase

VAULT = db.DATA_DIR / "vault"
FOLDER = VAULT / "Leituras"


class TestMarkdown(unittest.TestCase):
    def test_a_passage_is_only_text(self):
        for text, written in {
            "um *dois* _três_ e quatro_cinco": r"um \*dois\* \_três\_ e quatro_cinco",
            "[[nota]] <b> `x` 50%": r"\[\[nota\]\] \<b> \`x\` 50%",
            "%% oculto %% ==cor== ~~não~~ R$ 5": r"\%\% oculto \%\% \=\=cor\=\= \~\~não\~\~ R\$ 5",
            "#tema e n# 5 ^ABCD2345": r"\#tema e n# 5 \^ABCD2345",
            "- item\n1. dois\n# três\n> quatro\n1990 cinco": "\\- item\n1\\. dois\n\\# três\n\\> quatro\n1990 cinco",
            "em https://a.org/b_c_*d ali": "em https://a.org/b_c_*d ali",
            "a &amp; b & c": r"a \&amp; b & c",
            "<!-- /cotejo -->": r"\<!-- /cotejo -->",
        }.items():
            self.assertEqual(markdown.escape(text), written)

    def test_a_note_of_zotero(self):
        html = note_html.clean(
            '<h1>O palco</h1><p>Um <strong>dois </strong><em>três</em><br>- quatro <a href="https://a.org/b_(c)">cinco</a> <u>seis</u></p>'
            '<ul><li>a<ul><li>b</li></ul></li><li>c</li></ul><ol start="3"><li>d</li><li>e</li></ol><blockquote><p>f</p><p>g</p></blockquote><hr><table><tr><td>h*</td></tr></table><pre>i\nj</pre>', show=True).html
        self.assertEqual(markdown.from_html(html, 2), "\n\n".join((
            "### O palco", "Um **dois** *três*  \n\\- quatro [cinco](https://a.org/b_%28c%29) <u>seis</u>", "- a\n  - b\n- c", "3. d\n4. e", "> f\n>\n> g", "---",
            "<table><tbody><tr><td>h*</td></tr></tbody></table>", "```\ni\nj\n```",
        )))


class VaultCase(HighlightCase):
    """A vault with a folder for the notes, and a work with four highlights: a plain one, one with a comment, one with a code and an essential one."""

    def setUp(self):
        super().setUp()
        shutil.rmtree(VAULT, ignore_errors=True)
        (VAULT / ".obsidian").mkdir(parents=True)
        FOLDER.mkdir()
        self.addCleanup(shutil.rmtree, VAULT, True)
        self.addCleanup(self.setting, "")
        self.setting(str(FOLDER))
        self.doc_id = self.doc("FILE0020")
        with db.db_session() as conn:
            self.id = conn.execute("SELECT work_id FROM documents WHERE id = ?", (self.doc_id,)).fetchone()[0]
            conn.execute("UPDATE documents SET outline_json = ? WHERE id = ?", (json.dumps([[1, "Primeiro ato", 1], [2, "A *cena*", 2], [1, "Segundo ato", 3]]), self.doc_id))
        self.plain = self.mark("FILE0020", "A frase de número 1")
        self.said = self.mark("FILE0020", "como mostrou Prado", comment="ver [isto]\n- e isto")
        self.coded = self.mark("FILE0020", "como mostrou Dias", 2)
        self.call("POST", "/api/highlight-codes", {"ids": [self.coded["id"]], "add": ["teatro/palco"]})
        self.last = self.mark("FILE0020", "como mostrou Reis", 3)
        self.call("POST", "/api/highlights/essential", {"ids": [self.last["id"]], "on": True})

    def setting(self, folder):
        with db.db_session() as conn:
            conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('obsidian_dir', ?)", (folder,))

    def look(self, status=200):
        return self.call("GET", f"/api/works/{self.id}/obsidian", status=status)

    def chosen(self):
        return [m["zotero_key"] for m in self.look()["marks"] if m["chosen"]]

    def write(self, keys=None, status=200, **more):
        return self.call("POST", f"/api/works/{self.id}/obsidian", {"keys": self.chosen() if keys is None else keys, **more}, status=status)

    def keys(self, *marks):
        return [m["zotero_key"] for m in marks]

    def file(self):
        files = [f for f in FOLDER.rglob("*") if f.is_file()]
        self.assertEqual(len(files), 1, "nothing is left beside the note")
        return files[0]

    def text(self):
        return self.file().read_bytes().decode("utf-8")

    def save(self, text):
        self.file().write_bytes(text.encode("utf-8"))


class TestNote(VaultCase):
    def test_without_a_folder_there_is_nothing(self):
        self.assertTrue(self.call("GET", "/api/bootstrap")["obsidian"])
        self.setting("")
        self.assertFalse(self.call("GET", "/api/bootstrap")["obsidian"])
        self.assertIn("Configurações", self.look(status=400)["detail"])
        self.write([], status=400)

    def test_the_folder_must_be_in_a_vault(self):
        self.assertEqual(self.call("POST", "/api/settings", {"obsidian_dir": f'"{FOLDER}"'})["obsidian_dir"], str(FOLDER))
        self.assertIn("cofre", self.call("POST", "/api/settings", {"obsidian_dir": str(db.DATA_DIR)}, status=400)["detail"])
        self.call("POST", "/api/settings", {"obsidian_dir": str(VAULT / "nada")}, status=400)
        self.assertEqual(self.call("GET", "/api/settings")["obsidian_dir"], str(FOLDER))
        with mock.patch.dict("os.environ", {"COTEJO_OBSIDIAN_DIR": ""}):
            self.assertFalse(self.call("GET", "/api/bootstrap")["obsidian"], "a copy of the program does not write in the vault of the user")

    def test_what_goes_by_itself(self):
        found = self.look()
        self.assertEqual((found["note"], found["folder"], found["gone"]), (None, "Leituras", 0))
        self.assertEqual([m["zotero_key"] for m in found["marks"] if m["usual"]], self.keys(self.said, self.coded, self.last))
        self.assertEqual(self.chosen(), self.keys(self.said, self.coded, self.last))
        with db.db_session() as conn:
            conn.execute("UPDATE highlights SET embedded = 1 WHERE zotero_key = ?", (self.said["zotero_key"],))
        self.assertEqual(self.chosen(), self.keys(self.coded, self.last), "its key would change")

    def test_the_note(self):
        answer = self.write()
        self.assertTrue(answer["wrote"])
        self.assertTrue(answer["note"]["url"].startswith("obsidian://open?path="))
        text = self.text()
        self.assertTrue(text.startswith("---\n") and f'zotero: "{self.key_of_work()}"\n---\n\n<!-- cotejo {self.key_of_work()} ' in text, text)
        headings = re.findall(r"^#+ .*", text, re.M)
        self.assertEqual(headings, ["## Destaques", "### Primeiro ato", r"#### A \*cena\*", "### Segundo ato"])
        key = self.said["zotero_key"]
        passage = text[text.index("> “como mostrou Prado”"):text.index(f"^{key}")]
        self.assertIn("\n>\n> **Comentário:** ver \\[isto\\]\n> \\- e isto\n>\n> [Abrir no Cotejo](http://", passage)
        self.assertIn(f"/#/leitor?destaque={key}&arquivo=FILE0020&p=1) · [Abrir no Zotero](zotero://open-pdf/library/items/FILE0020?page=1&annotation={key})\n\n", passage)
        self.assertIn("**Códigos:** teatro/palco", text)
        self.assertNotIn(self.plain["zotero_key"], text)
        self.assertEqual(self.look()["note"]["name"], self.file().stem)

    def key_of_work(self):
        with db.db_session() as conn:
            return conn.execute("SELECT zotero_key FROM works WHERE id = ?", (self.id,)).fetchone()[0]

    def test_twice_changes_nothing_and_what_the_user_wrote_stays(self):
        self.write()
        text = self.text()
        before = self.file().stat().st_mtime_ns
        self.assertFalse(self.write()["wrote"])
        self.assertEqual((self.text(), self.file().stat().st_mtime_ns), (text, before))
        head, rest = text.split("<!-- cotejo ", 1)
        mine = head.replace("zotero:", "tags: [teatro]\nzotero:") + "Antes.\n\n<!-- cotejo " + rest + "\n# Depois\n\n- [[outra nota]]  \n"
        self.save(mine)
        self.assertFalse(self.write()["wrote"])
        self.assertEqual(self.text(), mine)
        self.assertTrue(self.write(self.keys(self.plain, self.said))["wrote"])
        now = self.text()
        self.assertTrue(now.startswith(head.replace("zotero:", "tags: [teatro]\nzotero:") + "Antes.\n\n<!-- cotejo ") and now.endswith("-->\n\n# Depois\n\n- [[outra nota]]  \n"), now)
        self.assertEqual(re.findall(r"^\^(\w+)$", now, re.M), self.keys(self.plain, self.said))

    def test_the_ends_of_the_lines_are_those_of_the_user(self):
        self.write()
        self.save("\ufeff" + self.text().replace("\n", "\r\n") + "Depois\r\n")
        self.assertFalse(self.write()["wrote"])
        self.write(self.keys(self.said))
        text = self.text()
        self.assertTrue(text.startswith("\ufeff---\r\n") and text.endswith("-->\r\nDepois\r\n"))
        self.assertNotIn("\n", text.replace("\r\n", ""))

    def test_what_was_left_out_does_not_come_back(self):
        self.write(self.keys(self.plain, self.said))
        self.assertEqual(self.chosen(), self.keys(self.plain, self.said))
        self.file().unlink()
        self.assertEqual(self.chosen(), self.keys(self.said))
        self.write(self.keys(self.said, self.coded))
        self.assertEqual(self.chosen(), self.keys(self.said, self.coded))

    def test_a_change_between_the_marks_is_asked_about(self):
        self.write()
        self.save(self.text().replace("**Comentário:** ver", "**Comentário:** O meu texto. ver"))
        changed = self.text()
        answer = self.write()
        self.assertFalse(answer["wrote"])
        self.assertEqual(answer["ask"]["lost"], [r"> **Comentário:** O meu texto. ver \[isto\]"])
        self.assertEqual(self.text(), changed)
        self.save(changed.replace("O meu texto", "Outro texto"))
        self.assertTrue(self.write(over=answer["ask"]["seen"])["ask"], "it is not what the user was shown")
        answer = self.write(over=self.write()["ask"]["seen"])
        self.assertTrue(answer["wrote"])
        self.assertNotIn("Outro texto", self.text())
        self.assertFalse(self.write()["wrote"])

    def test_a_formatter_that_only_moves_the_spaces_is_no_change(self):
        self.write()
        self.save(re.sub(r"\n\n+", "\n\n\n", self.text()))
        tidied = self.text()
        answer = self.write()
        self.assertEqual((answer["wrote"], answer["ask"]), (False, None))
        self.assertEqual(self.text(), tidied)

    def test_marks_that_were_broken(self):
        self.write()
        whole = self.text()
        for broken in (re.sub(r"<!-- /cotejo.*-->", "", whole), whole + whole):
            self.save(broken)
            self.assertIn("marcas", self.write([], status=400)["detail"])
            self.assertEqual(self.text(), broken)

    def test_a_note_with_another_name_or_in_another_folder(self):
        self.write()
        (FOLDER / "Teatro").mkdir()
        self.file().rename(FOLDER / "Teatro" / "Meu nome.md")
        self.assertEqual((self.look()["note"]["name"], Path(self.look()["note"]["place"]).name), ("Meu nome", "Teatro"))
        self.write(self.keys(self.said))
        self.assertEqual(self.file().stem, "Meu nome")
        shutil.copy(self.file(), FOLDER / "Meu nome.sync-conflict-1.md")
        self.assertEqual((self.look()["note"]["name"], self.look()["others"]), ("Meu nome", ["Meu nome.sync-conflict-1"]))

    def test_the_name_is_of_no_other_note_of_the_vault(self):
        name = self.write()["note"]["name"]
        self.file().unlink()
        (VAULT / "Fichamentos").mkdir()
        other = VAULT / "Fichamentos" / f"{name.upper()}.md"
        other.write_text("meu", "utf-8")
        self.assertEqual(self.write()["note"]["name"], f"{name} (destaques)")
        self.assertEqual(other.read_text("utf-8"), "meu")

    def test_a_joined_highlight_is_the_one_that_took_it_in(self):
        self.write(self.keys(self.said, self.last))
        self.call("POST", f"/api/works/{self.id}/joins", {"groups": [[self.plain["id"], self.said["id"]]]})
        self.assertEqual((self.look()["gone"], [m["zotero_key"] for m in self.look()["marks"] if m["there"]]), (0, self.keys(self.plain, self.last)))
        self.call("DELETE", f"/api/highlights/{self.last['id']}")
        self.assertEqual(self.look()["gone"], 1)
        self.write(self.keys(self.last), status=400)

    def test_the_reading_note_goes_along(self):
        self.assertFalse(self.look()["reading_note"])
        self.call("PUT", f"/api/works/{self.id}/reading-note", {"key": "", "revision": 0, "html": "<h1>O palco</h1><p>Um <strong>resumo</strong></p>"})
        self.assertTrue(self.look()["with_note"])
        self.write(reading_note=True)
        self.assertIn("## Nota de leitura\n\n### O palco\n\nUm **resumo**\n\n## Destaques", self.text())
        self.assertFalse(self.write(reading_note=True)["wrote"])
        self.assertTrue(self.write()["wrote"])
        self.assertNotIn("resumo", self.text())
        self.assertFalse(self.look()["with_note"], "the user did not want it")

    def crop(self, comment="planta"):
        return self.call("POST", f"/api/documents/{self.doc_id}/crops", {"page": 2, "box": [100, 200, 300, 330], "color": "#ffd400", "comment": comment})["changed"][0]

    def files(self):
        return {str(f.relative_to(VAULT)).replace("\\", "/"): f for f in VAULT.rglob("*") if f.is_file()}

    def test_a_crop_has_its_picture(self):
        h = self.crop()
        key = h["zotero_key"]
        answer = self.write()
        self.assertEqual((answer["wrote"], answer["left"], answer["kept"], answer["missing"]), (True, [], [], 0))
        note, picture = FOLDER / f"{answer['note']['name']}.md", FOLDER / "recortes" / f"{key}.jpg"
        self.assertEqual(set(self.files().values()), {note, picture})
        self.assertIn(f"\n\n> ![[{key}.jpg]]\n>\n> Recorte da página (", note.read_text("utf-8"))
        first = picture.read_bytes()
        drawn = pymupdf.Pixmap(first)
        self.assertEqual((drawn.width, drawn.height), (1200, 780))
        with mock.patch("app.services.pdf.picture_of", side_effect=AssertionError("drawn again")):
            self.assertFalse(self.write()["wrote"])
        # Another rectangle is another picture, in the same file.
        self.call("PATCH", f"/api/highlights/{h['id']}", {"box": [100, 200, 300, 400]})
        self.assertTrue(self.write()["wrote"])
        self.assertEqual(pymupdf.Pixmap(picture.read_bytes()).height, 1200)
        self.assertFalse(self.write()["wrote"])
        # Out of the note it is still there, and the user is told once.
        self.assertEqual([p["name"] for p in self.write(self.keys(self.said))["left"]], [key])
        self.assertTrue(picture.exists())
        self.assertEqual(self.write(self.keys(self.said))["left"], [])

    def test_a_picture_the_user_changed_or_moved_is_theirs(self):
        h = self.crop()
        self.write()
        picture = FOLDER / "recortes" / f"{h['zotero_key']}.jpg"
        mine = picture.read_bytes() + b"x"  # drawn over, with what we said of it still there
        picture.write_bytes(mine)
        self.assertEqual(self.write()["kept"], [], "the crop is the same: nothing to say")
        self.call("PATCH", f"/api/highlights/{h['id']}", {"box": [100, 200, 300, 400]})
        answer = self.write()
        self.assertEqual(([p["name"] for p in answer["kept"]], answer["wrote"], picture.read_bytes()), ([h["zotero_key"]], False, mine))
        # One in another folder of the vault is found, and not written: neither there nor again here.
        (VAULT / "anexos").mkdir()
        picture.unlink()
        self.write()
        moved = VAULT / "anexos" / picture.name
        picture.rename(moved)
        before = moved.read_bytes()
        self.assertEqual((self.write()["wrote"], self.write()["kept"]), (False, []))
        self.call("PATCH", f"/api/highlights/{h['id']}", {"box": [100, 200, 300, 450]})
        self.assertEqual(len(self.write()["kept"]), 1)
        self.assertEqual((moved.read_bytes(), picture.exists()), (before, False))

    def test_a_crop_without_its_pdf_goes_without_picture(self):
        key = self.crop()["zotero_key"]
        with mock.patch("app.services.highlights.picture_of", side_effect=highlights.HighlightError("não está")):
            answer = self.write()
            self.assertEqual((answer["wrote"], answer["missing"]), (True, 1))
            self.assertNotIn("![[", self.text())
        self.assertTrue(self.write()["wrote"])
        with mock.patch("app.services.highlights.picture_of", side_effect=highlights.HighlightError("não está")):
            answer = self.write()
            self.assertEqual((answer["wrote"], answer["missing"]), (False, 0), "the picture that is there goes on")
        # Nothing is written, not even a picture, before the user answers.
        (FOLDER / "recortes" / f"{key}.jpg").unlink()
        note = next(f for f in self.files().values() if f.suffix == ".md")
        note.write_bytes(note.read_bytes().replace("planta".encode(), "outra planta".encode()))
        self.assertTrue(self.write()["ask"])
        self.assertEqual(set(self.files().values()), {note})

    def test_a_failure_leaves_the_note_as_it_was(self):
        self.write()
        text = self.text()
        with mock.patch("app.services.obsidian.os.replace", side_effect=PermissionError):
            self.assertIn("Não consegui gravar", self.write([], status=400)["detail"])
        self.assertEqual(self.text(), text)
        self.assertEqual(self.chosen(), self.keys(self.said, self.coded, self.last), "nor is the choice kept")

    def test_in_english(self):
        self.addCleanup(language.use, "pt")
        language.use("en")
        self.write()
        self.assertIn("## Highlights", self.text())
        self.assertIn("\ntitle: ", self.text())
