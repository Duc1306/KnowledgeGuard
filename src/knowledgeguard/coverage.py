"""Mức đọc đủ của từng phiên bản: phần nào của file gốc còn thiếu và đã có ai tự đọc phần đó chưa."""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from knowledgeguard.gaps import describe
from knowledgeguard.models import DocVersion, Gap, Reading, ReadingChange
from knowledgeguard.store import Store

NEXT_STEP = (
    "Người phụ trách tài liệu hoặc HR cần tự đọc phần này trong file gốc rồi xác nhận ở trang tài liệu, hoặc"
    " tải lên bản đã gõ lại thành chữ."
)


class ReadingStatus(StrEnum):
    FULL = "full"
    PARTIAL = "partial"
    UNKNOWN = "unknown"  # tài liệu có từ trước khi kho ghi mức đọc


@dataclass(frozen=True)
class Coverage:
    doc: DocVersion
    reading: Reading | None
    history: tuple[ReadingChange, ...]  # các lần xác nhận và rút lại, cũ nhất trước

    @property
    def status(self) -> ReadingStatus:
        if self.reading is None:
            return ReadingStatus.UNKNOWN
        return ReadingStatus.PARTIAL if self.reading.gaps else ReadingStatus.FULL

    @property
    def is_confirmed(self) -> bool:
        """Lần thay đổi gần nhất về đúng các phần đang thiếu là một lần xác nhận."""
        current = [change for change in self.history if change.is_current]
        return bool(current) and current[-1].confirmed

    @property
    def open_gaps(self) -> tuple[Gap, ...]:
        """Phần thiếu có thể đổi kết luận và chưa ai xác nhận đã tự đọc."""
        if self.reading is None or self.is_confirmed:
            return ()
        return tuple(gap for gap in self.reading.gaps if gap.matters)

    @property
    def needs_review(self) -> bool:
        return bool(self.open_gaps) or (self.reading is None and not self.is_confirmed)

    @property
    def reason(self) -> str:
        name = f"{self.doc.doc_id} {self.doc.version}"
        if self.reading is None:
            return (
                f"{name} có trong kho từ trước khi hệ thống ghi mức đọc, nên chưa rõ đã đọc đủ chưa."
                " Tải lại đúng file đó để hệ thống ghi."
            )
        return f"{name} có phần chưa đọc được. {' '.join(describe(self.open_gaps))}"


@dataclass(frozen=True)
class Unread:
    """Tài liệu còn phần chưa đọc được, nên không có cảnh báo không có nghĩa là không có vấn đề."""

    doc: DocVersion
    reason: str


def coverage_of(store: Store, doc: DocVersion) -> Coverage:
    return Coverage(
        doc,
        store.reading(doc.doc_id, doc.version),
        tuple(store.reading_history(doc.doc_id, doc.version)),
    )


def unread(store: Store, docs: Iterable[DocVersion]) -> tuple[Unread, ...]:
    """Các tài liệu được biết là đọc thiếu và chưa ai xác nhận."""
    found = (coverage_of(store, doc) for doc in dict.fromkeys(docs))
    return tuple(Unread(item.doc, item.reason) for item in found if item.open_gaps)


def unproven(store: Store, revised: DocVersion) -> tuple[Unread, ...]:
    """Như `unread` cho bản mới dùng để đóng cảnh báo. Chưa rõ đã đọc đủ chưa thì cũng chưa đủ căn cứ."""
    item = coverage_of(store, revised)
    return (Unread(revised, item.reason),) if item.needs_review else ()
