"""Ngày nghỉ và ngày làm bù do HR khai báo. Không khai báo gì thì hạn y như trước."""

from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path

import pytest
from test_tasks import DUE, START, Site, add_people, fill

from knowledgeguard.pipeline import add_working_days, due_after
from knowledgeguard.store import Store
from knowledgeguard.work_calendar import DayKind, calendar_of, mark


@pytest.fixture
def site(tmp_path: Path) -> Iterator[Site]:
    add_people(tmp_path / "kho.db")
    site = Site(tmp_path / "kho.db")
    yield site
    site.service.store.close()
    site.app.state.accounts.close()


def days(first: str, count: int = 1) -> list[str]:
    start = date.fromisoformat(first)
    return [(start + timedelta(days=offset)).isoformat() for offset in range(count)]


def test_empty_calendar_changes_no_deadline() -> None:
    store = Store(":memory:")
    for offset in range(400):
        day = START + timedelta(days=offset)
        assert due_after(store, day) == add_working_days(day, 5)
    assert calendar_of(store).marked == {}, "không ghi sẵn ngày lễ nào"


def test_days_off_push_the_deadline_and_make_up_days_pull_it_back() -> None:
    store = Store(":memory:")
    assert due_after(store, START) == DUE  # thứ Hai 04/01 tới thứ Hai 11/01
    mark(store, map(date.fromisoformat, days("2027-01-06", 2)), DayKind.OFF, "Nghỉ", "Lan")
    assert due_after(store, START) == date(2027, 1, 13)
    mark(store, [date(2027, 1, 9)], DayKind.WORK, "Làm bù", "Lan")
    assert due_after(store, START) == date(2027, 1, 12)
    mark(store, map(date.fromisoformat, days("2027-01-06", 4)), None, "", "Lan")
    assert due_after(store, START) == DUE


def test_calendar_moves_new_deadlines_but_not_the_ones_already_given(site: Site) -> None:
    fill(site)
    body = {"days": days("2027-01-05", 3), "kind": "off", "note": "Nghỉ theo thông báo"}
    shown = site["lan"].put("/api/calendar", json=body).json()

    assert [item["day"] for item in shown["days"]] == body["days"]
    assert shown["changes"][0]["changed_by"] == "Lan (lan)"
    assert site.case()["due_on"] == DUE.isoformat()

    # Ngoại lệ hết hạn được đặt hạn mới, nên hạn đó theo lịch vừa khai báo.
    site.decide("an", "exception", expires_on=START.isoformat())
    site.on(START + timedelta(days=1))
    assert site.case()["due_on"] == "2027-01-14"


def test_only_hr_declares_days_but_everyone_sees_them(site: Site) -> None:
    body = {"days": days("2027-02-01"), "kind": "off", "note": "Nghỉ"}
    for who in ("an", "ai", "xem"):
        assert site[who].put("/api/calendar", json=body).status_code == 403
        assert site[who].get("/api/calendar").json() == {"days": [], "can_change": False, "changes": []}
    assert site["lan"].put("/api/calendar", json=body).status_code == 200
    assert site["xem"].get("/api/calendar").json()["days"][0]["note"] == "Nghỉ"


@pytest.mark.parametrize(
    "body",
    [{"days": [], "kind": "off"}, {"days": ["32/01"], "kind": "off"}, {"days": ["2027-02-01"], "kind": "le"}],
)
def test_unreadable_days_are_refused(site: Site, body: dict) -> None:
    assert site["lan"].put("/api/calendar", json=body).status_code == 422
