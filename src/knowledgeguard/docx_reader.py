"""Đọc file Word (.docx) thành các mục có tiêu đề và nguyên văn.

Số thứ tự tự động của Word không nằm trong chữ của đoạn, nên phải tính lại từ `numbering.xml`. Nếu bỏ qua,
vị trí hiện trên màn hình sẽ khác số mục mà người dùng thấy khi mở file.
"""

import re
import zipfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import BinaryIO, NamedTuple
from xml.etree import ElementTree
from xml.etree.ElementTree import Element

from knowledgeguard import gaps
from knowledgeguard.docx_runs import RunFormats, Runs
from knowledgeguard.docx_xml import attribute as _attribute
from knowledgeguard.docx_xml import characters as _characters
from knowledgeguard.docx_xml import child as _child
from knowledgeguard.docx_xml import is_on as _is_on
from knowledgeguard.docx_xml import name as _name
from knowledgeguard.docx_xml import value as _value
from knowledgeguard.models import Gap, GapKind

MAX_XML_BYTES = 20_000_000  # file nén nhỏ có thể bung ra rất lớn
MAX_HEADING = 200
PREAMBLE = "Phần mở đầu"
_MARGINS = {"header": "Đầu trang", "footer": "Chân trang"}

_CM = {"cm": 1.0, "mm": 0.1, "in": 2.54, "pt": 2.54 / 72, "px": 2.54 / 96}
_EMU_PER_CM = 360_000
_VML_SIDE = r"(?:^|;)\s*{}\s*:\s*([\d.]+)(cm|mm|in|pt|px)"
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
    start: int = 0  # đoạn văn đầu tiên của mục, kể cả tiêu đề

    @property
    def locator(self) -> str:
        return self.heading.split(". ", 1)[0].strip().removesuffix(".")


class DocxContent(NamedTuple):
    sections: list[Section]
    gaps: tuple[Gap, ...]
    blocks: int
    altered: frozenset[int] = frozenset()  # đoạn văn mà chữ đọc ra khác chữ nằm trong file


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
        section = _section(heading, self.body or [(self.heading, self.sources)])
        return section._replace(start=min((*self.sources, section.start)))


def read_docx(path: Path | BinaryIO, title: str = "") -> DocxContent:
    """Đọc phần nội dung. `title` để nhận ra đầu trang chỉ nhắc lại tên tài liệu."""
    try:
        with zipfile.ZipFile(path) as archive:
            document = _xml(archive, "word/document.xml")
            styles = _xml(archive, "word/styles.xml", required=False)
            numbering = _xml(archive, "word/numbering.xml", required=False)
            margins = list(_margins(archive))
        if document is None:
            raise DocxError("file không có phần nội dung của Word")
        if any(_name(node) in _TRACKED for node in document.iter()):
            raise DocxError(
                "file còn thay đổi chưa chốt trong chế độ Track Changes. Mở bằng Word, chấp nhận hoặc từ chối"
                " mọi thay đổi rồi lưu lại"
            )
        body = _child(document, "body")
        runs = Runs(RunFormats(styles), [document, *(part for _, part in margins)])
        reader = _Reader(_Styles(styles), _Numbering(numbering), document, runs)
        blocks = [block for block in reader.blocks(body if body is not None else ()) if block.text]
        skipped = list(reader.skipped(document))
        skipped += reader.misread()
        around = [gap for place, part in margins for gap in reader.margin_gaps(place, part, title)]
    except zipfile.BadZipFile as error:
        raise DocxError("đây không phải file .docx hợp lệ, hoặc file đang đặt mật khẩu") from error
    except (ElementTree.ParseError, KeyError, ValueError, RecursionError, RuntimeError, OSError) as error:
        raise DocxError(f"không đọc được nội dung file Word: {error}") from error
    if not blocks:
        raise DocxError("file không có chữ nào đọc được. Nếu là bản scan, cần chuyển thành chữ trước")
    sections = _sections(blocks)
    found = (replace(gap, place=_place(sections, paragraph)) for paragraph, gap in skipped)
    return DocxContent(
        sections, tuple(dict.fromkeys([*found, *around])), len(blocks), reader.numbers(runs.altered)
    )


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


def _margins(archive: zipfile.ZipFile) -> Iterator[tuple[str, Element]]:
    """Đầu trang và chân trang của mọi phần trong tài liệu, kèm tên vị trí."""
    links = _xml(archive, "word/_rels/document.xml.rels", required=False)
    for link in links if links is not None else ():
        place = _MARGINS.get((_attribute(link, "Type") or "").rpartition("/")[2])
        target = _attribute(link, "Target") or ""
        name = target.lstrip("/") if target.startswith("/") else f"word/{target}"
        if place and (part := _xml(archive, name, required=False)) is not None:
            yield place, part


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
    def __init__(self, styles: _Styles, numbering: _Numbering, document: Element, runs: Runs) -> None:
        self._styles = styles
        self._numbering = numbering
        paragraphs = (node for node in document.iter() if _name(node) == "p")
        self._order = {node: number for number, node in enumerate(paragraphs)}
        self._read: set[Element] = set()  # các thẻ chữ đã được lấy
        self._runs = runs

    def numbers(self, paragraphs: Iterable[Element]) -> frozenset[int]:
        return frozenset(self._order[node] for node in paragraphs if node in self._order)

    def misread(self) -> Iterator[tuple[int, Gap]]:
        """Chữ bị gạch ngang và chữ phông cũ chưa chắc đọc đúng."""
        for node, text in self._runs.struck_text.items():
            if node in self._order:
                yield self._order[node], gaps.struck(text)
        for node in self._runs.doubtful:
            if node in self._order:
                yield self._order[node], gaps.FONT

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
            self._read.update(node.iter())  # mục lục chỉ nhắc lại các tiêu đề
            return _Block("")
        text, is_bold = self._text(node, any(_is_on(_child(style, "rPr"), "b") for _, style in chain))
        text = "\n".join(" ".join(line.split()) for line in text.split("\n")).strip()
        if not text:
            if node in self._runs.struck_text:
                self._label(properties, chain)  # Word vẫn đánh số đoạn bị gạch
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
                        if child in self._runs.hidden:
                            continue
                        self._read.update(child)
                        if child in self._runs.struck:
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

    def skipped(self, node: Iterable[Element], paragraph: int = 0) -> Iterator[tuple[int, Gap]]:
        """Các phần mà `blocks` bỏ qua, kèm số thứ tự của đoạn văn chứa phần đó hoặc đứng ngay trước nó."""
        for child in node:
            paragraph = self._order.get(child, paragraph)
            match _name(child):
                case "AlternateContent":
                    # Các nhánh là cùng một nội dung, viết cho hai đời Word.
                    yield from self.skipped(child[:1], paragraph)
                    continue
                case "txbxContent" if text := _all_text(child).strip():
                    yield paragraph, gaps.text_box(text)
                    continue
                case "textpath" if text := _attribute(child, "string"):
                    yield paragraph, gaps.text_box(text)
                case "object" | "altChunk" | "subDoc":
                    yield paragraph, gaps.EMBEDDED
                    continue
                case "r" if child in self._runs.hidden:
                    if _all_text(child).strip():
                        yield paragraph, gaps.HIDDEN_TEXT
                    continue
                case "sdt" if _is_contents_table(child):
                    continue
                case "drawing" if any(_name(item) == "blip" for item in child.iter()):
                    yield paragraph, gaps.image(_drawing_size(child), _is_decorative(child))
                case "shape" | "rect" | "roundrect" | "oval" if any(
                    _name(item) == "imagedata" for item in child
                ):
                    yield paragraph, gaps.image(_vml_size(child))
                case "contentPart":
                    yield paragraph, gaps.image(None)  # nét viết tay
                case "chart" | "relIds":
                    yield paragraph, gaps.CHART
                case "footnoteReference" | "endnoteReference":
                    yield paragraph, gaps.NOTE
                case "commentReference":
                    yield paragraph, gaps.COMMENT
                case "sym":
                    yield paragraph, gaps.SYMBOL
                case "ffData" if any(_name(item) in ("checkBox", "ddList") for item in child):
                    yield paragraph, gaps.SYMBOL
                case "oMath":
                    yield paragraph, gaps.EQUATION
                case "t" if (child.text or "").strip() and child not in self._read:
                    yield paragraph, gaps.OTHER
            yield from self.skipped(child, paragraph)

    def margin_gaps(self, place: str, part: Element, title: str) -> Iterator[Gap]:
        """Lề trang được ghi thành một đoạn chữ, cộng các phần không phải chữ như logo."""
        if text := _all_text(part).strip():
            yield replace(gaps.margin(text, title), place=place)
        for _, gap in self.skipped(part):
            if gap.kind not in (GapKind.OTHER, GapKind.TEXT_BOX):
                yield replace(gap, place=place)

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


def _all_text(node: Element) -> str:
    """Mọi chữ trong một thẻ. Word cắt một từ thành nhiều mẩu, nên chỉ cách ra giữa các đoạn văn."""
    if _name(node) == "AlternateContent":
        return "".join(map(_all_text, node[:1]))
    if _name(node) == "textpath":
        return _attribute(node, "string") or ""
    text = _characters(node) + "".join(map(_all_text, node))
    return f"{text}\n" if _name(node) == "p" else text


def _drawing_size(node: Element) -> gaps.Size | None:
    extent = next((item for item in node.iter() if _name(item) == "extent"), None)
    width, height = _attribute(extent, "cx"), _attribute(extent, "cy")
    return (int(width) / _EMU_PER_CM, int(height) / _EMU_PER_CM) if width and height else None


def _is_decorative(node: Element) -> bool:
    """Người soạn đã đánh dấu "Mark as decorative" trong Word."""
    return any(
        _name(item) == "decorative" and _attribute(item, "val") in ("1", "true") for item in node.iter()
    )


def _vml_size(shape: Element) -> gaps.Size | None:
    """Cỡ ảnh theo định dạng cũ của Word, nằm trong thuộc tính `style`."""
    style = _attribute(shape, "style") or ""
    sides = [re.search(_VML_SIDE.format(name), style) for name in ("width", "height")]
    width, height = (float(side[1]) * _CM[side[2]] if side else None for side in sides)
    return (width, height) if width and height else None


def _place(sections: list[Section], paragraph: int) -> str:
    """Mục chứa đoạn văn này. Đoạn trước mục đầu tiên được tính vào mục đầu tiên."""
    before = [section for section in sections if section.start <= paragraph]
    return max(before, key=lambda section: section.start, default=sections[0]).locator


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
    start = min((source for _, sources in parts for source in sources), default=0)
    return Section(heading, "\n".join(text for text, _ in parts), lines, start)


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
