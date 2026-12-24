"""Kiểu dữ liệu chung. Các module chỉ trao đổi với nhau qua những kiểu này."""

from dataclasses import dataclass, field
from datetime import date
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


@dataclass(frozen=True)
class ParsedDoc:
    version: DocVersion
    chunks: tuple[Chunk, ...]
    raw_text: str
    # Phần của file gốc không đọc được. Chỉ để báo cho người tải lên, không lưu vào kho.
    warnings: tuple[str, ...] = field(default=(), compare=False)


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

    @property
    def can_approve(self) -> bool:
        return not self.problems
