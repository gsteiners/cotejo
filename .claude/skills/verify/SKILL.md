---
name: verify
description: Check a change to Cotejo by running the real program on isolated data, using what was changed and showing what came out. Use after changing the backend or the frontend, before saying that a change works, or when asked to verify, try or test something in the running program.
---

# Verify a change in the running program

`scripts/check.sh` says that the tests, the types and the texts are right. This says that the change does what it should in the program itself. Do both.

## 1. Isolated data

A variable left out means the user's real data, Zotero, Koofr, DeepL, paid models, OpenAlex or vault. So all of them go in the same command that starts the server, every time.

- **Clean clone (cloud):** there is no `data/`. An empty folder is enough: the program makes the database. Put in it what the change needs, through the API or as the tests do (`backend/tests/files.py` makes PDFs and EPUBs).
- **On the user's computer:** the same empty folder, if it serves. If the change needs real works, copy `data/` to a temporary folder, without `backups/` and `ocr/`, which are large, and with `pdfs/` only if files are to be opened. Only read `data/`. The files that come from Zotero are not in it, and are read where they are.

```bash
try=$(mktemp -d); command -v cygpath >/dev/null && try=$(cygpath -m "$try")
mkdir "$try/data" "$try/vault"
cp data/*.db data/*.db-wal "$try/data/" 2>/dev/null   # only when real works are needed; in a clean clone there is none
echo "$try"
```

## 2. Start it

The interface comes from `frontend/dist`: if the frontend changed, run `bun run build` first (`bun install --frozen-lockfile` in a clean clone). On the user's computer that is also the interface of the program they have open. `bun run dev` does not serve here, as it goes to port 8000, which may be the user's own program: use another port.

Run it in the background, with the folder of step 1 in the place of `$try`:

```bash
cd backend && COTEJO_DATA_DIR="$try/data" COTEJO_DB_PATH="$try/data/meu_acervo.db" \
  COTEJO_ZOTERO_URL=http://127.0.0.1:9 COTEJO_KOOFR_URL=http://127.0.0.1:9 COTEJO_DEEPL_URL=http://127.0.0.1:9 \
  COTEJO_AI_URL=http://127.0.0.1:9 COTEJO_OPENALEX_URL=http://127.0.0.1:9 COTEJO_UPDATES_URL=http://127.0.0.1:9 \
  COTEJO_OBSIDIAN_DIR="$try/vault" COTEJO_TESSERACT=none \
  uv run python -m uvicorn app.main:app --host 127.0.0.1 --port 8123
```

Nothing listens at port 9, so whatever asks Zotero, Koofr, DeepL, a paid model or OpenAlex fails, as it should. To try one of them, start a small server of your own on this computer that answers in its place, as the tests do; never the port 23119. In a copied database the settings are the user's: turn off there what is not being tried, as the AI (`ai_review`, `ollama_start`).

```bash
curl -sS --retry 20 --retry-connrefused --retry-delay 1 http://127.0.0.1:8123/api/bootstrap | head -c 600
```

## 3. Use what was changed

- **Backend:** call the address as the page does. What changes something needs the origin of the page: `-H 'Origin: http://127.0.0.1:8123'`. Then read the result by another address, or in the database of the copy, and not only the answer of the first.
- **Frontend:** open `http://127.0.0.1:8123/` in the browser, if there is a tool for it, and go through the steps of the user. Look at the console too. Without a browser, say that the screen was not seen.
- What reads files, synchronises or keeps something in memory is tried twice: the second time must change nothing.
- What stores something is tried again after the server is started again.

## 4. A case that must fail

Try at least one case that the change should refuse or take care of (an id that does not exist, an empty field, a file of another kind), and see that the message is the right one and that nothing was stored. If nothing fits, this one must always give 403, as the request comes from another site:

```bash
curl -sS -w '\n%{http_code}\n' -X POST -H 'Origin: http://example.com' http://127.0.0.1:8123/api/works/1/star
```

If the change is the fix of a bug, show also that the bug was there: do the same steps without the change, in a copy of the repository (`git worktree add`), and not by taking the change back.

## 5. Show it

Stop the server that you started, by its process or task, and no other. Then say:

- what was run and **what came out**, copied and not told, with the case that worked and the one that had to fail;
- the result of `scripts/check.sh`;
- what was not tried, and why.

The temporary folder has a copy of the user's work: delete it, and only it, when it is not needed any more.
