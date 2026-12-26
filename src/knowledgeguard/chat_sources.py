"""So nguồn chatbot đã dẫn với kho, để tách chỉ mục chưa đồng bộ, truy xuất thiếu và sinh sai.

Việc này chỉ dùng code và chỉ xét nguồn. Nội dung câu trả lời do người duyệt chốt.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Literal

from knowledgeguard.chat_target import SourceRef
from knowledgeguard.models import DocVersion
from knowledgeguard.store import Store

Check = Literal[
    "current",  # dẫn đúng nguồn cần có, đúng bản đang áp dụng
    "no_expected",  # câu hỏi không có nguồn cần có
    "outdated",  # dẫn bản cũ hoặc đoạn đã thay
    "missing",  # không dẫn nguồn cần có
    "unchecked",  # chưa hỏi, hoặc nguồn cần có không được gửi đi
    "failed",  # không lấy được câu trả lời
]


@dataclass(frozen=True)
class Finding:
    check: Check
    reason: str = ""
    outdated: tuple[str, ...] = ()  # mã các tài liệu mà chatbot còn dùng bản cũ


def check_sources(
    store: Store,
    expected: tuple[str, str] | None,
    on: date,
    cited: Iterable[SourceRef],
    retrieved: Iterable[SourceRef] | None = None,
) -> Finding:
    """`on` là ngày được hỏi. Bản đúng là bản áp dụng vào ngày đó, không phải bản mới nhất."""
    in_force = store.versions_in_force(on)
    cited = tuple(cited)
    wanted = in_force.get(expected[0]) if expected else None
    if expected and wanted is None:  # chưa công bố thì chatbot chưa có gì để đồng bộ
        return Finding("missing", f"Kho chưa có bản {expected[0]} nào áp dụng vào ngày {on:%d/%m/%Y}.")
    old = {ref.doc_id: why for ref in cited if (why := _outdated(store, ref, on, in_force))}
    if old:
        return Finding("outdated", " ".join(old.values()), tuple(old))
    if expected is None or wanted is None:
        return Finding("no_expected")
    doc_id, locator = expected

    def is_wanted(ref: SourceRef) -> bool:
        return (ref.doc_id, ref.version) == (doc_id, wanted.version) and ref.locator in (locator, None)

    found = [ref for ref in cited if is_wanted(ref)]
    if any(ref.locator for ref in found):
        return Finding("current")
    if found:
        return Finding(
            "current", f"Chatbot chỉ ghi tài liệu, không ghi đoạn, nên chưa rõ có đọc {locator} không."
        )
    need = f"Không dẫn {doc_id} {wanted.version}, {locator}."
    known = {doc.version for doc in store.versions(doc_id)}
    if unknown := {ref.version for ref in cited if ref.doc_id == doc_id} - known:
        need += (
            f" Chatbot ghi {doc_id} bản {', '.join(sorted(unknown))}, kho không có bản này."
            " So lại cách ghi phiên bản giữa hai bên."
        )
    elif retrieved is not None:
        was_read = any(map(is_wanted, retrieved))
        need += (
            " Chatbot đã đọc đoạn này nhưng không dẫn." if was_read else " Chatbot không tìm thấy đoạn này."
        )
    return Finding("missing", need)


def _outdated(store: Store, ref: SourceRef, on: date, in_force: Mapping[str, DocVersion]) -> str | None:
    """Câu nói rõ nguồn này cũ ở đâu. None khi nguồn còn đúng, hoặc kho không biết nó."""
    versions = store.versions(ref.doc_id)
    cited = next((doc for doc in versions if doc.version == ref.version), None)
    if cited is None or cited.effective_from > on:
        return None
    current = in_force.get(ref.doc_id)
    name = f"{ref.doc_id} {ref.version}"
    if current is None:
        return f"Chatbot còn dẫn {name}, tài liệu này không còn áp dụng vào ngày {on:%d/%m/%Y}."
    if current != cited:
        return f"Chatbot còn dẫn {name}, bản đang áp dụng là {current.version}."
    earlier = versions[: versions.index(cited)]
    if ref.locator and ref.locator not in _locators(store, cited):
        if any(ref.locator in _locators(store, doc) for doc in earlier):
            return f"Chatbot còn dẫn {ref.locator}, đoạn này không còn trong {name}."
    elif ref.quote and not _contains(store, cited, ref.quote):
        # Chỉ mục có thể đã ghi số phiên bản mới mà vẫn giữ chữ cũ.
        if source := next((doc for doc in reversed(earlier) if _contains(store, doc, ref.quote)), None):
            return f"Chatbot ghi là {name} nhưng còn dùng nguyên văn của bản {source.version}."
    return None


def _locators(store: Store, doc: DocVersion) -> set[str]:
    return {chunk.locator for chunk in store.chunks(doc.doc_id, doc.version)}


def _contains(store: Store, doc: DocVersion, quote: str) -> bool:
    return _squeeze(quote) in _squeeze(store.raw_text(doc.doc_id, doc.version))


def _squeeze(text: str) -> str:
    return " ".join(text.split())
