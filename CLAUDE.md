# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Cotejo is a local-only workbench for reading and citation analysis, made for research in history. A FastAPI + SQLite backend (`backend/app`, managed with `uv`) serves a built React SPA (`frontend/src`, managed with `bun`). The interface is in Portuguese or English; what is stored is in Portuguese, and code and comments are in English.

This file has what the code does not say by itself: boundaries, rules that hold between modules, and contracts with other programs. How a feature works is in the docstring of its module: read that of a service before changing it, and keep it up to date.

## Commands

```powershell
.\start.ps1                                          # 127.0.0.1:8000 on data\meu_acervo.db; ./start.sh on Linux
.\abrir.ps1                                          # what the shortcut runs: the same, with no terminal (`pythonw -m app.desktop`); it is closed on its screen
cd backend; uv run python -m unittest                # all tests; they use a temporary folder and a fake Ollama
cd backend; uv run python -m unittest tests.test_api
cd backend; uv run python -m app.measure             # reads again the works the user checked and compares; exit 1 if one got worse
cd frontend; bun install; bun run build              # tsc -b && vite build; there is no linter
bash scripts/demo/all.sh build/demo                  # the demonstration for the browser, made and gone through in one: what GitHub runs before it publishes it
cd frontend; bun run lang                            # every text of the interface has its English, and none was left out of `tr`
bash scripts/check.sh                                # all of these but `measure`, with the tests in many processes: what the CI runs
uv run --no-project python packaging/folder.py build/Cotejo    # the folder that the packages carry, for the system where it runs, with its own Python; needs `bun run build` before
```

- `scripts/demo/make.py <new folder>` makes an invented library about the theatre, which isolates itself and is always the same: start the program over its `data` with the variables below to try things without a copy of the user's. Its PDFs are read by the engine and nothing is put in by hand, so a change in the engine changes the counts of `tests/test_demo.py`: look at what changed before writing them again. What it makes does not go to git. Everything in it is invented, and the names were looked up: do the same with a new one.
- The backend serves `frontend/dist`, so frontend changes appear only after `bun run build`. `start.ps1` builds only when `dist` is missing, and does not reload Python changes: the header warns when the Python files are newer than the server (`outdated`, in `/api/bootstrap`). For HMR, `bun run dev` (port 5173, proxies `/api` to :8000).
- Start the server with `python -m uvicorn`: the `uvicorn` launcher in the venv breaks when the project folder moves.
- `app.measure` opens the database in `data/`, which updates it, and its first run writes the baseline (`data/gabarito.json`): use a copy. `--aceitar` replaces the baseline, which is the user's decision.

## Boundaries

`data/` may hold months of somebody's corrections: never delete it or run an experiment on it. To try things out, copy it elsewhere and start the program with all of these, as each one left out means the real thing:

| Variable | For a copy | Without it |
|---|---|---|
| `COTEJO_DATA_DIR` | the copy (database, `pdfs/`, `backups/`) | the real `data/`, or the folder of the system when `instalado` is beside `backend` (`system.data_folder`) |
| `COTEJO_DB_PATH` | unset, or inside the copy; it overrides the database alone | the one in `COTEJO_DATA_DIR` |
| `COTEJO_ZOTERO_URL` | an address where nothing listens, or a test server | the real Zotero, at port 23119 |
| `COTEJO_ZOTERO_DIR` | a folder that is not there, unless the copy needs the works and files of Zotero | the folder that Zotero's preferences say, which is only read: but its codes come to the library as soon as *Códigos* opens. The folder in the settings wins over it |
| `COTEJO_KOOFR_URL` | the same | the user's Koofr, with the stored password |
| `COTEJO_DEEPL_URL` | the same | DeepL, which spends the user's characters |
| `COTEJO_AI_URL` | the same, one for the three | Claude, Gemini and ChatGPT, with the stored keys, which spend the user's money |
| `COTEJO_OPENALEX_URL` | the same | OpenAlex, with the stored key if there is one, which spends the limit of the day |
| `COTEJO_UPDATES_URL` | the same; only what was installed, with `instalado` beside `backend`, ever asks it | GitHub, which is asked for the last version |
| `COTEJO_OBSIDIAN_DIR` | empty, or a folder of an invented vault | the vault of the settings |

In PowerShell 5.1, `$env:X = ''` deletes the variable: there, point `COTEJO_OBSIDIAN_DIR` to an invented vault, or the real one is used. The first two are read once, when `app.db` is imported. `COTEJO_TESSERACT` says where Tesseract is, or `none`, as in the tests. `COTEJO_PORT` is the port of `desktop.py`, 8000 without it: a copy opened by it takes another, far from that of the user. To try that, or a link to a highlight, without opening the user's browser, set `BROWSER`.

- **Zotero** is the user's library. Read only: never write to `zotero.sqlite`, and never move, change or delete a file there, with the one exception below. The program changes only two things in it, on the user's action and by asking Zotero itself (`zotero_write.py`): highlights with their codes, and the reading notes made here. The notes the user made there are only shown.
- **The one file of Zotero that is changed** is a linked PDF whose text was done again (`ocr/exchange.py`): one work at each click, never many at once, by a copy that `doubts.up_to_date` gave, with the original kept in `data/originais`. The same work may be exchanged again, as the user goes on correcting it: each time is a click of theirs, the copy is always written from the first original, and only that one is kept. Attachments inside Zotero (`storage:`) are refused, as it synchronises them itself. Nothing else may write there, and widening this is the user's decision.
- **The Obsidian vault** is the user's too. The program writes there only on their click and in the folder of the setting `obsidian_dir`: in a note, only what is between its marks; of the pictures, only those of crops that it made and nobody changed (`obsidian.py`); of the drawings, only the boards made here or in the reader (`boards.py`, `board_sync.py`). It deletes nothing there. `drawings.py` reads the whole vault and writes nothing.
- **What leaves the computer.** The works, the dissertation and the notes stay here, with these exceptions: the OpenAlex import; for who chose DeepL, the passage to translate with the text around it; for who chose Claude, Gemini or ChatGPT, what is asked of that model: the question with the passages found, the figures of a map, the notes when their review is on, the passages of a through line of the dissertation, and the pictures of pages and notes; and the works sent to the tablet and the boards made here, with their pictures, through the user's own Koofr. Each goes only when the user asks for it. Of the dissertation, only the passages of that through line go to a paid model, with its name and note and the titles of their chapters and sections: after the screen shows which they are, how many and to whom, and the user agrees, each time (`through_lines.asking`). Opening a screen that shows the tablet asks Koofr what is there, and changes nothing. An installed program asks GitHub once a day which is the last version, with nothing of the user in it, until they switch it off; a clone never does (`updates.py`). Any other way out is the user's decision.
- **The chapters** of the dissertation are read where they are, in a folder of the user: never write there. A chapter given to review is not kept, only its findings.
- **Tesseract** and its languages are installed by the user: the program downloads nothing, and says how in the settings.
- Delete a file of a work only through `db.resolve_upload`, which accepts nothing outside `data/pdfs`: the others belong to Zotero.

### Windows and Linux (`system.py`)

- What depends on the system asks `system.WINDOWS`, and the screen `system` of `useShared()`: no instruction may teach the other one. Each has its own whole text, and not pieces put together. The tests of one must pass in the other, which the CI runs: to try Windows there, change `system.WINDOWS` and not `sys.platform`.
- Without the fonts of Windows, `pdf._digit_models` has only the three of PyMuPDF, and it is enough: over 39 scanned books, 7,463 calls of notes were found with them and 7,464 without.
- `db.init_db` refuses a library of a later version before it writes anything. Keep that first.

### With no terminal (`desktop.py`)

- Two programs must never have the same library, as both would send to Zotero. `desktop.py` holds the file `*.aberto` beside the database while its process lives, and asks who is at the port (`GET /api/program`, with `library`). Keep that route and that field: a later version asks an earlier one.
- It takes the port before it opens the database, and closes only through the `lifespan`. What starts a process or a thread stops there, or the program stays open with nothing on the screen: after adding one, open and close it ten times and see what is left. Every process is started with `CREATE_NO_WINDOW`.
- What would stop halfway, and not go on by itself when it opens again, goes in `program.doing`, which asks first.
- The log never has passages, notes, keys or addresses: an error of a type that is not in `SAFE` goes without its words. Do not put them in a `log.…` either.
- With port 8000 taken by another program, it opens at one of the next twenty, and what is kept outside (cards, notes, copied links) still has 8000: `program.home`, and `HOME` in `reader/links.ts`.
- Closing asks each window whether it has something not saved, by the same `beforeunload` that the browser uses (`unsaved`, in `Quit.tsx`): what is written and waits for a save must answer it, or be kept in the browser until it is saved, as a reading note is.
- That the program goes on without its page is said by `TabNotice` while it is open, and never by a `beforeunload` of its own: the browser shows only its own words there, and `unsaved` would take it for something to save.

### The packages (`packaging/`)

- The installed folder is this one with a Python beside it: `folder.py` makes it, from what git knows and the versions of `uv.lock`, and `cotejo.iss` packs it for Windows and `deb.py` for Ubuntu, Mint and Debian. The file `instalado` in it is what sends the library to the folder of the system.
- Nothing in them may touch the library, not even to uninstall: it only says where it is. An update deletes the old `python`, `backend`, `frontend` and `LICENSES` whole, as Python would load a file left from before. Both close the program with `--encerrar`, and when that gives `desktop.OPEN_STILL` they change nothing.
- A computer that has other programs hides what is missing: the library of C++ that PyMuPDF asks for is not in a new Windows, and no test here or in GitHub sees it. `folder.add_runtime` brings it and looks for others. After adding or updating a library with compiled parts, try the installer in the Windows Sandbox too.
- What is left out of the libraries (`LEFT_OUT`) is used by nobody here: after changing it, or the libraries, run `folder.py` with `--all-tests`.
- In Linux, `folder.check_linux` refuses what asks for a system newer than Debian 10 (`NEWEST`) or for a library that is not in `OF_LINUX`: a new one goes there and in the `Depends` of `deb.py`. The folder is of the administrator, so nothing may write in it, and its Python is compiled before.
- `prove.ps1` and `prove.py` install, use, update and uninstall, and are only for what is thrown away (the Sandbox, a container, or GitHub): never run them, nor the installer, in the user's computer. The app of Claude also shows its own copy of `%LOCALAPPDATA%`, where what it says of an installation is not true.
- The files are not signed. Smart App Control, where it is on, blocks the installer and the compiled libraries as well, and has no exceptions.
- An installed program updates itself on the user's click (`services/updates.py`), by the same package that somebody would open: what closes, replaces and keeps is only in `cotejo.iss` and `deb.py`. The versions that are already out look for the names of the files, `SHA256SUMS.txt`, the tag `v1.2.3` and the parameter `/ABRIR` as they were when they were made: never change those. To try it, `packaging/github.py` is a GitHub of this computer. Never let it install in the user's computer.
- The number of the version is that of `app/version.py`, and `tests/test_version.py` says where else it is. A tag `v…` makes `release.yml` leave a draft: publishing it, and pushing the tag, are the user's.

### The demonstration (`frontend/demo`, `scripts/demo`)

- It is this same program in a browser, over the library about the theatre: Python runs in a worker (Pyodide), a service worker gives it what the page asks of `/api`, and nothing is kept. All that is different there is in `scripts/demo/browser.py` and in `CHANGED`, of `vite.demo.config.ts`: never ask in the program whether it is the demonstration.
- It has no threads, processes, PyMuPDF, numpy, network or other programs, and its pages come drawn (`publish.py`). A new route that needs one of these goes in `REFUSED`, and one that the screens ask by themselves must still answer. `tests/test_demo.py` calls all those that only read.
- It is in the same site as the reader for Android, which keeps there what its user did: the service worker takes only `/cotejo/`, only caches that begin with `cotejo-demo-` are deleted, and `localStorage` is changed for `demoKept`, in `kept.ts`.
- `frontend/prove/demo.ts` goes through it in a real browser. The pane of the app of Claude accepts no service worker, so open it in another: `bun prove/serve.ts <folder>` serves it as GitHub Pages does.
- Nothing of this computer may go in it, and `publish.py` refuses it (`_guard`). GitHub makes it and publishes it (`pages.yml`) when the user publishes a version, or by hand.

### Local-only guard (`security.py`)

- Requests must name a local Host, and changes must come from the program's own page. Bodies are capped at 5 MiB, except those of `UPLOADS`: a new upload endpoint needs its own line there.
- The CSP is `'self'` only: bundle fonts and scripts, never load them from a CDN. `boardFonts`, in `vite.config.ts`, takes the CDN out of Excalidraw. After changing its version, open a board with cards and see that `restore` of the Obsidian plugin keeps all of what is saved.
- The `sandbox` in the answer of `/api/documents/{id}/picture` keeps the scripts of an SVG from running as ours.
- The keys of DeepL, of OpenAlex and of the paid models are in `app_settings`, and so in the backups. The page only gets whether there is each (`_shown`, in `routes/ingest.py`, by `llm_provider.KEYS`, where a new one goes too): never send them, log them or put them in an address.

## Languages

- Portuguese is the language of the source, and the key of each translation. A new text needs its English in the same change, or `bun run lang` and `tests/test_language.py` fail.
- Frontend: `` tr`Abrir ${name}` ``, or `` trn`…` `` when what goes inside has elements, from `lang/index.ts`, with the English in `lang/en.ts`. After `##` comes the sense of a word that has two in English. The language is read once, when the page loads, so constants outside components may use `tr`.
- Backend: the catalogue is `english.py`, and `language.py` uses it on the way out. Raise `HTTPException` in Portuguese: `main.py` translates its `detail`. In an answer, the fields in `language.SPOKEN` are translated by `Answer`; any other text goes through `language.say`. In the catalogue `{}` is a value as it is, and `{*}` one that is itself in the catalogue.
- Never store English, and never compare with a text that was already translated: the rules, the undo and the tablet compare what is stored.
- What belongs to the user or to the sources is not translated: titles, codes, collections, names of archives and newspapers, and references, which are always in ABNT. `measure.py` speaks only Portuguese.
- The prompts of the AI, the starters of the vocabulary and the CSV follow the language chosen; the search takes its fields in both (`autor:`, `author:`). The words of the addresses (`#/leitor`, `?obra=`) are Portuguese in both.

## Database

- `routes/*` are thin; logic lives in `services/*`, which take a `sqlite3.Connection` and use raw SQL. `db_session()` commits on exit and rolls back on exception. Don't hold one open while a model writes: open one to read and another to save.
- `SCHEMA_SQL` in `db.py` creates missing tables, and its comments document the values of the enums. Anything else (a new column, a data fix) is a function appended to `MIGRATIONS`: never edit or reorder one that has already run, as `PRAGMA user_version` counts them. A backup goes to `data/backups` before any run.
- `works_fts` and `passages_fts` have no triggers: code that changes `works` or `citation_events` must call `rebuild_fts(conn)` or update the FTS rows. They cut words as if they were English (`aprendizes` becomes `aprend`): build queries with `search.fts_query`, which allows for it.
- A year of 0 means unknown: show years with `yearLabel()`. Older names survive: `thinkers` are authors, `schools` are currents ("correntes").
- A member of a current with a work here is in `school_members`, and one who is only cited in `school_names`: read both with `currents.members`. Few citations have `cited_thinker_id`, so they are found by name (`names.same_person`).
- `same_people` has the names that the user said are of one person, and is only an equivalence (`same_people.py`): no record changes, and nothing that writes may know of it, or separating them would not give back what there was. Whoever reads authors asks `People`: `of` says who a citation is of, `ids` gives all the records of an author, `main` the one that stands for them, and `same` and `may_be` go in the place of `same_person` and `compatible`. A new map or list of authors must do the same, and its screen follows `people` of `useShared()`. Never join names but by the user's click, two at a time and after showing the works of each. The author of a reference stays as the work has it.
- `works.reading_only` is a work the user only wants to read: its text is read, and the citation engine does not run. The `reading_only` of a followed collection is for the works that arrive later; importing and synchronising never change it in a work already here.
- `pdf_exchanges` notes each step of an exchange before it is done, and goes by the key of Zotero, so that an original stays listed when its work is deleted. After a failure or a restart, what decides is the digest of the file that is there, and a file that is neither the original nor our copy is never touched. `exchange.recover` comes before `resume_reading` when the program opens. While a file is exchanged its document is `reading`, and the mirror is locked.
- When a work is exchanged again, that is another row: `old_sha256` is always the first original and `from_sha256` the file that was there, and `last_edit` is that of the first. Where the original is, is told only by `ocr/originals.py`: never take the file of the library for it, as it may be a copy of ours. `written_json` says what the copy that is there has of the user, and in `pages` which pages were done again in it, and so what is still to go.
- A copy may have only some pages done again (`ocr_jobs`): `asked_json` has all that were asked for, and `done_json` those of the copy that was accepted. Whoever reads the copy goes by `done_json`: in the other pages the text is that of before, nothing can be corrected (`doubts.page`), and what the user had said there waits. While more pages are asked for, the copy that is there stays, and only `queue._do` puts another in its place, once it is accepted. Never delete it when they are refused or given up.
- A word may be corrected from the Reader (`reader/Correct.tsx`): the place selected there is in the text of the database, and `doubts.selected` finds its words in the copy by their boxes, as the two texts may be read by others. Never change `pages` there, nor show the corrected text as if it were that of the page: all the places kept in it would move. It waits, marked (`doubts.waiting`), for the next exchange.
- Only the user deletes what is in `data/originais`, through `exchange.delete_original`: no cleaning, not even of a deleted work, may do it.
- To undo an exchange, the updates of the texts of highlights (`text`) are undone first and the work is read after: the other way, `carry.note_texts` would take them for texts of somebody else. `highlights.take_back_texts` does it for all since the first exchange, in any order, and leaves what the user did to the same highlights later.
- What adds files to read, or ends a reading, calls `quality.start()`. What deletes works calls `queue.forget` (`services/ocr`) with their documents, or their folders stay in `data/ocr`.

### Citations and corrections

- `citation_events` is the central table: one row per citation that counts. Maps, ledgers and currents are computed from it, on demand.
- Every correction goes through `services/corrections.py`, which records the whole rows before and after it in `citation_edits`. Never change `citation_events` on the user's behalf anywhere else, or undo and re-reading break. The one exception is `identify.relink`, which only fills which work a citation is of: call it after adding works.
- What was undone may be done again (`redo.py`), in the order it was undone, until something else changes in that work, or in the codes: in the three logs (`citation_edits`, `highlight_edits`, `code_edits`), `undone` is 0 in force, 1 undone for good, and from 2 on the turn in which it comes back, the highest first. Citations and highlights of a work have one order, which only the server tells (`redoable`). A new kind of change calls `redo.forget`.
- Reading a work again replaces its citation events, except those the user reviewed (`review != ''`), so their ids are not stable. What must last keeps a copy of the passage, or the work and page, and never the id. The ids of notes and of highlights change too: a highlight is known by its Zotero key, and a note by its number and first words (`comment_notes`).
- `origins_json` tells which extracted citations a row stands for, and `reapply` uses it after each reading, so that what was corrected or rejected does not come back. A source and the work it is quoted in come from one reference and have equal origins: what tells them apart is `via_source_id` (`_key`).
- When the text of a PDF changes and its pages do not, what the user did goes to the new text by the boxes of the words, and not by its letters (`carry.py`). `carry.Before` is made before `save_pages` and before the notes are deleted, as nothing knows the old text after that. A new table or column that keeps a place, a passage, the number of a note or a key made of its text needs its part there, also inside the JSON of `citation_edits`. What finds no place stays as it was and is shown (`checking.lost`): never delete it.
- The user may correct a note, and not only the citation (`note_edits.py`, through `corrections.correct_note`): joined with a neighbour, marked in the page, one of its ends dragged, or typed. One without a citation is corrected by itself (`correct_lone_note`). It changes `notes` and all the citations of that note, says nothing of their review, and `reapply` does it again after each reading. The notes before and after are in `notes_json` of `citation_edits`.
- `corrections.update_all` corrects many works at once: its edits share a `batch`, and undoing one undoes them all, or none if one was corrected later.
- `dissertation_snapshots` has how many times each thing was in each chapter on a day (`snapshots.py`): numbers and names, in Portuguese, and never the text. All of them stay, and only the user deletes one, as it cannot be made again. What a snapshot did not count is `None`, and shown as “–”, never 0. A count that is added to `count` must allow for the snapshots from before, which do not have it, and what may change with the text being the same, as which work a citation is of when Zotero is closed, must not count as a change in `_same_counts`. They are of a folder: when it is gone and another is chosen, the screen offers to bring them (`left`), and nothing does it without that click.
- In `people.py`, what is said of the text (`people.find`) never changes because of the notes and citations: who is in them is apart (`_apart`), and a snapshot has only the text. An author who is not in the references comes in from a note only with a given name that is known, or publishers and cities would be people. A mistake in the first introduction (`_told`) hides a warning, and in the second (`_sure`) it blames who did nothing wrong: so the second has its own narrower rule, where a rank alone (`o general Osório`) introduces nobody. After changing it, try it on the text of the books in Portuguese too, as the example has no case. What the user says of a person is kept by the name, and a new kind of it goes also in the three places of `dissertation.py` that have `known`.
- In the balance of the chapters (`support.balance`), the year of a work is that of the edition cited (`_edition`), and not that of its record, which is what *Obras*, in the same screen, shows. The sections go by each heading, and the notes by where they are called; the words of headings and notes, and the quotations in notes, are in no side of the count, so the sections add up to the chapter. The limits (`LEAN`, `MUCH`, `ROW`) are said on the screen, and go there with the answer: never write one of them in a text. What is old in a bibliography is shown and never warned of.
- The sources of the dissertation (`support.sources`) go in the same tree as those of the books, and one is the same on both sides only when its key is (`_same_source`): what changes a label or a key in `primary_sources.py` changes both. `primary_sources.Names` only tells which ones may be the same, for the user to compare by the passages: never join or count anything by it. That a source is only in the dissertation is never said without how many works were read, nor as proof of anything. A new kind of document of the State goes in `of_official`, for the books cite them as sources and the dissertation as works. What a snapshot keeps of a citation is `_mark`, which still uses the first rules on purpose, or every old snapshot would seem changed.
- Through whom a word comes in (`through.py`): the unit is a paragraph of the text with the notes it calls (`dissertation.homes`), and a heading is none. “Contar também nas notas” says only where the word is looked for: who is in a note always counts with the paragraph that calls it. Each one is shown with the paragraphs they are in in the whole dissertation, also with one chapter chosen, as who is everywhere goes with any word. Nobody is the main one with fewer than `LEAST` paragraphs, nor when nobody is in two; the limit goes to the screen with the answer. A source with no name is of many, and is only counted. Here the names that the user joined are one person even when the text has both, which the list of *Pessoas* still shows as two.
- The score (`score.py`) counts by section, from one heading to the next of any level, and keeps nothing: a section is known only by its order in the chapter, so its key is good for one reading of the files and is never stored. A note counts in the section that calls it. Codes are left out on purpose, and its docstring says why.
- The curve of the snapshots takes its citations from `works` and `sources` (`snapshots.totals`), as each citation is in exactly one of their rows. `cited`, of a chapter, is a mark to compare and not a number.
- `revision_goals` (`goals.py`) are what the user still has to do in the text, tied to a paragraph or a heading by its beginning (`anchors.py`, which they share with the through lines), and never by its number. A goal goes away only by the user's click: when its place is not found, or its chapter is gone, it says so and waits. A place that is only alike is shown as a question, and becomes that of the goal when the user says so. Where the goals are is not noted while a file cannot be read. Of the chapters only that beginning is kept. They are of a folder, as the snapshots: a new table of that kind goes in `snapshots.KEPT`. Whatever renames or joins codes moves theirs, and those of the through lines (`_move_ties`, in `codes.py`). After changing a limit, try it on many paragraphs that are not the same, in a copy. A screen that points something out offers a goal with `MakeGoal`, which only fills the form.
- `through_lines` are the ideas that go through the chapters, and `through_line_marks` their passages, each with a role. They are tied to the text as the goals are, by the same code, and one is never deleted because its place is not found. A paragraph has one role in each line. A mark that is not `reviewed` is a suggestion of the AI: it does not count for what is loose (`_loose`), and no model may change one that is reviewed, also if the user reviewed it while the model was thinking. A request brings the name of the model that the screen showed, and the exact passages: if the model is another by then, or a passage is not of that line, nothing is sent. What a line is about keeps its name when it is deleted.
- `closings` keeps how a closed work was, and `checking.closed` compares, so nothing has to reopen it: a change to codes that reaches many works must call `follow_codes`, and a new reading calls `after_reading`.

### The citation engine (`services/citations/`)

- It has no AI, and no rule that finds the notes depends on the language of the book, but for the names of the months (`dates.py`): a day that begins a line is not the number of a note. A new kind of note only has to produce `SourceNote`s in `notes.py`; a new in-text system, `Mention`s, like `author_date.py`.
- Before changing a rule, run `app.measure`: a change that makes a format worse is refused. Regular expressions run over whole books of bad OCR: watch for backtracking.
- `documents.profile_json` is what the engine found of a document; what the user switched on or off (`profile_set_json`) wins over it.
- The maps of authors only take `cited_kind = 'work'`; the other kinds are primary sources. The kinds are fixed, and the user cannot add one: each says where a source goes in the tree (`primary_sources.py`), how it is named in a card (`excerpts.cited_as`) and has a name in both languages. A new one goes also in `SOURCE_KINDS` of `types.ts`, here and in the reader.

### Places in a text

- A place is a pair: page number and offset in that page's text. `start_page = 0` means the passage was not found. In an EPUB a "page" is one file of the spine, and `printed_page` may be a chapter and a paragraph: show it with `pageLabel()` or `pages.page_ref()`.
- The page that a citation says is in no column. `manuscript.py` reads it, from the text of the note (`read_note`) or after the year (`page_after_year`), for the Reviewer, for `support.py` and for `cited_place.py`, which takes the Reader to it: a number that may be a year is a page only after `p.`. Which page of a file has a printed number is told only by `pages.printed_pages` and `pages.place_of` (and `pages.chosen`, which reads a list of them that the user wrote), and when it is not known, the reason is told and not a guess.
- Whatever rewrites `pages` must go through `pages.save_pages`, which raises `documents.readings`: the places of highlights (`held.py`), the index of the search and the counts of the vocabulary are kept in memory until that changes.
- Never take text out of `Page.text`, or every place stored in the page moves. Running heads and feet stay in it, out of `body_start`/`body_end`. After changing `pages.number_pages`, compare all the works before and after, and have those it changes read again with a migration (`_m13_…`).
- PyMuPDF is not thread-safe: use it only inside `pdf.py` and `ocr/layer.py`, with the lock of `pdf.py`, and open files only while they are needed. It also stops all the rest of Python while it works, so what the screen asks to be drawn goes through `drawing.apart`, in other processes.
- In a page that is turned, PyMuPDF forgets the crop box: take the matrix from `pdf._upright`.

### Maps

- Every point of a map carries the ids of its citations, and `POST /api/maps/passages` reads them, 500 at a time. A new map must do the same: `maps.checked` counts from any `ids` it finds how many the user reviewed. Cells that count highlights (`matrix.py`) carry `marks` instead.
- Two citations are of the same work when `maps.CITED` is equal. `maps.scope(conn, collection=…)` is the only place that says which works are in a collection, with those inside it: `None` means all the works, and an empty set none.
- Every map takes both limits, `only` (the works that cite) and `events` (the citations that count), which `routes/_scope.py` makes from the address.
- What the tree of primary sources gathers under a `vague` node is not one source, by a label of `primary_sources.VAGUE` or by a name that names nothing (`NAMELESS`): it is never a row nor shared, and what stays out for that is counted and said. `primary_sources.places` goes down the tree to the series for whoever needs rows, with the keys of the tree: do not walk it again. A row of `source_matrix.py` counts what its node of the tree counts, whatever the filters.
- Two authors or works are cited together (`cocitation.py`) in the same note or, in the body of the text, on the same page. The “near” of `crossing.py` is wider on purpose, as it says where to read: the page in every PDF, with `same_note` for how many of them have both in one note. Who cites themself does not count. A pair is ordered by the works that have it, and never by how often one work repeats it.
- Whether who is cited cites back is told only by `crossing.cites_back`, by the name, for the list, its panel and *Comparar dois*. The panel of the other way is `by_name` and has the same number; the first way is what the row of the list counts. Not to cite is never said of who has no work read, of who cites only in the final bibliography or outside the filters, nor of whose works are all older, by the years of the records, which may be of a later edition. Who has an answer is in the list even after `top_n`.
- `groups.divisions` says which level of the collections divides some works best, as nearly all of them may be in one. The current of a work is only that of its authors: a map by current says how many works are in none.
- A list the screen cuts takes `whole=true` for all its rows, which the CSV asks for.
- A map also goes out as one HTML page (`frontend/src/saved/`), made by the same code, with `api.ts`, `route.ts` and `App.tsx` changed for others in `vite.saved.config.ts`. What a map asks from `api` goes also in `saved/gather.ts`, or it is missing in the page; what needs the program has the class `saved:hidden` or asks `LINKS`. The page asks nothing from the network, and without the passages (`texts`) nothing of a book or a comment may be in it. With a size, the map is in a frame inside the page (`saved/stage.ts`), as a presentation may not let the page itself scroll: what speaks to the presentation uses `outside()`, and what asks whether there is one, `FRAMED`.
- A saved SVG has no background: the rectangle behind a chart is marked `data-back`, and `saveSvg` leaves it out. It is saved in the colours of a theme for the ground the user chose (`inTheme`), and not in those of the screen.

## Zotero, highlights and codes

- `highlights` mirrors the Zotero annotations, with the changes in `highlight_queue` over them. Each synchronisation rewrites it, so never store anything else of ours there: that goes in a table by the key of Zotero, as `highlight_reviews`, and must follow a highlight that goes on with another key (`note_moved`).
- Every change to a highlight goes through `services/highlights.py`, as `_put` keeps the mirror and the queue together. The queue holds states, not steps. What was sent and had no answer (`sent_json`) may be in Zotero, so a change that takes it back stays in the queue, and `base_of`, never `base_json` alone, says where it starts.
- Whatever reads Zotero and then writes in the mirror holds `highlights.mirror_lock`. Whatever rewrites `highlights` must go through `embedded.add`, or the highlights that are inside the PDFs vanish. Those (`embedded`, keys that begin with 0) cannot be changed: Zotero would lose the change when the file is read again.
- `zotero_write.py` is the only module that asks Zotero to write. `_held` keeps a crop some seconds (`REDRAW`) before sending it again: with the file open, Zotero writes a crop back whole when its picture is drawn, and would undo a change that arrived meanwhile.
- A crop is an annotation of kind `image`, only in a PDF, with an `area` and no text: whoever shows or copies a highlight must allow for one.
- Importing and synchronising are the same comparison, so a second run must change nothing. That breaks if extraction starts to change a column that comes from Zotero (`FIELDS`).
- `reading_notes` says which notes are reading notes, made here or in the tablet: never put in it the key of another one. They are known in Zotero by `reading_notes.TAG`. When both sides changed one, nothing is sent until the user chooses. Here "note" alone is a footnote of a book, in the code as in the tables.
- `figure_areas` keeps the figures the user drew, by the place of the caption and not by the highlight. `figure_dates` has when each caption was last spoken of, here or in the tablet, and the last word counts: every change to `figure_areas` goes through `figures._keep`, but for `figures.carry`, which takes them to a new text with their dates, and `figures.forget`.
- `highlight_texts` keeps, of the highlights whose text is not that of the file any more, what the file said there before (`file_text`) and whether the user had changed it by hand (`edited`). It is written at the last moment in which that is known, and cannot be made again: `highlights.update_texts` takes the row out, keeps it in the edit (`noted`), and undoing puts it back.
- What is under a highlight, and whether it is what the highlight says, is told only by `under.py`. Its text comes from `pages.highlight_text`, which keeps the hyphens the book itself writes; `pages.flow` does not, as the reader has it too. Changing the texts of many highlights calls `checking.follow_texts`, or closed works reopen.
- A code is a tag `cod: theme/subtheme` on a highlight. Two spellings are one code when `codebook.key_of` is equal: never compare tags. Moving codes in the tree (`api.codeHighlights`, `api.moveCodes`) is one change to undo however many they are, and there a code does not vanish when the last highlight leaves it. `code_meta` keeps the deleted codes too: join the note of the codebook before `Book.remember`, and send it last, or the plugin brings an old name back.
- In the tree of codes, `works` and `most` (how many passages are in the work that has most) count what `total` counts, with the codes under each one, so that the tree, the passages and *Códigos por obra* say the same. From how many passages, and from what part, a code is shown as concentrated in one work is only in `codes/weight.ts`. It is a notice and not a fault: never make anything depend on it.
- The tag `essencial` marks an essential highlight, in both languages, and is no code.

## AI

- AI is off by default and every feature must work without it. `llm_provider` is the only module that calls a model of the AI. The user chooses one for the texts and one for the pictures (`model_for`), each of a local Ollama or of a paid service (`paid_models.py`). Adding another service is their decision. The translator does not depend on the AI being on.
- The model that reviews the citations must never see the engine's answer, or it repeats it. What it says that is not in the note is dropped, and an opinion changes nothing: only `ai_review.accept`, on the user's click, does, through `corrections.py`.
- `ai_answers` caches by the text of the note and `ai_reader.VERSION`: raise it when the prompt changes.
- What is asked of a paid model costs money: nothing goes to one but by the user's click or by `ai_review`, which goes off when they change to a service, also for the pictures alone, until they turn it on for that one. An error that would come back in every request (the key, the credit) is `AIUnavailable`, and stops the queue at once; what one model declines (`AIDeclined`) is only left out.
- The card seldom has room for two models of this computer: `ai_queue` waits for the translator (`resting`) and for the model that reads pages (`readers.busy`).
- `ollama.py` closes only the Ollama that it opened, and opens it through `llm_provider.wake`: not at each note, so that one the user closes stays closed.
- SSE events are `data: {json}` with `type` = `step | heartbeat | text_delta | done | error`.

## Rules that need real books to be checked

Tests do not have what scans do. After changing one of these, compare it before and after over many real works (a copy of `data/`), and look at the pages and not only at the numbers:

- `ocr/quality.py`: raise `VERSION` after changing how it measures; after changing a limit, measure all the scanned PDFs again. `embedded.read`: raise `VERSION` too.
- `ocr/pagewise.py`: raise `WORDS_VERSION` after changing which pages seem bad by their words, or `pdf.is_blank`, and look at every page it points to. It only points: nothing may be done to a page because of it but by the user's click.
- `ocr/vote.py`: no reader alone ever changes a word, but for the few cases in its docstring. After changing what the readers are given or how it is stored, delete the readings kept beside the copies.
- `queue._judged`: which new pages are worse than the old, by a reader that writes nothing. After changing `WORSE` or `JUDGES`, compare it over whole copies that exist, old and new against both readers. Without such a reader only the whole book may be done again.
- `ocr/layer.py`: nothing but the text may change in a copy, so a change to `make` never needs a new exception in `differences`. Never open `copia.pdf` directly: `doubts.up_to_date` writes what is behind and compares it with the original first. Nobody has to check all the doubts, so never make anything wait for that.
- `carry.py`: spoil the text of real works that have corrections, letter by letter and with the boxes as they are, read them again, and everything must be where it was; and try a real pair, a bad scan and its copy.
- `ocr_fixes` keeps what the user said of a word by its place, and never by its number, so that it survives a copy made again.
- `epub_pictures._captions`, `pdf_pictures.py`, `pdf._lighten`, `people.py`, `doubts._called`, the prompt of the translator (also with single words, which it easily answers with a list), and the review of a chapter (`manuscript.py`), over the author-date works, with the pages it finds in all the notes of the library. Classes such as `small-cap` are not captions, and a caption may come before its picture.
- The key of a finding of `manuscript.py` says what it is about: change how keys are made and what the user dismissed comes back.

## Contracts with other programs

Those that are not published are looked for beside this folder; without them, their screens or tests are skipped.

### The reader for Android (`cotejo-android`)

- Its `pack` makes the packages and only reads from here. It imports `db` (`db_session`, `DB_PATH`, `MIGRATIONS`), `documents.resolve_document`, `zotero.open_library`, `llm_provider.get_settings`, `highlights.place_on`, `pages.load_pages`, `abnt.records`, `abnt.citation`, `epub_pictures.pictures`, `pdf_pictures.pictures`, `figures._areas`, `figures.dates` and, in its test, `tests`. After changing one of these, or a table or column of pages, notes, highlights, citations, `figure_areas`, `figure_dates` or `tablet_requests`, run `bun run test:pack` there. Its `computer.test.ts` tries the routes of the boards with two devices.
- `tablet.py` runs `pack/send.py` in another process; the password of Koofr never comes here. `data/tablet.json` and `data/quadros` are copies that may be lost.
- The boards (`board_sync.py`): each device, and this computer, writes only its own file of each board, and joins those of the others. What was deleted is told by the versions that go with the newest (`board_share.py`), and not by the file in the vault. `board_shares` has those of this computer: without it, what was deleted here comes back. Only *Sincronizar* and the answer to a board that was deleted write in the vault. A format that the reader could not understand raises `board_share.FORMAT` and that of `src/boards.ts`, together.
- The corrections of notes come from the tablet in `renoted`, beside `requests`, as an older Cotejo refuses a whole file for a kind that it does not know. One that was dragged there has its place, which counts only where it says the same here (`note_edits.as_marked`); otherwise its words go as if they were typed.
- Nothing asked in the tablet changes a citation until the user clicks. `tablet_requests` keeps what was dealt with, which the next package tells the tablet: never delete its rows.

### Rules written twice

These must stay the same on both sides. When a change here touches one that has its other side in another project, tell the user what is still to be changed there, file by file, and change the other repository only if they ask for it. Where both sides are in this repository, change them together.

| Here | There |
|---|---|
| `pages.flow` and `piecesOf` (`reader/text.ts`) | `piecesOf` of the reader: the three agree |
| `highlights._in_pdf`, `highlights.merge` | the reader |
| `epub_pictures.py`, but for the captions | `pack/pictures.py`, `pack/looks.py` |
| `figures.of` | `src/figures.ts` |
| `reading_notes.py` | `src/notes.ts` |
| `note_html.py` and `reader/noteSchema.ts`, which must also agree with each other: what one lets through, the other knows | `src/noteHtml.ts`, `src/noteSchema.ts` |
| `tablet_requests.py` | `src/requests.ts` |
| `board_merge.py`, `board_share.py` | `src/boards.ts`, compared by its `boards.test.ts` |
| `cards/draw.ts` | `src/cards.ts`, compared by its `cards.test.ts` |
| `citation_links.py`, `excerpts.cited_as` | `nameOf` and `named` (`src/links.ts`), `workCited` (`src/cards.ts`) |
| `reader/line.ts`, and the pictures of the tools (`icons.tsx`) | the reader |
| `codebook.py` | `qda-codes.js`, of the plugin QDA Codes (`zotero-qda-codes`), and the tablet app |
| `note_edits._between` | `notePieces` (`reader/text.ts`), in this repository |
| `note_edits._by_page`, `_between`, `span`, and `clean_note` | `src/ends.ts` |
| `codebook.has_codes`, `codebook.key_of` | `hasCodes`, `keyOf` (`codes/shared.tsx`), in this repository |

### Zotero and its plugin

- A highlight must be the same to Zotero, the plugin and the tablet: its place is `annotationPosition` as Zotero writes it. `epub_address.py` counts nodes as Zotero does, and not as the standard says.
- Renaming or deleting a code reaches everything in Zotero that has it, also works that are not here, the trash, and items that are not highlights.

### Links kept outside the program

- `#/leitor?destaque=&arquivo=&p=` (`reader/links.ts`) is in the user's drawings and notes: never change its shape. It goes by the keys of Zotero, and `highlights.find` says where the highlight is now.
- `#/leitor?citacao=&arquivo=&p=` is that of a citation, by a name that says where it was read (`citation_links.py`), as its id changes: never change the shape of the address nor of the name. Its link to Zotero opens only the page.
- A card keeps those keys in the `customData` of its boxes, and its link to Zotero must work without this program.

### Obsidian

- A note is found by the key in its first mark, which also has the digest of what was written: if somebody changed it, nothing is written until the user has seen what would be lost. Writing twice must change nothing, so nothing that varies by itself, as a date, may go between the marks. A change to what is written there makes every note change at its next update.
- The name of a new note is never that of another in the vault, or links that exist would change where they go. The picture of a crop is written before its note.
- A board is saved over the file that was read (`revision`), and its scene is kept to the letter. If the file is another by then, both are joined (`board_merge.py`) from the last version they had in common, which `board_versions` keeps by revision. Without that version nothing counts as deleted. A file that shows no sign of our last writing is an old one, as the plugin may write over ours the scene it had open: what it lacks was not deleted there. A board with elements that our version of Excalidraw does not know goes through the joining whole, but is only shown, as `restoreElements` would drop them. The file cannot say that it is ours: the table `boards` does.
- `board_merge.py` has no database, joins groups of fields and not whole elements, and must give the same in either order and when done again. `tests/test_board_merge.py` draws pairs of changes by lot: `BOARD_PAIRS` says how many, so try more after changing a rule.

### MAXQDA

- `maxqda.py` uses the scripts of `plugin_maxqda` (not published), which are never changed from here. They print, exit and use PyMuPDF, so they run in another process (`_apart`).
- A project of the user (`.mqda`, `.mx24`) is only written on their click, and a copy always goes to a new file (`_beside`). To try things, use a copy of a project.
- What is added to `_state` must allow for the works taken before, which do not have it.

## Frontend

- `api.ts` lists every endpoint; `types.ts` also holds the labels and colours of stances and depths; `ui.tsx` and `index.css` have the shared pieces and classes. The chart colours were checked for colour-blind readers on the card of each theme, and those of `Network.tsx` (`--series-*`) in every pair: check them again before changing them.
- The colours of the program are only in `index.css`, a block for each theme, and `theme.ts` changes it at once, with no reload. Use the names (`text-ink`, `var(--color-line)`), never a hexadecimal, but for what lies over the paper of a page (`COLOURS`), the colours of Zotero and those of codes. White text is `strong`, and that over `main` is `on-main`. A new colour goes in every block. What needs the value and not the name, as a scale, takes `valueOf` and follows `useTheme`. No text may say that something is light or dark: it depends on the theme. The names are not those of Excalidraw (`--color-primary`), which is in the same page.
- `route.ts` has the hash routing. State worth returning to lives in the address: build links with `href()`, and never write in `location` or `history` in any other way than `go`, `goInPlace` or a link. A jump that does not change the address calls `takeStep()` before it (`steps.ts`), or Alt+← loses it. The answers of one search are one jump, and going through a list leaves the place only the first time.
- After a change, tell who shows it: `refresh()` (totals, authors, reading sets, AI), `watchReading()` (files to read), `watchOutbox()` (highlights) and `watchCodes()` (codes), from `useShared()`; `watchExchange()` (a PDF being exchanged in Zotero, which tells all the others when it ends: whoever keeps something of a work follows `exchanged`), `forgetPages()` when a work may have been read again, `refreshPage()` when only its highlights changed, and `figuresChanged` for the figures.
- The windows of the program talk through `sync.ts`. Whatever changes highlights also calls `announce({ what: 'marks' })`, whatever corrects citations, `announce({ what: 'citations' })`, whatever changes a current, `announce({ what: 'currents' })`, and whatever joins or separates names, `announce({ what: 'people' })`, besides `refresh()`. Never change the highlights of a Reader from another window but by an order (`order`), which says put or take off and never switch: otherwise its undo and its pages fall behind.
- The codes, the maps and the dissertation may each be in a window of their own (`popout.ts`), with `janela=1` in the address, which `href` keeps inside the area. There a link to another area opens outside it (`openOutside`), in the window it was opened from, and one to a passage in the Reader that is open, if there is one: so what leads out must be a real `<a href>`, never `go`. A passage that is clicked to open in the Reader uses `useOpening` (`reader/opening.ts`), over the link of its page.
- A screen that shows works follows the focus of the library (`focus.ts`): with a filter, by `useCollection()` or `useScope()`; without one, by `focus` of `useShared()` and `<FocusNote>`. Leave it out where the user chooses the collections, where one work is open, and where the task is about the whole library.
- In *Conferir afirmação*, an author or a work that is chosen wins over the focus (`ask.Where`).
- The second view (`Second.tsx`) is `DocumentView` with `quiet`: it selects no text, remembers no place and has no shortcuts of its own. Of the file that is open (`choosing`), it shares what is selected: a click there does what it does in the first view, through `onPageClick`, but only the second one moves. Of another file (`looking`), or while a form is being filled, a click only marks a note. What is added to `DocumentView` or `PdfPages` must respect `quiet`.
- The parts of the settings and of the panel of a work are each a `Fold` (`ui.tsx`), which says in `says` what is in it when it is closed. What is inside stays in the page, or the form would be saved without its fields. A place that sends the user to a setting opens its part: `openSettings('text')`.
- What only makes sense in the right panel of the Reader calls `setPanel(true)`, as the panel may be closed. A form that would be lost by a click outside has `data-writing`; one that floats beside the selection uses `useBeside` (`reader/beside.ts`). The field of a comment over the page must stay on the screen, or the browser scrolls the page at the first letter.
- Whatever listens to keys leaves out the fields, `[contenteditable=true]` and `.excalidraw`. While a `Dialog` is open it keeps the keys for itself. A shortcut or a picture that is added or changed goes also in `components/HelpDialog.tsx`, which is written by hand.
- `data-o` is only of text: whatever looks for a place on the screen must allow for pictures, which have none.
- Anything laid over a PDF page uses `--blend`, and anything whose size comes later, as a picture, has its size before it comes: what is being read must stay on the screen. In `PdfPages`, `view` keeps a height always with the width it was seen at: apart, a late scroll event applies a change of zoom twice.
- Wrap the text of a card (`wrap`, in `cards/`) measuring as Excalidraw does, which breaks the lines again when they are pasted. Only `board/Canvas.tsx` imports its package, so that it is loaded when a board opens.
- `ofMark` and `ofCitation` say what is asked for the figure of each, and must be the same everywhere, as the answers are kept by it.
- A tool that comes back in many screens is a picture from `icons.tsx`, with a `name`; the main task of a screen, a state, what is seldom done and the buttons of a dialog stay in words. Do not add `title` to a picture, or there are two tips.
- The CSV (`csv.ts`) has whole titles, never `cut`, an empty cell for a year of 0, and names in one cell joined by `listed`.
- Many codes in an address are one parameter with a code in each line, as names may have commas.

## Tests

- `backend/tests/__init__.py` isolates the tests from the real data, Zotero, DeepL and Tesseract: keep it so. It refuses to load after `app.db`, which would have the real database already: import `tests` before anything of `app`, also in the `pack` of the reader. `tests/test_zotero.py` builds a small fake library, and `tests/files.py` the PDFs and EPUB.
- `embedded.start` is off in the tests: call `embedded._work()`. Those of MAXQDA, of the real Tesseract and of the example dissertation are skipped without them.

## Origin

The code began as `qqap/stacks-referee` (MIT). Some modules still have much of it (`citation_engine.py`, `ingestor.py`, `db.py`, the two charts of authors): keep `LICENSES/MIT-stacks-referee.txt`.
