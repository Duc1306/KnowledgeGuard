"""Tổng hợp cảnh báo cho màn hình Tổng quan và file báo cáo Word.

Đầu vào là các cảnh báo mà API đã che theo quyền của người xem, nên báo cáo không thể lộ thêm nội dung.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from io import BytesIO
from typing import Any
from zoneinfo import ZoneInfo

from docx import Document
from docx.document import Document as DocxDocument
from docx.shared import Pt

from knowledgeguard.coverage import NEXT_STEP, ReadingStatus
from knowledgeguard.follow_up import Days, FollowUp
from knowledgeguard.gaps import describe
from knowledgeguard.models import AlertStatus, Gap, Label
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
EXPIRING_DAYS = 30  # ngoại lệ còn giá trị ít hơn mức này được nhắc trước
_TIMEZONE = ZoneInfo("Asia/Ho_Chi_Minh")
_NOT_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")

SCOPE_NOTE = (
    "Số liệu trong báo cáo chỉ tính các đoạn đã được đối chiếu, không phải kết quả của cả kho. Đoạn không có"
    " trong báo cáo chưa chắc đã đúng, vì có thể chưa được quét."
)

AlertView = dict[str, Any]
DocumentView = dict[str, Any]
CaseView = dict[str, Any]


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
    upcoming: int = 0  # đoạn sẽ trái chính sách khi bản mới có hiệu lực, chưa phải việc quá hạn được
    follow_up: FollowUp | None = None

    def as_json(self) -> dict[str, Any]:
        return asdict(self)


def summarize(
    alerts: Sequence[AlertView],
    documents: int,
    today: date,
    upcoming: int = 0,
    follow_up: FollowUp | None = None,
) -> Overview:
    """`alerts` có một cảnh báo đại diện cho mỗi vụ việc, nên một vấn đề chỉ được đếm một lần."""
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
        upcoming=upcoming,
        follow_up=follow_up,
    )


def unfinished(alerts: Iterable[AlertView]) -> list[AlertView]:
    return sorted(
        (alert for alert in alerts if alert["status"] in OPEN_STATUSES),
        key=lambda alert: (alert["due_on"], alert["alert_id"]),
    )


def expiring(alerts: Iterable[AlertView], today: date) -> list[AlertView]:
    """Ngoại lệ sắp hết hạn, hết hạn sớm nhất trước. Hết hạn thì việc tự quay lại hàng chờ."""
    until = today + timedelta(days=EXPIRING_DAYS)
    found = [
        alert
        for alert in alerts
        if alert["status"] is AlertStatus.EXCEPTION
        and (last := alert["decisions"][-1]["expires_on"]) is not None
        and last <= until
    ]
    return sorted(found, key=lambda alert: (alert["decisions"][-1]["expires_on"], alert["alert_id"]))


def build_docx(
    alerts: Sequence[AlertView],
    overview: Overview,
    author: str,
    documents: Sequence[DocumentView] = (),
    upcoming: Sequence[CaseView] = (),
) -> bytes:
    """File Word để gửi cho quản lý, gồm bảng tổng hợp và từng cảnh báo còn lại kèm trích dẫn."""
    doc = Document()
    doc.core_properties.author = "KnowledgeGuard"
    doc.core_properties.title = "Báo cáo rà soát tài liệu"
    style = doc.styles["Normal"]
    style.font.name, style.font.size = "Times New Roman", Pt(12)

    doc.add_heading("Báo cáo rà soát tài liệu", 0)
    _line(doc, f"Ngày {_day(overview.today)}. Người lập: {author or 'không ghi tên'}.")
    _line(doc, summary_text(overview))
    _line(doc, SCOPE_NOTE)
    if overview.owners:
        doc.add_heading("Việc còn lại theo người phụ trách", 1)
        _owner_table(doc, overview)
    if overview.follow_up:
        doc.add_heading("Theo dõi xử lý", 1)
        for line in follow_up_lines(overview, overview.follow_up):
            _line(doc, line, "List Bullet")
    if soon := expiring(alerts, overview.today):
        doc.add_heading("Ngoại lệ sắp hết hạn", 1)
        for alert in soon:
            last = alert["decisions"][-1]
            _line(
                doc,
                f"{_place(alert['target'])}: còn giá trị đến hết ngày {_day(last['expires_on'])}."
                f" {last['decided_by']} đã đánh dấu.",
                "List Bullet",
            )
    work = unfinished(alerts)
    if work:
        doc.add_heading("Các cảnh báo chưa xử lý xong", 1)
    for number, alert in enumerate(work, start=1):
        _describe(doc, number, alert, overview.today)
    if upcoming:
        doc.add_heading("Thay đổi sắp có hiệu lực", 1)
        for case in upcoming:
            _line(
                doc,
                f"{_place(case['target'])}: cần sửa trước ngày {_day(case['applies_from'])} theo"
                f" {_place(case['source'])}. Người phụ trách: {case['assignee']}.",
                "List Bullet",
            )
    if closed := [alert for alert in alerts if alert["status"] not in OPEN_STATUSES]:
        doc.add_heading("Các cảnh báo đã khép lại", 1)
        for alert in closed:
            _line(
                doc,
                f"{_place(alert['target'])}: {STATUSES[alert['status']]}. {_last_decision(alert)}",
                "List Bullet",
            )
    _reading_gaps(doc, documents)
    doc.add_heading("Cách đọc báo cáo", 1)
    _line(doc, "Kết luận do máy đưa ra và cần người phụ trách xác nhận trước khi sửa tài liệu.")
    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def _reading_gaps(doc: DocxDocument, documents: Sequence[DocumentView]) -> None:
    """Phần của file gốc mà hệ thống chưa đọc, để người đọc báo cáo không tưởng rằng đã rà soát hết."""
    readable = [document for document in documents if document["reading"]]
    partial = [document for document in readable if document["reading"]["status"] is ReadingStatus.PARTIAL]
    unknown = [document for document in readable if document["reading"]["status"] is ReadingStatus.UNKNOWN]
    if not partial and not unknown and len(readable) == len(documents):
        return
    doc.add_heading("Phần tài liệu chưa đọc được", 1)
    for document in partial:
        reading = document["reading"]
        missing = " ".join(describe(Gap(**gap) for gap in reading["gaps"]))
        _line(doc, f"{document['doc_id']} {document['version']}. {missing}", "List Bullet")
        if reading["needs_review"]:
            _line(doc, NEXT_STEP)
        for item in reading["history"]:
            action = "xác nhận đã tự đọc phần thiếu" if item["confirmed"] else "rút lại xác nhận"
            late = "" if item["is_current"] else " Danh sách phần thiếu đã đổi sau lần này."
            who = _signed(item["changed_by"], action, item["changed_at"])
            _line(doc, f"{who} Ghi chú: {item['note']}{late}")
    if unknown:
        names = ", ".join(f"{document['doc_id']} {document['version']}" for document in unknown)
        _line(doc, f"Có từ trước khi hệ thống ghi mức đọc, nên chưa rõ đã đọc đủ chưa: {names}.")
    if hidden := [document["doc_id"] for document in documents if not document["reading"]]:
        _line(doc, f"Người lập báo cáo không được xem nên không rõ mức đọc: {', '.join(hidden)}.")


def summary_text(overview: Overview) -> str:
    if not overview.unfinished:
        return f"Kho có {overview.documents} tài liệu. Không còn cảnh báo nào chưa xử lý xong."
    late = f"{overview.overdue} cảnh báo đã quá hạn" if overview.overdue else "chưa có cảnh báo nào quá hạn"
    return (
        f"Kho có {overview.documents} tài liệu. Còn {overview.unfinished} cảnh báo chưa xử lý xong, {late}."
    )


def follow_up_lines(overview: Overview, numbers: FollowUp) -> list[str]:
    return [
        f"Việc còn tồn: {overview.unfinished}, trong đó {overview.overdue} quá hạn.",
        f"Việc từng được mở lại: {numbers.reopened}.",
        f"Từ lúc mở tới lúc xử lý xong, trung vị: {_days(numbers.to_close)}.",
        f"Hướng dẫn sai đã được dùng tới lúc xử lý xong, trung vị: {_days(numbers.wrong)}.",
        f"Hướng dẫn sai vẫn đang được dùng, trung vị tới hôm nay: {_days(numbers.still_wrong)}.",
    ]


def _days(value: Days) -> str:
    if value.median is None:
        return "chưa tính được, vì chưa có vụ việc nào đủ dữ liệu"
    return f"{value.median:g} ngày, tính trên {value.cases} vụ việc".replace(".", ",")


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
    if alert["unread"]:
        reasons = " ".join(item["reason"] for item in alert["unread"])
        _line(doc, f"Bằng chứng còn thiếu: {reasons} {NEXT_STEP}")
    if decision := _last_decision(alert):
        _line(doc, decision)


def _last_decision(alert: AlertView) -> str:
    if not alert["decisions"]:
        return ""
    last = alert["decisions"][-1]
    details = [("Ghi chú", last["note"]), ("Phạm vi", last["scope"]), ("Căn cứ", last["basis"])]
    if last["expires_on"]:
        details.append(("Hết hạn sau ngày", _day(last["expires_on"])))
    noted = "".join(f" {name}: {value}" for name, value in details if value)
    return _signed(last["decided_by"], DECISIONS[last["decision"]], last["decided_at"]) + noted


def _signed(who: str, action: str, at: datetime) -> str:
    at = at.astimezone(_TIMEZONE)
    return f"{who} {action} lúc {at:%H:%M} ngày {_day(at.date())}."


def _place(passage: dict[str, Any]) -> str:
    return f"{passage['doc_id']}, {passage['locator']}" if passage["locator"] else passage["doc_id"]


def _day(value: date) -> str:
    return f"{value:%d/%m/%Y}"


def _line(doc: DocxDocument, text: str, style: str | None = None) -> None:
    doc.add_paragraph(_clean(text), style)


def _clean(text: str) -> str:
    """Bỏ ký tự điều khiển mà file Word không chứa được."""
    return _NOT_XML.sub("", text)
