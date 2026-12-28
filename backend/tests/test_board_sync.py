"""The boards between an invented vault and the devices, with a folder in the place of Koofr."""

import json
import shutil
from unittest import mock

from app import db
from app.services import board_share as share, tablet
from tests.test_board_share import Device
from tests.test_boards import FOLDER, VAULT, BoardCase, drawn, piece, words

PHOTO = {"mimeType": "image/jpeg", "id": "f1", "dataURL": "data:image/jpeg;base64,AAAA", "created": 5}


class Tablet(Device):
    """A device that writes in the folder that stands for Koofr."""

    def __init__(self, who, cloud, key):
        super().__init__(who * 8, cloud)
        self.key = key

    def sync(self):
        there = {m[2]: f.read_bytes() for f in self.cloud.iterdir() if (m := share.FILE_RE.fullmatch(f.name)) and m[1] == self.key}
        folder, self.cloud = self.cloud, there
        self.receive()
        if sent := self.send():
            (folder / share.file_name(self.key, self.who)).write_bytes(share.to_file(share.packed(self.key, self.who, self.known)))
        self.cloud = folder
        return sent

    def put(self, *elements, name="Peça", **more):
        self.keep(json.loads(drawn(*elements, **more)), name)

    def ids(self):
        return sorted(e["id"] for e in self.head["scene"]["elements"])


class TestBoardSync(BoardCase):
    def setUp(self):
        super().setUp()
        with db.db_session() as conn:
            conn.execute("DELETE FROM board_shares")
        self.cloud = db.DATA_DIR / "koofr"
        self.offline = False
        for folder in (self.cloud, db.DATA_DIR / "quadros"):
            shutil.rmtree(folder, ignore_errors=True)
            self.addCleanup(shutil.rmtree, folder, True)
        self.cloud.mkdir()
        for name, value in (("_run", self.run_), ("KNOWN", db.DATA_DIR / "tablet.json")):
            change = mock.patch.object(tablet, name, value)
            change.start()
            self.addCleanup(change.stop)
        self.file = FOLDER / "Peça.excalidraw"

    def run_(self, args, heard):
        """What `pack/boards.py` of the reader does."""
        if self.offline:
            raise tablet.TabletError("Sem internet.")
        folder = tablet._folder()
        folder.mkdir(exist_ok=True)
        if args[0] == "boards":
            for f in (folder / "enviar").glob("*.stacks"):
                shutil.copy(f, self.cloud)
                f.unlink()
        for f in folder.glob("quadro-*"):
            f.unlink()
        for f in self.cloud.iterdir():
            shutil.copy(f, folder)
        (folder / "indice.json").write_text(json.dumps({f.name: 1 for f in self.cloud.iterdir()}), "utf-8")
        return {"koofr": [], "tablet": None, "requests": None, "sent": [], "failed": []}

    def look(self):
        self.call("POST", "/api/tablet/look")
        return {b["name"]: b["state"] for b in self.call("GET", "/api/tablet/boards")["boards"]}

    def sync(self):
        self.call("POST", "/api/tablet/look")
        return self.call("POST", "/api/tablet/boards")

    def key(self, name="Peça"):
        with db.db_session() as conn:
            return conn.execute("SELECT key FROM boards WHERE file = ?", (str(FOLDER / f"{name}.excalidraw"),)).fetchone()[0]

    def begin(self, *elements, **more):
        board = self.make("Peça")
        board.update(self.save_board(board, drawn(*elements, **more)))
        self.sync()
        devices = [Tablet(who, self.cloud, self.key()) for who in "ab"]
        for d in devices:
            d.sync()
        return board, *devices

    def there(self, *elements, **more):
        self.file.write_text(drawn(*elements, **more), "utf-8")

    def ids(self, file=None):
        return sorted(e["id"] for e in json.loads((file or self.file).read_text("utf-8"))["elements"])

    def test_all_three_change_it_and_end_the_same(self):
        _, a, b = self.begin(piece("A"), piece("B"), piece("C"), words("T", "Entra"))
        a.put(piece("A", 2, x=5), piece("B"), words("T", "Sai", 2), piece("D"))
        b.put(piece("A"), piece("B", 2, y=7), piece("C"), words("T", "Entra"))
        self.there(piece("A"), piece("B"), piece("C"), words("T", "Volta", 2), piece("E"), appState={"viewBackgroundColor": "#eee", "scrollX": 9}, plugin="x")
        for d in (a, b):
            d.sync()
        self.assertEqual(self.look(), {"Peça": "both"})
        before = self.file.read_bytes()
        self.assertEqual(self.file.read_bytes(), before, "looking changes nothing")
        said = self.sync()
        self.assertEqual((said["made"], said["changed"], said["failed"], said["error"]), (0, 1, [], ""))
        for d in (a, b):
            self.assertFalse(d.sync())
        self.assertEqual(a.head, b.head)
        now = json.loads(self.file.read_text("utf-8"))
        self.assertEqual((now["elements"], now["appState"], now["plugin"]), (a.head["scene"]["elements"], {"viewBackgroundColor": "#eee", "scrollX": 9}, "x"))
        self.assertEqual({"A", "B", "D", "E", "T"}, set(a.ids()) - {i for i in a.ids() if len(i) > 1})
        self.assertEqual({e.get("originalText") for e in now["elements"]} - {None}, {"Sai", "Volta"})
        self.assertEqual(self.look(), {"Peça": ""})
        before = self.file.read_bytes(), sorted(f.read_bytes() for f in self.cloud.iterdir())
        self.sync()
        self.assertEqual((self.file.read_bytes(), sorted(f.read_bytes() for f in self.cloud.iterdir())), before, "again, nothing changes")

    def test_saved_here_after_it_came(self):
        """The page had begun with the version of before: what the device drew is not lost, and is not told again."""
        board, a, _ = self.begin(piece("A"))
        a.put(piece("A"), piece("B"))
        a.sync()
        self.sync()
        self.save_board(board, drawn(piece("A"), piece("C")))
        self.assertEqual((self.ids(), self.look()), (["A", "B", "C"], {"Peça": "goes"}))
        self.sync()
        a.sync()
        self.assertEqual(a.ids(), ["A", "B", "C"])

    def test_obsidian_wrote_over_what_came(self):
        _, a, _ = self.begin(piece("A"), piece("B"))
        a.put(piece("A"), piece("B"), piece("C"))
        a.sync()
        self.sync()
        self.there(piece("A", 2, x=3), piece("B"))  # what it had open
        self.assertEqual(self.sync()["changed"], 1)
        a.sync()
        self.assertEqual((self.ids(), a.ids()), (["A", "B", "C"], ["A", "B", "C"]))
        self.there(piece("A", 2, x=3), piece("C"))  # and this one saw it
        self.sync()
        a.sync()
        self.assertEqual((self.ids(), a.ids()), (["A", "C"], ["A", "C"]))

    def test_only_written_in_another_way_is_not_told(self):
        self.begin(piece("A"))
        self.there({**piece("A"), "seed": 5, "updated": 7}, appState={"scrollX": 3})
        self.assertEqual(self.look(), {"Peça": ""})

    def test_a_board_made_in_a_device(self):
        (FOLDER / "Elenco.excalidraw.md").write_text("de outro", "utf-8")
        a = Tablet("a", self.cloud, "ab" * 16)
        a.put(piece("A", type="image", fileId="f1"), name="Elenco", files={"f1": PHOTO})
        name = share.picture_name(PHOTO)
        (self.cloud / name).write_bytes(share.to_file({k: PHOTO[k] for k in ("mimeType", "dataURL")}))
        a.sync()
        self.assertEqual(self.look(), {"Elenco": "came"})
        self.assertEqual(self.names(), [])
        self.assertEqual(self.sync()["made"], 1)
        file = FOLDER / "Elenco (2).excalidraw"
        self.assertEqual(json.loads(file.read_text("utf-8"))["files"]["f1"], {**PHOTO, "created": 0})
        self.assertEqual((self.names(), (FOLDER / "Elenco.excalidraw.md").read_text("utf-8")), (["Elenco (2)"], "de outro"))
        a.sync()
        self.assertEqual((a.head["name"], self.look()), ("Elenco (2)", {"Elenco (2)": ""}))

    def test_a_picture_goes_once_and_one_that_comes_late_is_put_in(self):
        photo = piece("A", type="image", fileId="f1")
        _, a, _ = self.begin(photo, files={"f1": PHOTO})
        [name] = [f.name for f in self.cloud.iterdir() if f.name.startswith("imagem")]
        (self.cloud / name).write_bytes(b"the same")
        self.there({**photo, "version": 2, "x": 5}, files={"f1": PHOTO})
        self.sync()
        self.assertEqual((self.cloud / name).read_bytes(), b"the same", "it did not go again")
        late = {"mimeType": "image/png", "dataURL": "data:image/png;base64,BBBB"}
        a.sync()
        a.put({**photo, "version": 2, "x": 5}, piece("B", type="image", fileId="f2"), files={"f1": PHOTO, "f2": late})
        a.sync()
        self.sync()
        self.assertEqual((self.ids(), list(json.loads(self.file.read_text("utf-8"))["files"])), (["A", "B"], ["f1"]))
        self.assertEqual(self.look(), {"Peça": ""})
        (self.cloud / share.picture_name(late)).write_bytes(share.to_file(late))
        self.assertEqual(self.sync()["changed"], 1)
        self.assertEqual(json.loads(self.file.read_text("utf-8"))["files"]["f2"]["dataURL"], late["dataURL"])
        a.sync()
        self.assertEqual(sorted(a.head["scene"]["files"]), ["f1", "f2"])

    def test_deleted_in_the_vault(self):
        _, a, b = self.begin(piece("A"))
        self.file.unlink()
        self.sync()
        a.sync()
        self.assertTrue(a.head["gone"])
        self.assertEqual(self.look(), {})
        b.put(piece("A"), piece("B"))  # it does not know yet
        b.sync()
        self.assertFalse(b.head["gone"])
        self.assertEqual(self.sync()["boards"], [{"key": b.key, "name": "Peça", "gone": False, "state": "ask", "problem": ""}])
        self.assertEqual(self.drawings(), [], "only the user says that it is made again")
        self.sync()
        self.assertEqual(self.look(), {"Peça": "ask"}, "and it is asked until then")
        self.call("POST", f"/api/tablet/boards/{b.key}", {"keep": True})
        self.assertEqual((self.ids(), self.look(), self.key()), (["A", "B"], {"Peça": ""}, b.key))
        # The other answer.
        self.file.unlink()
        self.sync()
        b.put(piece("A"), piece("C"))
        b.sync()
        self.sync()
        self.call("POST", f"/api/tablet/boards/{b.key}", {"keep": False})
        self.assertEqual((self.look(), self.drawings()), ({}, []))
        for d in (a, b):
            d.sync()
        self.assertTrue(a.head["gone"] and b.head["gone"])
        self.call("POST", f"/api/tablet/boards/{b.key}", {"keep": True}, status=400)

    def test_it_comes_back_from_the_trash(self):
        _, a, b = self.begin(piece("A"), piece("B"))
        text = self.file.read_text("utf-8")
        self.file.unlink()
        self.sync()
        self.file.write_text(text, "utf-8")
        self.assertEqual(self.sync()["changed"], 0)
        a.sync()
        self.assertEqual((a.head["gone"], a.ids()), (False, ["A", "B"]))
        # And with something that a device drew meanwhile, which the file does not have.
        self.file.unlink()
        self.sync()
        a.put(piece("A"), piece("B"), piece("C"))
        a.sync()
        self.sync()
        self.file.write_text(text, "utf-8")
        self.assertEqual(self.sync()["changed"], 1)
        self.assertEqual((self.ids(), self.look()), (["A", "B", "C"], {"Peça": ""}))

    def test_another_board_took_the_name_of_one_that_was_deleted(self):
        _, a, _ = self.begin(piece("A"))
        self.file.unlink()
        self.make("Peça")
        self.sync()
        a.sync()
        self.assertTrue(a.head["gone"])
        self.assertEqual((self.names(), self.ids()), (["Peça"], []))

    def test_another_folder_of_the_notes_deletes_nothing(self):
        _, a, _ = self.begin(piece("A"))
        (VAULT / "Outra").mkdir()
        self.setting(str(VAULT / "Outra"))
        self.sync()
        a.sync()
        self.assertFalse(a.head["gone"])
        self.setting("")
        self.assertEqual(self.sync()["ready"], False)

    def test_another_name(self):
        _, a, b = self.begin(piece("A"))
        self.file.rename(FOLDER / "Ato.excalidraw")
        self.sync()
        a.sync()
        self.assertEqual(a.head["name"], "Ato")
        a.put(piece("A"), piece("B"), name="Cena")
        a.sync()
        self.sync()
        self.assertEqual((self.names(), self.ids(FOLDER / "Ato.excalidraw")), (["Ato"], ["A", "B"]), "the links to the file go on")
        self.assertEqual(self.look(), {"Cena": ""})

    def test_only_the_boards_made_here_go(self):
        (FOLDER / "Meu.excalidraw").write_text(drawn(piece("A")), "utf-8")
        self.sync()
        self.assertEqual(list(self.cloud.iterdir()), [])

    def test_without_internet_it_goes_the_next_time(self):
        _, a, _ = self.begin(piece("A"))
        self.there(piece("A"), piece("B"))
        self.offline = True
        said = self.call("POST", "/api/tablet/boards")
        self.assertEqual(said["error"], "Sem internet.")
        self.offline = False
        self.assertEqual(self.look(), {"Peça": "goes"})
        self.sync()
        a.sync()
        self.assertEqual(a.ids(), ["A", "B"])

    def test_one_that_cannot_be_read_does_not_stop_the_others(self):
        _, a, _ = self.begin(piece("A"))
        other = self.make("Outro")
        self.file.write_text('{"type": "exc', "utf-8")
        a.put(piece("A"), piece("B"))
        a.sync()
        said = self.sync()
        self.assertIn("“Peça” está incompleto", said["failed"][0]["what"])
        self.assertEqual((self.file.read_text("utf-8"), self.look()), ('{"type": "exc', {"Peça": "", "Outro": ""}))
        self.assertEqual(other["name"], "Outro")

    def test_what_a_later_reader_wrote(self):
        _, a, _ = self.begin(piece("A"))
        (self.cloud / share.file_name(a.key, "c" * 8)).write_bytes(share.to_file({"format": 2}))
        (self.cloud / share.file_name(a.key, "d" * 8)).write_bytes(b"\x1f\x8b half")
        said = self.sync()
        self.assertIn("mais nova do leitor", said["failed"][0]["what"])
        self.assertIn("mais nova do leitor", said["boards"][0]["problem"])

    def test_an_old_copy_of_the_database(self):
        """What this computer had told since is heard as from another, and its counts are not used again."""
        _, a, _ = self.begin(piece("A"))
        with db.db_session() as conn:
            old = tuple(conn.execute("SELECT * FROM board_shares").fetchone())
        self.there(piece("A"), piece("B"))
        self.sync()
        with db.db_session() as conn:
            conn.execute("UPDATE board_shares SET versions = ?, revision = ?", old[1:3])
        self.there(piece("A"), piece("B"), piece("C"))
        a.sync()
        self.sync()
        a.sync()
        self.assertEqual((self.ids(), a.ids()), (["A", "B", "C"], ["A", "B", "C"]))
