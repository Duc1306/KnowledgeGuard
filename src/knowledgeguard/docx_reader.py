"""Đọc file Word (.docx) thành các mục có tiêu đề và nguyên văn.

Số thứ tự tự động của Word không nằm trong chữ của đoạn, nên phải tính lại từ `numbering.xml`. Nếu bỏ qua,
vị trí hiện trên màn hình sẽ khác số mục mà người dùng thấy khi mở file.
"""

import re
import zipfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO, NamedTuple
from xml.etree import ElementTree
from xml.etree.ElementTree import Element

MAX_XML_BYTES = 20_000_000  # file nén nhỏ có thể bung ra rất lớn
MAX_HEADING = 200
PREAMBLE = "Phần mở đầu"

_TRACKED = frozenset({"ins", "del", "moveFrom", "moveTo"})
_KEYWORDS = "Chương|Phần|Mục|Điều|Phụ lục|Câu"
_NUMBER = r"(?:\d+|[IVXLC]+|[A-Z])(?:\.\d+)*"
_NAMED = re.compile(rf"^({_KEYWORDS})\s+({_NUMBER})\s*(?:[.:)–-]\s*|$)(.*)$", re.IGNORECASE | re.DOTALL)
_NUMBERED = re.compile(r"^(\d+(?:\.\d+)+|\d+(?=[.)])|[IVXLC]+(?=[.)])|[A-Z](?=[.)]))[.)]?\s+(.*)$", re.DOTALL)
_RANKS = {"chương": 0, "phần": 0, "phụ lục": 0, "mục": 1, "điều": 2, "câu": 2}


class DocxError(Exception):
    """File Word không đọc được hoặc có nội dung chưa chốt."""


Sources = tuple[int, ...]


class Section(NamedTuple):
    heading: str
    body: str
    sources: tuple[Sources, ...] = ()  # mỗi dòng của `body` đến từ những đoạn văn nào, đếm từ đầu file


class DocxContent(NamedTuple):
    sections: list[Section]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class _Block:
    """Một đoạn văn hoặc một dòng của bảng."""

    text: str
    sources: Sources = ()
    level: int | None = None  # cấp tiêu đề do kiểu của Word quy định
    is_bold: bool = False


@dataclass
class _Node:
    heading: str
    level: int
    body: list[tuple[str, Sources]] = field(default_factory=list)
    is_numbered: bool = True
    sources: Sources = ()  # đoạn văn chứa tiêu đề

    def section(self, heading: str) -> Section:
        # Tiêu đề không có nội dung lẫn mục con thì chính nó là nội dung, không được bỏ mất.
        return _section(heading, self.body or [(self.heading, self.sources)])


def read_docx(path: Path | BinaryIO) -> DocxContent:
    try:
        with zipfile.ZipFile(path) as archive:
            document = _xml(archive, "word/document.xml")
            styles = _xml(archive, "word/styles.xml", required=False)
            numbering = _xml(archive, "word/numbering.xml", required=False)
        if document is None:
            raise DocxError("file không có phần nội dung của Word")
        if any(_name(node) in _TRACKED for node in document.iter()):
            raise DocxError(
                "file còn thay đổi chưa chốt trong chế độ Track Changes. Mở bằng Word, chấp nhận hoặc từ chối"
                " mọi thay đổi rồi lưu lại"
            )
        body = _child(document, "body")
        reader = _Reader(_Styles(styles), _Numbering(numbering), document)
        blocks = [block for block in reader.blocks(body if body is not None else ()) if block.text]
    except zipfile.BadZipFile as error:
        raise DocxError("đây không phải file .docx hợp lệ, hoặc file đang đặt mật khẩu") from error
    except (ElementTree.ParseError, KeyError, ValueError, RecursionError, RuntimeError, OSError) as error:
        raise DocxError(f"không đọc được nội dung file Word: {error}") from error
    if not blocks:
        raise DocxError("file không có chữ nào đọc được. Nếu là bản scan, cần chuyển thành chữ trước")
    return DocxContent(_sections(blocks), tuple(_warnings(document, reader.hidden)))


def _xml(archive: zipfile.ZipFile, name: str, required: bool = True) -> Element | None:
    if name not in archive.namelist():
        if required:
            raise DocxError("đây không phải file Word .docx")
        return None
    if archive.getinfo(name).file_size > MAX_XML_BYTES:
        raise DocxError("nội dung file quá lớn. Chia nhỏ tài liệu rồi thử lại")
    content = archive.read(name)
    if b"<!DOCTYPE" in content[:4096]:
        raise DocxError("file Word có khai báo DOCTYPE không được phép")
    return ElementTree.fromstring(content)


def _name(node: Element) -> str:
    """Tên thẻ không kèm không gian tên, vì Word có hai bộ không gian tên cho cùng một định dạng."""
    return node.tag.rpartition("}")[2] if isinstance(node.tag, str) else ""


def _child(node: Element | None, *path: str) -> Element | None:
    for name in path:
        node = next((child for child in node if _name(child) == name), None) if node is not None else None
    return node


def _attribute(node: Element | None, name: str) -> str | None:
    if node is None:
        return None
    return next((value for key, value in node.attrib.items() if key.rpartition("}")[2] == name), None)


def _value(node: Element | None, *path: str) -> str | None:
    return _attribute(_child(node, *path), "val")


def _is_on(node: Element | None, name: str) -> bool | None:
    """Thuộc tính bật tắt của Word. None nghĩa là không ghi."""
    flag = _child(node, name)
    return None if flag is None else _attribute(flag, "val") not in ("0", "false", "off")


class _Styles:
    def __init__(self, root: Element | None) -> None:
        found = [node for node in root if _name(node) == "style"] if root is not None else []
        self._styles = {_attribute(node, "styleId"): node for node in found}
        self._default = next(
            (
                _attribute(node, "styleId")
                for node in found
                if _attribute(node, "type") == "paragraph" and _attribute(node, "default") in ("1", "true")
            ),
            None,
        )

    def chain(self, properties: Element | None) -> list[tuple[str | None, Element]]:
        """Kiểu của đoạn, rồi các kiểu mà nó kế thừa."""
        style_id = _value(properties, "pStyle") or self._default
        found: list[tuple[str | None, Element]] = []
        while style_id in self._styles and all(style_id != known for known, _ in found):
            style = self._styles[style_id]
            found.append((style_id, style))
            style_id = _value(style, "basedOn")
        return found


class _Level(NamedTuple):
    start: int
    format: str
    text: str


class _Numbering:
    """Tính số thứ tự mà Word hiển thị."""

    def __init__(self, root: Element | None) -> None:
        self._levels: dict[str, dict[int, _Level]] = {}
        self._style_levels: dict[tuple[str, str | None], int] = {}
        self._lists: dict[str, str] = {}
        self._restarts: dict[str, dict[int, int]] = {}
        self._counters: dict[str, dict[int, int]] = {}
        for node in root if root is not None else ():
            if _name(node) == "abstractNum":
                self._read_list(node)
            elif _name(node) == "num":
                number = _attribute(node, "numId") or ""
                self._lists[number] = _value(node, "abstractNumId") or ""
                self._restarts[number] = {
                    int(_attribute(item, "ilvl") or 0): int(start)
                    for item in node
                    if _name(item) == "lvlOverride" and (start := _value(item, "startOverride")) is not None
                }

    def _read_list(self, node: Element) -> None:
        list_id = _attribute(node, "abstractNumId") or ""
        levels = self._levels.setdefault(list_id, {})
        for item in node:
            if _name(item) != "lvl":
                continue
            depth = int(_attribute(item, "ilvl") or 0)
            levels[depth] = _Level(
                int(_value(item, "start") or 1),
                _value(item, "numFmt") or "decimal",
                _value(item, "lvlText") or "",
            )
            if style := _value(item, "pStyle"):
                self._style_levels[list_id, style] = depth

    def label(self, number: str, depth: int | None, styles: Iterable[str | None]) -> str:
        """Số thứ tự của đoạn kế tiếp trong danh sách `number`."""
        list_id = self._lists.get(number, "")
        levels = self._levels.get(list_id, {})
        if depth is None:
            known = (self._style_levels.get((list_id, style)) for style in styles)
            depth = next((level for level in known if level is not None), 0)
        if depth not in levels:
            return ""
        counters = self._counters.setdefault(list_id, {})
        counters.update({level: start - 1 for level, start in self._restarts.pop(number, {}).items()})
        for level in range(depth):
            counters.setdefault(level, levels[level].start if level in levels else 1)
        counters[depth] = counters.get(depth, levels[depth].start - 1) + 1
        for deeper in [level for level in counters if level > depth]:
            del counters[deeper]
        if levels[depth].format == "bullet":
            return "-"
        return re.sub(
            r"%(\d)",
            lambda match: _numeral(
                counters.get(int(match[1]) - 1, 1),
                levels[int(match[1]) - 1].format if int(match[1]) - 1 in levels else "decimal",
            ),
            levels[depth].text,
        ).strip()


def _numeral(value: int, style: str) -> str:
    if style == "none":
        return ""
    if style in ("upperRoman", "lowerRoman"):
        text = ""
        for size, letters in _ROMAN:
            text += letters * (value // size)
            value %= size
        return text if style == "upperRoman" else text.lower()
    if style in ("upperLetter", "lowerLetter") and value > 0:
        text = chr(ord("A") + (value - 1) % 26) * ((value - 1) // 26 + 1)
        return text if style == "upperLetter" else text.lower()
    return f"{value:02d}" if style == "decimalZero" else str(value)


_ROMAN = (
    (1000, "M"),
    (900, "CM"),
    (500, "D"),
    (400, "CD"),
    (100, "C"),
    (90, "XC"),
    (50, "L"),
    (40, "XL"),
    (10, "X"),
    (9, "IX"),
    (5, "V"),
    (4, "IV"),
    (1, "I"),
)


class _Reader:
    def __init__(self, styles: _Styles, numbering: _Numbering, document: Element) -> None:
        self._styles = styles
        self._numbering = numbering
        paragraphs = (node for node in document.iter() if _name(node) == "p")
        self._order = {node: number for number, node in enumerate(paragraphs)}
        self.hidden = False  # có chữ ẩn đã bị bỏ qua

    def blocks(self, parent: Iterable[Element]) -> Iterator[_Block]:
        for node in parent:
            match _name(node):
                case "p":
                    yield self._paragraph(node)
                case "tbl":
                    yield from self._rows(node)
                case "sdt" if not _is_contents_table(node):
                    yield from self.blocks(_child(node, "sdtContent") or ())
                case "customXml" | "smartTag":
                    yield from self.blocks(node)

    def _paragraph(self, node: Element) -> _Block:
        properties = _child(node, "pPr")
        chain = self._styles.chain(properties)
        names = [(_value(style, "name") or "").lower() for _, style in chain]
        if names and re.match(r"toc \d", names[0]):
            return _Block("")
        text, is_bold = self._text(node, any(_is_on(_child(style, "rPr"), "b") for _, style in chain))
        text = "\n".join(" ".join(line.split()) for line in text.split("\n")).strip()
        if not text:
            return _Block("")
        label = self._label(properties, chain)
        return _Block(
            f"{label} {text}".strip(), (self._order[node],), _outline(properties, chain, names), is_bold
        )

    def _label(self, properties: Element | None, chain: list[tuple[str | None, Element]]) -> str:
        sources = [properties, *(_child(style, "pPr") for _, style in chain)]
        found = [numbers for source in sources if (numbers := _child(source, "numPr")) is not None]
        number = next((value for numbers in found if (value := _value(numbers, "numId"))), None)
        if number is None or number == "0":
            return ""
        depth = next((value for numbers in found if (value := _value(numbers, "ilvl"))), None)
        return self._numbering.label(number, int(depth) if depth else None, [name for name, _ in chain])

    def _text(self, node: Element, is_style_bold: bool) -> tuple[str, bool]:
        """Chữ của đoạn và việc cả đoạn có in đậm hay không. Hộp chữ nằm trong đoạn được báo riêng."""
        parts: list[str] = []
        bold: list[bool] = []

        def walk(parent: Element) -> None:
            for child in parent:
                match _name(child):
                    case "r":
                        properties = _child(child, "rPr")
                        if _is_on(properties, "vanish"):
                            self.hidden = self.hidden or any(_name(item) == "t" for item in child)
                            continue
                        text = "".join(map(_characters, child))
                        parts.append(text)
                        if text.strip():
                            flag = _is_on(properties, "b")
                            bold.append(is_style_bold if flag is None else flag)
                    case "pPr" | "drawing" | "pict" | "object" | "AlternateContent":
                        continue
                    case _:
                        walk(child)

        walk(node)
        return "".join(parts), bool(bold) and all(bold)

    def _rows(self, table: Element) -> Iterator[_Block]:
        """Mỗi dòng của bảng là một dòng chữ. Ô gộp dọc được chép lại để dòng nào cũng đủ nghĩa."""
        above: dict[int, _Block] = {}
        for row in table:
            if _name(row) != "tr":
                continue
            cells: list[_Block] = []
            column = 0
            for cell in _cells(row):
                properties = _child(cell, "tcPr")
                blocks = [block for block in self.blocks(cell) if block.text]
                content = _Block(
                    " ".join(block.text.replace("\n", " ") for block in blocks),
                    tuple(source for block in blocks for source in block.sources),
                )
                merged = _child(properties, "vMerge")
                if merged is not None and _attribute(merged, "val") != "restart":
                    content = above.get(column, _Block(""))
                above[column] = content
                cells.append(content)
                column += int(_value(properties, "gridSpan") or 1)
            if any(cell.text for cell in cells):
                sources = tuple(source for cell in cells for source in cell.sources)
                yield _Block(" | ".join(cell.text for cell in cells), sources)


def _cells(row: Element) -> Iterator[Element]:
    for node in row:
        if _name(node) == "tc":
            yield node
        elif _name(node) == "sdt":
            yield from _cells(_child(node, "sdtContent") or Element("none"))


def _characters(node: Element) -> str:
    match _name(node):
        case "t":
            return node.text or ""
        case "tab":
            return " "
        case "noBreakHyphen":
            return "-"
        case "br" | "cr":
            return "" if _attribute(node, "type") in ("page", "column") else "\n"
    return ""


def _is_contents_table(node: Element) -> bool:
    return _value(node, "sdtPr", "docPartObj", "docPartGallery") == "Table of Contents"


def _outline(
    properties: Element | None, chain: list[tuple[str | None, Element]], names: list[str]
) -> int | None:
    """Cấp tiêu đề, tính từ 0. Cấp 9 của Word nghĩa là chữ thường."""
    for source in (properties, *(_child(style, "pPr") for _, style in chain)):
        if (value := _value(source, "outlineLvl")) is not None:
            return int(value) if int(value) < 9 else None
    return next((int(match[1]) - 1 for name in names if (match := re.match(r"heading (\d)$", name))), None)


def _warnings(document: Element, hidden: bool) -> Iterator[str]:
    names = {_name(node) for node in document.iter()}
    if any(
        _name(node) == "txbxContent" and any(_name(item) == "t" and item.text for item in node.iter())
        for node in document.iter()
    ):
        yield "Chữ trong hộp chữ (Text Box) chưa được đọc."
    if names & {"blip", "imagedata"}:
        yield "Hình ảnh chưa được đọc. Nếu quy định nằm trong ảnh, hãy gõ lại thành chữ."
    if names & {"footnoteReference", "endnoteReference"}:
        yield "Chú thích cuối trang và cuối tài liệu chưa được đọc."
    if hidden:
        yield "Chữ ẩn trong file đã bị bỏ qua."


def _sections(blocks: list[_Block]) -> list[Section]:
    root = _Node(PREAMBLE, -1)
    nodes: list[_Node] = [root]
    for block in blocks:
        started = _start(block)
        if started is None:
            nodes[-1].body.append((block.text, block.sources))
        else:
            nodes.append(started)
    if len(nodes) == 1:
        return [_section(f"Đoạn {n}", [part]) for n, part in enumerate(root.body, start=1)]
    _move_title(nodes)
    sections: list[Section] = []
    parents: list[_Node] = []
    seen: dict[str, int] = {}
    for position, node in enumerate(nodes):
        if node is root:
            if root.body:
                sections.append(root.section(PREAMBLE))
                seen[PREAMBLE] = 1
            continue
        parents = [parent for parent in parents if parent.level < node.level]
        has_children = position + 1 < len(nodes) and nodes[position + 1].level > node.level
        if node.body or not has_children:
            sections.append(node.section(_unique(node.heading, parents, seen)))
        parents.append(node)
    return sections


def _section(heading: str, parts: list[tuple[str, Sources]]) -> Section:
    lines = tuple(sources for text, sources in parts for _ in text.split("\n"))
    return Section(heading, "\n".join(text for text, _ in parts), lines)


def _start(block: _Block) -> _Node | None:
    """Mục mới mà đoạn này mở ra, hoặc None khi đoạn thuộc mục đang đọc."""
    text = " ".join(block.text.split())
    named = _NAMED.match(text)
    is_title = len(text) <= MAX_HEADING and (block.level is not None or block.is_bold)
    if named:
        keyword = named[1].capitalize()
        rank = _RANKS[keyword.lower()] if block.level is None else block.level
        name, rest = f"{keyword} {named[2].upper()}", named[3].strip()
        if not rest or is_title:
            return _Node(f"{name}. {rest}".removesuffix(". "), rank, sources=block.sources)
        return _Node(name, rank, [(rest, block.sources)])
    if not is_title:
        return None
    numbered = _NUMBERED.match(text)
    if block.level is None:
        if numbered is None:
            return None  # một dòng in đậm không có số thường chỉ là nhấn mạnh
        level = 3 + numbered[1].count(".")
    else:
        level = block.level
    name = f"Mục {numbered[1]}. {numbered[2]}" if numbered else text
    return _Node(name, level, is_numbered=numbered is not None, sources=block.sources)


def _move_title(nodes: list[_Node]) -> None:
    """Tên của cả tài liệu nằm ở phần mở đầu, để không lặp lại trong tên của mọi mục.

    Tiêu đề có số, như "Chương II. Khối văn phòng Đà Nẵng", nêu phạm vi nên phải ở lại.
    """
    first = nodes[1]
    if first.is_numbered or first.body or len(nodes) == 2:
        return
    if all(node.level > first.level for node in nodes[2:]):
        nodes[0].body.append((first.heading, first.sources))
        del nodes[1]


def _unique(heading: str, parents: list[_Node], seen: dict[str, int]) -> str:
    """Tên mục kèm tên các mục cha, vì phạm vi áp dụng thường chỉ ghi ở mục cha. Vị trí không trùng nhau."""
    locator, dot, title = heading.partition(". ")
    locator = locator.removesuffix(".")
    seen[locator] = seen.get(locator, 0) + 1
    if seen[locator] > 1:
        locator = f"{locator} ({seen[locator]})"
    name = f"{locator}{dot}{title}"
    above = "; ".join(parent.heading for parent in parents)
    if not above:
        return name
    return f"{name} (thuộc {above})" if dot else f"{name}. Thuộc {above}"
