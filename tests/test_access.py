"""Ma trận quyền ở chế độ đăng nhập: hai đơn vị A và B cùng vai, một HR, một nhóm AI, một người chỉ xem."""

import json
import shutil
import sqlite3
import zipfile
from collections.abc import Callable, Iterator
from contextlib import closing
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from knowledgeguard.accounts import Accounts
from knowledgeguard.api import create_app
from knowledgeguard.ingest import Role
from knowledgeguard.settings import Settings

PASSWORD = "mật khẩu để thử 2027"
PEOPLE = {
    "hr": (Role.HR, ""),
    "chu-a": (Role.DOC_OWNER, "Đơn vị A"),
    "chu-b": (Role.DOC_OWNER, "Đơn vị B"),
    "ai": (Role.AI_TEAM, ""),
    "staff": (Role.STAFF, ""),
}
EVERYONE = "hr, doc_owner, ai_team, staff"
AS_OF = "2027-01-04"
WORD = (Path(__file__).parent / "fixtures/quy-che-word.docx").read_bytes()
WORD_META = {
    "doc_id": "W-01",
    "version": "v1",
    "title": "Quy chế",
    "owner": "Đơn vị A",
    "effective_from": "2026-01-01",
    "visible_to": list(Role),
}
KEPT_TABLES = (
    *("documents", "chunks", "originals", "alerts", "decisions"),
    *("authorities", "authority_changes", "outbound_choices", "access_changes"),
    *("task_events", "outbox", "work_calendar"),
)


def markdown(doc_id: str, days: int = 2, **fields: str) -> str:
    meta = {
        "id": doc_id,
        "version": "v1",
        "title": f"Tài liệu {doc_id}",
        "owner": "Đơn vị A",
        "status": "published",
        "effective_from": "2026-01-01",
        "effective_to": "",
        "supersedes": "",
        "visible_to": EVERYONE,
        **fields,
    }
    head = "\n".join(f"{key}: {value}" for key, value in meta.items() if value is not None)
    rule = f"Nhân viên chính thức khối văn phòng Hà Nội được làm việc từ xa tối đa {days} ngày/tuần."
    return f"---\n{head}\n---\n\n## Mục 1. Hạn mức\n\n{rule}\n"


def upload(browser: TestClient, text: str, **data: str):  # noqa: ANN201
    return browser.post("/api/documents", files={"file": ("x.md", text.encode(), "text/markdown")}, data=data)


def upload_word(browser: TestClient, content: bytes, **meta: str):  # noqa: ANN201
    data = {"meta": json.dumps(WORD_META | meta)}
    return browser.post("/api/documents", files={"file": ("x.docx", content)}, data=data)


def word_with_new_logo() -> bytes:
    """Cùng chữ, khác file gốc."""
    copy = BytesIO(WORD)
    with zipfile.ZipFile(copy, "a") as archive:
        archive.writestr("word/media/logo-moi.png", b"x")
    return copy.getvalue()


class Site:
    """Một máy chủ và phiên đăng nhập có sẵn của từng người."""

    def __init__(self, db: Path, cookies: dict[str, dict[str, str]]) -> None:
        self.db = db
        app = create_app(Settings(db=str(db), auth="password"))
        self.server = TestClient(app)
        self.people = {name: TestClient(app, cookies=jar) for name, jar in cookies.items()}

    def __getitem__(self, name: str) -> TestClient:
        return self.people[name]

    def stored(self) -> dict[str, list[tuple]]:
        with closing(sqlite3.connect(self.db)) as db:
            return {table: db.execute(f"SELECT * FROM {table}").fetchall() for table in KEPT_TABLES}

    def visible(self, name: str, doc_id: str, version: str = "v1") -> bool:
        return self[name].get(f"/api/documents/{doc_id}/versions/{version}").status_code == 200


@pytest.fixture(scope="module")
def prepared(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, dict[str, str]]]:
    """Kho có tài liệu của đơn vị A được chia sẻ cho mọi vai, một cảnh báo giữa hai tài liệu của A."""
    db = tmp_path_factory.mktemp("quyen") / "mau.db"
    accounts = Accounts(db)
    for name, (role, unit) in PEOPLE.items():
        accounts.add(name, name.upper(), role, PASSWORD, unit=unit)
    accounts.close()
    app, cookies = create_app(Settings(db=str(db), auth="password")), {}
    for name in PEOPLE:
        browser = TestClient(app)
        body = {"username": name, "password": PASSWORD}
        assert browser.post("/api/session", json=body).status_code == 200
        cookies[name] = dict(browser.cookies)
    with TestClient(app, cookies=cookies["hr"]) as hr:
        new = markdown("A-02", 1, supersedes="A-01", effective_from="2027-01-01")
        for text in (markdown("A-01"), markdown("A-FAQ")):
            assert upload(hr, text).status_code == 200
        assert upload(hr, new, authoritative="true").status_code == 200
        assert upload_word(hr, WORD).status_code == 200
        assert hr.post("/api/scans", json={"doc_id": "A-02", "as_of": AS_OF}).status_code == 200
    return db, cookies


@pytest.fixture
def site(prepared: tuple[Path, dict[str, dict[str, str]]], tmp_path: Path) -> Iterator[Site]:
    db, cookies = prepared
    shutil.copy(db, tmp_path / "kho.db")
    site = Site(tmp_path / "kho.db", cookies)
    with site.server:
        yield site


def on_alert(browser: TestClient) -> str:
    """Đường dẫn của cảnh báo về A-FAQ."""
    alerts = browser.get("/api/alerts").json()
    return next(f"/api/alerts/{a['alert_id']}" for a in alerts if a["target"]["doc_id"] == "A-FAQ")


def transfer(browser: TestClient, me: str):  # noqa: ANN201
    """Chuyển việc về A-FAQ cho người phụ trách khác."""
    cases = browser.get("/api/cases").json()
    case = next(case for case in cases if case["target"]["doc_id"] == "A-FAQ")
    body = {"to": "chu-a" if me == "hr" else "hr", "reason": "Nhờ xem", "revision": case["task"]["revision"]}
    return browser.post(f"/api/cases/{case['case_id']}/transfers", json=body)


READ = {"chu-a", "chu-b", "ai", "hr", "staff"}
RUN = {"hr", "chu-a", "chu-b", "ai"}
IN_CHARGE = {"hr", "chu-a"}
ACTIONS: dict[str, tuple[set[str], Callable[[TestClient], object]]] = {
    "read": (READ, lambda who: who.get("/api/documents/A-FAQ/versions/v1")),
    "create": (RUN, lambda who: upload(who, markdown("MOI", owner="Đơn vị B"))),
    "add_version": (IN_CHARGE, lambda who: upload(who, markdown("A-FAQ", 1, version="v2"))),
    "take_over": (
        IN_CHARGE,
        lambda who: upload(who, markdown("A-FAQ", 1, version="v2", owner="Đơn vị B")),
    ),
    "add_older_version": (
        IN_CHARGE,
        lambda who: upload(who, markdown("A-FAQ", 1, version="v0", effective_from="2020-01-01")),
    ),
    "replace_word_original": (IN_CHARGE, lambda who: upload_word(who, word_with_new_logo())),
    "supersede": (
        IN_CHARGE,
        lambda who: upload(who, markdown("MOI", owner="Đơn vị B", supersedes="A-FAQ")),
    ),
    "change_readers": (
        IN_CHARGE,
        lambda who: who.put("/api/documents/A-FAQ/versions/v1/access", json={"visible_to": ["hr"]}),
    ),
    "confirm_source": (
        IN_CHARGE,
        lambda who: who.put("/api/documents/A-FAQ/versions/v1/authority", json={"confirmed": True}),
    ),
    "decide": (
        IN_CHARGE,
        lambda who: who.post(f"{on_alert(who)}/decisions", json={"decision": "approve"}),
    ),
    "download_draft": (IN_CHARGE, lambda who: who.get(f"{on_alert(who)}/fix")),
    "rescan": (
        IN_CHARGE,
        lambda who: who.post("/api/rescans", json={"doc_id": "A-FAQ", "as_of": AS_OF}),
    ),
    "scan": (RUN, lambda who: who.post("/api/scans", json={"doc_id": "A-02", "as_of": AS_OF})),
    "audit": (RUN, lambda who: who.post("/api/audits", json={"as_of": AS_OF})),
    "report": (RUN, lambda who: who.get("/api/report")),
    "list_unclassified": (
        {"hr", "chu-a", "chu-b"},
        lambda who: who.get("/api/documents/unclassified"),
    ),
    "transfer_task": (
        IN_CHARGE,
        lambda who: transfer(who, who.get("/api/session").json()["username"]),
    ),
    "declare_days_off": (
        {"hr"},
        lambda who: who.put("/api/calendar", json={"days": ["2027-02-01"], "kind": "off", "note": "Nghỉ"}),
    ),
    "email_status": ({"hr"}, lambda who: who.get("/api/outbox")),
    "own_notices": (READ, lambda who: who.get("/api/notifications")),
}


@pytest.mark.parametrize("who", PEOPLE)
@pytest.mark.parametrize("action", ACTIONS)
def test_permission_matrix(site: Site, action: str, who: str) -> None:
    allowed, act = ACTIONS[action]
    before = site.stored()

    response = act(site[who])

    if who in allowed:
        assert response.status_code == 200, response.text
    else:
        assert (response.status_code, response.json()["error"]["code"]) == (403, "forbidden")
        assert site.stored() == before


def test_uploading_the_same_file_again_changes_nothing(site: Site) -> None:
    before = site.stored()

    assert upload(site["chu-b"], markdown("A-FAQ")).json()["kind"] == "unchanged"
    assert upload_word(site["chu-b"], WORD).json()["kind"] == "unchanged"

    assert site.stored() == before


def test_new_document_without_readers_waits_for_classification(site: Site) -> None:
    uploaded = upload(site["ai"], markdown("MOI", visible_to=None)).json()["document"]
    assert (uploaded["awaiting_classification"], uploaded["readable"]) == (True, False)

    assert {name: site.visible(name, "MOI") for name in PEOPLE} == {
        "hr": True,
        "chu-a": True,
        "chu-b": False,
        "ai": False,
        "staff": False,
    }
    [listed] = [doc for doc in site["staff"].get("/api/documents").json() if doc["doc_id"] == "MOI"]
    assert (listed["title"], listed["visible_to"]) == ("MOI", None)
    waiting = {
        name: site[name].get("/api/documents/unclassified").json() for name in ("hr", "chu-a", "chu-b")
    }
    assert {name: [doc["doc_id"] for doc in docs] for name, docs in waiting.items()} == {
        "hr": ["MOI"],
        "chu-a": ["MOI"],
        "chu-b": [],
    }
    assert waiting["hr"][0]["visible_to"] == [], "không gợi ý sẵn rằng mọi vai đều được xem"

    url = "/api/documents/MOI/versions/v1/access"
    saved = site["hr"].put(url, json={"visible_to": ["hr", "staff"]}).json()
    assert (saved["awaiting_classification"], saved["visible_to"]) == (False, ["hr", "staff"])
    assert saved["access_changes"][0]["changed_by"] == "HR (hr)"
    assert site.visible("staff", "MOI") and not site.visible("chu-b", "MOI")
    assert site["hr"].get("/api/documents/unclassified").json() == []


def test_open_documents_of_an_older_store_are_held_and_listed(site: Site) -> None:
    with closing(sqlite3.connect(site.db)) as db, db:
        db.execute("UPDATE documents SET visible_to = '[]' WHERE doc_id IN ('A-01', 'A-FAQ')")

    assert not site.visible("staff", "A-FAQ") and site.visible("chu-a", "A-FAQ")
    listed = site["hr"].get("/api/documents/unclassified").json()
    assert [doc["doc_id"] for doc in listed] == ["A-01", "A-FAQ"]


def test_new_version_of_a_waiting_document_also_waits(site: Site) -> None:
    upload(site["hr"], markdown("MOI", visible_to=None))
    second = upload(site["hr"], markdown("MOI", 1, version="v2", visible_to=None)).json()["document"]
    assert second["awaiting_classification"] is True

    site["hr"].put("/api/documents/MOI/versions/v2/access", json={"visible_to": ["hr", "staff"]})
    assert site.visible("staff", "MOI", "v1") and site.visible("staff", "MOI", "v2")


def test_owner_cannot_reopen_what_hr_closed_to_them(site: Site) -> None:
    url = "/api/documents/A-FAQ/versions/v1/access"
    assert site["hr"].put(url, json={"visible_to": ["hr"]}).status_code == 200
    before = site.stored()

    assert site["chu-a"].put(url, json={"visible_to": ["hr", "doc_owner"]}).status_code == 403
    without_hr = site["hr"].put(url, json={"visible_to": ["staff"]})
    assert (without_hr.status_code, without_hr.json()["error"]["code"]) == (400, "invalid_access")
    assert site.stored() == before


def test_revoked_role_loses_every_version_and_old_files_do_not_give_it_back(site: Site) -> None:
    upload(site["chu-a"], markdown("A-FAQ", 2, version="v2", effective_from="2026-06-01"))
    url = "/api/documents/A-FAQ/versions/v2/access"
    site["hr"].put(url, json={"visible_to": ["hr", "doc_owner"]})
    assert not site.visible("staff", "A-FAQ", "v1") and not site.visible("staff", "A-FAQ", "v2")

    # Tải lại đúng file cũ, trong đó còn ghi nhân viên được xem.
    same = markdown("A-FAQ", 2, version="v2", effective_from="2026-06-01")
    assert upload(site["chu-a"], same).json()["kind"] == "unchanged"
    assert not site.visible("staff", "A-FAQ", "v2")


def test_downloaded_draft_does_not_restore_a_revoked_reader(site: Site) -> None:
    url = "/api/documents/A-FAQ/versions/v1/access"
    site["hr"].put(url, json={"visible_to": ["hr", "doc_owner"]})

    draft = site["chu-a"].get(f"{on_alert(site['chu-a'])}/fix").text
    uploaded = upload(site["chu-a"], draft).json()

    assert uploaded["kind"] == "new_version"
    assert uploaded["document"]["visible_to"] == ["doc_owner", "hr"]


def test_revoked_reader_loses_alerts_report_and_draft_at_once(site: Site) -> None:
    b = site["chu-b"]
    alert = on_alert(b)
    assert b.get(alert).json()["hidden"] is False

    site["hr"].put("/api/documents/A-01/versions/v1/access", json={"visible_to": ["hr"]})

    seen = b.get(alert).json()
    assert (seen["hidden"], seen["reason"], seen["proposed_text"]) == (True, None, None)
    scanned = b.post("/api/scans", json={"doc_id": "A-02", "as_of": AS_OF})
    assert "2 ngày/tuần" not in scanned.text
    assert b.post(f"{alert}/evaluate", json={"as_of": AS_OF}).status_code == 403
    assert site["chu-a"].get(f"{alert}/fix").status_code == 403
    report = zipfile.ZipFile(BytesIO(b.get("/api/report").content)).read("word/document.xml").decode()
    assert "2 ngày/tuần" not in report
