<h1><img src="frontend/public/icon-192.png" alt="" width="44" align="top"> Cotejo</h1>

<p align="center"><b><a href="https://gsteiners.github.io/cotejo/?lang=en">Try it in the browser</a> · <a href="https://gsteiners.github.io/cotejo/?lang=pt">Experimentar no navegador</a></b></p>

<p align="center"><img src="docs/cotejo.jpg" alt="Cotejo: the Reader, with the citations marked in the text beside the note of each, and over it the codes, the library network and the map of a book"></p>

A workbench for reading and citation analysis, made for research in history. It reads the books and articles of your library, extracts whom each one cites, on what page and in what passage, and helps turn that into an argument. It runs on your own computer and works without AI, and the interface is in **English** or **Brazilian Portuguese**.

*Cotejo* is Portuguese for setting texts side by side to compare them.

- **Library:** works, authors and reading sets. Imports Zotero collections, PDF, BibTeX and references from OpenAlex.
- **Reader:** the PDF or EPUB, with its pictures, and each citation marked in the text, beside its note and your Zotero highlights. Highlight or cite the caption of a figure and the figure goes along with it, here in Cotejo; in a scanned PDF its edges are approximate. You can draw it yourself on the page when it is not right, or was not found, as with a table. There you confirm, correct or add a citation, put right a note that was read wrong, highlight and code the text, go over your old highlights one by one with the keyboard, and write a reading note that is kept in Zotero. The highlights you choose can go to a note of the work in Obsidian, and each highlight says in which Excalidraw drawings and notes of your vault it already is. You can also draw there, beside the page: drag highlights and citations to an Excalidraw board, and click on a card to go back to its passage.
- **Codes:** the themes you give to the highlights, with colours and memos.
- **Maps:** who cites whom, authors compared, a timeline, historiographical currents, vocabulary and primary sources. Each can be saved as a page that works by itself, in the browser or inside a slide.
- **Dissertation:** questions to the library, gaps, excerpts in `.docx`, hypotheses with passages for and against, the checking of citations and references (ABNT, the Brazilian norm) and a view of all the chapters together, also drawn section by section and compared with how they were on another day.

The library in the picture is invented.

**To try it without installing anything,** open the [demonstration](https://gsteiners.github.io/cotejo/?lang=en) on a computer. It is the program itself, running inside your browser over sixteen invented works about the theatre of a city. The first visit downloads some 13 MB. Nothing leaves your computer, and what you change goes away when you close or reload the page. What needs your computer, as Zotero, new files, Obsidian, the tablet and AI, only works in the installed program, and says so.

## Before you use it

This is a personal project, made for one piece of research and published as it is. Citations are extracted by rules, from footnotes, endnotes, author-date and numeric systems, and **they contain errors**: check them in the Reader before you cite.

It is used every day on Windows, with Zotero 10. On Linux it was only tried with an invented library: if something does not work there, please say so.

## Install and open

### On Windows, with the installer

Download `Cotejo-Setup-….exe` from the page of [versions](https://github.com/gsteiners/cotejo/releases) and open it. It is for Windows 10 or 11 of 64 bits, though it was only tried on 11, and needs no administrator password and nothing else installed. Cotejo then opens from the Start menu, in the browser.

- **Windows will warn you**, as the installer is not signed. If a blue window says *Windows protected your PC*, choose *More info* and *Run anyway*. The page of each version has the SHA-256 of the file, and all of it is built by GitHub, in the open, from the code that is here.
- **If Windows says that Smart App Control blocked it**, or that a policy did, Cotejo does not run on that computer as it is. That protection, which some computers with Windows 11 have on, blocks programs that are not signed and that it does not know, and [allows no exceptions](https://support.microsoft.com/windows/smart-app-control-faq-285ea03d-fa88-4d56-882e-6698afdb7003). It also blocked the libraries that Cotejo uses, so running it from the source should not help. It can be turned off in *Windows Security*, but it protects you from other programs too: weigh that before doing it only for Cotejo.
- **Closing the tab does not close Cotejo.** Use the power button at the top right.
- **To update**, click when Cotejo tells you. Once a day it asks GitHub which is the last version, and sends nothing of yours with that; when there is a new one, a line at the top of the screen says so. If you click *Update*, it downloads the version, checks that it came whole, closes, installs it and opens again. You can switch that off in *Settings*, *About Cotejo*, or look there at any time. Installing the new version over the old one by hand also works.
- **Your library is in `%LOCALAPPDATA%\Cotejo`**, apart from the program. Updating and uninstalling never touch it. If you uninstall Cotejo and do not want the library any more, delete that folder.

### On Ubuntu, Mint or Debian, with the package

Download `cotejo_…_amd64.deb` from the same page. Open it with the program that installs applications, or in a terminal, in the folder where it is:

```bash
sudo apt install ./cotejo_*_amd64.deb
```

It is for computers of 64 bits (x86-64) with Ubuntu 20.04, Debian 10 or later, or what is made from them. Cotejo then opens from the menu, in the browser.

- **Closing the tab does not close Cotejo.** Use the power button at the top right.
- **To update**, click when Cotejo tells you, as on Windows: here the system asks for the password of the administrator. Installing the new version over the old one by hand also works. If Cotejo is open, it is closed first; if it is in the middle of something, it asks you.
- **To remove it**, use the same program, or `sudo apt remove cotejo`. **Your library stays** in `~/.local/share/cotejo`, in the folder of each user, and is never touched. If you do not want it any more, delete that folder.
- To read again the text of bad scans it uses Tesseract, which you install if you want: `sudo apt install tesseract-ocr tesseract-ocr-por`.

In Fedora, Arch and others, run it from the source.

### From the source, on Windows or Linux

You need [uv](https://docs.astral.sh/uv/), for Python, and [bun](https://bun.sh/), for the interface. Download the project and, in its folder, run in PowerShell, on Windows:

```powershell
.\start.ps1
```

or in a terminal, on Linux:

```bash
bash start.sh
```

The first time, the program installs what is missing and builds the interface. Then open http://127.0.0.1:8000/. On Windows, if it does not let the file run, use `powershell -ExecutionPolicy Bypass -File .\start.ps1`.

To open it with one click on Windows, and without a terminal, make a shortcut to `powershell.exe -NoProfile -ExecutionPolicy Bypass -File "<project folder>\abrir.ps1"`. A window flashes for a moment, and then Cotejo opens in the browser. Closing the tab does not close it: use the power button at the top right. If something goes wrong, `data\logs\cotejo.log` says what; it has nothing of what you read or wrote. With the installer or the package, it is in the folder of the library.

The library starts empty and is kept in `data\meu_acervo.db`. To use another: `.\start.ps1 -DbName other.db`, or `bash start.sh other.db`. When a new version changes the format of the database, a copy of the old one goes first to `data\backups`. An older version refuses to open a library that a newer one has already opened, and leaves it as it is.

## Language

An empty library opens in the language of your browser: Portuguese if that is what it asks for first, and English otherwise. To change it, open **Settings** (**Configurações**, in Portuguese), the sliders at the top right, and choose under *Language · Idioma*.

The choice changes the interface, the messages, the `.docx` and CSV files and what is asked of the AI, if you turn it on. CSV files follow it too: `;` and a decimal comma in Portuguese, `,` and a decimal point in English. Your works, codes and notes stay as they are, and references are always written in the ABNT norm.

The works themselves can be in any language: no rule for finding citations depends on it, but for the names of the months, which tell a date from the number of a note.

## Your data

- **The program only answers on this computer.** Your works, notes and chapters do not leave it. The only requests to the internet are the OpenAlex import and, if you choose them in Settings, those to DeepL, with the passage you ask to translate and the text around it, and to Claude, Gemini or ChatGPT, with what you ask of the model.
- **Zotero:** the program reads the files where they are and never touches Zotero's database, nor the files, but for a PDF whose text was redone and that you ask to exchange (see *Quality of the text*). All else it changes there are the highlights you make, change or code in the Reader and the reading notes you write in it, and it is Zotero itself that writes them, after asking for your permission. The notes you made in Zotero are only shown.
- **Obsidian:** nothing happens until you choose, in Settings, the folder of your vault where the notes go. The program writes there only when you ask, one note for each work, with the pictures of its crops in a folder beside it, and changes only what is between its two marks: what you write around them stays. The boards you draw in the Reader go to the same folder when you save them, and one that was changed in Obsidian meanwhile is joined with yours: the program says what came from there, and you can undo it. To find the drawings and notes where your highlights are, it reads the files of the vault and changes none.
- **Artificial intelligence:** it comes turned off, and nothing depends on it. In Settings you choose one model for the texts (the comments on the passages found, in the Dissertation, the summaries of the maps, the suggested roles of the passages of a thread of your dissertation and, if you want, a review of the citations) and one for the pictures (scanned pages and notes with a damaged text), or the same for both. Each may be a local [Ollama](https://ollama.com/) model, which Cotejo can open and close with itself, and then nothing leaves the computer; or Claude, Gemini or ChatGPT, with your own API key, and then the questions, passages, notes or pictures are sent to that service, which charges you for them. The passages of your dissertation that are in a thread go only after the program shows which they are, and to whom, and you agree. The keys are kept in the database, and so also in its backups.
- **Quality of the text:** the text inside many scanned PDFs is bad, and searching and finding citations fail with it. If you install [Tesseract](https://tesseract-ocr.github.io/) and its languages, which are free, the program reads some pages of each scanned book again from the picture, on this computer, and the Library shows which ones have a bad text. A good book may have some bad pages, as tables printed on their side: those that seem illegible are pointed out, and **Check all the pages** compares every page with its picture, which takes some minutes, may be paused, and gives a list from the worst to the best, each with its picture beside its text. Nothing changes in the files. Settings say how to install it, and let you turn this off. The text of any scanned one can be **redone** in a copy of the PDF: only its bad pages, those that you name (`16-17, 110`) or the whole book, and others later. It is read by Tesseract, by the OCR of Windows and, if you want, by the model you chose for the pictures. Each new page is compared with the old one by a reader that did not write it, and one that came out worse keeps the old text. The copy is offered only if nothing but the invisible text changed; your file stays as it was until you ask for the exchange. In **Check the redone text** you see what it gained, how your highlights would read, and the words in doubt beside a crop of the page, those in highlights and citations first; you can also correct any word of any page that was redone, there or in the Reader: select it and press `O`. In the Reader the corrected word is only underlined until you update the PDF in Zotero, with all the corrections at once. A table whose picture lies on its side in a page that stands cannot be read, and stays as it was. **Exchange in Zotero** then puts the copy in the place of the PDF, one work at a time, and reads the work again, taking your corrections to the new text. It works for linked files, and not for those kept inside Zotero. You can go on correcting words after that, and put them there with **Update in Zotero**, as many times as you want. The first original is kept, so that you can undo it all and go on correcting, until you delete it in Settings. Close the PDF in Zotero before, and use its *Reindex Item* after.
- **Translation:** select a passage in the Reader and press T. It also comes turned off. In Settings you choose a local model (`ollama pull translategemma:12b`, or `translategemma:4b` for a smaller graphics card) or DeepL, with your own API key.

## What does not work by itself

Two screens depend on other programs by the author, and work only when Cotejo runs from its source. Without them, the screens say that they were not found, and the rest works as usual:

- **Tablet**, which sends works to a reader for Android: it needs [cotejo-android](https://github.com/gsteiners/cotejo-android) in a folder beside this one, with that name, and a Koofr account.
- **MAXQDA**, which takes coded works to a MAXQDA project: the program that does it has not been published yet. There is no MAXQDA for Linux, and the screen does not appear there.

## Origin and credits

- The code began as [qqap/stacks-referee](https://github.com/qqap/stacks-referee), under the MIT licence, and still uses part of it. The first commits of this repository are those of the original project.
- The idea comes from Stacks and The Referee, by Evgeny Morozov, who has no connection with this project.
- The author decided what the program should do, and used it in their own research. Apart from what comes from the original project, the code was written by AI, with [Claude Code](https://claude.com/claude-code), from Anthropic.

## Licence

[AGPL-3.0](LICENSE): you may use, change and distribute it, as long as you keep the code open under the same licence. PDFs are read with [PyMuPDF](https://github.com/pymupdf/PyMuPDF), also AGPL. The parts that come from the original project remain under the [MIT licence](LICENSES/MIT-stacks-referee.txt) of its author.

## Development

```powershell
cd backend; uv run python -m unittest        # tests, in a temporary folder
cd frontend; bun run lang                    # every text of the interface has its English
cd frontend; bun run dev                     # interface on port 5173, with the server open on 8000
```

A new version: change its number in `backend/app/version.py` and in the three files that `tests/test_version.py` names, and push a tag such as `v1.1.0`. GitHub tests it, builds the installer and the package, tries both on clean systems and leaves a draft among the releases, to be read and published by hand. Write its notes for who uses the program: Cotejo shows them before it updates. Once it is published, those that are installed offer it within a day, and take from it the files by their names and `SHA256SUMS.txt`: do not rename or remove any.

How the code is organised is in [CLAUDE.md](CLAUDE.md).
