"""The drawings made here in the vault: made, read, found under another name, and never written over what changed there."""

import json
import os
import shutil
from unittest import mock

from app import db, language
from app.security import MAX_BODY_BYTES
from tests.test_obsidian import FOLDER, VAULT, VaultCase


def scene(*ids, **more):
    return json.dumps({"type": "excalidraw", "version": 2, "elements": [{"id": i, "type": "rectangle", "isDeleted": False} for i in ids], "appState": {}, "files": {}, **more}, ensure_ascii=False)


class BoardCase(VaultCase):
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


class TestBoards(BoardCase):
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

    def test_a_copy_does_not_touch_what_changed_in_the_vault(self):
        board = self.make()
        file = FOLDER / "Elenco.excalidraw"
        theirs = scene("de", "la")
        file.write_text(theirs, "utf-8")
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
        joined = self.save_board(board, scene("a"))["joined"]
        self.assertEqual((joined["came"], len(json.loads(joined["scene"])["elements"])), (1, 2), "it goes on knowing what both had")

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


def drawn(*elements, **more):
    return json.dumps({"type": "excalidraw", "version": 2, "elements": list(elements), "appState": {}, "files": {}, **more}, ensure_ascii=False)


def piece(i, version=1, **more):
    return {"id": i, "type": "rectangle", "x": 0, "y": 0, "width": 10, "height": 10, "version": version, "versionNonce": 7, "isDeleted": False, "index": f"a{i}", **more}


def words(i, said, version=1, **more):
    return piece(i, version, type="text", text=said, originalText=said, containerId=None, **more)


class TestJoined(BoardCase):
    """The board changed here and in Obsidian. The vault is only that of `COTEJO_OBSIDIAN_DIR`, an invented one."""

    def setUp(self):
        super().setUp()
        vault = mock.patch.dict(os.environ, {"COTEJO_OBSIDIAN_DIR": str(FOLDER)})
        vault.start()
        self.addCleanup(vault.stop)
        self.file = FOLDER / "Peça.excalidraw"

    def begin(self, *elements):
        board = self.make("Peça")
        return {**board, **self.save_board(board, drawn(*elements))}

    def there(self, *elements, **more):
        self.file.write_text(drawn(*elements, **more), "utf-8")

    def ids(self, text=None):
        return [e["id"] for e in json.loads(self.file.read_text("utf-8") if text is None else text)["elements"]]

    def test_the_changes_of_both(self):
        board = self.begin(piece("A"), piece("B"), piece("C"))
        self.there(piece("A", 2, x=5), piece("B"), piece("C"), piece("D"), plugin="x")
        saved = self.save_board(board, drawn(piece("A"), piece("B", 2, x=9), piece("E")))
        joined = saved["joined"]
        self.assertEqual((saved["ask"], [joined[k] for k in ("came", "changed", "gone", "twice", "kept")]), ("", [1, 1, 0, 0, 0]))
        self.assertEqual(self.file.read_text("utf-8"), joined["scene"])
        now = {e["id"]: e for e in json.loads(joined["scene"])["elements"]}
        self.assertEqual((sorted(now), now["A"]["x"], now["B"]["x"], json.loads(joined["scene"])["plugin"]), (["A", "B", "D", "E"], 5, 9, "x"))
        self.assertEqual(self.read(board, seen=saved["revision"])["scene"], None)
        again = self.save_board({**board, **saved}, joined["scene"])
        self.assertEqual((again["revision"], again["joined"]), (saved["revision"], None))

    def test_undone(self):
        board = self.begin(words("A", "Entra"))
        self.file.write_bytes(b"\xef\xbb\xbf" + drawn(words("A", "Sai", 2)).encode())
        before, mine = self.file.read_bytes(), drawn(words("A", "Volta", 3))
        saved = self.save_board(board, mine)
        self.assertEqual((saved["joined"]["twice"], len(self.ids())), (1, 2))
        back = self.save_board({**board, **saved}, saved["joined"]["theirs"], back=True)
        self.assertEqual((back["ask"], self.file.read_bytes()), ("", before), "to the letter")
        again = self.save_board(board, mine)
        self.assertEqual((again["revision"], again["joined"]), (saved["revision"], saved["joined"]), "it can be joined again")
        self.there(piece("Z"))
        self.assertEqual(self.save_board({**board, **again}, again["joined"]["theirs"], back=True)["ask"], "changed")
        self.assertEqual(self.ids(), ["Z"], "what somebody drew after it is not undone")

    def test_what_is_there_is_not_a_drawing(self):
        board = self.begin(piece("A"))
        self.file.write_text('{"type": "exc', "utf-8")
        saved = self.save_board(board, drawn(piece("B")))
        self.assertEqual((saved["ask"], saved["joined"], self.file.read_text("utf-8")), ("broken", None, '{"type": "exc'))

    def test_two_windows(self):
        """Each says which version it began with: with that of the other as the base, what came between them would be taken for deleted."""
        board = self.begin(piece("A"))
        self.there(piece("A"), piece("B"))
        self.read(board)
        self.save_board(board, drawn(piece("A"), piece("C")))
        self.assertEqual(self.ids(), ["A", "B", "C"])
        self.save_board(board, drawn(piece("A"), piece("D")))
        self.assertEqual(self.ids(), ["A", "B", "C", "D"])

    def test_who_never_saw_ours_did_not_delete_it(self):
        """The plugin wrote what it had over what was saved here."""
        board = self.begin(piece("A"), piece("B"))
        board.update(self.save_board(board, drawn(piece("A"), piece("B"), piece("C"))))
        self.there(piece("A", 2, x=3), piece("B"))
        self.assertTrue(self.read(board, seen=board["revision"])["behind"])
        saved = self.save_board(board, drawn(piece("A"), piece("B"), piece("C"), piece("D")))
        self.assertEqual((self.ids(), json.loads(saved["joined"]["scene"])["elements"][0]["x"]), (["A", "B", "C", "D"], 3))
        self.there(piece("A", 2, x=3), piece("B"))  # the same again, over what was joined
        self.save_board({**board, **saved}, saved["joined"]["scene"])
        self.assertEqual(self.ids(), ["A", "B", "C", "D"])

    def test_who_saw_ours_may_delete_it(self):
        board = self.begin(piece("A"))
        board.update(self.save_board(board, drawn(piece("A"), piece("B"), piece("C"))))
        self.there(piece("A"), piece("C"))
        self.assertFalse(self.read(board, seen=board["revision"])["behind"])
        self.save_board(board, drawn(piece("A", 2, x=1), piece("B"), piece("C")))
        self.assertEqual(self.ids(), ["A", "C"])

    def test_the_same_changed_here_and_then_there_is_not_behind(self):
        board = self.begin(words("A", "um"))
        board.update(self.save_board(board, drawn(words("A", "dois", 4))))
        self.there(words("A", "três", 9))
        self.assertFalse(self.read(board, seen=board["revision"])["behind"])
        self.there(words("A", "outro", 2))
        self.assertTrue(self.read(board, seen=board["revision"])["behind"])

    def test_without_the_version_it_began_with(self):
        board = self.begin(piece("A"), piece("B"))
        with db.db_session() as conn:
            conn.execute("DELETE FROM board_versions")
        self.there(piece("A"))
        saved = self.save_board(board, drawn(piece("A"), piece("B"), piece("C")))
        self.assertEqual((saved["ask"], self.ids()), ("", ["A", "B", "C"]))

    def test_the_versions_that_are_kept(self):
        board = self.begin()
        with db.db_session() as conn:
            key = conn.execute("SELECT key FROM boards WHERE id = ?", (board["id"],)).fetchone()[0]
        for n in range(25):
            board.update(self.save_board(board, drawn(piece("A", n + 1), files={"f": {"dataURL": "A" * 9999}})))
        self.file.rename(FOLDER / "Outra.excalidraw")
        self.read(board)
        other = self.make("", copy_of=board["id"], scene=drawn(piece("A")))
        with db.db_session() as conn:
            kept = conn.execute("SELECT revision, length(scene) FROM board_versions WHERE board_id = ? ORDER BY id DESC", (board["id"],)).fetchall()
            keys = dict(conn.execute("SELECT id, key FROM boards").fetchall())
        self.assertEqual((len(kept), kept[0][0]), (20, board["revision"]))
        self.assertLess(max(k[1] for k in kept), 1000, "without the pictures")
        self.assertEqual((keys[board["id"]], len(key), len(set(keys.values()))), (key, 32, len(keys)))
        self.assertNotEqual(keys[other["id"]], key)
