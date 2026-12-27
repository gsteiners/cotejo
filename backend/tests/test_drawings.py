"""In which drawings and notes of the vault the highlights are, in a vault made for the tests."""

import json
import os
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from app.services import drawings
from tests.test_obsidian import FOLDER, VAULT, VaultCase

PROPERTIES = "---\n\nexcalidraw-plugin: parsed\ntags: [excalidraw]\n\n---\n==⚠  Switch to EXCALIDRAW VIEW ⚠==\n\n\n"


def link(mark):
    return f"http://127.0.0.1:8000/#/leitor?destaque={mark['zotero_key']}&arquivo=FILE0020&p=1"


def drawing(links="", texts="", files="", scene="N4KAkARALgngDgUwgLgAQQQDwMYEMA2AlgCYBOuA7hADTgQBuCpAzoQPYB2KqATLZMzYBXUtiRoIACyhQ4zZAHoFAc0JRJQgEYA6bGwC2CgF7N6hbEcK4OCtptbErHALRY8RMpWdx8Q1TdIEfARcZgRmBShcZQUebQAGbQBGGjoghH0EDihmbgBtcDBQMBKIEm4ICgBrAEEACQBZAA0eACEAEQAWAGEADgBWVJLIWEQKwn1opH5SzG5nHk6ATgBmbWWkgDYe"):
    return f"{PROPERTIES}# Excalidraw Data\n\n## Text Elements\n{texts}\n## Element Links\n{links}\n## Embedded Files\n{files}\n%%\n## Drawing\n```compressed-json\n{scene}\n```\n%%"


class TestDrawings(VaultCase):
    def put(self, name, text):
        file = VAULT / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(text.encode("utf-8"))
        return file

    def where(self, status=200):
        return self.call("GET", f"/api/works/{self.id}/drawings", status=status)

    def of(self, mark):
        """The files where a highlight is, each with the place in it."""
        found = self.where()
        return [(found["files"][n]["name"], found["files"][n]["drawing"], at) for n, at in found["marks"].get(mark["zotero_key"], [])]

    def test_a_drawing_of_the_plugin(self):
        a, b, c, d = self.plain, self.said, self.coded, self.last
        self.put("media/Elenco.excalidraw.md", drawing(
            links=f"aB3dE6gH: {link(a)}\n\nzZ3dE6gH: zotero://open-pdf/library/items/FILE0020?page=1&annotation={a['zotero_key']}\n",
            texts=f"O que diz\n[[HALE 1990#^{b['zotero_key']}|Prado]] ^tExt5678\n",
            files=f"{'0a' * 20}: [[{c['zotero_key']}.jpg]]\n",
            scene=json.dumps({"elements": [{"id": "gone1234", "isDeleted": True, "link": link(d)}]}),
        ))
        self.assertEqual(self.of(a), [("Elenco", True, "aB3dE6gH")])
        self.assertEqual(self.of(b), [("Elenco", True, "tExt5678")])
        self.assertEqual(self.of(c), [("Elenco", True, "")], "a picture is there, but the file does not say in which element")
        self.assertEqual(self.of(d), [], "what is under the title of the drawing may have been deleted")
        file = self.where()["files"][0]
        self.assertEqual((file["place"], file["url"]), ("media", "obsidian://open?path=" + quote(str(VAULT / "media" / "Elenco.excalidraw.md"), safe="")))

    def test_a_drawing_that_is_only_json(self):
        elements = [
            {"id": "caixa-1", "type": "rectangle", "link": link(self.plain), "isDeleted": False},
            {"id": "caixa-2", "type": "rectangle", "link": link(self.said), "isDeleted": True},
            {"id": "caixa-3", "type": "rectangle", "link": None, "customData": {"cotejo": {"highlight": self.coded["zotero_key"]}}},
        ]
        self.put("Um.excalidraw", json.dumps({"type": "excalidraw", "elements": elements, "files": {"x": {"dataURL": f"data:image/jpeg;base64,/{self.last['zotero_key']}/"}}}))
        self.assertEqual([self.of(m) for m in (self.plain, self.said, self.coded, self.last)], [[("Um", True, "caixa-1")], [], [("Um", True, "caixa-3")], []])
        for broken in ("", "[]", '{"elements": [1]}', '{"elements": [{"id": '):
            self.put("Um.excalidraw", broken)
            self.assertEqual(self.where(), {"files": [], "marks": {}})

    def test_the_notes(self):
        self.write()
        name = self.file().stem
        self.put("Temas/A cena.md", f"---\ntags: [excalidraw-plugin]\n---\nVer ![[{name}#^{self.said['zotero_key']}]] e obsidian://open?vault=v&file={name}%23%5E{self.last['zotero_key']}.\r\n")
        self.put("Temas/Desenho.excalidraw.md", drawing(links=f"aB3dE6gH: [[{name}#^{self.said['zotero_key']}]]\n"))
        self.assertEqual(self.of(self.said), [("Desenho", True, "aB3dE6gH"), ("A cena", False, ""), (name, False, self.said["zotero_key"])])
        self.assertEqual([n for n, _, _ in self.of(self.last)], ["A cena", name])
        self.assertEqual(self.of(self.plain), [], "it is not in the note")
        self.put("Longa.md", f"x{self.plain['zotero_key']} {self.plain['zotero_key']}y")
        self.assertEqual(self.of(self.plain), [], "part of a word is no key")

    def test_what_is_hidden_does_not_count(self):
        for folder in (".trash", ".obsidian/plugins"):
            self.put(f"{folder}/Um.excalidraw.md", drawing(links=f"aB3dE6gH: {link(self.plain)}\n"))
        self.put("Um.txt", link(self.plain))
        self.assertEqual(self.where()["files"], [])

    def test_only_what_changed_is_read_again(self):
        first = self.put("Um.md", link(self.plain))
        self.put("Dois.md", "nada")
        self.assertEqual(self.of(self.plain), [("Um", False, "")])
        with mock.patch("app.services.drawings._read", side_effect=AssertionError("read again")):
            self.assertEqual(self.of(self.plain), [("Um", False, "")])
        second = self.put("Dois.md", link(self.plain))
        with mock.patch("app.services.drawings._read", wraps=drawings._read) as read:
            self.assertEqual([n for n, _, _ in self.of(self.plain)], ["Dois", "Um"])
            self.assertEqual([c.args[0] for c in read.call_args_list], [second])
        # The same size, and another date.
        first.write_bytes(first.read_bytes().replace(self.plain["zotero_key"].encode(), self.said["zotero_key"].encode()))
        os.utime(first, ns=(1, 1))
        self.assertEqual((self.of(self.plain), self.of(self.said)), ([("Dois", False, "")], [("Um", False, "")]))
        second.unlink()
        self.assertEqual(self.of(self.plain), [])

    def test_a_file_in_use_stays_as_it_was(self):
        self.put("Um.md", link(self.plain))
        self.where()
        self.put("Um.md", link(self.plain) + " e mais")
        self.put("Dois.md", link(self.plain))
        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError):
            self.assertEqual([n for n, _, _ in self.of(self.plain)], ["Um"])
        self.assertEqual([n for n, _, _ in self.of(self.plain)], ["Dois", "Um"], "and it is read when it can be")

    def test_a_joined_highlight_is_the_one_that_took_it_in(self):
        self.put("Um.md", link(self.said))
        change = self.call("POST", f"/api/works/{self.id}/joins", {"groups": [[self.plain["id"], self.said["id"]]]})
        self.assertEqual((self.of(self.plain), self.of(self.said)), ([("Um", False, "")], []))
        self.call("POST", f"/api/highlight-edits/{change['undoable']['id']}/undo")
        self.assertEqual((self.of(self.plain), self.of(self.said)), ([], [("Um", False, "")]))

    def test_nothing_is_written_in_the_vault(self):
        self.put("Um.md", link(self.plain))
        before = {f: f.stat().st_mtime_ns for f in VAULT.rglob("*")}
        self.where()
        self.assertEqual({f: f.stat().st_mtime_ns for f in VAULT.rglob("*")}, before)

    def test_without_a_vault(self):
        self.setting("")
        self.assertIn("Configurações", self.where(status=400)["detail"])
        self.setting(str(FOLDER / "nada"))
        self.where(status=400)
