"""The chapters of the invented dissertation, as Word would write them, from `texts/dissertacao.txt`.

`@ ` begins a file, `# ` and `## ` are headings, `!aviso` is the notice that all is invented and `!referencias` the works that the chapter cites. `{2}` is a
paragraph that only the second version has, and `{1-1}` one that only the first had, so that there is something to compare. The mistakes of the second
chapter are on purpose, for the Reviewer to find: `tests/test_demo.py` says which they are.
"""

import io
import re
import zipfile
from typing import Dict, List, Tuple
from xml.sax.saxutils import escape

from app.services import docx
from books import TEXTS, Pages, Writer, listed, split_notes
from library import EVERY

NOTICE = "Texto inventado, feito para a demonstração do Cotejo. As obras, as pessoas e os arquivos que ele cita não existem."
LISTED = {"2 A noite": ["restelo", "fenwright"]}  # in the list of the chapter, besides what `texts/` calls by its key: nothing there cites the second
LAST = 2
PLACE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
KIND = "application/vnd.openxmlformats-officedocument.wordprocessingml"


def _files(version: int) -> List[Tuple[str, List[str]]]:
    files: List[Tuple[str, List[str]]] = []
    for line in (TEXTS / "dissertacao.txt").read_text(encoding="utf-8").splitlines():
        only = re.match(r"\{(\d)(?:-(\d))?\}", line)
        if line.startswith("@ "):
            files.append((line[2:], []))
        elif line.strip() and (not only or int(only[1]) <= version <= int(only[2] or LAST)):
            files[-1][1].append(line[only.end():] if only else line)
    return files


def _runs(text: str) -> str:
    return "".join(
        f'<w:r>{"<w:rPr><w:i/></w:rPr>" if n % 2 else ""}<w:t xml:space="preserve">{escape(piece)}</w:t></w:r>' for n, piece in enumerate(text.split("*")) if piece
    )


def _document(paragraphs: List[Tuple[str, str]]) -> bytes:
    """From (style, text), by what `docx.write` makes, with the notes that it does not know."""
    body, notes = [], []
    for style, text in paragraphs:
        pieces, called = split_notes(text)
        xml = _runs(pieces[0])
        for note, piece in zip(called, pieces[1:]):
            notes.append(note)
            xml += f'<w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:footnoteReference w:id="{len(notes) + 1}"/></w:r>{_runs(piece)}'
        body.append(f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr>{xml}</w:p>')
    head = f'{docx.XML}<w:footnotes xmlns:w="{docx.W}"><w:footnote w:type="separator" w:id="0"><w:p><w:r><w:separator/></w:r></w:p></w:footnote><w:footnote w:type="continuationSeparator" w:id="1"><w:p><w:r><w:continuationSeparator/></w:r></w:p></w:footnote>'
    foot = "".join(
        f'<w:footnote w:id="{n}"><w:p><w:pPr><w:pStyle w:val="Referncia"/></w:pPr><w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:footnoteRef/></w:r>{_runs(" " + t)}</w:p></w:footnote>' for n, t in enumerate(notes, 2)
    )
    second = '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Heading1"/><w:next w:val="Normal"/><w:qFormat/><w:pPr><w:outlineLvl w:val="1"/></w:pPr></w:style></w:styles>'
    changes = {
        "word/document.xml": lambda x: re.sub(r"(<w:body>).*(<w:sectPr>)", lambda m: m[1] + "".join(body) + m[2], x, flags=re.S),
        "word/styles.xml": lambda x: x.replace("</w:styles>", second),
        "[Content_Types].xml": lambda x: x.replace("</Types>", f'<Override PartName="/word/footnotes.xml" ContentType="{KIND}.footnotes+xml"/></Types>'),
        "word/_rels/document.xml.rels": lambda x: x.replace("</Relationships>", f'<Relationship Id="rId2" Type="{PLACE}/footnotes" Target="footnotes.xml"/></Relationships>'),
    }
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(docx.write([]))) as plain, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        parts = {name: plain.read(name).decode("utf-8") for name in plain.namelist()} | {"word/footnotes.xml": f"{head}{foot}</w:footnotes>"}
        for name, text in parts.items():
            z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), changes.get(name, lambda x: x)(text), zipfile.ZIP_DEFLATED)
    return out.getvalue()


def chapters(pages: Pages, version: int = LAST) -> Dict[str, bytes]:
    """The name of each file and what is in it."""
    done = {}
    for name, lines in _files(version):
        writer, paragraphs = Writer(name, "pt", "year", pages), []
        for line in lines:
            if line == "!aviso":
                paragraphs.append(("Comentrio", NOTICE))
            elif line == "!referencias":
                entries = sorted((listed(EVERY[k]) for k in {*writer.seen, *LISTED.get(name, [])}), key=str.casefold)
                paragraphs += [("Heading1", "Referências"), *(("Referncia", e) for e in entries)]
            else:
                style, text = ("Heading2", line[3:]) if line.startswith("## ") else ("Heading1", line[2:]) if line.startswith("# ") else ("Normal", writer.text(line))
                paragraphs.append((style, text))
        done[f"{name}.docx"] = _document(paragraphs)
    return done
