"""Ghi nội dung đề xuất vào file Word gốc dưới dạng Track Changes, để người phụ trách duyệt trong Word.

Vị trí cần sửa được tìm bằng chữ, nên có thể tìm nhầm. Trước khi trả file, module này chấp nhận mọi thay đổi
trên một bản sao rồi đọc lại. Nếu kết quả không phải là đúng một mục đổi thành đúng nội dung đề xuất thì
không có file Word nào được trả ra.
"""

import io
import re
import zipfile
from collections.abc import Iterator
from copy import copy, deepcopy
from datetime import UTC, datetime
from difflib import SequenceMatcher
from itertools import islice, product
from typing import NamedTuple

from lxml import etree

from knowledgeguard.docx_reader import DocxError, Section, read_docx

MAX_TRIES = 50
_DOCUMENT = "word/document.xml"
_AUTHOR = "KnowledgeGuard"
_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_SKIPPED = frozenset({"pPr", "rPr", "drawing", "pict", "object", "AlternateContent"})


class _Edit(NamedTuple):
    """Thay các chữ từ `start` đến trước `end` của một đoạn văn bằng `text`."""

    start: int
    end: int
    text: str


class _Atom:
    """Một chữ của đoạn văn và nơi nó nằm. `run` và `node` đổi khi run bị tách."""

    __slots__ = ("char", "index", "node", "run")

    def __init__(self, char: str, run: etree._Element, node: etree._Element, index: int) -> None:
        self.char, self.run, self.node, self.index = char, run, node, index


def tracked_fix(content: bytes, heading: str, old: str, new: str) -> bytes | None:
    """File Word có chỗ sửa trong mục `heading`, hoặc None khi không ghi được một cách chắc chắn."""
    try:
        before = read_docx(io.BytesIO(content)).sections
    except DocxError:
        return None
    expected = [
        Section(s.heading, new) if (s.heading.strip(), s.body.strip()) == (heading, old) else s
        for s in before
    ]
    if expected == before:
        return None
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        # `read_docx` đã chặn file quá lớn và file có DOCTYPE.
        root = etree.fromstring(
            archive.read(_DOCUMENT), etree.XMLParser(resolve_entities=False, no_network=True)
        )
        for places in islice(_placements(root, old, new), MAX_TRIES):
            marked = deepcopy(root)
            paragraphs = list(_paragraphs(marked))
            for paragraph, edits in places.items():
                _mark(paragraphs[paragraph], edits)
            if _reads_as(archive, marked, expected):
                return _with_document(archive, marked)
    return None


def _placements(root: etree._Element, old: str, new: str) -> Iterator[dict[int, list[_Edit]]]:
    """Các cách đặt chỗ sửa vào đoạn văn. Khóa là số thứ tự của đoạn văn."""
    pieces = [(left, right) for left, right in _pieces(old, new) if left != right]
    texts = [_normalized(_atoms(paragraph)) for paragraph in _paragraphs(root)]
    options = [list(_places(texts, *piece)) for piece in pieces]
    for chosen in product(*options) if options else ():
        found: dict[int, list[_Edit]] = {}
        for paragraph, edits in chosen:
            found.setdefault(paragraph, []).extend(edits)
        yield found


def _pieces(old: str, new: str) -> list[tuple[str, str]]:
    """Ghép từng dòng, và từng ô của dòng bảng. Rỗng khi hai bên có số dòng hoặc số ô khác nhau."""
    pairs: list[tuple[str, str]] = []
    before, after = old.split("\n"), new.split("\n")
    if len(before) != len(after):
        return []
    for left, right in zip(before, after, strict=True):
        cells, changed = left.split(" | "), right.split(" | ")
        if len(cells) != len(changed):
            return []
        pairs.extend(zip(cells, changed, strict=True))
    return pairs


def _places(texts: list[list[tuple[str, int]]], old: str, new: str) -> Iterator[tuple[int, list[_Edit]]]:
    changes = _changes(old, new)
    for number, chars in enumerate(texts):
        text = "".join(char for char, _ in chars)
        if not text:
            continue
        # Dòng của kho có thể dài hơn đoạn văn (kèm số tự động) hoặc ngắn hơn (tiêu đề đã tách riêng).
        shift = text.find(old) if old in text else -old.find(text) if text in old else None
        if shift is None:
            continue
        edits = [_Edit(start + shift, end + shift, added) for start, end, added in changes]
        if all(0 <= edit.start <= edit.end <= len(text) for edit in edits):
            positions = [position for _, position in chars]
            positions.append(positions[-1] + 1)
            yield (
                number,
                [
                    _Edit(
                        positions[e.start],
                        positions[e.end - 1] + 1 if e.end > e.start else positions[e.start],
                        e.text,
                    )
                    for e in edits
                ],
            )


def _changes(old: str, new: str) -> list[_Edit]:
    """So theo từng cụm chữ liền nhau, để người đọc thấy trọn số hoặc trọn từ đã đổi."""
    left, right = (re.findall(r"\s+|\w+(?:[.,]\w+)*|[^\w\s]", text) for text in (old, new))
    starts = [0]
    for token in left:
        starts.append(starts[-1] + len(token))
    return [
        _Edit(starts[a], starts[b], "".join(right[c:d]))
        for kind, a, b, c, d in SequenceMatcher(None, left, right, autojunk=False).get_opcodes()
        if kind != "equal"
    ]


def _name(node: etree._Element) -> str:
    return etree.QName(node).localname if isinstance(node.tag, str) else ""


def _paragraphs(root: etree._Element) -> Iterator[etree._Element]:
    return (node for node in root.iter() if _name(node) == "p" and _namespace(node) == _namespace(root))


def _namespace(node: etree._Element) -> str | None:
    return etree.QName(node).namespace


def _atoms(paragraph: etree._Element) -> list[_Atom]:
    """Các chữ đọc được của đoạn văn, bỏ qua đúng những phần mà `docx_reader` bỏ qua."""
    atoms: list[_Atom] = []

    def walk(parent: etree._Element) -> None:
        for child in parent:
            name = _name(child)
            if name == "r":
                if not _is_hidden(child):
                    for node in child:
                        atoms.extend(_Atom(char, child, node, i) for i, char in enumerate(_characters(node)))
            elif name and name not in _SKIPPED:
                walk(child)

    walk(paragraph)
    return atoms


def _is_hidden(run: etree._Element) -> bool:
    flags = [node for node in run.iterfind("{*}rPr/{*}vanish")]
    return any(node.get(f"{{{_namespace(node)}}}val") not in ("0", "false", "off") for node in flags)


def _characters(node: etree._Element) -> str:
    match _name(node):
        case "t":
            return node.text or ""
        case "tab":
            return " "
        case "noBreakHyphen":
            return "-"
        case "br" | "cr":
            return "" if node.get(f"{{{_namespace(node)}}}type") in ("page", "column") else "\n"
    return ""


def _normalized(atoms: list[_Atom]) -> list[tuple[str, int]]:
    """Gộp khoảng trắng như `docx_reader`, kèm vị trí của từng chữ trong đoạn văn."""
    found: list[tuple[str, int]] = []
    for position, atom in enumerate(atoms):
        if atom.char == "\n":
            while found and found[-1][0] == " ":
                found.pop()
            if found:
                found.append(("\n", position))
        elif not atom.char.isspace():
            found.append((atom.char, position))
        elif found and found[-1][0] not in " \n":
            found.append((" ", position))
    while found and found[-1][0].isspace():
        found.pop()
    return found


def _mark(paragraph: etree._Element, edits: list[_Edit]) -> None:
    atoms = _atoms(paragraph)
    # Đi từ cuối lên để vị trí của các chỗ sửa phía trước không bị xê dịch.
    for edit in sorted(edits, reverse=True):
        _split(atoms, edit.start)
        _split(atoms, edit.end)
        runs = list(dict.fromkeys(atom.run for atom in atoms[edit.start : edit.end]))
        near = runs[-1] if runs else atoms[max(edit.start - 1, 0)].run
        inserted = _inserted(near, edit.text) if edit.text else None
        if inserted is not None:
            near.addprevious(inserted) if not runs and edit.start == 0 else near.addnext(inserted)
        for run in runs:
            _delete(run)


def _split(atoms: list[_Atom], position: int) -> None:
    """Tách run để `position` luôn là chữ đầu của một run."""
    if not 0 < position < len(atoms) or atoms[position].run is not atoms[position - 1].run:
        return
    first = atoms[position]
    run, node, index = first.run, first.node, first.index
    tail = etree.Element(run.tag, run.attrib, nsmap=run.nsmap)
    if (style := run.find("{*}rPr")) is not None:
        tail.append(deepcopy(style))
    rest = [node, *node.itersiblings()]
    if index:
        text = node.text
        moved = etree.SubElement(tail, node.tag)
        node.text, moved.text = text[:index], text[index:]
        for part in (node, moved):
            part.set(_SPACE, "preserve")
        rest = rest[1:]
    else:
        moved = node
    for item in rest:
        tail.append(item)
    run.addnext(tail)
    for atom in atoms[position:]:
        if atom.run is not run:
            break
        atom.run = tail
        if atom.node is node and index:
            atom.node, atom.index = moved, atom.index - index


def _change(run: etree._Element, kind: str) -> etree._Element:
    space = _namespace(run)
    change = etree.Element(f"{{{space}}}{kind}", nsmap=run.nsmap)
    used = [int(value) for value in run.getroottree().xpath("//@*[local-name()='id']") if value.isdigit()]
    change.set(f"{{{space}}}id", str(max(used, default=0) + 1))
    change.set(f"{{{space}}}author", _AUTHOR)
    change.set(f"{{{space}}}date", datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
    return change


def _inserted(near: etree._Element, text: str) -> etree._Element:
    change = _change(near, "ins")
    run = etree.SubElement(change, near.tag)
    if (style := near.find("{*}rPr")) is not None:
        run.append(deepcopy(style))
    node = etree.SubElement(run, f"{{{_namespace(near)}}}t")
    node.text = text
    node.set(_SPACE, "preserve")
    return change


def _delete(run: etree._Element) -> None:
    change = _change(run, "del")
    run.addprevious(change)
    change.append(run)
    for node in run:
        if _name(node) == "t":
            node.tag = f"{{{_namespace(node)}}}delText"
            node.set(_SPACE, "preserve")


def _reads_as(archive: zipfile.ZipFile, marked: etree._Element, expected: list[Section]) -> bool:
    accepted = deepcopy(marked)
    for node in [node for node in accepted.iter() if _name(node) in ("ins", "del")]:
        if _name(node) == "ins":
            for run in list(node):
                node.addprevious(run)
        node.getparent().remove(node)
    try:
        return read_docx(io.BytesIO(_with_document(archive, accepted))).sections == expected
    except DocxError:
        return False


def _with_document(archive: zipfile.ZipFile, root: etree._Element) -> bytes:
    """Chép mọi phần của file gốc, chỉ thay phần nội dung chính."""
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as target:
        for item in archive.infolist():
            is_main = item.filename == _DOCUMENT
            data = (
                etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
                if is_main
                else None
            )
            # `writestr` ghi đè vị trí trong `item`, nên không dùng chung với file gốc.
            target.writestr(copy(item), archive.read(item) if data is None else data)
    return output.getvalue()
