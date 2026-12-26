"""Số liệu theo dõi việc xử lý cho HR, tính theo vụ việc và chỉ trên các vụ việc người xem được biết.

Mẫu số bằng 0 thì giá trị là None, để giao diện và báo cáo ghi "chưa tính được" thay vì số 0.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from statistics import median

from knowledgeguard.access import Viewer
from knowledgeguard.cases import CaseState
from knowledgeguard.models import AlertStatus, Label
from knowledgeguard.store import Store
from knowledgeguard.tasks import EventKind, TaskEvent

_WRONG = frozenset({Label.STALE, Label.CONFLICT})


@dataclass(frozen=True)
class Days:
    """Số ngày trung vị trên `cases` vụ việc. None khi không có vụ việc nào tính được."""

    median: float | None
    cases: int


@dataclass(frozen=True)
class FollowUp:
    reopened: int  # số vụ việc từng được mở lại
    to_close: Days  # từ ngày mở tới ngày xử lý xong
    wrong: Days  # từ ngày hướng dẫn bắt đầu trái tới ngày xử lý xong
    still_wrong: Days  # như trên, tính tới hôm nay với việc còn mở


def follow_up(
    store: Store,
    viewer: Viewer,
    states: Iterable[CaseState],
    events_of: Callable[[str], list[TaskEvent]],
    today: date,
) -> FollowUp:
    reopened, to_close, wrong, still_wrong = 0, [], [], []
    for state in states:
        events = events_of(state.case_id)
        reopened += any(event.kind is EventKind.REOPENED for event in events)
        opened = min((e.day for e in events if e.kind is EventKind.OPENED and e.day), default=None)
        closed = max((e.day for e in events if e.kind is EventKind.CLOSED and e.day), default=None)
        is_closed = not state.is_live and state.current is not None
        started = _wrong_since(store, viewer, state)
        if is_closed and closed:
            # Việc có từ trước khi kho giữ lịch sử thì không rõ ngày mở, nên không tính vào mẫu số.
            if all(e.day for e in events if e.kind is EventKind.OPENED) and opened:
                to_close.append((closed - opened).days)
            if started:
                wrong.append(max((closed - started).days, 0))
        elif state.open_alerts and started:
            still_wrong.append(max((today - started).days, 0))
    return FollowUp(reopened, _days(to_close), _days(wrong), _days(still_wrong))


def _wrong_since(store: Store, viewer: Viewer, state: CaseState) -> date | None:
    """Ngày cả quy định nguồn lẫn đoạn đích cùng áp dụng. None khi chưa kết luận được là đoạn đích sai.

    Ngày hiệu lực không thuộc phần được chia sẻ giữa các phòng ban, nên thiếu quyền ở một bên thì không tính.
    """
    alert = state.current
    if alert is None or alert.status is AlertStatus.EXCEPTION or alert.verdict.label not in _WRONG:
        return None
    if not (viewer.reaches(alert.source.doc_id) and viewer.reaches(alert.target.doc_id)):
        return None
    versions = [
        store.get_version(chunk.doc_id, chunk.version)
        for seen in state.sightings
        if seen.label in _WRONG and (chunk := store.get_chunk(seen.target_id))
    ]
    starts = [doc.effective_from for doc in versions if doc]
    return max(state.case.facts.period_from, min(starts)) if starts else None


def _days(values: list[int]) -> Days:
    return Days(float(median(values)) if values else None, len(values))
