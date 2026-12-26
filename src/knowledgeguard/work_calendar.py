"""Lịch làm việc của doanh nghiệp: ngày nghỉ và ngày làm bù do HR khai báo, dùng để tính hạn xử lý.

Mặc định trống, khi đó chỉ thứ Bảy và Chủ nhật được bỏ qua. Không ghi sẵn ngày lễ nào, vì lịch nghỉ mỗi năm và
mỗi công ty một khác. Đổi lịch chỉ ảnh hưởng hạn được đặt sau đó, hạn đã giao thì giữ nguyên.
"""

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum

from knowledgeguard.store import Store


class DayKind(StrEnum):
    OFF = "off"
    WORK = "work"  # làm bù vào ngày cuối tuần


@dataclass(frozen=True)
class MarkedDay:
    day: date
    kind: DayKind
    note: str


@dataclass(frozen=True)
class CalendarChange:
    """Một lần khai báo hoặc bỏ khai báo nhiều ngày."""

    days: tuple[date, ...]
    kind: DayKind | None  # None là bỏ khai báo
    note: str
    changed_by: str
    changed_at: datetime  # UTC


@dataclass(frozen=True)
class WorkCalendar:
    marked: Mapping[date, DayKind] = field(default_factory=dict)

    def is_working(self, day: date) -> bool:
        kind = self.marked.get(day)
        return day.weekday() < 5 if kind is None else kind is DayKind.WORK

    def add_working_days(self, start: date, days: int) -> date:
        current = start
        while days > 0:
            current += timedelta(days=1)
            if self.is_working(current):
                days -= 1
        return current


def marked_days(store: Store) -> list[MarkedDay]:
    return [
        MarkedDay(date.fromisoformat(row["day"]), DayKind(row["kind"]), row["note"])
        for row in store.rows("SELECT * FROM work_calendar ORDER BY day")
    ]


def calendar_of(store: Store) -> WorkCalendar:
    return WorkCalendar({item.day: item.kind for item in marked_days(store)})


def mark(store: Store, days: Iterable[date], kind: DayKind | None, note: str, changed_by: str) -> None:
    """Khai báo nhiều ngày cùng lúc. `kind` là None thì các ngày đó trở lại như lịch thường."""
    chosen = sorted(set(days))
    with store.transaction() as db:
        for day in chosen:
            if kind is None:
                db.execute("DELETE FROM work_calendar WHERE day = ?", (day.isoformat(),))
            else:
                db.execute(
                    "INSERT OR REPLACE INTO work_calendar (day, kind, note) VALUES (?, ?, ?)",
                    (day.isoformat(), kind.value, note),
                )
        db.execute(
            "INSERT INTO work_calendar_changes (days, kind, note, changed_by, changed_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (
                json.dumps([day.isoformat() for day in chosen]),
                kind and kind.value,
                note,
                changed_by,
                datetime.now(UTC).isoformat(),
            ),
        )


def changes(store: Store, limit: int = 20) -> list[CalendarChange]:
    """Mới nhất trước."""
    return [
        CalendarChange(
            tuple(map(date.fromisoformat, json.loads(row["days"]))),
            DayKind(row["kind"]) if row["kind"] else None,
            row["note"],
            row["changed_by"],
            datetime.fromisoformat(row["changed_at"]),
        )
        for row in store.rows("SELECT * FROM work_calendar_changes ORDER BY id DESC LIMIT ?", limit)
    ]
