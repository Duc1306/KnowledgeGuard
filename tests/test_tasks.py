"""Mỗi việc có đúng người nhận, chuyển được, không biến mất khi người giữ nó không còn làm được."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_access import PASSWORD, markdown, upload
from test_cases import HOME, REMOTE
from test_cases import markdown as case_document

from knowledgeguard.accounts import Accounts
from knowledgeguard.api import create_app
from knowledgeguard.ingest import Role
from knowledgeguard.settings import Settings
from knowledgeguard.store import Store

START = date(2027, 1, 4)
DUE = date(2027, 1, 11)
SCAN = {"doc_id": "P-02", "as_of": START.isoformat()}
JOINED = "Phòng An và Bình"  # tên đơn vị có chữ "và"
PEOPLE = {
    "lan": (Role.HR, ""),
    "an": (Role.DOC_OWNER, JOINED),
    "binh": (Role.DOC_OWNER, JOINED),
    "tu": (Role.DOC_OWNER, "Phòng Chính sách"),
    "ai": (Role.AI_TEAM, ""),
    "xem": (Role.STAFF, JOINED),
}


class Site:
    """Máy chủ có đăng nhập, đổi được ngày. P-02 vừa thay P-01, và FAQ còn ghi mức cũ."""

    def __init__(self, db: Path, **changes: object) -> None:
        self.db = db
        self.settings = Settings(db=str(db), auth="password", today=START, **changes)
        self.app = create_app(self.settings, clock=self.clock)
        self.service = self.app.state.service
        self.people: dict[str, TestClient] = {}

    def clock(self) -> datetime:
        """Trưa của ngày mà máy chủ đang coi là hôm nay."""
        return datetime.combine(self.settings.today, datetime.min.time(), UTC) + timedelta(hours=5)

    def on(self, day: date) -> None:
        self.settings = self.service.settings = Settings(**{**vars(self.settings), "today": day})

    def __getitem__(self, name: str) -> TestClient:
        if name not in self.people:
            browser = self.people[name] = TestClient(self.app)
            body = {"username": name, "password": PASSWORD}
            assert browser.post("/api/session", json=body).status_code == 200
        return self.people[name]

    def account(self, name: str, **change: object) -> None:
        assert self["lan"].patch(f"/api/accounts/{name}", json=change).status_code == 200
        self.people.pop(name, None)

    def case(self, who: str = "lan", doc_id: str = "FAQ") -> dict:
        return next(c for c in self[who].get("/api/cases").json() if c["target"]["doc_id"] == doc_id)

    def mine(self, who: str) -> list[str]:
        return [c["target"]["doc_id"] for c in self[who].get("/api/cases?mine=true").json()]

    def transfer(self, who: str, to: str, reason: str = "Bạn viết câu này", **changes: object):  # noqa: ANN201
        case = self.case()
        body = {"to": to, "reason": reason, "revision": case["task"]["revision"], **changes}
        return self[who].post(f"/api/cases/{case['case_id']}/transfers", json=body)

    def notices(self, who: str) -> list[tuple[str, bool]]:
        """Loại thông báo và việc đó còn là của người này không, cũ nhất trước."""
        items = self[who].get("/api/notifications").json()["items"]
        return [(item["kind"], item["current"]) for item in reversed(items)]

    def decide(self, who: str, decision: str, **terms: object) -> None:
        alert = self.case(who)["alert"]
        body = {"decision": decision, "evidence": alert["evidence"], **terms}
        assert self[who].post(f"/api/alerts/{alert['alert_id']}/decisions", json=body).status_code == 200

    def rows(self, sql: str) -> list[tuple]:
        with closing(sqlite3.connect(self.db)) as db:
            return db.execute(sql).fetchall()


def add_people(db: Path) -> None:
    accounts = Accounts(db)
    for name, (role, unit) in PEOPLE.items():
        accounts.add(name, name.capitalize(), role, PASSWORD, unit=unit)
    accounts.close()


def fill(site: Site) -> None:
    hr = site["lan"]
    for text in (
        markdown("P-01", 2, owner="Phòng Chính sách"),
        markdown("FAQ", 2, owner=JOINED),
    ):
        assert upload(hr, text).status_code == 200
    new = markdown("P-02", 1, owner="Phòng Chính sách", supersedes="P-01", effective_from="2027-01-01")
    assert upload(hr, new, authoritative="true").status_code == 200
    assert hr.post("/api/scans", json=SCAN).status_code == 200


@pytest.fixture
def site(tmp_path: Path) -> Iterator[Site]:
    add_people(tmp_path / "kho.db")
    site = Site(tmp_path / "kho.db")
    fill(site)
    yield site  # không mở luồng nền, nên chỉ có việc mà test gọi
    site.service.store.close()
    site.app.state.accounts.close()


# Người nhận


def test_task_goes_to_the_accounts_of_the_unit_even_when_its_name_has_the_word_and(site: Site) -> None:
    case = site.case()

    assert case["assignee"] == JOINED
    assert case["task"]["people"] == [f"An ({JOINED})", f"Binh ({JOINED})"], "người chỉ xem không nhận việc"
    assert "FAQ" in case["task"]["reason"] and case["task"]["attention"] is None
    assert {who: site.mine(who) for who in PEOPLE} == {
        "lan": [],
        "an": ["FAQ"],
        "binh": ["FAQ"],
        "tu": [],
        "ai": [],
        "xem": [],
    }
    assert {who: site.notices(who) for who in ("an", "binh", "tu", "lan", "xem")} == {
        "an": [("opened", True)],
        "binh": [("opened", True)],
        "tu": [],
        "lan": [],
        "xem": [],
    }


def test_two_equal_sources_go_to_both_units(site: Site) -> None:
    for doc_id, owner, days in (("X-1", JOINED, 4), ("X-2", "Phòng Chính sách", 5)):
        text = markdown(doc_id, days, owner=owner).replace("làm việc từ xa", "gửi xe")
        upload(site["lan"], text)
    site["lan"].post("/api/audits", json={"as_of": START.isoformat()})

    case = site.case(doc_id="X-2")

    assert case["assignee"] == f"{JOINED} và Phòng Chính sách"
    assert case["task"]["people"] == [f"An ({JOINED})", f"Binh ({JOINED})", "Tu (Phòng Chính sách)"]
    assert "X-2" in site.mine("an") and "X-2" in site.mine("tu")


def test_alert_saved_before_recipients_existed_finds_the_same_people(site: Site) -> None:
    before = site.case()["task"]
    with closing(sqlite3.connect(site.db)) as db, db:
        db.execute("UPDATE alerts SET payload = json_remove(payload, '$.recipients')")

    assert site.case()["task"] == before


def test_name_that_no_document_states_reaches_nobody_but_hr(site: Site) -> None:
    """Chuỗi do mô hình hoặc nội dung tài liệu sinh ra không bao giờ được dùng để tìm tài khoản."""
    with closing(sqlite3.connect(site.db)) as db, db:
        db.execute(
            "UPDATE alerts SET payload = json_set(payload, '$.recipients',"
            """ json('[{"unit": "Phòng Chính sách", "doc_ids": []}]'))"""
        )

    assert site.case()["task"]["people"] == []
    assert (site.mine("tu"), site.mine("lan")) == ([], ["FAQ"])


def test_task_follows_the_document_to_its_new_owner(site: Site) -> None:
    later = markdown("FAQ", 2, version="v2", owner="Phòng Chính sách", effective_from="2027-02-01")
    assert upload(site["lan"], later).status_code == 200

    assert site.case()["assignee"] == "Phòng Chính sách"
    assert (site.mine("tu"), site.mine("an")) == (["FAQ"], [])


# Chuyển việc


def test_transfer_keeps_the_deadline_and_the_story(site: Site) -> None:
    moved = site.transfer("an", "binh", "Binh viết câu này").json()

    assert (moved["assignee"], moved["due_on"]) == (f"Binh ({JOINED})", DUE.isoformat())
    [event] = moved["task"]["history"]
    assert (event["kind"], event["actor"], event["recipient_name"], event["reason"], event["day"]) == (
        "transferred",
        "An (an)",
        f"Binh ({JOINED})",
        "Binh viết câu này",
        START.isoformat(),
    )
    assert (site.mine("an"), site.mine("binh")) == ([], ["FAQ"])
    assert site.notices("an") == [("opened", False)], "người cũ không còn bị nhắc"
    assert site.notices("binh") == [("opened", True), ("transferred", True)]

    back = site.transfer("binh", "lan", "Cần HR quyết").json()
    assert back["assignee"] == "Lan" and len(back["task"]["history"]) == 2


def test_only_people_who_can_finish_the_task_are_offered(site: Site) -> None:
    case_id = site.case()["case_id"]

    offered = site["an"].get(f"/api/cases/{case_id}/assignees").json()

    # Người phụ trách P-02 cũng quyết định được, vì hai tài liệu cùng phòng ban.
    assert [person["username"] for person in offered] == ["an", "binh", "lan", "tu"]
    for who in ("ai", "xem"):
        assert site[who].get(f"/api/cases/{case_id}/assignees").status_code == 403


@pytest.mark.parametrize(
    ("to", "reason"),
    [("xem", "không có quyền quyết định"), ("ai", "không có quyền quyết định"), ("ma", "Không có tài khoản")],
)
def test_transfer_to_someone_who_can_not_decide_is_refused(site: Site, to: str, reason: str) -> None:
    refused = site.transfer("an", to)

    assert (refused.status_code, refused.json()["error"]["code"]) == (400, "invalid_recipient")
    assert reason in refused.json()["error"]["message"]
    assert site.case()["task"]["history"] == [] and site.notices(to if to != "ma" else "ai") == []


def test_transfer_to_someone_who_can_not_read_both_documents_is_refused(site: Site) -> None:
    url = "/api/documents/P-01/versions/v1/access"
    assert site["lan"].put(url, json={"visible_to": ["hr"]}).status_code == 200

    refused = site.transfer("lan", "an")

    assert refused.status_code == 400 and "chưa được xem P-01" in refused.json()["error"]["message"]


def test_transfer_to_a_locked_account_or_by_the_wrong_person_is_refused(site: Site) -> None:
    site.account("binh", active=False)
    assert "đang bị khóa" in site.transfer("an", "binh").json()["error"]["message"]
    for who in ("ai", "xem"):
        assert site.transfer(who, "an").status_code == 403
    site.account("tu", unit="Phòng khác")
    assert site.transfer("tu", "an").status_code == 403


def test_two_people_do_not_transfer_over_each_other(site: Site) -> None:
    assert site.transfer("an", "binh").status_code == 200

    late = site.transfer("lan", "tu", revision=0)

    assert (late.status_code, late.json()["error"]["code"]) == (409, "task_changed")
    assert site.case()["assignee"] == f"Binh ({JOINED})"
    assert "đang giữ" in site.transfer("lan", "binh").json()["error"]["message"]


def test_settled_task_can_not_be_transferred(site: Site) -> None:
    site.decide("an", "exception")
    assert site.transfer("an", "binh").json()["error"]["code"] == "blocked"


def test_reason_of_a_transfer_is_hidden_with_the_evidence(site: Site) -> None:
    site.transfer("an", "binh", "Mức cũ là 2 ngày")
    site["lan"].put("/api/documents/P-01/versions/v1/access", json={"visible_to": ["hr", "doc_owner"]})

    seen = site["xem"].get("/api/cases")

    assert seen.json()[0]["hidden"] is True
    assert "Mức cũ" not in seen.text and "Binh" not in seen.text


# Không còn ai nhận


@pytest.mark.parametrize("change", [{"active": False}, {"unit": "Phòng khác"}, {"role": "staff"}])
def test_task_of_someone_who_can_not_act_returns_to_hr_once(site: Site, change: dict) -> None:
    site.transfer("an", "binh")
    site.account("binh", **change)

    for _ in range(3):
        site.app.state.notifier.step()
        case = site.case()

    assert case["task"]["people"] == [] and case["task"]["attention"]
    assert case["status"] == "pending"
    assert (site.mine("lan"), site.mine("an")) == (["FAQ"], [])
    assert site.notices("lan") == [("unattended", True)]

    site.transfer("lan", "an")
    assert (site.mine("lan"), site.mine("an")) == ([], ["FAQ"])


def check_twice(site: Site) -> None:
    """Hai lần xét liền nhau, để lộ việc báo trùng trong cùng một đợt."""
    for _ in range(2):
        site.app.state.notifier.recheck()
        site.app.state.notifier.step()


def read_all(site: Site, who: str) -> int:
    """Đánh dấu đã đọc mọi thông báo. Trả về số chưa đọc trước đó."""
    box = site[who].get("/api/notifications").json()
    ids = [item["id"] for item in box["items"]]
    site[who].post("/api/notifications/read", json={"ids": ids}).raise_for_status()
    return box["unread"]


def lost(site: Site) -> int:
    return site.rows("SELECT COUNT(*) FROM task_events WHERE kind = 'unattended'")[0][0]


@pytest.mark.parametrize(
    ("away", "back"),
    [
        ({"active": False}, {"active": True}),
        ({"role": "staff"}, {"role": "doc_owner"}),
        ({"unit": "Kho vận"}, {"unit": JOINED}),
    ],
    ids=["khóa", "mất quyền quyết định", "đổi đơn vị"],
)
def test_each_time_a_task_loses_its_holder_hr_is_told_once(site: Site, away: dict, back: dict) -> None:
    assert site.transfer("an", "binh").status_code == 200

    for time in (1, 2, 3):
        site.account("binh", **away)
        check_twice(site)
        assert (site.mine("lan"), read_all(site, "lan"), lost(site)) == (["FAQ"], 1, time)
        site.account("binh", **back)
        check_twice(site)
        assert (site.mine("lan"), read_all(site, "lan"), lost(site)) == ([], 0, time)

    assert site.case()["due_on"] == DUE.isoformat()


def test_restart_during_one_absence_tells_nobody_again(site: Site) -> None:
    site.transfer("an", "binh")
    for active in (False, True, False):
        site.account("binh", active=active)
        check_twice(site)
    read_all(site, "lan")
    site.service.store.close()
    site.app.state.accounts.close()

    again = Site(site.db)
    check_twice(again)

    assert (read_all(again, "lan"), lost(again)) == (0, 2)
    again.service.store.close()
    again.app.state.accounts.close()


def test_other_reason_for_the_same_absence_is_not_a_new_one(site: Site) -> None:
    site.transfer("an", "binh")
    site.account("binh", role="staff")
    check_twice(site)
    site.account("binh", active=False)
    check_twice(site)

    assert lost(site) == 1


def test_cases_split_again_are_each_told_about_the_next_absence(tmp_path: Path) -> None:
    """Hai việc cùng mất người, được gộp, có người trở lại rồi được tách ra."""
    add_people(tmp_path / "kho.db")
    site = Site(tmp_path / "kho.db")
    hr = site["lan"]
    everyone = "hr, doc_owner, ai_team, staff"

    def put(doc_id: str, clauses: dict[str, str], *args: str, owner: str = JOINED, **fields: str) -> None:
        text = case_document(doc_id, clauses, *args, owner=owner, visible_to=everyone, **fields)
        assert upload(hr, text, authoritative=str(doc_id == "P-02").lower()).status_code == 200

    def everyone_is(active: bool) -> None:
        for name in ("an", "binh"):
            site.account(name, active=active)
        check_twice(site)

    def link(same: bool) -> None:
        body = {"other_id": suggested["other_id"], "same": same}
        assert hr.post(f"/api/cases/{suggested['case_id']}/links", json=body).status_code == 200
        check_twice(site)

    put("P-01", {"Mục 1": REMOTE.format(2)}, owner="Phòng Chính sách")
    put("P-02", {"Mục 1": REMOTE.format(1)}, "v1", "2027-01-01", owner="Phòng Chính sách", supersedes="P-01")
    put("FAQ", {"Câu 1": REMOTE.format(2)})
    hr.post("/api/scans", json=SCAN).raise_for_status()
    put("FAQ", {"Câu 1": REMOTE.format(1), "Câu 9": HOME.format(4)}, "v2", "2027-01-02")
    hr.post("/api/rescans", json={"doc_id": "FAQ", "as_of": "2027-01-20"}).raise_for_status()
    [suggested] = next(case["links"] for case in hr.get("/api/cases").json() if case["links"])
    everyone_is(False)
    first = lost(site)
    link(True)
    everyone_is(True)
    link(False)
    waiting = len(hr.get("/api/cases?status=pending").json())

    everyone_is(False)

    assert waiting == 2 and lost(site) - first == waiting
    site.service.store.close()
    site.app.state.accounts.close()


def test_absence_is_not_recorded_without_its_notice(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    site.transfer("an", "binh")
    site.account("binh", active=False)
    with monkeypatch.context() as broken:
        broken.setattr(site.service.outbox, "add", lambda *_: 1 / 0)
        site.app.state.notifier.recheck()
        with pytest.raises(ZeroDivisionError):
            site.app.state.notifier.step()
    assert lost(site) == 0

    check_twice(site)
    assert (read_all(site, "lan"), lost(site)) == (1, 1)


def test_transfer_ends_an_absence_and_the_next_one_is_new(site: Site) -> None:
    site.transfer("an", "binh")
    site.account("binh", active=False)
    check_twice(site)
    assert read_all(site, "lan") == 1

    assert site.transfer("lan", "an").status_code == 200
    check_twice(site)
    assert (site.mine("lan"), read_all(site, "lan")) == ([], 0)
    site.account("an", active=False)
    check_twice(site)

    assert (read_all(site, "lan"), lost(site)) == (1, 2)


def test_store_from_before_returns_were_recorded_is_not_flooded(site: Site) -> None:
    """Kho cũ chỉ ghi lần mất người đầu tiên. Mở lại không báo dồn, và đợt sau vẫn được báo."""
    site.transfer("an", "binh")
    for active in (False, True):
        site.account("binh", active=active)
        check_twice(site)
    read_all(site, "lan")
    with closing(sqlite3.connect(site.db)) as db, db:
        db.execute("DELETE FROM task_events WHERE kind = 'attended'")

    check_twice(site)
    assert (read_all(site, "lan"), lost(site)) == (0, 1)
    site.account("binh", active=False)
    check_twice(site)

    assert (read_all(site, "lan"), lost(site)) == (1, 2)


def test_unit_without_any_account_left_returns_to_hr(site: Site) -> None:
    site.account("an", active=False)
    assert site.mine("lan") == []
    site.account("binh", unit="Phòng khác")

    assert site.mine("lan") == ["FAQ"]
    assert JOINED in site.case()["task"]["attention"]
    site.app.state.notifier.step()
    assert site.notices("lan") == [("unattended", True)]


# Quá hạn


def test_overdue_task_is_escalated_once_however_often_it_is_opened(site: Site) -> None:
    site.transfer("an", "binh")
    site.on(DUE + timedelta(days=1))

    for who in ("lan", "tu", "an", "lan"):
        case = site.case(who)
        site[who].get("/api/overview")

    assert (case["overdue"], case["assignee"]) == (True, "Phòng Chính sách")
    assert [event["kind"] for event in case["task"]["history"]] == ["transferred", "escalated"]
    assert site.notices("tu") == [("escalated", True)]
    assert (site.mine("tu"), site.mine("binh")) == (["FAQ"], [])

    # Người phụ trách chính sách giao tiếp được, và việc không tự quay lại chỗ họ.
    site.transfer("tu", "an", "Sửa giúp tôi")
    site.on(DUE + timedelta(days=5))
    assert (site.mine("an"), site.notices("tu")) == (["FAQ"], [("escalated", False)])


# Ngoại lệ hết hạn


def test_exception_reopens_on_its_day_without_a_scan_and_only_once(site: Site) -> None:
    last = date(2027, 1, 20)
    site.decide("an", "exception", expires_on=last.isoformat())
    overview = site["lan"].get("/api/overview").json()
    assert [(e["target"]["doc_id"], e["expires_on"]) for e in overview["expiring"]] == [("FAQ", "2027-01-20")]
    notifier = site.app.state.notifier
    notifier.step()
    assert site.rows("SELECT status FROM alerts") == [("exception",)]

    site.on(last + timedelta(days=1))
    for _ in range(3):
        notifier.step()

    assert site.rows("SELECT status FROM alerts") == [("pending",)]
    assert [kind for (kind,) in site.rows("SELECT kind FROM task_events ORDER BY id")] == [
        "opened",
        "excused",
        "reopened",
    ]
    assert site.notices("an") == [("opened", True), ("reopened", True)]
    assert site["lan"].get("/api/overview").json()["expiring"] == []


def test_exception_far_from_its_last_day_is_not_listed(site: Site) -> None:
    site.decide("an", "exception", expires_on="2027-06-30")
    assert site["lan"].get("/api/overview").json()["expiring"] == []
    site.on(date(2027, 6, 1))
    assert len(site["lan"].get("/api/overview").json()["expiring"]) == 1


# Cùng một giao dịch


def test_notice_and_change_are_saved_together_or_not_at_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_people(tmp_path / "kho.db")
    site = Site(tmp_path / "kho.db")

    def broken(*_: object) -> None:
        raise sqlite3.OperationalError("đĩa đầy")

    monkeypatch.setattr(site.service.outbox, "add", broken)
    with pytest.raises(sqlite3.OperationalError):
        fill(site)

    for table in ("alerts", "cases", "task_events", "outbox"):
        assert site.rows(f"SELECT * FROM {table}") == [], table


def test_scanning_again_tells_nobody_again(site: Site) -> None:
    for day in ("2027-01-05", "2027-01-06"):
        site["lan"].post("/api/scans", json={**SCAN, "as_of": day})

    assert site.notices("an") == [("opened", True)]


def test_reading_a_notice_affects_only_its_owner(site: Site) -> None:
    [notice] = site["an"].get("/api/notifications").json()["items"]
    assert site["binh"].post("/api/notifications/read", json={"ids": [notice["id"]]}).json()["unread"] == 1
    assert site["an"].get("/api/notifications").json()["unread"] == 1

    assert site["an"].post("/api/notifications/read", json={"ids": [notice["id"]]}).json()["unread"] == 0


# Số liệu


def test_numbers_say_what_can_not_be_counted_yet(site: Site) -> None:
    numbers = site["lan"].get("/api/overview").json()["follow_up"]
    empty = {"median": None, "cases": 0}
    assert (numbers["reopened"], numbers["to_close"], numbers["wrong"]) == (0, empty, empty)
    # P-02 áp dụng từ 01/01/2027 và hôm nay là 04/01/2027.
    assert numbers["still_wrong"] == {"median": 3.0, "cases": 1}


def test_numbers_follow_a_case_from_the_first_wrong_day_to_its_end(site: Site) -> None:
    site.decide("an", "exception", expires_on="2027-01-05")
    site.on(date(2027, 1, 8))
    site.case()
    site.on(date(2027, 1, 14))
    fixed = markdown("FAQ", 1, version="v2", owner=JOINED, effective_from="2027-01-14")
    upload(site["an"], fixed)
    closed = site["an"].post("/api/rescans", json={"doc_id": "FAQ", "as_of": "2027-01-14"}).json()
    assert len(closed["resolved"]) == 1

    site.on(date(2027, 3, 1))
    numbers = site["lan"].get("/api/overview").json()["follow_up"]

    assert numbers == {
        "reopened": 1,
        "to_close": {"median": 10.0, "cases": 1},
        "wrong": {"median": 13.0, "cases": 1},
        "still_wrong": {"median": None, "cases": 0},
    }
    assert site.notices("an") == [("opened", False), ("reopened", False)]


# Kho cũ và bản demo


def test_older_store_opens_without_telling_everyone_about_old_tasks(site: Site) -> None:
    with closing(sqlite3.connect(site.db)) as db, db:
        for name in ("alert_is_added", "alert_is_moved"):
            db.execute(f"DROP TRIGGER {name}")
        for table in ("outbox", "task_events", "alert_changes", "work_calendar", "work_calendar_changes"):
            db.execute(f"DROP TABLE {table}")
        db.execute("ALTER TABLE accounts DROP COLUMN email")
        db.execute("UPDATE alerts SET payload = json_remove(payload, '$.recipients')")

    old = Site(site.db)
    assert old["lan"].get("/api/accounts").json()[0]["email"] == ""
    assert (old.mine("an"), old.notices("an")) == (["FAQ"], [])
    old.decide("an", "verify")
    old.decide("an", "exception")
    assert old.notices("an") == []
    old.decide("an", "verify")  # đổi ý: việc quay lại hàng chờ, và từ đây có lịch sử
    assert old.notices("an") == [("reopened", True)]

    upload(old["an"], markdown("FAQ", 1, version="v2", owner=JOINED, effective_from="2027-01-04"))
    old["an"].post("/api/rescans", json={"doc_id": "FAQ", "as_of": START.isoformat()})
    numbers = old["lan"].get("/api/overview").json()["follow_up"]
    assert numbers["to_close"] == {"median": None, "cases": 0}, "không rõ việc được mở ngày nào"
    assert numbers["wrong"] == {"median": 3.0, "cases": 1}


def test_demo_keeps_its_wording_and_has_no_people(tmp_path: Path) -> None:
    app = create_app(Settings(db=str(tmp_path / "demo.db"), today=date(2027, 1, 20)))
    hr = TestClient(app, headers={"X-KG-User": "Ph%C3%B2ng%20Nh%C3%A2n%20s%E1%BB%B1", "X-KG-Role": "hr"})
    other = TestClient(app, headers={"X-KG-User": "Ch%E1%BB%A7%20kh%C3%A1c", "X-KG-Role": "doc_owner"})
    hr.post("/api/demo/reset")
    update = Path(__file__).parents[1] / "data/updates/dev/HR-02.md"
    text = update.read_text(encoding="utf-8")
    assert upload(hr, text, authoritative="true").status_code == 200
    hr.post("/api/scans", json={"doc_id": "HR-02", "as_of": "2027-01-18"})
    cases = [hr.get("/api/cases").json() for _ in range(2)][-1]

    assert {case["assignee"] for case in cases} == {
        "Chủ tài liệu Handbook",
        "Hành chính Hà Nội",
        "Nhóm Onboarding",
    }
    task = cases[0]["task"]
    assert (task["people"], task["attention"], task["can_transfer"]) == (None, None, False)
    assert hr.get("/api/cases?mine=true").json() == other.get("/api/cases?mine=true").json() == []
    assert hr.get("/api/notifications").json() == {"unread": 0, "items": []}
    body = {"to": "lan", "reason": "x", "revision": 0}
    refused = hr.post(f"/api/cases/{cases[0]['case_id']}/transfers", json=body)
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "blocked")

    app.state.service.settings = Settings(db=str(tmp_path / "demo.db"), today=date(2027, 2, 20))
    for _ in range(3):
        late = hr.get("/api/cases?mine=true").json()
    assert {case["assignee"] for case in late} == {"Phòng Nhân sự"} and len(late) == len(cases)
    store: Store = app.state.service.store
    [count] = store.rows("SELECT COUNT(*) AS n FROM task_events WHERE kind = 'escalated'")
    assert count["n"] == len(cases)
