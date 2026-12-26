"""Đọc tài liệu Markdown, Word và PDF có lớp văn bản thành `ParsedDoc`."""

import re
from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import date
from enum import StrEnum
from itertools import takewhile
from pathlib import Path

from pypdf.errors import PyPdfError

from knowledgeguard import gaps
from knowledgeguard.docx_reader import DocxError, Section, read_docx
from knowledgeguard.legacy_fonts import MIN_SUSPECTS, suspects
from knowledgeguard.models import Chunk, DocStatus, DocVersion, Gap, ParsedDoc, Reading
from knowledgeguard.observability import observed
from knowledgeguard.ocr import OcrEngine
from knowledgeguard.pdf_reader import read_pdf

_REQUIRED = ("id", "version", "title", "owner", "status", "effective_from")
_NULLABLE = ("effective_to", "supersedes")
# Ghi nguồn của tài liệu công khai, chỉ để tra cứu.
_PROVENANCE = ("source_url", "source_commit", "source_id", "licence", "effective_from_basis")
_OPTIONAL = (
    "visible_to",
    *_PROVENANCE,
)


# Tăng số khi bộ đọc nhận ra thêm nội dung, để biết bản nào được đọc bằng bộ đọc cũ.
_MARKDOWN, _WORD, _PDF = "markdown-2", "docx-2", "pdf-2"


def reads_differently(old: Reading | None, new: Reading) -> bool:
    """Hai lần đọc cùng một file có thể ra chữ khác nhau. Markdown luôn được giữ nguyên văn."""
    if new.parser == _MARKDOWN:
        return False
    return old is None or (
        old.parser != new.parser and old.parser.partition("-")[0] == new.parser.partition("-")[0]
    )


def is_outdated(parser: str) -> bool:
    """Bản này được đọc bằng bộ đọc cũ, có thể thiếu những gì bộ đọc hiện nay nhận ra."""
    return parser.removesuffix("+ocr") not in (_MARKDOWN, _WORD, _PDF)


# Mọi mẫu dưới đây chạy trên file người khác gửi, nên phần lặp đều có giới hạn hoặc không quay lui.
_MD_IMAGE = re.compile(r"!\[([^\]]{0,500}+)\](?=[(\[])")
_HTML_IMAGE = re.compile(r"<img\b[^>]{0,2000}+>", re.IGNORECASE)
_ALT = re.compile(r"""\balt\s*=\s*(["'])(.*?)\1""", re.IGNORECASE)
_HTML_TABLE = re.compile(r"<table\b", re.IGNORECASE)
_HTML_COMMENT = re.compile(r"<!--(.*?)(?:-->|\Z)", re.DOTALL)
_STRUCK = re.compile(
    r"~~(?=\S)(.+?)~~|<(del|s|strike)\b[^>]{0,200}+>(.{0,2000}?)</\2>", re.DOTALL | re.IGNORECASE
)
# Mã chèn của Hugo {{< ten >}} và {{% ten %}}, của Jekyll {% ten %}, và biến {{ ten }}.
_SHORTCODE = re.compile(r"\{\{[<%]?-?\s*+(/?+)\s*+([\w./-]*+)[^{}]*\}\}|\{%-?\s*+()(\w++)[^{}]*%\}")
_HTML_EMBEDDED = re.compile(r"<(?:iframe|object|embed|video|audio|svg|canvas)\b", re.IGNORECASE)

# File không tự ghi được thông tin đầu trang, nên cần tệp `.meta` đi kèm.
NEEDS_META = frozenset({".docx", ".pdf"})


class Role(StrEnum):
    """Vai trò được phép ghi trong trường `visible_to`."""

    HR = "hr"
    DOC_OWNER = "doc_owner"
    AI_TEAM = "ai_team"
    STAFF = "staff"


class IngestError(Exception):
    """Tài liệu đầu vào không đọc được hoặc sai định dạng."""

    def __init__(self, path: Path, problem: str) -> None:
        super().__init__(f"{path}: {problem}")
        self.path = path


@observed(
    "kg.parse",
    lambda doc: {"chunks": len(doc.chunks), "warnings": len(doc.reading.gaps) if doc.reading else None},
)
def parse_file(path: Path, ocr: OcrEngine | None = None) -> ParsedDoc:
    """Đọc một tài liệu `.md`, hoặc `.docx` và `.pdf` kèm tệp `.meta`. `ocr` chỉ dùng cho trang PDF là ảnh."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".md":
        return _parse_markdown(path)
    if suffix in NEEDS_META:
        return _parse_with_meta(path, ocr)
    raise IngestError(path, f"không hỗ trợ phần mở rộng '{path.suffix}'")


def parse_dir(path: Path) -> list[ParsedDoc]:
    """Đọc mọi tài liệu trong thư mục theo thứ tự tên tệp, bỏ qua tệp ẩn."""
    path = Path(path)
    if not path.is_dir():
        raise IngestError(path, "không phải thư mục")
    files = sorted(p for p in path.iterdir() if not p.name.startswith("."))
    sidecars = {p.with_suffix(".meta") for p in files if p.suffix.lower() in NEEDS_META}
    return [parse_file(p) for p in files if p not in sidecars]


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise IngestError(path, "tệp không phải UTF-8") from error
    except OSError as error:
        raise IngestError(path, f"không đọc được tệp: {error}") from error


def _parse_markdown(path: Path) -> ParsedDoc:
    return _parse_text(path, _read_text(path))


def _parse_text(path: Path, text: str, reading: Reading | None = None) -> ParsedDoc:
    lines = text.split("\n")
    if lines[0].strip() != "---":
        raise IngestError(path, "thiếu frontmatter mở đầu bằng '---'")
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        raise IngestError(path, "frontmatter không có dòng '---' kết thúc")
    version = _doc_version(path, _fields(path, lines[1:end]))
    chunks = tuple(
        _chunk(path, version, heading, body) for heading, body in _sections(path, lines[end + 1 :])
    )
    _check_chunks(path, chunks)
    if reading is None:
        closed = {match[2] for match in _SHORTCODE.finditer(text) if match[1]}
        missing = [
            *_unread_headings(lines[end + 1 :], version.title),
            *(gap for chunk in chunks for gap in _unread_markup(chunk, closed)),
        ]
        reading = Reading(_MARKDOWN, tuple(missing), blocks=len(chunks))
    found = dict.fromkeys([*reading.gaps, *_garbled(chunks)])
    return ParsedDoc(version, chunks, text, replace(reading, gaps=tuple(found)))


def _garbled(chunks: Iterable[Chunk]) -> Iterable[Gap]:
    """Đoạn còn ký tự của phông cũ mà không có tên phông làm căn cứ để chuyển mã."""
    found = {chunk.locator: suspects(f"{chunk.heading}\n{chunk.quote}") for chunk in chunks}
    if len(set().union(*found.values())) < MIN_SUSPECTS:
        return []
    return [replace(gaps.FONT, place=place) for place, words in found.items() if words]


def _unread_headings(lines: Iterable[str], title: str) -> Iterable[Gap]:
    """Dòng '# ' đứng trước mục đầu tiên không thuộc đoạn nào."""
    for line in takewhile(lambda line: not line.startswith("## "), lines):
        if line.strip() and (gap := gaps.heading(line.removeprefix("# "), title)):
            yield gap


def _unread_markup(chunk: Chunk, closed_shortcodes: set[str]) -> Iterable[Gap]:
    text = f"{chunk.heading}\n{chunk.quote}"
    captions = [match[1] for match in _MD_IMAGE.finditer(text)]
    captions += [alt[2] if (alt := _ALT.search(tag)) else "" for tag in _HTML_IMAGE.findall(text)]
    found = [gaps.linked_image(caption) for caption in captions]
    if _HTML_TABLE.search(text):
        found.append(gaps.HTML_TABLE)
    if _HTML_EMBEDDED.search(text):
        found.append(gaps.EMBEDDED)
    found += [gaps.comment_markup(match[1]) for match in _HTML_COMMENT.finditer(text)]
    found += [gaps.struck_markdown(match[1] or match[3]) for match in _STRUCK.finditer(text)]
    for match in _SHORTCODE.finditer(text):
        name = match[2] or match[4] or ""
        if not match[1] and not name.startswith("end"):
            found.append(gaps.shortcode(match[0], has_content=name in closed_shortcodes))
    return [replace(gap, place=chunk.locator) for gap in found]


def _sections(path: Path, lines: Iterable[str]) -> list[tuple[str, str]]:
    sections: list[tuple[str, list[str]]] = []
    for line in lines:
        if line.startswith("## "):
            sections.append((line[3:].strip(), []))
        elif sections:
            sections[-1][1].append(line)
        elif line.strip() and not line.startswith("# "):
            raise IngestError(path, f"có nội dung nằm ngoài mọi mục '## ': '{line.strip()}'")
    return [(heading, "\n".join(body).strip()) for heading, body in sections]


def _chunk(path: Path, version: DocVersion, heading: str, body: str) -> Chunk:
    locator = Section(heading, body).locator
    if not locator:
        raise IngestError(path, "có tiêu đề '## ' để trống")
    if not body:
        raise IngestError(path, f"mục '{locator}' không có nội dung")
    return Chunk(version.doc_id, version.version, locator, heading, body)


def _check_chunks(path: Path, chunks: tuple[Chunk, ...]) -> None:
    if not chunks:
        raise IngestError(path, "không có mục nào")
    seen: set[str] = set()
    for chunk in chunks:
        if chunk.locator in seen:
            raise IngestError(path, f"trùng vị trí '{chunk.locator}'")
        seen.add(chunk.locator)


def _fields(path: Path, lines: Iterable[str]) -> dict[str, str]:
    """Đọc các dòng `key: value` và kiểm tra đủ trường."""
    fields: dict[str, str] = {}
    for line in lines:
        if not line.strip():
            continue
        key, separator, value = line.partition(":")
        key = key.strip()
        if not separator:
            raise IngestError(path, f"dòng metadata không đúng dạng 'key: value': '{line.strip()}'")
        if key not in _REQUIRED + _NULLABLE + _OPTIONAL:
            raise IngestError(path, f"trường metadata không được hỗ trợ: '{key}'")
        if key in fields:
            raise IngestError(path, f"trường '{key}' bị khai báo hai lần")
        fields[key] = _unquote(value.strip())
    for key in _REQUIRED + _NULLABLE:
        if key not in fields:
            raise IngestError(path, f"thiếu trường '{key}'")
        if key in _REQUIRED and not fields[key]:
            raise IngestError(path, f"trường '{key}' để trống")
    return fields


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _date(path: Path, key: str, value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise IngestError(path, f"trường '{key}' không phải ngày YYYY-MM-DD: '{value}'") from error


# Cùng giới hạn với biểu mẫu tải lên, vì file Markdown tự ghi các trường này.
_MAX_LENGTH = {"id": 80, "version": 40, "title": 300, "owner": 200, "supersedes": 80}


def _doc_version(path: Path, fields: dict[str, str]) -> DocVersion:
    for key, limit in _MAX_LENGTH.items():
        if len(fields[key]) > limit or not fields[key].isprintable():
            raise IngestError(path, f"trường '{key}' dài quá {limit} ký tự hoặc có ký tự điều khiển")
    for key in ("id", "version"):
        if "@" in fields[key] or "#" in fields[key]:
            raise IngestError(path, f"trường '{key}' không được chứa '@' hoặc '#'")
    try:
        status = DocStatus(fields["status"])
    except ValueError as error:
        raise IngestError(path, f"trạng thái không hợp lệ: '{fields['status']}'") from error
    start = _date(path, "effective_from", fields["effective_from"])
    end = _date(path, "effective_to", fields["effective_to"]) if fields["effective_to"] else None
    if end is not None and end < start:
        raise IngestError(path, "'effective_to' sớm hơn 'effective_from'")
    return DocVersion(
        doc_id=fields["id"],
        version=fields["version"],
        title=fields["title"],
        owner=fields["owner"],
        status=status,
        effective_from=start,
        effective_to=end,
        supersedes=fields["supersedes"] or None,
        visible_to=_roles(path, fields.get("visible_to", "")),
    )


def _roles(path: Path, value: str) -> frozenset[str]:
    if not value:
        return frozenset()
    roles = [role.strip() for role in value.split(",")]
    if not all(roles):
        raise IngestError(path, f"trường 'visible_to' có vai trò để trống: '{value}'")
    if unknown := [role for role in roles if role not in set(Role)]:
        names = ", ".join(f"'{role}'" for role in unknown)
        raise IngestError(
            path, f"trường 'visible_to' có vai trò không hợp lệ: {names}. Dùng {', '.join(Role)}"
        )
    return frozenset(roles)


def _read_pdf(path: Path, ocr: OcrEngine | None) -> tuple[list[Section], Reading]:
    try:
        content = read_pdf(path, ocr)
    except (PyPdfError, OSError, ValueError, KeyError) as error:
        raise IngestError(path, f"không đọc được PDF: {error}") from error
    except Exception as error:  # noqa: BLE001 - file hỏng làm thư viện đọc ném đủ loại lỗi
        raise IngestError(path, f"file PDF hỏng hoặc sai cấu trúc ({type(error).__name__})") from error
    if not content.sections:
        raise IngestError(
            path,
            f"không trang nào trong {content.pages} trang có chữ đọc được. Nếu là bản scan, hãy gõ lại nội"
            " dung thành file Word hoặc Markdown",
        )
    parser = f"{_PDF}+ocr" if content.used_ocr else _PDF
    return content.sections, Reading(parser, content.gaps, pages=content.pages)


def _read_word(path: Path, title: str) -> tuple[list[Section], Reading]:
    try:
        content = read_docx(path, title)
    except DocxError as error:
        raise IngestError(path, str(error)) from error
    except Exception as error:  # noqa: BLE001 - file hỏng làm thư viện đọc ném đủ loại lỗi
        raise IngestError(path, f"file Word hỏng hoặc sai cấu trúc ({type(error).__name__})") from error
    return content.sections, Reading(_WORD, content.gaps, blocks=content.blocks)


def _parse_with_meta(path: Path, ocr: OcrEngine | None) -> ParsedDoc:
    """Chuyển file sang dạng Markdown của kho, để bản nháp sửa dựng được như mọi tài liệu khác."""
    meta = path.with_suffix(".meta")
    if not meta.is_file():
        raise IngestError(path, f"thiếu tệp metadata '{meta.name}'")
    header = _read_text(meta).strip()
    version = _doc_version(
        meta, _fields(meta, header.split("\n"))
    )  # báo lỗi thông tin trước khi đọc nội dung
    is_pdf = path.suffix.lower() == ".pdf"
    sections, reading = _read_pdf(path, ocr) if is_pdf else _read_word(path, version.title)
    body = "\n".join(f"## {section.heading}\n\n{_escape(section.body)}\n" for section in sections)
    return _parse_text(path, f"---\n{header}\n---\n\n{body}", reading)


def _escape(text: str) -> str:
    """Dòng của file gốc mở đầu bằng '## ' không được thành một mục mới."""
    return "\n".join(f"\\{line}" if line.startswith("## ") else line for line in text.split("\n"))


def meta_text(fields: Mapping[str, str]) -> str:
    """Nội dung tệp `.meta` từ các trường người dùng nhập."""
    return "\n".join(f'{key}: "{" ".join(value.split())}"' for key, value in fields.items())
