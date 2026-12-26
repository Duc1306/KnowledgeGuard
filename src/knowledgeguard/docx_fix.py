"""Ghi nội dung đề xuất vào file Word gốc dưới dạng Track Changes, để người phụ trách duyệt trong Word.

Vị trí cần sửa được tìm bằng chữ, nên có thể tìm nhầm. Trước khi trả file, module này chấp nhận mọi thay đổi
trên một bản sao rồi đọc lại. Nếu kết quả không phải là đúng một mục đổi thành đúng nội dung đề xuất thì
không có file Word nào được trả ra.
"""

import io
import re
import unicodedata
import zipfile
import zlib
from collections.abc import Iterator
from copy import copy, deepcopy
from datetime import UTC, datetime
from difflib import SequenceMatcher
from itertools import islice, pairwise, product
from typing import NamedTuple

from lxml import etree

from knowledgeguard.docx_reader import DocxError, Section, Sources, read_docx

MAX_TRIES = 50
MAX_UNPACKED = 100_000_000  # ảnh nén nhỏ có thể bung ra hàng trăm MB
_DOCUMENT = "word/document.xml"
_AUTHOR = "KnowledgeGuard"
_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_READ_PARTS = (_DOCUMENT, "word/styles.xml", "word/numbering.xml")
# Những thứ được phép nằm trong phần chữ bị gạch. Chú thích hay ảnh thì không, vì chúng sẽ mất theo.
_PLAIN = frozenset({"rPr", "t", "tab", "br", "cr", "noBreakHyphen", "lastRenderedPageBreak"})
_SKIPPED = frozenset({"pPr", "rPr", "drawing", "pict", "object", "AlternateContent"})


class _Unplaceable(Exception):
    """Nội dung mà Track Changes không ghi được an toàn."""


_FAILURES = (_Unplaceable, DocxError, zipfile.BadZipFile, zlib.error, etree.XMLSyntaxError)
_FAILURES += (ValueError, RuntimeError, NotImplementedError)  # ký tự cấm, phần đặt mật khẩu, kiểu nén lạ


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
        return _tracked_fix(content, heading, old, new)
    except _FAILURES:
        return None


def _tracked_fix(content: bytes, heading: str, old: str, new: str) -> bytes | None:
    read = read_docx(io.BytesIO(content))
    before = read.sections
    place = next(
        (i for i, s in enumerate(before) if (s.heading.strip(), s.body.strip()) == (heading, old)), None
    )
    if place is None:
        return None
    expected = [*before[:place], before[place]._replace(body=new), *before[place + 1 :]]
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        if sum(item.file_size for item in archive.infolist()) > MAX_UNPACKED:
            return None
        # `read_docx` đã chặn phần nội dung quá lớn và file có DOCTYPE.
        root = etree.fromstring(
            archive.read(_DOCUMENT), etree.XMLParser(resolve_entities=False, no_network=True)
        )
        for places in islice(_placements(root, before[place], new), MAX_TRIES):
            if places.keys() & read.altered:
                return None  # chữ đề xuất là Unicode, ghi vào đoạn dùng phông cũ sẽ hiện sai
            marked = deepcopy(root)
            paragraphs = list(_paragraphs(marked))
            for paragraph, edits in places.items():
                _mark(paragraphs[paragraph], edits)
            if _reads_as(archive, marked, expected):
                return _with_document(archive, marked)
    return None


def _placements(root: etree._Element, section: Section, new: str) -> Iterator[dict[int, set[_Edit]]]:
    """Các cách đặt chỗ sửa vào những đoạn văn của mục. Khóa là số thứ tự của đoạn văn.

    Ô gộp dọc xuất hiện ở nhiều dòng nhưng chỉ là một đoạn văn, nên các chỗ sửa giống nhau được gộp lại.
    """
    paragraphs = list(_paragraphs(root))
    options = [
        list(_places({n: _normalized(_atoms(paragraphs[n])) for n in dict.fromkeys(sources)}, left, right))
        for left, right, sources in _pieces(section, new)
        if _nfc(left) != _nfc(right)
    ]
    for chosen in product(*options) if options else ():
        found: dict[int, set[_Edit]] = {}
        for paragraph, edits in chosen:
            found.setdefault(paragraph, set()).update(edits)
        if not any(_overlap(edits) for edits in found.values()):
            yield found


def _overlap(edits: set[_Edit]) -> bool:
    ordered = sorted(edits)
    return any(a.end > b.start or a.start == b.start for a, b in pairwise(ordered))


def _pieces(section: Section, new: str) -> Iterator[tuple[str, str, Sources]]:
    """Ghép từng dòng, và từng ô của dòng bảng, kèm các đoạn văn đã tạo ra dòng đó."""
    before, after = section.body.split("\n"), new.split("\n")
    if len(before) != len(after):
        raise _Unplaceable("số dòng thay đổi")
    for left, right, sources in zip(before, after, section.sources, strict=True):
        cells, changed = left.split(" | "), right.split(" | ")
        if len(cells) != len(changed):
            raise _Unplaceable("số ô thay đổi")
        yield from ((a, b, sources) for a, b in zip(cells, changed, strict=True))


def _places(texts: dict[int, list[tuple[str, int]]], old: str, new: str) -> Iterator[tuple[int, list[_Edit]]]:
    changes = _changes(old, new)
    for number, chars in texts.items():
        text = "".join(char for char, _ in chars)
        # Dòng của kho có thể dài hơn đoạn văn (kèm số tự động) hoặc ngắn hơn (tiêu đề đã tách riêng).
        shift = text.find(old) if old in text else -old.find(text) if text and text in old else None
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


def _nfc(text: str) -> str:
    """Tiếng Việt gõ kiểu tổ hợp và dựng sẵn trông giống nhau nhưng khác mã."""
    return unicodedata.normalize("NFC", text)


_WORD = r"[\w\u0300-\u036f]+"
_TOKEN = re.compile(rf"\s+|{_WORD}(?:[.,]{_WORD})*|[^\w\s]")


def _changes(old: str, new: str) -> list[_Edit]:
    """So theo từng cụm chữ liền nhau, để người đọc thấy trọn số hoặc trọn từ đã đổi."""
    left, right = _TOKEN.findall(old), _TOKEN.findall(new)
    starts = [0]
    for token in left:
        starts.append(starts[-1] + len(token))
    return [
        _Edit(starts[a], starts[b], "".join(right[c:d]))
        for kind, a, b, c, d in SequenceMatcher(
            None, [*map(_nfc, left)], [*map(_nfc, right)], autojunk=False
        ).get_opcodes()
        if kind != "equal"
    ]


def _name(node: etree._Element) -> str:
    return etree.QName(node).localname if isinstance(node.tag, str) else ""


def _paragraphs(root: etree._Element) -> Iterator[etree._Element]:
    """Đếm giống `docx_reader`, để số thứ tự của hai bên trỏ vào cùng một đoạn."""
    return (node for node in root.iter() if _name(node) == "p")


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


def _mark(paragraph: etree._Element, edits: set[_Edit]) -> None:
    atoms = _atoms(paragraph)
    fields = _field_runs(paragraph)
    # Đi từ cuối lên để vị trí của các chỗ sửa phía trước không bị xê dịch.
    for edit in sorted(edits, reverse=True):
        _split(atoms, edit.start)
        _split(atoms, edit.end)
        runs = list(dict.fromkeys(atom.run for atom in atoms[edit.start : edit.end]))
        near = runs[-1] if runs else atoms[max(edit.start - 1, 0)].run
        for run in runs or [near]:
            _require_plain(run, fields)
        inserted = _inserted(near, edit.text) if edit.text else None
        if inserted is not None:
            near.addprevious(inserted) if not runs and edit.start == 0 else near.addnext(inserted)
        for run in runs:
            _delete(run)


def _field_runs(paragraph: etree._Element) -> set[etree._Element]:
    """Chữ do Word tự tính, ví dụ số mục được dẫn chiếu. Word sẽ ghi lại số cũ khi cập nhật trường."""
    found = {run for field in paragraph.iterfind(".//{*}fldSimple") for run in field.iter("{*}r")}
    depth = 0
    for run in paragraph.iter("{*}r"):
        kinds = [value for mark in run.iterfind("{*}fldChar") for value in mark.attrib.values()]
        depth += kinds.count("begin")
        if depth:
            found.add(run)
        depth -= kinds.count("end")
    return found


def _require_plain(run: etree._Element, fields: set[etree._Element]) -> None:
    if _namespace(run) != _namespace(run.getroottree().getroot()):
        raise _Unplaceable("chữ nằm trong công thức")
    if run in fields:
        raise _Unplaceable("chữ do Word tự tính")
    page_break = any(_name(node) == "br" and not _characters(node) for node in run)
    if page_break or any(_name(node) not in _PLAIN for node in run):
        raise _Unplaceable("có chú thích hoặc hình nằm cùng chữ cần sửa")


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
    used = [
        int(value) for value in run.getroottree().xpath("//@w:id", namespaces={"w": space}) if value.isdigit()
    ]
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
    found = read_docx(io.BytesIO(_with_document(archive, accepted, _READ_PARTS))).sections
    return [(_nfc(s.heading), _nfc(s.body)) for s in found] == [
        (_nfc(s.heading), _nfc(s.body)) for s in expected
    ]


def _with_document(
    archive: zipfile.ZipFile, root: etree._Element, only: tuple[str, ...] | None = None
) -> bytes:
    """Chép các phần của file gốc (hoặc chỉ các phần trong `only`), thay phần nội dung chính."""
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as target:
        for item in archive.infolist():
            if only is not None and item.filename not in only:
                continue
            is_main = item.filename == _DOCUMENT
            data = (
                etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
                if is_main
                else None
            )
            # `writestr` ghi đè vị trí trong `item`, nên không dùng chung với file gốc.
            target.writestr(copy(item), archive.read(item) if data is None else data)
    return output.getvalue()
