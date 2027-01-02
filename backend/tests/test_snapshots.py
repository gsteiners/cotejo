"""The snapshots of the dissertation: what is kept of a day, when the program keeps one by itself, and what is compared with what."""

import json
import threading
from datetime import datetime, timedelta
from unittest import mock

from app import db, language
from app.services import dissertation, snapshots
from tests.test_api import client
from tests.test_dissertation import FILL, REFERENCES, WholeCase

PEOPLE = "O historiador João Lima escreveu. O tenente Barroso leu, e João Lima riu."


class SnapshotCase(WholeCase):
    def setUp(self):
        super().setUp()
        self.chapter(1, "As estreias", PEOPLE)
        self.chapter(2, "Os ensaios", "O tenente Barroso voltou ao palco.")
        self.use()

    def forget(self):
        super().forget()
        with db.db_session() as conn:
            conn.execute("DELETE FROM dissertation_snapshots")

    def chapter(self, n, title, *paragraphs, notes=(), file=""):
        self.write(file or f"{n}.docx", ("Heading1", title), *paragraphs, FILL, notes=notes)

    def sql(self, text, *values):
        with db.db_session() as conn:
            return [tuple(r) for r in conn.execute(text, values)]

    def weekly(self):
        return self.call("/snapshots/weekly", "POST")

    def keep(self, label=""):
        return self.call("/snapshots", "POST", {"label": label})[0]["id"]

    def age(self, days):
        """As if all there is had been kept some days before."""
        for i, at in self.sql("SELECT id, at FROM dissertation_snapshots"):
            self.sql("UPDATE dissertation_snapshots SET at = ? WHERE id = ?", f"{datetime.fromisoformat(at) - timedelta(days=days):%Y-%m-%d %H:%M:%S}", i)

    def entry(self, name, *variants, kind="term"):
        r = client().post("/api/vocabulary", json={"kind": kind, "name": name, "variants": list(variants) or [name.lower()]})
        self.assertEqual(r.status_code, 200, r.text)
        return self.sql("SELECT id FROM vocabulary WHERE name = ?", name)[0][0]

    def people(self, against):
        data = self.call(f"/people?against={against}")
        self.against = data["against"]
        return {p["name"]: (p["before"] and p["before"]["total"], p["total"]) for p in data["people"]}

    def words(self, against, kind="term", notes="false"):
        data = self.call(f"/words?kind={kind}&notes={notes}&against={against}")
        self.against = data["against"]
        return {r["name"]: (r["before"] and (r["before"]["total"], r["before"]["counts"]), r["counts"]) for r in data["rows"]}


class TestKeeping(SnapshotCase):
    def test_only_numbers_are_kept(self):
        self.entry("Palco", "palco")
        self.chapter(3, "Os camarins", "Um (PRADO, 1998, p. 3).^1^", notes=["Arquivo Nacional. Série Justiça, XM 541, 1861. O palco."])
        self.write("4.docx", *REFERENCES)
        self.keep("  Qualificação ")
        (folder, made_by, label, text), = self.sql("SELECT folder, made_by, label, counts_json FROM dissertation_snapshots")
        self.assertEqual((made_by, label), ("user", "Qualificação"))
        kept = json.loads(text)
        self.assertEqual([(c["key"], c["name"]) for c in kept["chapters"]], [("1.docx", "As estreias"), ("2.docx", "Os ensaios"), ("3.docx", "Os camarins")])
        self.assertTrue(all(c["words"] > 40 for c in kept["chapters"]))
        self.assertEqual([c["noted"] > 0 for c in kept["chapters"]], [False, False, True])
        self.assertEqual({p["name"]: (p["forms"], p["counts"]) for p in kept["people"]}, {"João Lima": ({"João Lima": 2}, {"1.docx": 2}), "Barroso": ({"Barroso": 2}, {"1.docx": 1, "2.docx": 1})})
        self.assertEqual([(e["text"], e["all"]) for e in kept["term"]], [({"2.docx": 1}, {"2.docx": 1, "3.docx": 1})])
        self.assertEqual([(w["author"], w["title"], w["counts"]) for w in kept["works"]], [("Ana Prado", "Maestros do palco", {"3.docx": 1})])
        self.assertEqual(kept["sources"], [{"name": "Arquivo Nacional", "counts": {"3.docx": 1}}])
        for said in ("escreveu", "riu", "só dá tamanho", "XM 541"):
            self.assertNotIn(said, text)

    def test_what_is_stored_is_in_portuguese(self):
        self.addCleanup(language.use, "pt")
        self.chapter(3, "Os camarins", "Um (BRASIL, 1870).")
        language.use("en")
        self.keep()
        self.assertIn('"Documentos oficiais"', self.sql("SELECT counts_json FROM dissertation_snapshots")[0][0])
        self.assertIn("Official documents", [w["title"] for w in self.call("/support")["works"]])

    def test_names_days_and_deleting(self):
        mine = self.keep()
        self.age(30)
        self.chapter(2, "Os ensaios", "Nada.")
        own = self.weekly()[0]
        self.assertEqual([(s["made_by"], s["label"]) for s in self.weekly()], [("program", ""), ("user", "")])
        self.assertEqual([s["made_by"] for s in self.call(f"/snapshots/{own['id']}", "PUT", {"label": "  "})], ["program", "user"])  # no name was given
        named = self.call(f"/snapshots/{own['id']}", "PUT", {"label": "Qualificação"})[0]
        self.assertEqual(named, {**own, "made_by": "user", "label": "Qualificação"})  # the day is the same
        self.assertEqual(self.call(f"/snapshots/{own['id']}", "PUT", {"label": ""})[0]["made_by"], "user")
        self.assertEqual([s["id"] for s in self.call(f"/snapshots/{mine}", "DELETE")], [own["id"]])
        for method, body in (("PUT", {"label": "x"}), ("DELETE", None)):
            self.assertIn("não existe mais", self.call(f"/snapshots/{mine}", method, body, 404)["detail"])
        self.call(f"/people?against={mine}", status=404)
        self.call("/snapshots", "POST", {"label": "x" * 101}, 422)

    def test_only_those_of_the_folder(self):
        here = self.keep("Aqui")
        other = self.folder / "outra"
        other.mkdir()
        (other / "1.docx").write_bytes((self.folder / "1.docx").read_bytes())
        self.call(method="PUT", body={"folder": str(other)})
        self.assertEqual([s["made_by"] for s in self.weekly()], ["program"])
        self.call(f"/people?against={here}", status=404)
        self.call(f"/snapshots/{here}", "DELETE", status=404)
        self.call(method="PUT", body={"folder": f"{self.folder}/"})  # the same folder, written in another way
        self.assertEqual([s["label"] for s in self.weekly()], ["Aqui"])

    def test_the_user_is_told_why_nothing_was_kept(self):
        (self.folder / "3.docx").write_bytes(b"nada")
        self.assertIn("não consegui ler 3.docx", self.call("/snapshots", "POST", {}, 400)["detail"])
        self.call(method="PUT", body={"off": ["1.docx", "2.docx", "3.docx"]})
        self.assertIn("nenhum capítulo", self.call("/snapshots", "POST", {}, 400)["detail"])
        self.assertEqual(self.sql("SELECT * FROM dissertation_snapshots"), [])


class TestCurve(SnapshotCase):
    """The sums of each snapshot, for the curve of all of them."""

    SUMS = ("citations", "primary_citations", "bib_citations")

    def cite(self):
        self.chapter(3, "Os camarins", "Um (PRADO, 1998, p. 3).^1^", "Dois (PRADO, 1998; HALE, 1990).", notes=["Arquivo Nacional. Série Justiça, XM 541, 1861."])
        self.write("4.docx", *REFERENCES)

    def test_the_sums_of_each(self):
        self.keep("Sem citações")
        self.age(30)
        self.cite()
        self.keep("Com citações")
        last, first = self.weekly()
        self.assertEqual([first[k] for k in self.SUMS], [0, 0, 0])  # chapters that cite nothing were counted: it is not a gap
        self.assertEqual([last[k] for k in self.SUMS], [4, 1, 3])
        self.assertEqual(last["words"], sum(c["words"] for c in self.call()["chapters"]))
        self.assertGreater(last["words"], first["words"])

    def test_now_is_counted_as_a_snapshot_is(self):
        self.cite()
        self.keep()
        kept = self.weekly()[0]
        self.assertEqual(self.call("/snapshots/now"), {k: kept[k] for k in ("words", *self.SUMS)})
        self.assertEqual(len(self.weekly()), 1)  # and nothing was kept because of it

    def test_those_kept_before_the_curve(self):
        """As the first version wrote them, with a mark in `cited`; and one without what is counted now."""
        old = {
            "chapters": [{"key": "1.docx", "name": "As estreias", "file": "1.docx", "words": 900, "noted": 40, "cited": "da39a3ee5e6b"}, {"key": "2.docx", "name": "Os ensaios", "file": "2.docx", "words": 100, "noted": 0, "cited": "0"}],
            "people": [], "added": [], "term": [], "place": [],
            "works": [{"author": "Ana Prado", "title": "Maestros do palco", "year": 1998, "work_id": None, "zotero_key": "", "counts": {"1.docx": 7, "2.docx": 1}}],
            "sources": [{"name": "Arquivo Nacional", "counts": {"1.docx": 2}}],
        }
        self.keep()
        self.sql("UPDATE dissertation_snapshots SET counts_json = ?", json.dumps(old))
        self.assertEqual([self.weekly()[0][k] for k in ("words", *self.SUMS)], [1000, 10, 2, 8])
        self.sql("UPDATE dissertation_snapshots SET counts_json = ?", json.dumps({k: v for k, v in old.items() if k != "sources"}))
        self.assertEqual([self.weekly()[0][k] for k in ("words", *self.SUMS)], [1000, None, None, 8])

    def test_there_is_no_now_when_it_would_lack_a_chapter(self):
        self.keep()
        (self.folder / "3.docx").write_bytes(b"nada")
        self.assertIsNone(self.call("/snapshots/now"))
        self.call(method="PUT", body={"off": ["1.docx", "2.docx", "3.docx"]})
        self.assertIsNone(self.call("/snapshots/now"))


class TestWeekly(SnapshotCase):
    def test_once_a_week_and_only_if_something_changed(self):
        self.assertEqual(len(self.weekly()), 1)  # the first is what the others are compared with
        self.chapter(2, "Os ensaios", "O tenente Barroso voltou. Barroso saiu.")
        self.assertEqual(len(self.weekly()), 1)
        self.age(6)
        self.assertEqual(len(self.weekly()), 1)
        self.age(1)
        self.assertEqual(len(self.weekly()), 2)
        self.assertEqual(len(self.weekly()), 2)
        self.age(7)
        self.assertEqual(len(self.weekly()), 2)  # a week later, with the same text

    def test_one_of_the_user_counts_for_the_week(self):
        self.keep("Meu")
        self.chapter(2, "Os ensaios", "Nada.")
        self.assertEqual(len(self.weekly()), 1)
        self.age(7)
        self.assertEqual([s["made_by"] for s in self.weekly()], ["program", "user"])

    def test_the_days_are_those_of_the_calendar(self):
        self.keep()
        self.chapter(2, "Os ensaios", "Nada.")
        self.sql("UPDATE dissertation_snapshots SET at = ?", f"{datetime.now() - timedelta(days=7):%Y-%m-%d} 23:59:59")
        self.assertEqual(len(self.weekly()), 2)

    def test_what_is_not_a_change(self):
        self.keep()
        self.age(7)
        dissertation._whole = None  # as when the program opens again
        dissertation._paragraphs.clear()
        self.entry("Ausente", "ausente")  # it is nowhere
        (self.folder / "2.docx").rename(self.folder / "9 Os ensaios.docx")
        self.assertEqual(len(self.weekly()), 1)
        self.entry("Palco", "palco")
        self.assertEqual(len(self.weekly()), 2)

    def test_another_citation_of_the_same_size_is_a_change(self):
        self.chapter(2, "Os ensaios", "Um (PRADO, 1998).")
        self.keep()
        self.age(7)
        self.chapter(2, "Os ensaios", "Um (HALE, 1990).")
        self.assertEqual(len(self.weekly()), 2)

    def test_nothing_is_kept_when_something_was_not_read(self):
        self.keep()
        self.age(7)
        good = (self.folder / "2.docx").read_bytes()
        (self.folder / "2.docx").write_bytes(b"nada")
        self.assertEqual(len(self.weekly()), 1)
        (self.folder / "2.docx").write_bytes(good)
        read = type(self.folder).read_bytes

        def locked(path):  # as Word does
            if path.name == "2.docx":
                raise PermissionError(13, "in use")
            return read(path)

        self.chapter(1, "As estreias", "Nada.")
        dissertation._paragraphs.clear()
        with mock.patch.object(type(self.folder), "read_bytes", locked):
            self.assertEqual(len(self.weekly()), 1)
        away = self.folder.with_name(self.folder.name + "-longe")
        self.folder.rename(away)
        try:
            self.assertEqual(len(self.weekly()), 1)
        finally:
            away.rename(self.folder)
        self.assertEqual(len(self.weekly()), 2)

    def test_what_was_deleted_does_not_come_back_at_once(self):
        only = self.weekly()[0]["id"]
        self.assertEqual(self.call(f"/snapshots/{only}", "DELETE"), [])
        self.assertEqual(self.weekly(), [])
        with mock.patch.object(snapshots, "datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime.now() + timedelta(days=7)
            self.assertEqual(len(self.weekly()), 1)

    def test_two_windows_keep_only_one(self):
        both = threading.Barrier(2, timeout=20)
        count = snapshots.count

        def together(conn, whole):  # the two have seen that it is time before any of them keeps it
            counts = count(conn, whole)
            both.wait()
            return counts

        seen = []

        def window():
            with db.db_session() as conn:
                seen.append(len(snapshots.weekly(conn)))

        with mock.patch.object(snapshots, "count", together):
            windows = [threading.Thread(target=window) for _ in range(2)]
            [w.start() for w in windows]
            [w.join() for w in windows]
        self.assertEqual((seen, len(self.sql("SELECT * FROM dissertation_snapshots"))), ([1, 1], 1))

    def test_without_a_folder(self):
        self.forget()
        self.assertEqual(self.weekly(), [])


class TestMovedFolder(SnapshotCase):
    def setUp(self):
        super().setUp()
        self.keep("Qualificação")
        self.new = self.folder.with_name(self.folder.name + "-nova")
        self.addCleanup(lambda: self.new.is_dir() and self.new.rename(self.folder))

    def move(self):
        self.folder.rename(self.new)
        return self.call(method="PUT", body={"folder": str(self.new)})["left"]

    def bring(self, on, folder="", status=200):
        return self.call("/snapshots/bring", "POST", {"folder": folder or str(self.folder), "on": on}, status)

    def names(self):
        return [s["label"] for s in self.weekly()]

    def test_they_are_offered_and_brought(self):
        self.assertIsNone(self.call()["left"])
        self.assertEqual(self.move(), {"folder": str(self.folder), "count": 1, "goals": 0, "lines": 0})
        self.assertEqual(self.names(), [])  # nothing is brought without the user, and none is made that would be the same as the last
        self.assertIsNone(self.bring(True)["left"])
        self.assertEqual(self.names(), ["Qualificação"])
        self.bring(True, status=404)
        self.age(7)
        self.assertEqual(self.names(), ["Qualificação"])  # the text is the same

    def test_another_dissertation(self):
        self.move()
        self.assertIsNone(self.bring(False)["left"])
        self.assertEqual(self.names(), [""])  # the first of this one
        self.assertEqual([r[0] for r in self.sql("SELECT label FROM dissertation_snapshots ORDER BY id")], ["Qualificação", ""])

    def test_the_week_goes_on_without_an_answer(self):
        self.move()
        self.age(7)
        self.folder, old = self.new, self.folder
        self.chapter(1, "As estreias", "Nada.")
        self.folder = old
        self.assertEqual(self.names(), [""])
        self.bring(True)
        self.assertEqual(self.names(), ["", "Qualificação"])

    def test_only_when_the_old_one_is_gone(self):
        other = self.folder / "outra"
        other.mkdir()
        (other / "1.docx").write_bytes((self.folder / "1.docx").read_bytes())
        self.assertIsNone(self.call(method="PUT", body={"folder": str(other)})["left"])
        self.bring(True, status=404)

    def test_a_wrong_folder_on_the_way_and_the_old_one_back(self):
        wrong = self.folder.with_name(self.folder.name + "-errada")
        wrong.mkdir()
        self.addCleanup(wrong.rmdir)
        self.write("x.docx", FILL)
        (self.folder / "x.docx").rename(wrong / "x.docx")
        self.addCleanup((wrong / "x.docx").unlink)
        self.folder.rename(self.new)
        self.call(method="PUT", body={"folder": str(wrong)})
        self.assertEqual(self.call(method="PUT", body={"folder": str(self.new)})["left"]["count"], 1)  # still offered
        self.new.rename(self.folder)
        self.assertIsNone(self.call()["left"])

    def test_the_example_has_no_part_in_it(self):
        before = dissertation.EXAMPLE
        self.addCleanup(setattr, dissertation, "EXAMPLE", before)
        dissertation.EXAMPLE = self.new
        self.assertIsNone(self.move())
        dissertation.EXAMPLE = self.folder
        self.call(method="PUT", body={"folder": str(self.new)})
        with db.db_session() as conn:
            dissertation.choose(conn, left=[])
        self.new.rename(self.folder)
        self.use()
        self.assertIsNone(self.move())


class TestComparing(SnapshotCase):
    def test_only_what_changed(self):
        self.entry("Palco", "palco")
        self.entry("Teatro", "teatro", "historiador")
        then = self.keep()
        self.assertEqual(self.people(then), {"João Lima": (2, 2), "Barroso": (2, 2)})
        self.chapter(2, "Os ensaios", "O tenente Barroso voltou ao palco, e Barroso saiu do palco.")
        dissertation._whole = None
        self.assertEqual(self.people(then), {"João Lima": (2, 2), "Barroso": (2, 3)})
        self.assertEqual(self.words(then), {"Palco": ((1, {"2.docx": 1}), {"2.docx": 2}), "Teatro": ((1, {"1.docx": 1}), {"1.docx": 1})})
        now = {c["key"]: c["words"] for c in self.call()["chapters"]}
        self.assertEqual(self.against["chapters"]["1.docx"], now["1.docx"])
        self.assertLess(self.against["chapters"]["2.docx"], now["2.docx"])
        self.assertEqual((self.against["gone"], self.against["unread"], self.against["lost"]), ([], [], []))

    def test_without_a_snapshot_the_tables_are_as_they_were(self):
        self.assertNotIn("against", self.call("/people"))
        self.assertNotIn("against", self.call("/words"))

    def test_the_notes_are_compared_with_the_notes(self):
        self.entry("Palco", "palco")
        self.chapter(2, "Os ensaios", "Um palco.^1^", notes=["Outro palco."])
        then = self.keep()
        self.assertEqual(self.words(then)["Palco"][0][0], 1)
        short = self.against["words"]
        self.assertEqual(self.words(then, notes="true")["Palco"][0][0], 2)
        self.assertEqual(self.against["words"], short + 2)

    def test_an_entry_made_later_was_not_counted(self):
        self.entry("Lisboa", "Lisboa", kind="place")
        then = self.keep()
        self.entry("Palco", "palco")
        self.assertEqual(self.words(then), {"Palco": (None, {"2.docx": 1})})
        self.assertEqual(self.words(then, "place"), {"Lisboa": ((0, {}), {})})  # this one was, and there was none

    def test_an_entry_that_is_sought_in_another_way(self):
        was = self.entry("Palco", "palco")
        then = self.keep()
        r = client().put(f"/api/vocabulary/{was}", json={"kind": "term", "name": "Palcos", "variants": ["palco", "tenente"]})
        self.assertEqual(r.status_code, 200, r.text)
        row = self.call(f"/words?against={then}")["rows"][0]
        self.assertEqual((row["before"]["total"], row["sought"]), (1, ["palco"]))

    def test_a_person_whose_name_grew(self):
        then = self.keep()
        self.chapter(1, "As estreias", "O historiador João Lima escreveu, e João Lima riu. O tenente Manuel Barroso leu.")
        self.chapter(2, "Os ensaios", "O tenente Barroso voltou ao palco.")
        self.assertEqual(self.people(then), {"João Lima": (2, 2), "Manuel Barroso": (2, 2)})
        self.chapter(2, "Os ensaios", "O tenente Manuel Barroso voltou ao palco.")  # nowhere by the surname alone
        self.assertEqual((self.people(then)["Manuel Barroso"], self.against["lost"]), ((2, 2), []))

    def test_the_same_surname_is_not_the_same_person(self):
        self.chapter(1, "As estreias", "O tenente José Pinto partiu, e Pinto voltou.")
        then = self.keep()
        self.chapter(1, "As estreias", "O tenente Francisco Pinto partiu, e Pinto voltou.")
        self.assertEqual(self.people(then), {"Francisco Pinto": (0, 2), "Barroso": (1, 1)})
        self.assertEqual([(p["name"], p["before"]) for p in self.against["lost"]], [("José Pinto", {"counts": {"1.docx": 2}, "total": 2})])

    def test_a_name_that_may_now_be_of_two(self):
        then = self.keep()  # Barroso, in both chapters
        self.chapter(1, "As estreias", "O tenente Manuel Barroso leu.")
        self.chapter(2, "Os ensaios", "O general Pedro Barroso voltou.")
        self.assertEqual(self.people(then), {"Manuel Barroso": (None, 1), "Pedro Barroso": (None, 1)})
        self.assertEqual([p["name"] for p in self.against["lost"]], ["João Lima"])

    def test_who_was_not_looked_for(self):
        self.chapter(2, "Os ensaios", "O velho Quincas riu, e João Lima também.")
        then = self.keep()
        say = lambda name, what, on=True: self.call("/people", "POST", {"name": name, "what": what, "on": on})
        say("Quincas", "added")
        self.assertEqual(self.people(then)["Quincas"], (None, 1))
        later = self.keep()
        self.assertEqual(self.people(later)["Quincas"], (1, 1))
        say("Quincas", "added", False)
        self.people(later)
        self.assertEqual(self.against["lost"], [])
        say("barroso", "hidden")
        self.chapter(1, "As estreias", "O historiador João Lima escreveu.")
        self.assertEqual((self.people(then), self.against["lost"]), ({"João Lima": (3, 2)}, []))

    def test_a_file_with_another_name(self):
        self.entry("Palco", "palco")
        then = self.keep()
        (self.folder / "2.docx").rename(self.folder / "3 Os ensaios.docx")
        self.assertEqual(self.words(then)["Palco"], ((1, {"3 Os ensaios.docx": 1}), {"3 Os ensaios.docx": 1}))
        self.assertEqual(self.against["gone"], [])
        (self.folder / "3 Os ensaios.docx").unlink()
        self.chapter(2, "Outro título", "O tenente Barroso voltou ao palco.", file="Novo.docx")
        before, now = self.words(then)["Palco"]
        self.assertEqual((before, now), ((1, {}), {"Novo.docx": 1}))
        self.assertIsNone(self.against["chapters"]["Novo.docx"])  # it is new, and not one that lost anything
        self.assertEqual([c["name"] for c in self.against["gone"]], ["Os ensaios"])

    def test_a_chapter_put_in_the_middle(self):
        then = self.keep()
        self.chapter(3, "Os ensaios", "O tenente Barroso voltou ao palco.")
        self.chapter(2, "Os camarins", "Nada.")
        self.people(then)
        self.assertEqual([self.against["chapters"][f"{n}.docx"] is None for n in (1, 2, 3)], [False, True, False])
        self.assertEqual(self.against["gone"], [])

    def test_a_chapter_with_another_title(self):
        then = self.keep()
        self.chapter(2, "Os bastidores", "O tenente Barroso voltou ao palco.")
        self.people(then)
        self.assertTrue(all(self.against["chapters"].values()))

    def test_a_file_that_is_now_many_chapters(self):
        pair = snapshots._pair([{"key": "t.docx", "file": "t.docx", "name": "Capítulo 1"}], [{"key": f"t.docx|Capítulo {n}", "file": "t.docx", "name": f"Capítulo {n}"} for n in (1, 2)])
        self.assertEqual(pair, {})

    def test_a_chapter_that_cannot_be_read_now_lost_nothing(self):
        then = self.keep()
        (self.folder / "2.docx").write_bytes(b"nada")
        self.assertEqual(self.people(then), {"João Lima": (2, 2), "Barroso": (1, 1)})
        self.assertEqual((self.against["unread"], self.against["gone"]), (["Os ensaios"], []))
        self.assertEqual(self.against["words"], sum(c["words"] for c in self.call()["chapters"]))

    def test_a_file_with_another_name_that_cannot_be_read(self):
        then = self.keep()
        (self.folder / "2.docx").unlink()
        (self.folder / "3.docx").write_bytes(b"nada")
        self.people(then)
        self.assertEqual((self.against["unread"], self.against["gone"], self.against["lost"]), (["Os ensaios"], [], []))
        self.chapter(3, "Os bastidores", "Nada.")
        self.people(then)
        self.assertEqual((self.against["unread"], [c["name"] for c in self.against["gone"]]), ([], ["Os ensaios"]))

    def test_who_is_known_by_a_chapter_that_cannot_be_read_did_not_leave(self):
        self.chapter(1, "As estreias", "João Lima escreveu, e Amaral leu.")
        self.chapter(2, "Os ensaios", "O ministro Pedro Amaral voltou.")
        then = self.keep()
        self.assertEqual(self.people(then)["Pedro Amaral"], (2, 2))
        (self.folder / "2.docx").write_bytes(b"nada")
        self.assertNotIn("Pedro Amaral", self.people(then))  # in the first chapter there is only a surname, of nobody
        self.assertEqual(self.against["lost"], [])


class TestOnlyCited(SnapshotCase):
    """Who is only in the notes and citations is not in a snapshot, which is of the text."""

    def test_it_is_not_kept_and_is_no_change(self):
        self.chapter(3, "Os camarins", "Um (PRADO, 1998, p. 3).")
        self.write("4.docx", *REFERENCES)
        self.keep()
        (text,), = self.sql("SELECT counts_json FROM dissertation_snapshots")
        self.assertNotIn("Ana Prado", [p["name"] for p in json.loads(text)["people"]])
        kept = self.sql("SELECT id FROM dissertation_snapshots")[0][0]
        data = self.call(f"/people?against={kept}")
        self.assertEqual([(p["name"], p["before"]) for p in data["cited"]], [("Ana Prado", {"counts": {}, "total": 0})])
        self.assertEqual(data["against"]["lost"], [])

    def test_who_left_the_text_and_is_still_cited(self):
        self.chapter(3, "Os camarins", "Ana Prado e o tenente Gustavo Mota riram (PRADO, 1998, p. 3).")
        self.write("4.docx", *REFERENCES)
        kept = self.keep()
        self.chapter(3, "Os camarins", "Um (PRADO, 1998, p. 3). Dois (MOTA, 1970).")
        data = self.call(f"/people?against={kept}")
        before = {p["name"]: p["before"] for p in data["cited"]}
        self.assertEqual(before["Ana Prado"], {"counts": {"3.docx": 1}, "total": 1})
        self.assertEqual(before["Rui da Mota"]["total"], 0, "the lieutenant is another one")
        self.assertEqual([p["name"] for p in data["against"]["lost"]], ["Gustavo Mota"])
        self.assertNotIn("Ana Prado", [p["name"] for p in data["people"]])
