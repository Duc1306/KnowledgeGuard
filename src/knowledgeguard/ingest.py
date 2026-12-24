"""Đọc tài liệu Markdown, Word và PDF có lớp văn bản thành `ParsedDoc`."""

from collections.abc import Iterable, Mapping
from datetime import date
from enum import StrEnum
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from knowledgeguard.docx_reader import DocxError, Section, read_docx
from knowledgeguard.models import Chunk, DocStatus, DocVersion, ParsedDoc

_REQUIRED = ("id", "version", "title", "owner", "status", "effective_from")
_NULLABLE = ("effective_to", "supersedes")
# Ghi nguồn của tài liệu công khai, chỉ để tra cứu.
_PROVENANCE = ("source_url", "source_commit", "source_id", "licence", "effective_from_basis")
_OPTIONAL = (
    "visible_to",
    *_PROVENANCE,
)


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


def parse_file(path: Path) -> ParsedDoc:
    """Đọc một tài liệu `.md`, hoặc `.docx` và `.pdf` kèm tệp `.meta`."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".md":
        return _parse_markdown(path)
    if suffix in NEEDS_META:
        return _parse_with_meta(path)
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


def _parse_text(path: Path, text: str, warnings: tuple[str, ...] = ()) -> ParsedDoc:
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
    return ParsedDoc(version, chunks, text, warnings)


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
    locator = heading.split(". ", 1)[0].strip().removesuffix(".")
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


def _doc_version(path: Path, fields: dict[str, str]) -> DocVersion:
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


def _page_texts(path: Path) -> list[str]:
    try:
        return [page.extract_text().strip() for page in PdfReader(path).pages]
    except (PyPdfError, OSError, ValueError, KeyError) as error:
        raise IngestError(path, f"không đọc được PDF: {error}") from error


def _pages(path: Path) -> list[Section]:
    texts = _page_texts(path)
    for number, text in enumerate(texts, start=1):
        if not text:
            raise IngestError(path, f"trang {number} không có lớp văn bản")
    return [Section(f"Trang {number}", text) for number, text in enumerate(texts, start=1)]


def _parse_with_meta(path: Path) -> ParsedDoc:
    """Chuyển file sang dạng Markdown của kho, để bản nháp sửa dựng được như mọi tài liệu khác."""
    meta = path.with_suffix(".meta")
    if not meta.is_file():
        raise IngestError(path, f"thiếu tệp metadata '{meta.name}'")
    header = _read_text(meta).strip()
    _doc_version(meta, _fields(meta, header.split("\n")))  # báo lỗi thông tin trước khi đọc nội dung
    warnings: tuple[str, ...] = ()
    if path.suffix.lower() == ".pdf":
        sections = _pages(path)
    else:
        try:
            sections, warnings = read_docx(path)
        except DocxError as error:
            raise IngestError(path, str(error)) from error
    body = "\n".join(f"## {section.heading}\n\n{_escape(section.body)}\n" for section in sections)
    return _parse_text(path, f"---\n{header}\n---\n\n{body}", warnings)


def _escape(text: str) -> str:
    """Dòng của file gốc mở đầu bằng '## ' không được thành một mục mới."""
    return "\n".join(f"\\{line}" if line.startswith("## ") else line for line in text.split("\n"))


def meta_text(fields: Mapping[str, str]) -> str:
    """Nội dung tệp `.meta` từ các trường người dùng nhập."""
    return "\n".join(f'{key}: "{" ".join(value.split())}"' for key, value in fields.items())
