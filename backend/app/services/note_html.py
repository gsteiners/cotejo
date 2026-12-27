"""The HTML of the notes of Zotero: what of it is shown, what the editor here can change, and when two notes say the same. No database.

Everything goes through a list of what is allowed, so nothing in a note can run here. `clean` writes a note always in the same way, whatever
the order of the marks and the spaces between the blocks, as the editor of Zotero writes again, in its own way, each note it opens: two notes
are the same when they are equal once cleaned.

The editor (`frontend/src/reader/noteSchema.ts`) knows what `clean` lets through without `show`, and only that. A note with more than it,
as a picture, a table or a citation made in Zotero, is not `whole`, and is only to be seen: changing it here would lose that.

`src/noteHtml.ts` of the tablet is this file over again: a change to one goes to the other, and `tests/note-html.test.ts` there compares both.
"""

import re
import unicodedata
from html import escape
from html.parser import HTMLParser
from itertools import groupby
from typing import Dict, List, NamedTuple, Optional, Tuple, Union

from app.language import say

SCHEMA = 9  # of the editor of Zotero: the one it gives to notes with nothing newer
LINKS = re.compile(r"(?:https?|zotero|obsidian)://\S+|mailto:\S+", re.I)
HEADINGS = {f"h{n}" for n in range(1, 7)}
GROUPS = {"div", "body", "html", "section", "article", "main", "header", "footer", "address", "dl", "dt", "dd", "figure", "figcaption"}
TABLE = {"table", "thead", "tbody", "tfoot", "tr", "td", "th"}
BLOCKS = {"p", "blockquote", "ul", "ol", "li", "hr", "pre"} | HEADINGS | GROUPS | TABLE
VOID = {"br", "hr", "img", "col", "input", "wbr", "meta", "link", "source", "embed", "area", "base", "track"}
DROPPED = {"script", "style", "head", "title", "template", "iframe", "object", "svg", "noscript", "textarea", "select", "button", "audio", "video"}
SIMPLE = {"b": "strong", "strong": "strong", "i": "em", "em": "em", "cite": "em", "u": "u", "s": "s", "strike": "s", "del": "s", "sub": "sub", "sup": "sup", "code": "code"}
MARKS = ("a", "strong", "em", "u", "s", "sub", "sup", "color", "background-color", "code")  # from the outside in
# Attributes that say nothing of what is written.
IDLE = {"class", "rel", "target", "xmlns", "data-schema-version", "data-citation-items"}

Marks = Dict[str, str]


class Node(NamedTuple):
    tag: str
    attrs: Dict[str, str]
    inside: List[Union["Node", str]]


class Clean(NamedTuple):
    html: str
    whole: bool


class _Tree(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("body", {}, [])
        self.open = [self.root]

    def _close(self, tags: set, until: set) -> None:
        """Closes the nearest of these, as the browser does with a paragraph or an item left open."""
        for n in range(len(self.open) - 1, 0, -1):
            if self.open[n].tag in tags:
                del self.open[n:]
                return
            if self.open[n].tag in until:
                return

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        if tag in BLOCKS:
            self._close({"p"}, {"li", "td", "th", "blockquote", "div"})
        if tag == "li":
            self._close({"li"}, {"ul", "ol"})
        elif tag in ("td", "th", "tr"):
            self._close({"tr"} if tag == "tr" else {"td", "th"}, {"table"})
        node = Node(tag, {k: v or "" for k, v in attrs}, [])
        self.open[-1].inside.append(node)
        if tag not in VOID:
            self.open.append(node)

    def handle_startendtag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        self.handle_starttag(tag, attrs)  # `<p/>` opens a paragraph, as in the browser

    def handle_endtag(self, tag: str) -> None:
        if any(n.tag == tag for n in self.open[1:]):
            self._close({tag}, set())

    def handle_data(self, data: str) -> None:
        self.open[-1].inside.append(data)


def _color(value: str) -> str:
    """A colour as the browser says it, whichever way it was written; empty when it is not one of these ways."""
    if m := re.fullmatch(r"#([0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})", value):
        digits = m[1] if len(m[1]) > 4 else "".join(c * 2 for c in m[1])
        parts = [int(digits[i:i + 2], 16) for i in range(0, len(digits), 2)]
        alpha = parts[3] / 255 if len(parts) == 4 else 1.0
    elif m := re.fullmatch(r"rgba?\((\d{1,3}), ?(\d{1,3}), ?(\d{1,3})(?:, ?([\d.]{1,8}))?\)", value):
        parts, alpha = [int(v) for v in m.groups()[:3]], float(m[4]) if m[4] and re.fullmatch(r"\d*\.?\d+", m[4]) else 1.0
    else:
        return ""
    said = ", ".join(map(str, parts[:3]))
    return f"rgb({said})" if alpha >= 1 else f"rgba({said}, {round(alpha, 2):g})"


class _Writer:
    def __init__(self, show: bool):
        self.show = show
        self.whole = True

    # ----------------------------------------------------------------------- the text

    def _styled(self, style: str) -> Marks:
        marks: Marks = {}
        for name, _, value in (part.partition(":") for part in style.lower().split(";") if part.strip()):
            name, value = name.strip(), value.strip()
            if name == "font-weight" and re.fullmatch(r"bold(?:er)?|[5-9]\d\d", value):
                marks["strong"] = ""
            elif name == "font-style" and value == "italic":
                marks["em"] = ""
            elif name in ("text-decoration", "text-decoration-line") and value in ("underline", "line-through"):
                marks["u" if value == "underline" else "s"] = ""
            elif name in ("color", "background-color") and (color := _color(value)):
                marks[name] = color
            else:
                self.whole = False
        return marks

    def _runs(self, node: Union[Node, str], marks: Marks) -> List[Tuple[str, Marks]]:
        """The text of something in a line, in pieces with the marks of each. A break is `\\n`, which no text has by then."""
        if isinstance(node, str):
            return [(re.sub(r"[ \t\r\n\f\v\xa0]{2,}|[ \t\r\n\f\v]", " ", node), marks)]
        if node.tag == "br":
            return [("\n", marks)]
        if node.tag == "img":
            self.whole = False
            return [(say("[imagem]"), marks)]
        if node.tag in DROPPED:
            self.whole = False
            return []
        attrs = {k: v for k, v in node.attrs.items() if k not in IDLE and v}
        style = attrs.pop("style", "")
        if node.tag == "a":
            address = attrs.pop("href", "").strip()
            attrs.pop("title", "")
            if LINKS.fullmatch(address):
                marks = {**marks, "a": address}
            else:
                self.whole = False
        elif node.tag in SIMPLE:
            marks = {**marks, SIMPLE[node.tag]: ""}
        elif node.tag != "span" or not style:  # what Zotero makes of a citation, of a highlight or of a formula is a span too
            self.whole = False
        if attrs:
            self.whole = False
        marks = {**marks, **self._styled(style)}
        return [run for child in node.inside for run in self._runs(child, marks)]

    def _marked(self, runs: List[Tuple[str, Marks]], order: Tuple[str, ...] = MARKS) -> str:
        if not order:
            return "".join("<br>" if text == "\n" else escape(text, quote=False) for text, _ in runs)
        mark, written = order[0], ""
        for value, group in groupby(runs, key=lambda run: run[1].get(mark)):
            inside = self._marked(list(group), order[1:])
            if value is None:
                written += inside
            elif mark == "a":
                written += f'<a href="{escape(value)}">{inside}</a>'
            elif value:
                written += f'<span style="{mark}: {value}">{inside}</span>'
            else:
                written += f"<{mark}>{inside}</{mark}>"
        return written

    def _line(self, nodes: List[Union[Node, str]]) -> str:
        """What is in a line, with one space where there were many, and none at its ends."""
        runs: List[Tuple[str, Marks]] = []
        for text, marks in (run for node in nodes for run in self._runs(node, {})):
            if not runs or runs[-1][0] == "\n" or runs[-1][0].endswith(" "):
                text = text if text == "\n" else text.lstrip(" ")
            if text == "\n":
                self._trim(runs)
            if text:
                runs.append((text, marks))
        self._trim(runs)
        return self._marked(runs)

    @staticmethod
    def _trim(runs: List[Tuple[str, Marks]]) -> None:
        while runs and runs[-1][0] != "\n":
            text, marks = runs.pop()
            if text := text.rstrip(" "):
                runs.append((text, marks))
                return

    # ----------------------------------------------------------------------- the blocks

    def _checked(self, node: Node, *known: str) -> None:
        """An attribute the editor here does not keep, as the one that centres a paragraph."""
        if any(v and k not in IDLE and k not in known and (k, v) != ("dir", "ltr") for k, v in node.attrs.items()):
            self.whole = False

    def blocks(self, nodes: List[Union[Node, str]]) -> List[str]:
        found: List[str] = []
        loose: List[Union[Node, str]] = []

        def gather() -> None:
            if line := self._line(loose):
                found.append(f"<p>{line}</p>")
            loose.clear()

        for node in nodes:
            if isinstance(node, str) or not self._has_block(node):
                loose.append(node)
                continue
            gather()
            found += self._block(node)
        gather()
        return found

    def _has_block(self, node: Union[Node, str]) -> bool:
        """An old note may have a paragraph inside a mark. The mark is lost, and the paragraph is not."""
        return isinstance(node, Node) and node.tag not in DROPPED and (node.tag in BLOCKS or any(map(self._has_block, node.inside)))

    def _block(self, node: Node) -> List[str]:
        tag, inside = node.tag, node.inside
        if tag == "hr":
            return ["<hr>"]
        if tag in HEADINGS or tag == "p":
            if any(map(self._has_block, inside)):
                self.whole = False
                return self.blocks(inside)
            self._checked(node)
            return [f"<{tag}>{self._line(inside)}</{tag}>"]
        if tag == "blockquote":
            self._checked(node)
            return [f"<blockquote>{''.join(self.blocks(inside)) or '<p></p>'}</blockquote>"]
        if tag in ("ul", "ol"):
            self._checked(node, "start")
            items = [
                self._item(child if isinstance(child, Node) and child.tag == "li" else Node("li", {}, [child]))
                for child in inside if not isinstance(child, str) or child.strip()
            ]
            first = node.attrs.get("start", "") if tag == "ol" else ""
            numbered = f' start="{int(first)}"' if re.fullmatch(r"[0-9]{1,6}", first) and int(first) != 1 else ""
            return [f"<{tag}{numbered}>{''.join(items)}</{tag}>"] if items else []
        if tag == "li":
            return self._block(Node("ul", {}, [node]))
        if tag == "pre" or tag in TABLE:
            self.whole = False
            if self.show and tag == "pre":
                return [f"<pre>{escape(_text(node), quote=False)}</pre>"]
            if self.show and tag == "table":
                rows = ""
                for row in _all(node, {"tr"}):
                    rows += f"<tr>{''.join(f'<{cell.tag}>{chr(10).join(self.blocks(cell.inside))}</{cell.tag}>' for cell in _all(row, {'td', 'th'}))}</tr>"
                return [f"<table><tbody>{rows}</tbody></table>"]
            return self.blocks(inside)
        if tag in GROUPS:
            self._checked(node)
        else:
            self.whole = False
        return self.blocks(inside)

    def _item(self, node: Node) -> str:
        self._checked(node)
        blocks = self.blocks(node.inside)
        # Alone, the paragraph goes without its tag, as Zotero writes it.
        return f"<li>{blocks[0][3:-4] if len(blocks) == 1 and blocks[0].startswith('<p>') else ''.join(blocks)}</li>"


def _text(node: Union[Node, str]) -> str:
    return node if isinstance(node, str) else "\n" if node.tag == "br" else "" if node.tag in DROPPED else "".join(map(_text, node.inside))


def _all(node: Node, tags: set) -> List[Node]:
    """These, inside another, without going into those that were found."""
    return [found for child in node.inside if isinstance(child, Node) for found in ([child] if child.tag in tags else _all(child, tags))]


def clean(html: str, show: bool = False) -> Clean:
    """A note with only what is known here. With `show`, it also has what can be seen and not changed, as tables."""
    tree = _Tree()
    tree.feed(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", unicodedata.normalize("NFC", html)))
    tree.close()
    writer = _Writer(show)
    blocks = writer.blocks(tree.root.inside)
    while blocks and blocks[-1] == "<p></p>":  # the line where one would go on writing
        blocks.pop()
    return Clean("\n".join(blocks), writer.whole)


def same(a: Optional[str], b: Optional[str]) -> bool:
    """Whether two notes say the same, however each was written. What is not known here is compared as it is."""
    if a is None or b is None or a == b:
        return a == b
    one, other = clean(a), clean(b)
    if one.whole and other.whole:
        return one.html == other.html
    return one.whole == other.whole and " ".join(a.split()) == " ".join(b.split())


def wrapped(html: str) -> str:
    """A note as Zotero keeps it."""
    return f'<div data-schema-version="{SCHEMA}">{html}</div>'
