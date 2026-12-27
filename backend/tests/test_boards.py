"""The drawings made here in the vault: made, read, found under another name, and never written over what changed there."""

import json
import shutil

from app import db, language
from app.security import MAX_BODY_BYTES
from tests.test_obsidian import FOLDER, VAULT, VaultCase


def scene(*ids, **more):
    return json.dumps({"type": "excalidraw", "version": 2, "elements": [{"id": i, "type": "rectangle", "isDeleted": False} for i in ids], "appState": {}, "files": {}, **more}, ensure_ascii=False)


class TestBoards(VaultCase):
    def setUp(self):
        super().setUp()
        with db.db_session() as conn:
            conn.execute("DELETE FROM boards")

    def make(self, name="Elenco", status=200, **more):
        return self.call("POST", "/api/boards", {"name": name, **more}, status=status)

    def save_board(self, board, text, status=200, **more):
        return self.call("PUT", "/api/boards", {"id": board["id"], "scene": text, "revision": board["revision"], **more}, status=status)

    def read(self, board, status=200, seen=""):
        return self.call("GET", f"/api/boards/{board['id']}?seen={seen}", status=status)

    def names(self):
        return [b["name"] for b in self.call("GET", "/api/boards")["boards"]]

    def drawings(self):
        return sorted(str(f.relative_to(VAULT)).replace("\\", "/") for f in VAULT.rglob("*") if f.is_file())

    def test_a_new_board(self):
        board = self.make(' Quem: disse "o quê"? ')
        self.assertEqual((board["name"], board["place"]), ("Quem disse o quê", "Leituras"))
        file = FOLDER / "Quem disse o quê.excalidraw"
        self.assertEqual(json.loads(file.read_text("utf-8"))["type"], "excalidraw")
        self.assertEqual(self.drawings(), ["Leituras/Quem disse o quê.excalidraw"], "nothing is left beside it")
        self.assertEqual(self.names(), ["Quem disse o quê"])
        self.assertEqual(self.read(board)["revision"], board["revision"])
        self.assertIsNone(self.read(board, seen=board["revision"])["scene"])
        self.make(" ? ", status=400)

    def test_a_name_that_is_taken(self):
        self.make()
        self.make("elenco", status=400)
        (VAULT / "media").mkdir()
        (VAULT / "media" / "Palco.excalidraw.md").write_text("---\nexcalidraw-plugin: parsed\n---\n", "utf-8")
        self.make("Palco", status=400)
        (VAULT / "Cena.md").write_text("nota", "utf-8")
        self.make("Cena")

    def test_it_is_saved_to_the_letter(self):
        board = self.make()
        text = scene("a", "b", nota="ação — “x”")
        saved = self.save_board(board, text)
        self.assertEqual((saved["ask"], (FOLDER / "Elenco.excalidraw").read_text("utf-8")), ("", text))
        self.assertEqual(self.read(board)["revision"], saved["revision"])
        again = self.save_board({**board, **saved, "id": board["id"]}, text)
        self.assertEqual((again["ask"], again["revision"]), ("", saved["revision"]))

    def test_what_changed_in_the_vault_is_not_written_over(self):
        board = self.make()
        file = FOLDER / "Elenco.excalidraw"
        theirs = scene("de", "la")
        file.write_text(theirs, "utf-8")
        self.assertEqual(self.save_board(board, scene("daqui"))["ask"], "changed")
        self.assertEqual(file.read_text("utf-8"), theirs)
        copy = self.make("", copy_of=board["id"], scene=scene("daqui"))
        self.assertEqual((copy["name"], copy["scene"]), ("Elenco (cópia)", scene("daqui")))
        self.assertEqual(self.make("", copy_of=board["id"], scene=scene("daqui"))["name"], "Elenco (cópia 2)")
        self.assertEqual(file.read_text("utf-8"), theirs)
        self.assertEqual(self.read(board)["scene"], theirs)

    def test_one_that_is_gone(self):
        board = self.make()
        (FOLDER / "Elenco.excalidraw").unlink()
        self.assertEqual(self.save_board(board, scene("a"))["ask"], "gone")
        self.assertEqual((self.names(), self.drawings()), ([], []))
        self.read(board, status=404)
        self.read({"id": 99999}, status=404)
        self.assertEqual(self.make("", copy_of=board["id"], scene=scene("a"))["name"], "Elenco (cópia)")
        self.assertNotEqual(self.make()["id"], board["id"], "another board may have the name")

    def test_another_name_or_folder(self):
        board = self.make()
        board.update(self.save_board(board, scene("a", "b", "c")))
        other = self.make("Outro")
        self.save_board(other, scene("x", "y"))
        (FOLDER / "peças").mkdir()
        (FOLDER / "Elenco.excalidraw").rename(FOLDER / "peças" / "Atores.excalidraw")
        (FOLDER / "peças" / "Atores.excalidraw").write_text(scene("a", "c", "novo"), "utf-8")
        (FOLDER / "Alheio.excalidraw").write_text(scene("c", "z"), "utf-8")
        self.assertEqual(sorted(self.names()), ["Atores", "Outro"])
        self.assertEqual(self.read(board)["place"].replace("\\", "/"), "Leituras/peças")
        self.assertEqual(self.save_board(board, scene("a"))["ask"], "changed")

    def test_only_those_made_here(self):
        (FOLDER / "Meu.excalidraw").write_text(scene("a"), "utf-8")
        self.assertEqual(self.names(), [])

    def test_out_of_the_folder_of_the_notes_nothing_is_written(self):
        board = self.make()
        (VAULT / "Outra").mkdir()
        self.setting(str(VAULT / "Outra"))
        self.assertEqual(self.names(), [])
        self.assertEqual(self.save_board(board, scene("a"))["ask"], "gone")
        self.setting(str(FOLDER))
        self.assertEqual(self.names(), ["Elenco"])

    def test_what_is_not_a_drawing(self):
        board = self.make()
        before = (FOLDER / "Elenco.excalidraw").read_bytes()
        for text in ("", "{", "[]", '{"type": "excalidraw"}', '{"type": "excalidraw", "elements": [1]}'):
            self.save_board(board, text, status=400)
        self.assertEqual((FOLDER / "Elenco.excalidraw").read_bytes(), before)
        (FOLDER / "Elenco.excalidraw").write_text('{"type": "exc', "utf-8")
        self.read(board, status=400)

    def test_a_large_one(self):
        board = self.make()
        text = scene("a", files={"x": {"dataURL": "data:image/jpeg;base64," + "A" * (MAX_BODY_BYTES + 1)}})
        self.assertEqual(self.save_board(board, text)["ask"], "")

    def test_its_cards_are_found_in_the_vault(self):
        board = self.make()
        self.save_board(board, json.dumps({"type": "excalidraw", "elements": [{"id": "caixa-1", "type": "rectangle", "customData": {"cotejo": {"highlight": self.plain["zotero_key"]}}}]}))
        found = self.call("GET", f"/api/works/{self.id}/drawings")
        self.assertEqual([(f["name"], f["drawing"]) for f in found["files"]], [("Elenco", True)])

    def test_without_a_folder(self):
        self.setting("")
        self.call("GET", "/api/boards", status=400)
        self.make(status=400)
        self.setting(str(FOLDER))
        shutil.rmtree(FOLDER)
        self.make(status=400)

    def test_a_copy_in_english(self):
        board = self.make()
        language.use("en")
        self.addCleanup(language.use, "pt")
        self.assertEqual(self.make("", copy_of=board["id"], scene=scene("a"))["name"], "Elenco (copy)")
