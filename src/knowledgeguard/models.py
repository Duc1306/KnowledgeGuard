"""Kiểu dữ liệu chung. Các module chỉ trao đổi với nhau qua những kiểu này."""

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from typing import Protocol

MAX_CONTEXT_ROUNDS = 2
TOP_K = 5


class Label(StrEnum):
    CONFLICT = "CONFLICT"
    STALE = "STALE"
    COMPATIBLE = "COMPATIBLE"
    NEEDS_REVIEW = "NEEDS_REVIEW"


class DocStatus(StrEnum):
    PUBLISHED = "published"
    ARCHIVED = "archived"


class AlertStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    EXCEPTION = "exception"
    VERIFYING = "verifying"
    RESOLVED = "resolved"


@dataclass(frozen=True)
class DocVersion:
    doc_id: str
    version: str
    title: str
    owner: str
    status: DocStatus
    effective_from: date
    effective_to: date | None = None
    supersedes: str | None = None
    visible_to: frozenset[str] = frozenset()  # rỗng nghĩa là mọi vai trò đều xem được

    def in_force(self, on: date) -> bool:
        return self.effective_from <= on and (self.effective_to is None or on <= self.effective_to)


@dataclass(frozen=True)
class Chunk:
    """Một đoạn gốc. `quote` là nguyên văn, chưa chuẩn hóa."""

    doc_id: str
    version: str
    locator: str  # "Mục 4.2", "Câu 8", "Trang 2"
    heading: str  # tiêu đề đầy đủ, gồm cả locator
    quote: str

    @property
    def chunk_id(self) -> str:
        return f"{self.doc_id}@{self.version}#{self.locator}"


class GapKind(StrEnum):
    """Loại nội dung của file gốc mà bộ đọc bỏ qua."""

    PAGE = "page"  # trang PDF không có chữ
    IMAGE = "image"
    TEXT_BOX = "text_box"
    NOTE = "note"  # chú thích cuối trang hoặc cuối tài liệu
    EMBEDDED = "embedded"  # bảng tính hoặc file nhúng
    CHART = "chart"
    HIDDEN_TEXT = "hidden_text"
    MARGIN = "margin"  # đầu trang và chân trang
    COMMENT = "comment"
    SYMBOL = "symbol"  # ký hiệu riêng của phông chữ, ô đánh dấu
    EQUATION = "equation"
    ANNOTATION = "annotation"  # ô điền, con dấu, chữ gõ thêm và chữ ký số trên PDF
    TABLE = "table"  # bảng HTML trong Markdown, bảng PDF không dựng lại được
    FONT = "font"  # chữ phông TCVN3 hoặc VNI chưa chắc đọc đúng
    STRUCK = "struck"  # chữ bị gạch ngang
    MARKUP = "markup"  # chú thích HTML và mã chèn trong Markdown
    OCR = "ocr"  # đọc được bằng OCR, có thể sai
    OTHER = "other"


@dataclass(frozen=True)
class Gap:
    """Một phần của file gốc chưa đọc được."""

    kind: GapKind
    reason: str
    matters: bool  # phần bị bỏ có thể chứa quy định, nên có thể đổi kết luận
    place: str | None = None  # vị trí chứa phần này, viết như `Chunk.locator`
    excerpt: str | None = None  # chữ đầu của phần bị bỏ, khi lấy được


@dataclass(frozen=True)
class Reading:
    """Kết quả đọc file gốc của một phiên bản."""

    parser: str  # tên và số phiên bản của bộ đọc
    gaps: tuple[Gap, ...] = ()
    pages: int | None = None  # chỉ PDF có số trang cố định
    blocks: int | None = None  # số đoạn văn và dòng bảng của Word, hoặc số mục của Markdown


@dataclass(frozen=True)
class ReadingChange:
    """Một lần xác nhận đã tự đọc phần còn thiếu, hoặc rút lại lần xác nhận trước."""

    confirmed: bool
    changed_by: str
    note: str
    changed_at: datetime  # UTC
    is_current: bool  # False khi danh sách phần thiếu đã đổi sau đó


@dataclass(frozen=True)
class ParsedDoc:
    version: DocVersion
    chunks: tuple[Chunk, ...]
    raw_text: str
    # None khi không biết file gốc đã được đọc đủ chưa. Không so sánh, vì cùng chữ là cùng một phiên bản.
    reading: Reading | None = field(default=None, compare=False)


@dataclass(frozen=True)
class ChangedClause:
    new: Chunk
    old: Chunk | None  # None khi điều khoản mới thêm


@dataclass(frozen=True)
class Candidate:
    chunk: Chunk
    score: float


@dataclass(frozen=True)
class JudgeInput:
    source: Chunk  # điều khoản chuẩn đang có hiệu lực vào ngày as_of
    source_doc: DocVersion
    target: Chunk
    target_doc: DocVersion
    as_of: date
    superseded: Chunk | None = None  # điều khoản cũ mà source thay thế
    context: tuple[Chunk, ...] = ()
    can_request_context: bool = False


@dataclass(frozen=True)
class Verdict:
    label: Label
    reason: str
    proposed_text: str | None = None  # toàn văn đoạn target sau khi sửa
    question: str | None = None  # bắt buộc khi NEEDS_REVIEW
    ask: str | None = None  # người cần xác nhận, bắt buộc khi NEEDS_REVIEW
    context_query: str | None = None  # khác None nghĩa là xin tìm thêm một lượt
    source_quote: str | None = None  # câu mà LLM nói đã dựa vào, None khi bộ phán đoán không trích câu
    target_quote: str | None = None


class Judge(Protocol):
    name: str

    def judge(self, pair: JudgeInput) -> Verdict: ...


@dataclass(frozen=True)
class Recipient:
    """Đơn vị nhận việc, gắn với tài liệu mà họ phụ trách. Tên chỉ để hiển thị, không tách ra để tìm người."""

    unit: str
    doc_ids: tuple[str, ...] = ()  # rỗng khi không tìm được tài liệu nào ghi tên đơn vị này


@dataclass(frozen=True)
class Alert:
    alert_id: str
    source: Chunk
    target: Chunk
    as_of: date
    verdict: Verdict
    judge: str
    assignee: str
    due_on: date
    status: AlertStatus = AlertStatus.PENDING
    problems: tuple[str, ...] = field(default=())  # khác rỗng thì khóa duyệt
    # Mã và phiên bản của tài liệu được đọc thêm. Lý do có thể nhắc lại chúng, nên người xem phải đọc được cả.
    read_docs: tuple[tuple[str, str], ...] = ()
    # Người nhận lúc cảnh báo được tạo. `assignee` là cách viết để hiển thị. Rỗng với cảnh báo lưu từ trước.
    recipients: tuple[Recipient, ...] = ()

    @property
    def can_approve(self) -> bool:
        return not self.problems


@dataclass(frozen=True)
class Observation:
    """Một lần đối chiếu cho ra kết luận về một vụ việc. Chỉ thêm, không sửa."""

    source: Chunk
    target: Chunk
    as_of: date
    verdict: Verdict
    judge: str
    applies_from: date | None = None  # ngày vấn đề bắt đầu, khi đây mới là việc sắp tới
    problems: tuple[str, ...] = ()
    read_docs: tuple[tuple[str, str], ...] = ()  # tài liệu khác mà phần giải thích có thể nhắc lại
    dropped_by: tuple[str, str] | None = None  # bản chính sách đã bỏ điều khoản nguồn
    model: str | None = None
    prompt_hash: str | None = None
    alert_id: str | None = None
    run_key: str | None = None
    # None khi cảnh báo có từ trước lúc kho giữ lịch sử quan sát, nên không rõ đã được thấy khi nào.
    observed_at: datetime | None = None
