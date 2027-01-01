# Code review

What to look for in a change to Cotejo. `CLAUDE.md` has the rules in full: read the sections of what the change touches.

## Important

A finding is **Important** when the change can do one of these:

- **Lose or corrupt what is in `data/`**: the database, `pdfs/`, `backups/`, or what the user corrected.
- **Write where it must not**: in Zotero, but through `zotero_write.py` on the user's action; in the Obsidian vault, outside the marks, crops and boards that are ours; in Koofr, without the user's click; in the chapters of the dissertation, ever.
- **Let something out**: a key (of DeepL or of a paid model) in an answer, a log or an address; a new request to the outside; something loaded from another site, against the CSP `'self'`; a way around the guard of `security.py`.
- **Break a rule that the code does not enforce**:
  - `MIGRATIONS` edited or reordered, and not only appended to;
  - `works` or `citation_events` changed without `rebuild_fts` or the FTS rows;
  - `citation_events` changed for the user outside `corrections.py` (but for `identify.relink`);
  - a highlight changed outside `highlights.py`, or `highlights` rewritten without `embedded.add` or the `mirror_lock`;
  - `pages` rewritten without `pages.save_pages`, or PyMuPDF used outside `pdf.py` and `ocr/layer.py`.
- **Break a contract with `cotejo-android` or `plugin_zotero`** and not say so: what is in "Contracts with other programs" of `CLAUDE.md`, the rules written twice, and the shape of the links `#/leitor?destaque=`. The change must say what is still to be done there.
- **Leave a text without its English**, store English in the database, or compare with a text already translated.
- **Give a wrong result or an error** in something the user does, in a case that can really happen.

Anything else is a **Nit**, or is not worth saying.

## Evidence

- Whatever is said of how the code behaves names the file and the line that show it (`backend/app/db.py:846`), read in the code and not guessed from a name. For a bug, say also what input or state leads to it.
- What could not be confirmed is said as a question, and is not Important.
- Before reporting a bug, look for the same mistake elsewhere. If it is part of a pattern, say so, once, with the other places.

## Leave out

- Lockfiles (`uv.lock`, `bun.lock`), `frontend/dist` and anything generated.
- What the CI already checks (`scripts/check.sh`): the tests, the types, the build, and the texts that `bun run lang` and `tests/test_language.py` find.
- Style and names, when the code is as the code around it. There is no linter, on purpose.
- Bugs that were there before the change, unless it makes them worse.

## Length

At most **5 Nits** in a review: the most useful ones, and how many others were left out. Important findings have no limit. If there is nothing Important, say so in the first line.
