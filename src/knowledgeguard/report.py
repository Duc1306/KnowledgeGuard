"""Tổng hợp cảnh báo cho màn hình Tổng quan và file báo cáo Word.

Đầu vào là các cảnh báo mà API đã che theo quyền của người xem, nên báo cáo không thể lộ thêm nội dung.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from io import BytesIO
from typing import Any
from zoneinfo import ZoneInfo

from docx import Document
from docx.document import Document as DocxDocument
from docx.shared import Pt

from knowledgeguard.models import AlertStatus, Label
from knowledgeguard.pipeline import OPEN_STATUSES

LABELS = {
    Label.CONFLICT: "Mâu thuẫn",
    Label.STALE: "Lỗi thời",
    Label.NEEDS_REVIEW: "Cần xác minh",
}
STATUSES = {
    AlertStatus.PENDING: "Chờ duyệt",
    AlertStatus.APPROVED: "Đã đồng ý sửa, chờ bản sửa",
    AlertStatus.EXCEPTION: "Đã đánh dấu ngoại lệ",
    AlertStatus.VERIFYING: "Đang chờ xác minh",
    AlertStatus.RESOLVED: "Đã xử lý",
}
DECISIONS = {"approve": "đồng ý sửa", "exception": "đánh dấu ngoại lệ", "verify": "yêu cầu xác minh"}
_TIMEZONE = ZoneInfo("Asia/Ho_Chi_Minh")
_NOT_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")

AlertView = dict[str, Any]


@dataclass
class OwnerLoad:
    """Việc còn lại của một người phụ trách."""

    assignee: str
    next_due: date
    labels: dict[Label, int] = field(default_factory=lambda: dict.fromkeys(LABELS, 0))
    overdue: int = 0


@dataclass(frozen=True)
class Overview:
    today: date
    documents: int
    unfinished: int
    overdue: int
    labels: dict[Label, int]
    statuses: dict[AlertStatus, int]
    owners: tuple[OwnerLoad, ...]

    def as_json(self) -> dict[str, Any]:
        return asdict(self)


def summarize(alerts: Sequence[AlertView], documents: int, today: date) -> Overview:
    owners: dict[str, OwnerLoad] = {}
    work = unfinished(alerts)
    for alert in work:
        name, due = alert["assignee"], alert["due_on"]
        owner = owners.setdefault(name, OwnerLoad(name, due))
        owner.next_due = min(owner.next_due, due)
        owner.labels[alert["label"]] += 1
        owner.overdue += alert["due_on"] < today
    return Overview(
        today=today,
        documents=documents,
        unfinished=len(work),
        overdue=sum(owner.overdue for owner in owners.values()),
        labels={label: sum(owner.labels[label] for owner in owners.values()) for label in LABELS},
        statuses={status: sum(alert["status"] == status for alert in alerts) for status in AlertStatus},
        owners=tuple(sorted(owners.values(), key=lambda o: (-o.overdue, o.next_due, o.assignee))),
    )


def unfinished(alerts: Iterable[AlertView]) -> list[AlertView]:
    return sorted(
        (alert for alert in alerts if alert["status"] in OPEN_STATUSES),
        key=lambda alert: (alert["due_on"], alert["alert_id"]),
    )


def build_docx(alerts: Sequence[AlertView], overview: Overview, author: str) -> bytes:
    """File Word để gửi cho quản lý, gồm bảng tổng hợp và từng cảnh báo còn lại kèm trích dẫn."""
    doc = Document()
    doc.core_properties.author = "KnowledgeGuard"
    doc.core_properties.title = "Báo cáo rà soát tài liệu"
    style = doc.styles["Normal"]
    style.font.name, style.font.size = "Times New Roman", Pt(12)

    doc.add_heading("Báo cáo rà soát tài liệu", 0)
    _line(doc, f"Ngày {_day(overview.today)}. Người lập: {author or 'không ghi tên'}.")
    _line(doc, summary_text(overview))
    if overview.owners:
        doc.add_heading("Việc còn lại theo người phụ trách", 1)
        _owner_table(doc, overview)
    work = unfinished(alerts)
    if work:
        doc.add_heading("Các cảnh báo chưa xử lý xong", 1)
    for number, alert in enumerate(work, start=1):
        _describe(doc, number, alert, overview.today)
    if closed := [alert for alert in alerts if alert["status"] not in OPEN_STATUSES]:
        doc.add_heading("Các cảnh báo đã khép lại", 1)
        for alert in closed:
            _line(
                doc,
                f"{_place(alert['target'])}: {STATUSES[alert['status']]}. {_last_decision(alert)}",
                "List Bullet",
            )
    doc.add_heading("Cách đọc báo cáo", 1)
    _line(
        doc,
        "Báo cáo chỉ gồm các đoạn đã được đối chiếu. Đoạn không có trong báo cáo chưa chắc đã đúng, vì có thể"
        " chưa được quét. Kết luận do máy đưa ra và cần người phụ trách xác nhận trước khi sửa tài liệu.",
    )
    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def summary_text(overview: Overview) -> str:
    if not overview.unfinished:
        return f"Kho có {overview.documents} tài liệu. Không còn cảnh báo nào chưa xử lý xong."
    late = f"{overview.overdue} cảnh báo đã quá hạn" if overview.overdue else "chưa có cảnh báo nào quá hạn"
    return (
        f"Kho có {overview.documents} tài liệu. Còn {overview.unfinished} cảnh báo chưa xử lý xong, {late}."
    )


def _owner_table(doc: DocxDocument, overview: Overview) -> None:
    table = doc.add_table(rows=1, cols=len(LABELS) + 3, style="Table Grid")
    heads = ("Người phụ trách", *LABELS.values(), "Quá hạn", "Hạn gần nhất")
    for cell, text in zip(table.rows[0].cells, heads, strict=True):
        cell.paragraphs[0].add_run(text).bold = True
    for owner in overview.owners:
        values = (owner.assignee, *owner.labels.values(), owner.overdue, _day(owner.next_due))
        for cell, value in zip(table.add_row().cells, values, strict=True):
            cell.text = _clean(str(value))


def _describe(doc: DocxDocument, number: int, alert: AlertView, today: date) -> None:
    late = ", đã quá hạn" if alert["due_on"] < today else ""
    doc.add_heading(_clean(f"{number}. {_place(alert['target'])}: {LABELS[alert['label']]}"), 2)
    _line(
        doc,
        f"{STATUSES[alert['status']]}. Giao cho {alert['assignee']}, hạn {_day(alert['due_on'])}{late}."
        f" Đối chiếu vào ngày {_day(alert['as_of'])}.",
    )
    if alert["hidden"]:
        _line(doc, "Nội dung bị ẩn vì người lập báo cáo không được xem đủ các tài liệu liên quan.")
        return
    for title, passage in (("Nguồn đối chiếu", alert["source"]), ("Đoạn cần xem lại", alert["target"])):
        _line(doc, f"{title}: {_place(passage)}, bản {passage['version']}.")
        _line(doc, f"“{passage['quote']}”", "Quote")
    _line(doc, f"Căn cứ: {alert['reason']}")
    if alert["question"]:
        _line(doc, f"Câu hỏi cho {alert['ask'] or alert['assignee']}: {alert['question']}")
    if alert["proposed_text"]:
        _line(doc, "Nội dung đề xuất:")
        _line(doc, f"“{alert['proposed_text']}”", "Quote")
    if alert["problems"]:
        _line(doc, f"Chưa duyệt được: {' '.join(alert['problems'])}")
    if decision := _last_decision(alert):
        _line(doc, decision)


def _last_decision(alert: AlertView) -> str:
    if not alert["decisions"]:
        return ""
    last = alert["decisions"][-1]
    at: datetime = last["decided_at"].astimezone(_TIMEZONE)
    note = f" Ghi chú: {last['note']}" if last["note"] else ""
    return f"{last['decided_by']} {DECISIONS[last['decision']]} lúc {at:%H:%M} ngày {_day(at.date())}.{note}"


def _place(passage: dict[str, Any]) -> str:
    return f"{passage['doc_id']}, {passage['locator']}" if passage["locator"] else passage["doc_id"]


def _day(value: date) -> str:
    return f"{value:%d/%m/%Y}"


def _line(doc: DocxDocument, text: str, style: str | None = None) -> None:
    doc.add_paragraph(_clean(text), style)


def _clean(text: str) -> str:
    """Bỏ ký tự điều khiển mà file Word không chứa được."""
    return _NOT_XML.sub("", text)
