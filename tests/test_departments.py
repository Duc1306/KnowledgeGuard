"""Chia kho theo phòng ban: ma trận quyền giữa hai phòng ban, và nội dung không lọt sang phòng ban kia.

Hai phòng ban cố ý có chủ tài liệu mang cùng tên đơn vị, và mọi tài liệu mở cho mọi vai. Nhờ đó thứ duy nhất
chặn được người của phòng ban kia là chính ranh giới phòng ban.
"""

import json
import re
import shutil
import sqlite3
import zipfile
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import replace
from datetime import date
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_access import AS_OF, PASSWORD, markdown, upload

from knowledgeguard import accounts as accounts_module
from knowledgeguard.access import Viewer
from knowledgeguard.accounts import Accounts
from knowledgeguard.api import create_app
from knowledgeguard.ingest import Role
from knowledgeguard.llm_judge import LLMReply, LLMRequest
from knowledgeguard.outbound import OutboundPolicy
from knowledgeguard.settings import Settings, SettingsError
from knowledgeguard.store import Store
from knowledgeguard.sync_questions import ExposedQuestion

NS, TC = "Nhân sự", "Tài chính"
NAMES = (NS, TC)
UNIT = "Đơn vị A"
PEOPLE = {
    "quan-tri": (NS, Role.STAFF, ""),
    "ns-hr": (NS, Role.HR, ""),
    "ns-chu": (NS, Role.DOC_OWNER, UNIT),
    "ns-ai": (NS, Role.AI_TEAM, ""),
    "ns-staff": (NS, Role.STAFF, ""),
    "tc-hr": (TC, Role.HR, ""),
    "tc-chu": (TC, Role.DOC_OWNER, UNIT),
    "tc-ai": (TC, Role.AI_TEAM, ""),
    "tc-staff": (TC, Role.STAFF, ""),
}
FINANCE = {name for name in PEOPLE if name.startswith("tc-")}
KEPT_TABLES = (
    *("documents", "chunks", "alerts", "decisions", "authorities", "authority_changes"),
    *("access_changes", "outbound_choices", "document_departments", "department_shares"),
    *("department_changes", "accounts", "task_events", "outbox", "work_calendar"),
)
SECRETS = {NS: "BIMATNS", TC: "BIMATTC"}


def document(doc_id: str, department: str, days: int, **fields: str) -> str:
    """Tài liệu có dấu nhận ra được ở tên, tiêu đề mục, nguyên văn và số phiên bản."""
    secret = SECRETS[department]
    text = markdown(doc_id, days, version=f"v1-{secret}", title=f"Tài liệu {secret}", **fields)
    return text.replace("Mục 1. Hạn mức", f"Mục 1. Hạn mức {secret}")


class Echo:
    """LLM giả chép lại nguyên văn vào mọi trường chữ, để phép che thiếu ở đâu cũng lộ ra."""

    model = "gpt-6.2-sol"
    max_tokens = 1000
    context_query: str | None = None  # khác None thì xin đọc thêm ngữ cảnh ở lượt đầu

    def complete(self, request: LLMRequest) -> LLMReply:
        passages = json.loads(request.user.split("<du_lieu>\n")[1].split("\n</du_lieu>")[0])
        said = " ".join(f"{passage['muc']} {passage['nguyen_van']}" for passage in passages)
        if "cited" in request.schema.model_fields:
            return LLMReply(json.dumps({"answer": said, "cited": [1]}), 10, 10)
        source, target, *_ = passages
        answer = {
            "source_quote": source["nguyen_van"],
            "target_quote": target["nguyen_van"],
            "reason": said,
            "label": "NEEDS_REVIEW",
            "proposed_text": None,
            "question": said,
            "ask": "target_owner",
        }
        if "context_query" in request.schema.model_fields:
            answer["context_query"] = self.context_query
        return LLMReply(json.dumps(answer), 10, 10)


class Site:
    def __init__(self, settings: Settings, cookies: dict[str, dict[str, str]], client: Echo | None) -> None:
        self.app = create_app(settings, client)
        self.server = TestClient(self.app)
        self.people = {name: TestClient(self.app, cookies=jar) for name, jar in cookies.items()}
        self.db = settings.db

    def __getitem__(self, name: str) -> TestClient:
        return self.people[name]

    def stored(self) -> dict[str, list[tuple]]:
        with closing(sqlite3.connect(self.db)) as db:
            return {table: db.execute(f"SELECT * FROM {table}").fetchall() for table in KEPT_TABLES}

    def alert(self, source: str, target: str) -> str:
        """Đường dẫn của một cảnh báo, đọc thẳng từ kho để người không có quyền cũng gọi thử được."""
        store: Store = self.app.state.service.store
        return next(
            f"/api/alerts/{alert.alert_id}"
            for alert in store.list_alerts()
            if (alert.source.doc_id, alert.target.doc_id) == (source, target)
        )

    def case_url(self, source: str, target: str) -> str:
        alert_id = self.alert(source, target).rpartition("/")[2]
        return f"/api/cases/{self.app.state.service.store.case_ids_of_alerts()[alert_id]}"

    def transfer(self, who: str, case_url: str, to: str, reason: str = "Nhờ xem"):  # noqa: ANN201
        body = {"to": to, "reason": reason, "revision": 0}
        return self[who].post(f"{case_url}/transfers", json=body)

    def share(self, who: str, doc_id: str, department: str, *shared: str):  # noqa: ANN201
        body = {"department": department, "shared_with": list(shared)}
        return self[who].put(f"/api/documents/{doc_id}/department", json=body)


def policy_of(department: str, prefix: str) -> list[str]:
    old = document(f"{prefix}-01", department, 2)
    new = document(
        f"{prefix}-02",
        department,
        1,
        supersedes=f"{prefix}-01",
        effective_from="2027-01-01",
        owner="Ban hành",
    )
    return [old, new, document(f"{prefix}-FAQ", department, 2)]


def prepare_store(settings: Settings, client: Echo | None) -> dict[str, dict[str, str]]:
    """Mỗi phòng ban có chính sách cũ, chính sách mới đã xác nhận và một FAQ còn ghi mức cũ."""
    accounts = Accounts(settings.db, departments=NAMES)
    for name, (department, role, unit) in PEOPLE.items():
        accounts.add(
            name,
            name.upper(),
            role,
            PASSWORD,
            unit=unit,
            department=department,
            is_admin=name == "quan-tri",
        )
    accounts.close()
    app, cookies = create_app(settings, client), {}
    for name in PEOPLE:
        browser = TestClient(app)
        assert browser.post("/api/session", json={"username": name, "password": PASSWORD}).status_code == 200
        cookies[name] = dict(browser.cookies)
    with TestClient(app, cookies=cookies["ns-hr"]) as hr:
        finance = TestClient(app, cookies=cookies["tc-hr"])
        for browser, department, prefix in ((hr, NS, "NS"), (finance, TC, "TC")):
            old, new, faq = policy_of(department, prefix)
            for text in (old, faq):
                assert upload(browser, text).status_code == 200
            assert upload(browser, new, authoritative="true").status_code == 200
        for browser, doc_id in ((hr, "NS-02"), (finance, "TC-02")):
            scanned = browser.post("/api/scans", json={"doc_id": doc_id, "as_of": AS_OF})
            assert scanned.status_code == 200, scanned.text
    return cookies


Prepared = tuple[Settings, dict[str, dict[str, str]]]


def _settings(folder: Path, **changes: object) -> Settings:
    base = Settings(db=str(folder / "mau.db"), auth="password", departments=NAMES, today=date(2027, 1, 5))
    return replace(base, **changes)


@pytest.fixture(scope="module")
def prepared(tmp_path_factory: pytest.TempPathFactory) -> Prepared:
    settings = _settings(tmp_path_factory.mktemp("phong-ban"))
    return settings, prepare_store(settings, None)


@pytest.fixture(scope="module")
def prepared_with_llm(tmp_path_factory: pytest.TempPathFactory) -> Prepared:
    folder = tmp_path_factory.mktemp("phong-ban-llm")
    questions = [
        {
            "id": f"Q-{prefix}",
            "question": f"{SECRETS[department]}: được làm việc từ xa mấy ngày?",
            "expected": f"{SECRETS[department]} 1 ngày",
            "citation": {"doc": f"{prefix}-02", "locator": "Mục 1"},
        }
        for department, prefix in ((NS, "NS"), (TC, "TC"))
    ]
    path = folder / "cau-hoi.jsonl"
    path.write_text("\n".join(json.dumps(row) for row in questions), encoding="utf-8")
    outbound = OutboundPolicy(frozenset({"openai"}))
    settings = _settings(folder, judge="llm", outbound=outbound, questions=path)
    cookies = prepare_store(settings, Echo())
    reasons = [alert.verdict.reason for alert in Store(settings.db).list_alerts()]
    assert reasons and all(set(SECRETS.values()) & set(reason.split()) for reason in reasons)
    return settings, cookies


def open_copy(prepared: Prepared, folder: Path, client: Echo | None) -> Iterator[Site]:
    settings, cookies = prepared
    shutil.copy(settings.db, folder / "kho.db")
    site = Site(replace(settings, db=str(folder / "kho.db")), cookies, client)
    try:
        yield site  # không mở luồng nền, nên tác vụ chỉ chạy khi test gọi
    finally:
        site.app.state.service.store.close()
        site.app.state.accounts.close()


@pytest.fixture
def site(prepared: Prepared, tmp_path: Path) -> Iterator[Site]:
    yield from open_copy(prepared, tmp_path, None)


@pytest.fixture
def talkative(prepared_with_llm: Prepared, tmp_path: Path) -> Iterator[Site]:
    """Kho có cảnh báo và lượt chatbot do LLM giả viết, chép lại nguyên văn tài liệu của hai phòng ban."""
    yield from open_copy(prepared_with_llm, tmp_path, Echo())


# Ma trận quyền. Mọi thao tác nhắm vào tài liệu và cảnh báo riêng của phòng Tài chính.

URL = "/api/documents/TC-FAQ/versions/v1-BIMATTC"
RUN = {"tc-hr", "tc-chu", "tc-ai"}
IN_CHARGE = {"tc-hr", "tc-chu"}
Act = Callable[[Site, str], object]
ACTIONS: dict[str, tuple[set[str], Act]] = {
    "read": (FINANCE, lambda s, who: s[who].get(URL)),
    "add_version": (IN_CHARGE, lambda s, who: upload(s[who], markdown("TC-FAQ", 1, version="v2"))),
    "take_over": (
        IN_CHARGE,
        lambda s, who: upload(s[who], markdown("TC-FAQ", 1, version="v2", owner="Đơn vị khác")),
    ),
    "supersede": (IN_CHARGE, lambda s, who: upload(s[who], markdown("MOI", supersedes="TC-FAQ"))),
    "change_readers": (IN_CHARGE, lambda s, who: s[who].put(f"{URL}/access", json={"visible_to": ["hr"]})),
    "confirm_source": (IN_CHARGE, lambda s, who: s[who].put(f"{URL}/authority", json={"confirmed": True})),
    "share": (IN_CHARGE, lambda s, who: s.share(who, "TC-FAQ", TC, NS)),
    "move": ({"tc-hr"}, lambda s, who: s.share(who, "TC-FAQ", NS)),
    "decide": (
        IN_CHARGE,
        lambda s, who: s[who].post(f"{s.alert('TC-02', 'TC-FAQ')}/decisions", json={"decision": "approve"}),
    ),
    "download_draft": (IN_CHARGE, lambda s, who: s[who].get(f"{s.alert('TC-02', 'TC-FAQ')}/fix")),
    "evaluate": (
        FINANCE,
        lambda s, who: s[who].post(f"{s.alert('TC-02', 'TC-FAQ')}/evaluate", json={"as_of": AS_OF}),
    ),
    "open_alert": (FINANCE, lambda s, who: s[who].get(s.alert("TC-02", "TC-FAQ"))),
    "scan": (RUN, lambda s, who: s[who].post("/api/scans", json={"doc_id": "TC-02", "as_of": AS_OF})),
    "rescan": (
        IN_CHARGE,
        lambda s, who: s[who].post("/api/rescans", json={"doc_id": "TC-FAQ", "as_of": AS_OF}),
    ),
    "assignees": (
        IN_CHARGE,
        lambda s, who: s[who].get(f"{s.case_url('TC-02', 'TC-FAQ')}/assignees"),
    ),
    "transfer_task": (
        IN_CHARGE,
        lambda s, who: s.transfer(
            who, s.case_url("TC-02", "TC-FAQ"), "tc-chu" if who == "tc-hr" else "tc-hr"
        ),
    ),
    "declare_days_off": (
        {"quan-tri"},
        lambda s, who: s[who].put("/api/calendar", json={"days": ["2027-02-01"], "kind": "off"}),
    ),
    "email_status": ({"quan-tri"}, lambda s, who: s[who].get("/api/outbox")),
    "manage_accounts": ({"quan-tri"}, lambda s, who: s[who].get("/api/accounts")),
    "change_account": (
        {"quan-tri"},
        lambda s, who: s[who].patch("/api/accounts/tc-staff", json={"display_name": "Tên mới"}),
    ),
}


@pytest.mark.parametrize("who", PEOPLE)
@pytest.mark.parametrize("action", ACTIONS)
def test_permission_matrix(site: Site, action: str, who: str) -> None:
    allowed, act = ACTIONS[action]
    before = site.stored()

    response = act(site, who)

    if who in allowed:
        assert response.status_code in (200, 204), response.text
        return
    # Cảnh báo nội bộ của phòng ban khác được trả lời như không tồn tại.
    about_the_alert = {"decide", "download_draft", "evaluate", "open_alert", "assignees", "transfer_task"}
    unknown = who not in FINANCE and action in about_the_alert
    is_role_checked_first = action in {"decide", "download_draft"} and PEOPLE[who][1] not in {
        Role.HR,
        Role.DOC_OWNER,
    }
    expected = (404, "not_found") if unknown and not is_role_checked_first else (403, "forbidden")
    assert (response.status_code, response.json()["error"]["code"]) == expected
    assert SECRETS[TC] not in response.text or who in FINANCE
    assert site.stored() == before


def test_viewer_without_a_department_reads_nothing(site: Site) -> None:
    """Đường gọi mới quên truyền phòng ban phải hỏng, không được lộ."""
    store: Store = site.app.state.service.store
    viewer = Viewer("hệ thống", Role.HR, "", store, holds_unclassified=True)

    assert not any(viewer.can_read(doc) or viewer.may_update(doc.doc_id) for doc in store.list_documents())


def test_new_document_belongs_to_the_department_of_whoever_uploads_it(site: Site) -> None:
    uploaded = upload(site["tc-ai"], markdown("MOI", owner="Phòng Nhân sự")).json()["document"]

    assert uploaded["department"]["name"] == TC
    assert site["ns-hr"].get("/api/documents/MOI/versions/v1").status_code == 403


# Cảnh báo giữa hai phòng ban


def cross_alert(site: Site) -> str:
    return site.alert("NS-02", "TC-FAQ")


def test_alert_between_departments_shows_only_codes_and_owners_until_shared(site: Site) -> None:
    for who in ("ns-hr", "tc-hr"):
        seen = site[who].get(cross_alert(site)).json()
        assert (seen["hidden"], seen["can_decide"]) == (True, False)
        for side, doc_id, owner in (("source", "NS-02", "Ban hành"), ("target", "TC-FAQ", UNIT)):
            shown = {key: value for key, value in seen[side].items() if value is not None}
            assert shown.pop("chunk_id").startswith("hidden-")
            assert shown == {"doc_id": doc_id, "owner": owner}
        assert (
            site[who].post(f"{cross_alert(site)}/decisions", json={"decision": "approve"}).status_code == 403
        )


def test_only_the_side_with_the_passage_to_fix_decides_across_departments(site: Site) -> None:
    for doc_id in ("NS-01", "NS-02"):
        assert site.share("ns-hr", doc_id, NS, TC).status_code == 204
    assert site.share("tc-hr", "TC-FAQ", TC, NS).status_code == 204

    readable = {who: not site[who].get(cross_alert(site)).json()["hidden"] for who in ("ns-hr", "tc-chu")}
    assert readable == {"ns-hr": True, "tc-chu": True}
    before = site.stored()
    refused = site["ns-hr"].post(f"{cross_alert(site)}/decisions", json={"decision": "exception"})
    assert refused.status_code == 403
    assert site.stored() == before
    assert site["ns-hr"].get(cross_alert(site)).json()["can_decide"] is False

    decided = site["tc-chu"].post(f"{cross_alert(site)}/decisions", json={"decision": "approve"})
    assert decided.json()["status"] == "approved"


def mine(site: Site, who: str) -> set[tuple[str, str]]:
    cases = site[who].get("/api/cases?mine=true").json()
    return {(case["source"]["doc_id"], case["target"]["doc_id"]) for case in cases}


def test_unattended_task_waits_for_the_arbiter_of_its_own_department(site: Site) -> None:
    """Hai phòng ban có chủ tài liệu cùng tên đơn vị, nên không được giao nhầm sang phòng ban kia."""
    inside, across = ("TC-02", "TC-FAQ"), ("NS-02", "TC-FAQ")
    assert inside in mine(site, "tc-chu") and inside not in mine(site, "ns-chu") | mine(site, "ns-hr")
    # Chưa chia sẻ thì không ai đọc đủ hai bên. Việc thuộc người phân xử của bên có đoạn cần sửa.
    assert across in mine(site, "tc-hr") and across not in mine(site, "tc-chu") | mine(site, "ns-hr")

    assert site["quan-tri"].patch("/api/accounts/tc-chu", json={"active": False}).status_code == 200

    assert inside in mine(site, "tc-hr") and inside not in mine(site, "ns-hr") | mine(site, "quan-tri")
    site.app.state.notifier.step()
    kinds = [item["kind"] for item in site["tc-hr"].get("/api/notifications").json()["items"]]
    assert "unattended" in kinds


def test_absence_waits_for_an_arbiter_instead_of_being_marked_as_told(site: Site) -> None:
    def check() -> None:
        site.app.state.notifier.recheck()
        site.app.state.notifier.step()

    def set_active(who: str, active: bool) -> None:
        assert site["quan-tri"].patch(f"/api/accounts/{who}", json={"active": active}).status_code == 200
        check()

    def told() -> int:
        with closing(sqlite3.connect(site.db)) as db:
            [count] = db.execute(
                "SELECT COUNT(*) FROM outbox o JOIN task_events e ON e.id = o.event_id"
                " WHERE o.username = 'tc-hr' AND e.kind = 'unattended'"
            ).fetchone()
        return count

    check()
    before = told()
    set_active("tc-hr", False)
    set_active("tc-chu", False)
    assert told() == before
    set_active("tc-hr", True)

    assert told() > before


def test_task_can_not_be_given_to_the_other_department(site: Site) -> None:
    refused = site.transfer("tc-hr", site.case_url("TC-02", "TC-FAQ"), "ns-chu")
    unknown = site.transfer("tc-hr", site.case_url("TC-02", "TC-FAQ"), "khong-co")

    assert refused.status_code == unknown.status_code == 400
    messages = [answer.json()["error"]["message"] for answer in (refused, unknown)]
    assert messages[0].replace("ns-chu", "khong-co") == messages[1], "không cho dò tài khoản phòng ban khác"


def test_shared_document_can_be_read_but_not_changed(site: Site) -> None:
    site.share("tc-chu", "TC-FAQ", TC, NS)
    before = site.stored()

    shown = site["ns-hr"].get(URL).json()["document"]
    assert (shown["can_update"], shown["can_confirm"]) == (False, False)
    assert (shown["department"]["can_share"], shown["department"]["can_move"]) == (False, False)
    assert shown["department"]["changes"][0]["changed_by"] == "TC-CHU (tc-chu)"
    refused = [
        upload(site["ns-hr"], markdown("TC-FAQ", 1, version="v2")),
        site["ns-hr"].put(f"{URL}/access", json={"visible_to": ["hr"]}),
        site["ns-hr"].put(f"{URL}/authority", json={"confirmed": True}),
        site.share("ns-hr", "TC-FAQ", NS),
        site["ns-hr"].post("/api/rescans", json={"doc_id": "TC-FAQ", "as_of": AS_OF}),
    ]
    assert [response.status_code for response in refused] == [403] * len(refused)
    assert site.stored() == before

    site.share("tc-chu", "TC-FAQ", TC)
    assert site["ns-hr"].get(URL).status_code == 403, "rút lại chia sẻ có hiệu lực ngay"


def test_sharing_does_not_open_a_document_to_more_roles(site: Site) -> None:
    site["tc-hr"].put(f"{URL}/access", json={"visible_to": ["hr"]})
    site.share("tc-hr", "TC-FAQ", TC, NS)

    assert site["ns-hr"].get(URL).status_code == 200
    assert site["ns-staff"].get(URL).status_code == 403


def test_moving_hands_the_document_over_completely(site: Site) -> None:
    assert site.share("tc-chu", "TC-FAQ", NS).status_code == 403
    assert site.share("tc-hr", "TC-FAQ", "Phòng lạ").json()["error"]["code"] == "invalid_department"

    assert site.share("tc-hr", "TC-FAQ", NS).status_code == 204

    assert site["tc-hr"].get(URL).status_code == 403
    assert site["ns-hr"].get(URL).json()["document"]["can_update"] is True


def test_versions_of_another_department_cannot_be_probed(site: Site) -> None:
    answers = [
        site["ns-hr"].get(f"/api/documents/TC-FAQ/versions/{version}") for version in ("v1-BIMATTC", "v9")
    ]
    assert [response.status_code for response in answers] == [403, 403]
    assert answers[0].json() == answers[1].json()


def test_document_cannot_replace_one_the_store_does_not_have_yet(site: Site) -> None:
    refused = upload(site["tc-hr"], markdown("TC-05", supersedes="NS-SAP-CO"))
    assert (refused.status_code, refused.json()["error"]["code"]) == (400, "invalid_document")


# Quét chuỗi trong mọi phản hồi


def body_of(response: object) -> str:
    """Chữ trong phản hồi, kể cả trong file Word của báo cáo."""
    if response.content[:2] == b"PK":
        with zipfile.ZipFile(BytesIO(response.content)) as word:
            return "\n".join(word.read(name).decode("utf-8", "replace") for name in word.namelist())
    return response.text + str(response.headers)


def get_urls(site: Site) -> list[str]:
    """Mọi đường dẫn GET của ứng dụng, với mọi mã có trong kho. Đường dẫn thêm sau này cũng được quét."""
    store: Store = site.app.state.service.store
    versions = [version for doc in store.list_documents() for version in store.versions(doc.doc_id)]
    known = {
        "alert_id": [alert.alert_id for alert in store.list_alerts()],
        "username": ["tc-hr"],
        "case_id": [case.case_id for case in store.cases()],
        "job_id": [job.job_id for job in site.app.state.service.jobs.recent()],
    }
    assert known["case_id"]
    urls: list[str] = []
    for path, methods in site.app.openapi()["paths"].items():
        if "get" not in methods:
            continue
        names = re.findall(r"\{(\w+)\}", path)
        if "doc_id" in names:
            urls += [
                path.replace("{doc_id}", doc.doc_id).replace("{version}", doc.version) for doc in versions
            ]
        elif names:
            urls += [path.replace(f"{{{names[0]}}}", value) for value in known[names[0]]]
        else:
            urls.append(path)
    lists = ("documents", "alerts", "overview", "report", "chat/runs", "cases", "jobs", "source", "outbound")
    lists += ("notifications", "outbox", "calendar", "cases?mine=true")
    urls.append("/api/cases?mine=true")
    assert {f"/api/{name}" for name in lists} <= set(urls)
    return urls


def everything(site: Site, who: str) -> Iterator[tuple[str, object]]:
    """Mọi phản hồi mà một người nhận được khi thử mọi thao tác, kể cả thao tác bị từ chối."""
    browser, urls = site[who], get_urls(site)
    for url in urls:
        yield url, browser.get(url)
    for alert in [url for url in urls if re.fullmatch(r"/api/alerts/[^/]+", url)]:
        yield alert, browser.post(f"{alert}/evaluate", json={"as_of": AS_OF})
        yield alert, browser.post(f"{alert}/decisions", json={"decision": "verify"})
    for case in [url for url in urls if re.fullmatch(r"/api/cases/[^/]+", url)]:
        for to in ("ns-chu", "tc-chu", "khong-co"):
            yield case, site.transfer(who, case, to)
    yield "ngày nghỉ", browser.put("/api/calendar", json={"days": ["2027-02-01"], "kind": "off"})
    for prefix in ("NS", "TC"):
        for doc_id in (f"{prefix}-01", f"{prefix}-02", f"{prefix}-FAQ"):
            body = {"doc_id": doc_id, "as_of": AS_OF}
            yield f"quét {doc_id}", browser.post("/api/scans", json=body)
            yield f"quét lại {doc_id}", browser.post("/api/rescans", json=body)
            for text in (markdown(doc_id, 5, version="v9"), markdown("X-1", 5, supersedes=doc_id)):
                yield f"tải lên {doc_id}", upload(browser, text)
            for path, change in (
                ("access", {"visible_to": ["hr"]}),
                ("authority", {"confirmed": True}),
            ):
                yield path, browser.put(f"/api/documents/{doc_id}/versions/v0/{path}", json=change)
            yield "chia sẻ", site.share(who, doc_id, NS, TC)
            for kind in ("scan", "rescan"):
                yield f"tác vụ {doc_id}", browser.post("/api/jobs", json=body | {"kind": kind})
    for job in [url for url in urls if re.fullmatch(r"/api/jobs/[^/]+", url)]:
        for action in ("cancel", "resume"):
            yield job, browser.post(f"{job}/{action}")
    yield "rà soát", browser.post("/api/audits", json={"as_of": AS_OF})
    yield "chatbot", browser.post("/api/chat/runs", json={"as_of": AS_OF, "stage": "after"})
    for url in urls:
        yield url, browser.get(url)


@pytest.mark.parametrize("who", ["ns-hr", "ns-chu", "ns-ai", "ns-staff", "quan-tri", "tc-hr", "tc-chu"])
def test_no_response_carries_content_of_the_other_department(talkative: Site, who: str) -> None:
    mine = PEOPLE[who][0]
    theirs = NS if mine == TC else TC
    arbiter = {NS: "ns-hr", TC: "tc-hr"}
    # Quyết định có ghi chú, và một lượt chatbot trả lời được, để lịch sử có gì đó để lộ.
    for department, prefix in ((NS, "NS"), (TC, "TC")):
        note = {"decision": "exception", "note": SECRETS[department]}
        url = talkative.alert(f"{prefix}-02", f"{prefix}-FAQ")
        case = talkative.case_url(f"{prefix}-02", f"{prefix}-FAQ")
        moved = talkative.transfer(arbiter[department], case, f"{prefix.lower()}-chu", SECRETS[department])
        assert moved.status_code == 200, moved.text
        assert talkative[arbiter[department]].post(f"{url}/decisions", json=note).status_code == 200
    for department in (NS, TC):  # tác vụ của mỗi phòng ban, đã chạy xong và có kết quả
        for kind, doc_id in (("scan", "02"), ("rescan", "FAQ"), ("audit", None)):
            doc = doc_id and f"{'NS' if department == NS else 'TC'}-{doc_id}"
            body = {"kind": kind, "doc_id": doc, "as_of": AS_OF}
            assert talkative[arbiter[department]].post("/api/jobs", json=body).status_code == 202
    while talkative.app.state.background.runner.run_next():
        pass
    assert {job.status for job in talkative.app.state.service.jobs.recent()} == {"done"}
    ran = talkative["tc-hr"].post("/api/chat/runs", json={"as_of": AS_OF, "stage": "before"}).json()
    assert ran["answers"][0]["id"] == "Q-TC"

    seen_mine = 0
    for what, response in everything(talkative, who):
        text = body_of(response)
        assert SECRETS[theirs] not in text, f"{what}: {response.status_code} {text[:2000]}"
        seen_mine += SECRETS[mine] in text
    assert seen_mine > 5, "phép thử phải thật sự đọc được nội dung của phòng ban mình"


def test_unread_document_of_another_department_is_still_reported(site: Site) -> None:
    """Không nêu thì người quét tưởng đã đối chiếu hết. Chỉ nêu mã và người phụ trách."""
    page = markdown("TC-ANH", 2) + "\n![Bảng định mức](dinh-muc.png)\n"
    assert upload(site["tc-hr"], page).json()["warnings"]

    scanned = site["ns-hr"].post("/api/scans", json={"doc_id": "NS-02", "as_of": AS_OF}).json()

    assert "TC-ANH" not in {item["document"]["doc_id"] for item in scanned["unread"]}
    [told] = [
        i for i in scanned["unchecked"] if i["passage"]["doc_id"] == "TC-ANH" and "chưa đọc" in i["reason"]
    ]
    assert (told["passage"]["owner"], told["passage"]["version"]) == (UNIT, None)


def test_investigation_does_not_read_an_appendix_of_another_department(
    prepared_with_llm: Prepared, tmp_path: Path
) -> None:
    """Đọc thêm thì lý do có thể nhắc lại phụ lục, và cảnh báo bị ẩn với chính người phải xử lý nó."""
    curious = Echo()
    for site in open_copy(prepared_with_llm, tmp_path, curious):
        faq = markdown("NS-SO", 2) + "\n## Mục 2. Ngoại lệ\n\nTheo Phụ lục TC-FAQ và NS-FAQ.\n"
        assert upload(site["ns-hr"], faq).status_code == 200
        curious.context_query = "hạn mức làm việc từ xa"
        assert site["ns-hr"].post("/api/scans", json={"doc_id": "NS-02", "as_of": AS_OF}).status_code == 200

        seen = site["ns-hr"].get(site.alert("NS-02", "NS-SO")).json()

        assert seen["hidden"] is False
        assert SECRETS[NS] in seen["reason"] and SECRETS[TC] not in seen["reason"]


def test_draft_folder_treats_a_department_document_as_restricted(prepared: Prepared, tmp_path: Path) -> None:
    folder = tmp_path / "nhap"
    folder.mkdir()
    for site in open_copy((replace(prepared[0], draft_dir=folder), prepared[1]), tmp_path, None):
        url = site.alert("TC-02", "TC-FAQ")
        site["tc-hr"].post(f"{url}/decisions", json={"decision": "approve"})
        assert site["ns-hr"].get(f"{url}/draft-preview").status_code == 404
        assert site["ns-hr"].get(f"{url}/drafts").status_code == 404

        shown = site["tc-hr"].get(f"{url}/draft-preview").json()
        assert {item["doc_id"] for item in shown["restricted"]} == {"TC-01", "TC-02", "TC-FAQ"}
        body = {"fingerprint": shown["fingerprint"], "acknowledge_restricted": False}
        assert site["tc-hr"].post(f"{url}/drafts", json=body).status_code == 409
        body["acknowledge_restricted"] = True
        assert site["tc-chu"].post(f"{url}/drafts", json=body).status_code == 403, "không phụ trách TC-02"
        assert site["ns-hr"].post(f"{url}/drafts", json=body).status_code == 404
        assert list(folder.iterdir()) == []
        assert site["tc-hr"].post(f"{url}/drafts", json=body).status_code == 200


def test_counts_leave_out_other_departments(site: Site) -> None:
    assert site["ns-hr"].get("/api/overview").json()["documents"] == 3
    listed = {doc["doc_id"] for doc in site["ns-hr"].get("/api/documents").json()}
    assert listed == {"NS-01", "NS-02", "NS-FAQ"}
    pairs = {(a["source"]["doc_id"], a["target"]["doc_id"]) for a in site["ns-hr"].get("/api/alerts").json()}
    assert ("TC-02", "TC-FAQ") not in pairs and ("NS-02", "TC-FAQ") in pairs


# Tài khoản


def test_admin_manages_accounts_but_reads_only_what_the_role_allows(site: Site) -> None:
    admin = site["quan-tri"]
    new = {"username": "moi", "display_name": "Mới", "role": "staff", "password": PASSWORD}
    missing = admin.post("/api/accounts", json=new)
    assert (missing.status_code, TC in missing.json()["error"]["message"]) == (400, True)
    assert admin.post("/api/accounts", json={**new, "department": TC}).json()["department"] == TC
    assert admin.get(URL).status_code == 403
    assert admin.post("/api/scans", json={"doc_id": "NS-02", "as_of": AS_OF}).status_code == 403


@pytest.mark.parametrize("change", [{"department": TC}, {"role": "hr"}, {"is_admin": False}])
def test_admin_cannot_widen_or_drop_their_own_rights(site: Site, change: dict) -> None:
    before = site.stored()
    refused = site["quan-tri"].patch("/api/accounts/quan-tri", json=change)
    assert (refused.status_code, refused.json()["error"]["code"]) == (400, "invalid_account")
    assert site.stored() == before
    kept = {"display_name": "Tên khác", "role": "staff", "unit": "", "department": NS, "is_admin": True}
    assert site["quan-tri"].patch("/api/accounts/quan-tri", json=kept).status_code == 200


def test_the_last_admin_stays_and_moving_a_person_ends_their_sessions(site: Site) -> None:
    admin = site["quan-tri"]
    locked = admin.patch("/api/accounts/quan-tri", json={"active": False})
    assert (locked.status_code, locked.json()["error"]["code"]) == (409, "last_admin")

    assert admin.patch("/api/accounts/tc-staff", json={"department": NS}).status_code == 200
    assert site["tc-staff"].get("/api/session").status_code == 401


# Bật, tắt và cấu hình sai


@pytest.fixture
def old_store(tmp_path: Path) -> Settings:
    """Kho dùng trước khi có phòng ban: một HR, một chủ tài liệu, và cột mới chưa tồn tại."""
    settings = Settings(db=str(tmp_path / "cu.db"), auth="password")
    accounts = Accounts(settings.db)
    accounts.add("lan", "Lan", Role.HR, PASSWORD)
    accounts.add("tu", "Tú", Role.DOC_OWNER, PASSWORD, unit=UNIT)
    accounts.close()
    with TestClient(create_app(settings)) as hr:
        sign_in(hr, "lan")
        assert upload(hr, markdown("A-01")).status_code == 200
        assert upload(hr, markdown("KIN", visible_to="hr")).status_code == 200
    with closing(sqlite3.connect(settings.db)) as db, db:
        for column in ("department", "is_admin"):
            db.execute(f"ALTER TABLE accounts DROP COLUMN {column}")
        for table in (
            "department_default",
            "document_departments",
            "department_shares",
            "department_changes",
        ):
            db.execute(f"DROP TABLE {table}")
    return settings


def sign_in(browser: TestClient, name: str) -> TestClient:
    assert browser.post("/api/session", json={"username": name, "password": PASSWORD}).status_code == 200
    return browser


def rights(settings: Settings) -> dict[str, object]:
    """Ai đọc, sửa và quản lý được gì, để so trước và sau khi bật."""
    found: dict[str, object] = {}
    with TestClient(create_app(settings)) as server:
        for name in ("lan", "tu"):
            browser = sign_in(TestClient(server.app), name)
            found[name] = [
                (doc["doc_id"], doc["readable"], doc["can_update"], doc["can_confirm"])
                for doc in browser.get("/api/documents").json()
            ]
            found[f"{name} quản lý"] = browser.get("/api/accounts").status_code
    return found


def test_turning_departments_on_and_off_changes_nobodys_rights(old_store: Settings) -> None:
    before = rights(old_store)
    assert before["lan quản lý"] == 200 and before["tu quản lý"] == 403

    enabled = replace(old_store, departments=NAMES)
    assert rights(enabled) == before
    assert rights(enabled) == before, "khởi động lại không đổi gì"
    assert rights(old_store) == before, "chưa giao gì cho phòng ban khác thì tắt lại được"


def test_turning_off_leaves_nothing_behind(old_store: Settings) -> None:
    enabled = replace(old_store, departments=NAMES)
    with TestClient(create_app(enabled)) as server:
        admin = sign_in(server, "lan")
        body = {"username": "mai", "display_name": "Mai", "role": "staff", "password": PASSWORD}
        assert admin.post("/api/accounts", json={**body, "department": NS}).status_code == 200
        assert upload(admin, markdown("MOI")).json()["document"]["department"]["name"] == NS

    with TestClient(create_app(old_store)) as server:
        hr = sign_in(server, "lan")
        assert {account["department"] for account in hr.get("/api/accounts").json()} == {""}
        assert {doc["department"] for doc in hr.get("/api/documents").json()} == {None}

    other = replace(old_store, departments=(TC, NS))
    with TestClient(create_app(other)) as server:
        hr = sign_in(server, "lan")
        assert {account["department"] for account in hr.get("/api/accounts").json()} == {TC}
        assert {doc["department"]["name"] for doc in hr.get("/api/documents").json()} == {TC}


@pytest.mark.parametrize("move", ["account", "document"])
def test_one_account_or_document_elsewhere_is_enough_to_refuse_turning_off(
    old_store: Settings, move: str
) -> None:
    with TestClient(create_app(replace(old_store, departments=NAMES))) as server:
        admin = sign_in(server, "lan")
        if move == "account":
            changed = admin.patch("/api/accounts/tu", json={"department": TC})
        else:
            changed = admin.put("/api/documents/KIN/department", json={"department": TC, "shared_with": []})
        assert changed.is_success
    for names in ((), (NS,)):
        with pytest.raises(SettingsError, match=TC):
            create_app(replace(old_store, departments=names))


@pytest.mark.parametrize("names", [(), (TC, NS), (NS,), (NS, "CNTT")])
def test_store_with_departments_does_not_open_with_other_settings(
    prepared: Prepared, tmp_path: Path, names: tuple[str, ...]
) -> None:
    settings, _ = prepared
    shutil.copy(settings.db, tmp_path / "kho.db")
    with pytest.raises(SettingsError, match="KG_DEPARTMENTS"):
        create_app(replace(settings, db=str(tmp_path / "kho.db"), departments=names))


def test_departments_need_real_accounts(tmp_path: Path) -> None:
    with pytest.raises(SettingsError, match="KG_AUTH=password"):
        create_app(Settings(db=str(tmp_path / "x.db"), departments=NAMES))


def test_names_are_read_from_the_environment() -> None:
    assert Settings.from_env({}).departments == ()
    assert Settings.from_env({"KG_DEPARTMENTS": " Nhân  sự, Tài chính "}).departments == NAMES
    for wrong in ("Nhân sự,", "Nhân sự, nhân sự"):
        with pytest.raises(SettingsError, match="KG_DEPARTMENTS"):
            Settings.from_env({"KG_DEPARTMENTS": wrong})


def test_command_line_asks_for_department_and_first_admin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "moi.db"
    monkeypatch.setenv("KG_DB", str(db))
    monkeypatch.setenv("KG_DEPARTMENTS", ",".join(NAMES))
    monkeypatch.setattr(accounts_module, "_read_password", lambda _: PASSWORD)
    command = ["add", "lan", "--name", "Lan", "--role", "hr"]

    assert accounts_module.main(command) == 1
    assert "Chọn phòng ban" in capsys.readouterr().err
    assert accounts_module.main([*command, "--department", NS]) == 1
    assert "--admin" in capsys.readouterr().err
    assert accounts_module.main([*command, "--department", NS, "--admin"]) == 0
    create_app(Settings(db=str(db), auth="password", departments=NAMES))

    monkeypatch.delenv("KG_DEPARTMENTS")
    assert accounts_module.main(["add", "tu", "--name", "Tú", "--role", "hr"]) == 1
    assert "KG_DEPARTMENTS" in capsys.readouterr().err


def test_sync_task_names_only_questions_about_shared_documents(site: Site) -> None:
    """Một việc của phòng Tài chính, với một câu hỏi về tài liệu của phòng Nhân sự."""
    site.app.state.service.store.open_sync_task(
        "bot",
        "TC-01",
        date(2027, 1, 4),
        [
            ExposedQuestion.of(f"Q-{name}", "Mấy ngày?", "1 ngày", f"{name}-02, Mục 1")
            for name in ("NS", "TC")
        ],
    )

    def seen(who: str) -> dict | None:
        return next(iter(site[who].get("/api/chat/sync-tasks").json()), None)

    def waive(who: str, key: int, close: bool = False):  # noqa: ANN202
        body = {"note": f"Lý do của {who}", "close_task": close}
        return site[who].post(f"/api/chat/sync-tasks/1/questions/{key}/waiver", json=body)

    theirs, mine = 1, 2
    for who in PEOPLE.keys() - FINANCE:
        assert seen(who) is None
        assert {waive(who, key).status_code for key in (theirs, mine)} == {404}
    for who in FINANCE:
        task = seen(who)
        assert task and [item["id"] for item in task["missing"]] == task["questions"] == ["Q-TC"]
        assert task["missing_elsewhere"] == 1
        assert task["missing"][0]["can_waive"] == (who == "tc-hr"), "tc-chu không phụ trách TC-02"
        assert waive(who, theirs).status_code == 404
        if who != "tc-hr":
            assert waive(who, mine).status_code == 403
    assert waive("tc-hr", mine).json()["closed_at"] is None

    assert site.share("tc-hr", "TC-01", TC, NS).status_code == 204
    task = seen("ns-hr")
    assert task and (task["questions"], task["waivers"], task["missing_elsewhere"]) == (["Q-NS"], [], 0)
    assert waive("ns-hr", theirs).status_code == 409
    assert waive("ns-hr", theirs, close=True).json()["closed_at"]
    closed = seen("tc-hr")
    assert closed and closed["closed_unconfirmed"] and "Lý do của ns-hr" not in str(closed)
