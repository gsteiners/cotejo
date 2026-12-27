"""Text as Markdown, for the notes that go to Obsidian. No database.

`escape` is for what is not Markdown, as a passage of a book: nothing in it may become a heading, a tag, a link or the address of a block.
`from_html` turns a note of Zotero, already cleaned by `note_html.clean`, into Markdown. What Markdown has no way to say, as an underlined
word or a table, stays in HTML, which Obsidian shows; the colours of the letters are lost.
"""

import re
from html import escape as html_escape
from typing import List, Union

from app.services.note_html import BLOCKS, HEADINGS, Node, _all, _text, _Tree

ADDRESS = re.compile(r"(https?://\S+)")
SPECIAL = re.compile(
    r"[\\*`\[\]<]"
    r"|(?<![^\W_])_|_(?![^\W_])"  # inside a word it is only a letter
    r"|~(?=~)|(?<=~)~|=(?==)|(?<==)=|%(?=%)|(?<=%)%|\$"
    r"|(?<!\S)#(?=\S)|(?<!\S)\^(?=\S)"  # a tag, and the address of a block
    r"|&(?=#?\w+;)"
)
OPENING = re.compile(r"(\d{1,9})(?=[.)](?:\s|$))|(?=[-+>#]|=(?!=))")  # what a line cannot begin with, as it would be a list, a heading or a quotation


def plain(text: str) -> str:
    """Text to go inside a line. The addresses stay as they are, or their links would break."""
    return "".join(piece if n % 2 else SPECIAL.sub(lambda m: f"\\{m[0]}", piece) for n, piece in enumerate(ADDRESS.split(text)))


def _begun(line: str) -> str:
    return OPENING.sub(lambda m: f"{m[1] or ''}\\", line, count=1) if OPENING.match(line) else line


def escape(text: str) -> str:
    """Text to be read as it is, line by line."""
    return "\n".join(_begun(plain(line.strip())) for line in text.splitlines())


def quoted(text: str) -> str:
    return "\n".join(f"> {line}".rstrip() for line in text.split("\n"))


def link(label: str, address: str) -> str:
    return f"[{label}]({address.replace(' ', '%20').replace('(', '%28').replace(')', '%29')})"


# --------------------------------------------------------------------------- from HTML

Piece = Union[Node, str]
SIGNS = {"strong": "**", "em": "*", "s": "~~"}


def around(inside: str, sign: str, after: str = "") -> str:
    """The spaces go outside, as `** a**` is not bold."""
    text = inside.strip()
    if not text:
        return inside
    at = inside.index(text)
    return f"{inside[:at]}{sign}{text}{after or sign}{inside[at + len(text):]}"


def _inline(nodes: List[Piece]) -> str:
    out = ""
    for node in nodes:
        if isinstance(node, str):
            out += plain(node)
        elif node.tag == "br":
            out += "\n"
        elif node.tag == "code":
            text = _text(node)
            fence = "`" * (1 + max((len(run) for run in re.findall("`+", text)), default=0))
            out += f"{fence} {text} {fence}" if "`" in text else f"`{text}`"
        elif node.tag == "a":
            out += link(_inline(node.inside), node.attrs.get("href", ""))
        elif node.tag in SIGNS:
            out += around(_inline(node.inside), SIGNS[node.tag])
        elif node.tag in ("u", "sub", "sup"):
            out += around(_inline(node.inside), f"<{node.tag}>", f"</{node.tag}>")
        elif node.attrs.get("style", "").startswith("background-color"):
            out += around(_inline(node.inside), "==")
        else:
            out += _inline(node.inside)
    return out


def _paragraph(nodes: List[Piece]) -> str:
    return "  \n".join(_begun(line.strip()) for line in _inline(nodes).split("\n"))


def _blocks(nodes: List[Piece], under: int) -> List[str]:
    out: List[str] = []
    loose: List[Piece] = []

    def gather() -> None:
        if text := _paragraph(loose).strip():
            out.append(text)
        loose.clear()

    for node in nodes:
        if isinstance(node, str) or node.tag not in BLOCKS:
            loose.append(node)
            continue
        gather()
        if node.tag in HEADINGS:
            if title := " ".join(_inline(node.inside).split()):
                out.append(f"{'#' * min(6, int(node.tag[1]) + under)} {title}")
        elif node.tag == "blockquote":
            out.append(quoted("\n\n".join(_blocks(node.inside, under))))
        elif node.tag in ("ul", "ol"):
            out.append(_list(node, under))
        elif node.tag == "hr":
            out.append("---")
        elif node.tag == "pre":
            text = _text(node).strip("\n")
            fence = "`" * max(3, 1 + max((len(run) for run in re.findall("`+", text)), default=0))
            out.append(f"{fence}\n{text}\n{fence}")
        elif node.tag == "table":
            rows = "".join(f"<tr>{''.join(f'<{c.tag}>{html_escape(_text(c), quote=False)}</{c.tag}>' for c in _all(row, {'td', 'th'}))}</tr>" for row in _all(node, {"tr"}))
            out.append(re.sub(r"\s+", " ", f"<table><tbody>{rows}</tbody></table>"))
        else:
            out += _blocks(node.inside, under)
    gather()
    return out


def _list(node: Node, under: int) -> str:
    first = int(node.attrs.get("start") or 1)
    items = []
    for n, item in enumerate(i for i in node.inside if isinstance(i, Node)):
        sign = "- " if node.tag == "ul" else f"{first + n}. "
        lines = "\n".join(_blocks(item.inside, under)).split("\n")
        items.append("\n".join([sign + lines[0], *(f"{' ' * len(sign)}{line}".rstrip() for line in lines[1:])]))
    return "\n".join(items)


def from_html(html: str, under: int = 0) -> str:
    """A cleaned note. Its headings go down `under` levels, to stay inside the part they are put in."""
    tree = _Tree()
    tree.feed(html)
    tree.close()
    return "\n\n".join(_blocks(tree.root.inside, under))
