import json
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from knowledgeguard.api import HIDDEN_REASON, create_app
from knowledgeguard.audit import AuditResult, audit
from knowledgeguard.ingest import parse_dir, parse_file
from knowledgeguard.llm_judge import Budget, JudgeError, LLMJudge, LLMReply, LLMRequest
from knowledgeguard.models import (
    TOP_K,
    Alert,
    AlertStatus,
    Chunk,
    DocStatus,
    DocVersion,
    Judge,
    JudgeInput,
    Label,
    ParsedDoc,
    Reading,
    Verdict,
)
from knowledgeguard.outbound import OutboundPolicy
from knowledgeguard.pipeline import ScanError, build_retriever, rescan, scan
from knowledgeguard.rules_judge import RulesJudge
from knowledgeguard.settings import Settings
from knowledgeguard.store import Store

DATA = Path(__file__).parents[1] / "data"
DAY = date(2027, 1, 4)
HANDBOOK = "HB-04@v3#Mục 4.2"
FAQ = "FAQ-HN@v2#Câu 8"
DANANG = "FAQ-DN@v1#Câu 3"
HR = {"X-KG-User": quote("Phòng Nhân sự"), "X-KG-Role": "hr"}
AI_TEAM = {"X-KG-User": "ai", "X-KG-Role": "ai_team"}
STAFF = {"X-KG-User": quote("Nhân viên"), "X-KG-Role": "staff"}


class FakeJudge:
    """Kết luận theo hàm cho trước và nhớ mọi cặp được hỏi. Có `budget` thì mỗi cặp tốn một lần gọi."""

    name = "fake"

    def __init__(self, answer: Callable[[JudgeInput], Verdict], budget: Budget | None = None) -> None:
        self.answer = answer
        self.budget = budget
        self.pairs: list[JudgeInput] = []

    def judge(self, pair: JudgeInput) -> Verdict:
        if self.budget:
            self.budget.reserve(0.0)
        self.pairs.append(pair)
        return self.answer(pair)


class AlwaysCompatible:
    """LLM giả luôn trả lời là không mâu thuẫn."""

    model = "claude-opus-5-6"
    max_tokens = 100

    def __init__(self) -> None:
        self.calls = 0

    def complete(self, request: LLMRequest) -> LLMReply:
        self.calls += 1
        quote = "Nhân viên được gửi xe tối đa 2 ngày mỗi tuần."
        answer = dict.fromkeys(request.schema.model_fields)
        answer |= {"source_quote": quote, "target_quote": quote, "reason": "Như nhau.", "label": "COMPATIBLE"}
        return LLMReply(json.dumps(answer), 100, 10)


def conflict(_: JudgeInput) -> Verdict:
    return Verdict(Label.CONFLICT, "Trái nhau.")


def document(doc_id: str, clauses: dict[str, str], version: str = "v1", **fields: object) -> ParsedDoc:
    defaults = {
        "title": f"Tài liệu {doc_id}",
        "owner": f"Chủ {doc_id}",
        "status": DocStatus.PUBLISHED,
        "effective_from": date(2026, 1, 1),
    }
    info = DocVersion(doc_id=doc_id, version=version, **{**defaults, **fields})
    chunks = tuple(Chunk(doc_id, version, name, name, text) for name, text in clauses.items())
    return ParsedDoc(info, chunks, "\n".join(clauses.values()), Reading("test"))


def parking(doc_id: str, days: int, **fields: object) -> ParsedDoc:
    return document(doc_id, {"Mục 1": f"Nhân viên được gửi xe tối đa {days} ngày mỗi tuần."}, **fields)


def store_of(*docs: ParsedDoc, official: str | None = None) -> Store:
    store = Store(":memory:")
    for doc in docs:
        store.add_document(doc)
    if official:
        store.set_authority(official, "v1", True, "HR")
    return store


@pytest.fixture
def dev() -> Store:
    """Kho dev như lúc giao cho người dùng, chưa ai tải lên hay xác nhận gì."""
    return store_of(*parse_dir(DATA / "docs" / "dev"))


def run(
    store: Store, judge: Judge | None = None, day: date = DAY, budget: Budget | None = None
) -> AuditResult:
    return audit(store, build_retriever(store, day, None), judge or RulesJudge(), day, budget)


def scan_from(store: Store, doc_id: str, day: date = DAY) -> list[Alert]:
    return list(scan(store, build_retriever(store, day, None), RulesJudge(), doc_id, day).alerts)


def sides(alert: Alert) -> tuple[str, str]:
    return alert.source.chunk_id, alert.target.chunk_id


def alerted(result: AuditResult) -> set[frozenset[str]]:
    return {frozenset(sides(alert)) for alert in result.alerts}


def open_alerts(store: Store) -> list[Alert]:
    return store.list_alerts(AlertStatus.PENDING)


def test_contradiction_already_in_the_store_is_found_without_an_upload(dev: Store) -> None:
    result = run(dev)

    [found] = [alert for alert in result.alerts if set(sides(alert)) == {HANDBOOK, FAQ}]
    assert found.verdict.label is Label.CONFLICT
    assert found.verdict.proposed_text is None
    assert "Chưa ai xác nhận bên nào là nguồn chuẩn" in found.verdict.reason
    assert {"Chủ tài liệu Handbook", "Hành chính Hà Nội"} == set(found.assignee.split(" và "))
    assert found.can_approve


def test_rule_for_another_location_stays_compatible(dev: Store) -> None:
    result = run(dev)

    kept = {
        frozenset((item.source.chunk_id, item.target.chunk_id)): item.reason for item in result.compatible
    }
    assert "địa điểm" in kept[frozenset((HANDBOOK, DANANG))]
    assert frozenset((HANDBOOK, DANANG)) not in alerted(result)


def test_every_pair_is_judged_once(dev: Store) -> None:
    judge = FakeJudge(conflict)

    result = run(dev, judge)

    asked = [frozenset((pair.source.chunk_id, pair.target.chunk_id)) for pair in judge.pairs]
    assert len(asked) == len(set(asked)) == result.pairs == result.related_pairs
    assert all(pair.source.doc_id != pair.target.doc_id for pair in judge.pairs)


def test_counts_cover_only_documents_in_force(dev: Store) -> None:
    result = run(dev)

    assert result.documents == 12
    assert {item.doc.doc_id for item in result.skipped} == {"HR-01", "KT-CT", "LV-02-A"}
    reasons = {item.doc.doc_id: item.reason for item in result.skipped}
    assert "31/12/2026" in reasons["HR-01"]
    assert "01/02/2027" in reasons["KT-CT"]


def test_second_run_gives_the_same_alerts_and_no_duplicates(dev: Store) -> None:
    first = run(dev)
    second = run(dev)

    assert second.alerts == first.alerts
    assert len(dev.list_alerts()) == len(first.alerts)


def test_passage_repeating_a_replaced_clause_is_stale_with_a_proposal(dev: Store) -> None:
    dev.add_document(parse_file(DATA / "updates" / "dev" / "HR-02.md"))
    dev.set_authority("HR-02", "v2", True, "HR")

    found = {sides(alert): alert for alert in run(dev).alerts}[("HR-02@v2#Mục 2.1", HANDBOOK)]

    assert found.verdict.label is Label.STALE
    assert "1 ngày/tuần" in (found.verdict.proposed_text or "")
    assert "Chưa ai xác nhận" not in found.verdict.reason


@pytest.mark.parametrize("official", ["A", "B"])
def test_the_confirmed_document_is_the_source(official: str) -> None:
    [alert] = run(store_of(parking("A", 2), parking("B", 3), official=official)).alerts

    assert alert.source.doc_id == official
    assert alert.verdict.proposed_text is not None


def test_alert_from_a_scan_is_reused_whatever_its_direction() -> None:
    store = store_of(parking("A", 2), parking("B", 3))
    [scanned] = scan_from(store, "B")
    assert scanned.source.doc_id == "B"

    [audited] = run(store).alerts

    assert audited.alert_id == scanned.alert_id
    assert len(store.list_alerts()) == 1


def test_confirming_a_source_later_replaces_the_undecided_alert() -> None:
    store = store_of(parking("A", 2), parking("B", 3))
    [before] = run(store).alerts
    assert before.source.doc_id == "A"
    store.set_authority("B", "v1", True, "HR")

    [after] = run(store).alerts

    assert after.source.doc_id == "B"
    assert after.verdict.proposed_text is not None
    assert [alert.alert_id for alert in open_alerts(store)] == [after.alert_id]


def test_next_week_run_updates_the_undecided_alert_and_keeps_its_deadline() -> None:
    store = store_of(parking("A", 2), parking("B", 3))
    [first] = run(store).alerts

    [second] = run(store, day=date(2027, 1, 11)).alerts

    assert second.alert_id == first.alert_id
    assert (second.as_of, second.due_on) == (date(2027, 1, 11), first.due_on)
    assert len(store.list_alerts()) == 1


def test_trying_a_future_date_first_does_not_postpone_the_deadline() -> None:
    store = store_of(parking("A", 2), parking("B", 3))
    run(store, day=date(2027, 3, 1))

    [today] = run(store).alerts

    assert (today.as_of, today.due_on) == (DAY, date(2027, 1, 11))
    assert len(store.list_alerts()) == 1


def test_source_confirmed_before_the_next_run_replaces_the_older_alert() -> None:
    store = store_of(parking("A", 2), parking("B", 3))
    run(store)
    store.set_authority("B", "v1", True, "HR")

    [after] = run(store, day=date(2027, 1, 11)).alerts

    assert after.source.doc_id == "B"
    assert open_alerts(store) == [after]


@pytest.mark.parametrize("decision", [AlertStatus.APPROVED, AlertStatus.VERIFYING])
def test_decided_alert_keeps_its_direction_after_a_source_is_confirmed(decision: AlertStatus) -> None:
    store = store_of(parking("A", 2), parking("B", 3))
    [before] = run(store).alerts
    store.record_decision(before.alert_id, decision, "an")
    store.set_authority("B", "v1", True, "HR")

    [after] = run(store).alerts

    assert (after.alert_id, after.status) == (before.alert_id, decision)
    assert len(store.list_alerts()) == 1


@pytest.mark.parametrize("day", [DAY, date(2027, 2, 1)])
def test_exception_stays_an_exception_in_either_direction(day: date) -> None:
    store = store_of(parking("A", 2), parking("B", 3))
    [scanned] = scan_from(store, "B")
    store.record_decision(scanned.alert_id, AlertStatus.EXCEPTION, "an", "bãi xe riêng")

    [audited] = run(store, day=day).alerts

    assert audited.status is AlertStatus.EXCEPTION
    assert store.decisions(audited.alert_id)[-1].note == "bãi xe riêng"
    assert open_alerts(store) == []


@pytest.mark.parametrize(
    ("fixed", "days", "is_resolved"), [("A", 3, True), ("B", 2, True), ("A", 4, False), ("B", 4, False)]
)
def test_correcting_either_side_settles_an_unconfirmed_conflict(
    fixed: str, days: int, is_resolved: bool
) -> None:
    store = store_of(parking("A", 2), parking("B", 3))
    [found] = run(store).alerts
    store.add_document(parking(fixed, days, version="v2", effective_from=DAY))

    result = rescan(store, RulesJudge(), fixed, DAY)

    assert [alert.alert_id for alert in result.resolved] == ([found.alert_id] if is_resolved else [])
    assert bool(open_alerts(store)) is not is_resolved


def test_correcting_side_that_drops_the_clause_settles_the_conflict() -> None:
    store = store_of(parking("A", 2), parking("B", 3))
    [found] = run(store).alerts
    clauses = {"Mục 2": "Bảo vệ khóa cổng lúc 22 giờ."}
    store.add_document(document("A", clauses, version="v2", effective_from=DAY))

    assert rescan(store, RulesJudge(), "A", DAY).resolved[0].alert_id == found.alert_id


def test_pairs_beyond_the_budget_are_listed_and_the_likely_conflict_comes_first() -> None:
    topics = ("đồng phục", "thẻ ra vào", "phòng họp", "máy in")
    others = [document(f"M{n}", {"Mục 1": f"Nhân viên giữ gìn {topic}."}) for n, topic in enumerate(topics)]
    store = store_of(*others, parking("Y", 2), parking("Z", 3))
    budget = Budget(max_calls=1, max_usd=1, max_seconds=60)

    result = run(store, FakeJudge(conflict, budget), budget=budget)

    assert alerted(result) == {frozenset(("Y@v1#Mục 1", "Z@v1#Mục 1"))}
    assert result.pairs == 1
    assert len(result.unchecked) == result.related_pairs - 1 > 0
    assert all("hết ngân sách" in item.reason for item in result.unchecked)
    [record] = store.list_runs()
    assert (record.kind, record.status) == ("audit", "partial")


def test_run_that_ran_out_of_budget_continues_where_it_stopped() -> None:
    store = store_of(*(parking(name, 2) for name in "ABCD"))
    client = AlwaysCompatible()

    progress = []
    for _ in range(3):
        limit = Budget(max_calls=2, max_usd=1.0, max_seconds=60.0)
        result = run(store, LLMJudge(client, limit, store), budget=limit)
        progress.append((result.pairs, result.out_of_budget))

    assert progress == [(2, True), (4, True), (6, False)]
    assert client.calls == 6


def test_failed_pair_is_shown_locked_and_settled_by_the_next_run() -> None:
    store = store_of(parking("A", 2), parking("B", 2))

    def fail(_: JudgeInput) -> Verdict:
        raise JudgeError("mất mạng")

    failed = run(store, FakeJudge(fail))

    [alert] = failed.alerts
    assert alert.verdict.label is Label.NEEDS_REVIEW
    assert not alert.can_approve
    assert "mất mạng" in alert.problems[0]
    assert failed.pairs == 0
    assert run(store).alerts == ()
    assert open_alerts(store) == []


def test_failed_run_does_not_overwrite_an_alert_that_has_a_conclusion() -> None:
    store = store_of(parking("A", 2), parking("B", 3))
    [before] = run(store).alerts

    def broken(_: JudgeInput) -> Verdict:
        raise JudgeError("mất kết nối")

    [after] = run(store, FakeJudge(broken), day=date(2027, 1, 11)).alerts

    assert after == before
    assert store.list_alerts() == [before]


def test_judge_that_keeps_failing_is_stopped_and_the_rest_is_listed(dev: Store) -> None:
    def fail(_: JudgeInput) -> Verdict:
        raise JudgeError("mất mạng")

    result = run(dev, FakeJudge(fail))

    assert len(result.alerts) == TOP_K
    unreached = [item for item in result.unchecked if "gặp lỗi" in item.reason]
    assert len(unreached) == result.related_pairs - TOP_K


def test_clauses_that_were_never_compared_are_listed() -> None:
    clauses = {
        "Phạm vi": "Tài liệu áp dụng cho nhân viên.",
        "Mục 1": "Nhân viên được gửi xe tối đa 2 ngày mỗi tuần.",
    }
    result = run(store_of(document("A", clauses)))

    assert (result.documents, result.clauses, result.related_pairs) == (1, 1, 0)
    reasons = {item.passage.locator: item.reason for item in result.unchecked}
    assert "Không tìm thấy đoạn liên quan" in reasons["Mục 1"]
    assert "phạm vi" in reasons["Phạm vi"]


def test_date_without_any_document_in_force_is_refused(dev: Store) -> None:
    with pytest.raises(ScanError, match="01/01/2020"):
        run(dev, day=date(2020, 1, 1))

    [record] = dev.list_runs()
    assert record.status == "error"


ALLOWED = OutboundPolicy(frozenset({"anthropic"}))
SECRET = "Nhân viên được gửi xe tối đa 5 ngày mỗi tuần."


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    for name in ("ANTHROPIC_API_KEY", "AWS_BEARER_TOKEN_BEDROCK", "OPENAI_API_KEY", "KG_LLM", "KG_LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)
    with TestClient(create_app(Settings(db=str(tmp_path / "a.db"), today=DAY)), headers=HR) as client:
        store = client.app.state.service.store
        for doc in (parking("A", 2), parking("B", 3)):
            store.add_document(doc)
        info = replace(parking("BOD", 5).version, visible_to=frozenset({"hr"}), title="Chế độ riêng")
        store.add_document(replace(parking("BOD", 5), version=info))
        yield client


def post(client: TestClient, headers: dict[str, str] = HR, as_of: str = "2027-01-04"):  # noqa: ANN201
    return client.post("/api/audits", json={"as_of": as_of}, headers=headers)


def test_api_returns_the_counts_and_every_alert_to_hr(client: TestClient) -> None:
    body = post(client).json()

    assert (body["as_of"], body["judge"]) == ("2027-01-04", "rules")
    assert (body["documents"], body["clauses"], body["pairs"], body["related_pairs"]) == (3, 3, 3, 3)
    assert len(body["alerts"]) == 3
    assert not any(alert["hidden"] for alert in body["alerts"])
    assert SECRET in str(body)


def test_restricted_document_is_hidden_from_other_roles(client: TestClient) -> None:
    for alerts, whole in [
        ((response := post(client, AI_TEAM)).json()["alerts"], response.text),
        ((response := client.get("/api/alerts", headers=STAFF)).json(), response.text),
    ]:
        assert len(alerts) == 3
        assert [alert["hidden"] for alert in alerts].count(True) == 2
        assert SECRET not in whole and "Chế độ riêng" not in whole


def test_unchecked_pairs_hide_the_restricted_side(tmp_path: Path) -> None:
    class Broken:
        model = "fake"
        max_tokens = 1

        def complete(self, _: object) -> object:
            raise JudgeError("mất mạng")

    settings = Settings(db=str(tmp_path / "b.db"), judge="llm", outbound=ALLOWED, today=DAY)
    with TestClient(create_app(settings, Broken()), headers=HR) as client:
        store = client.app.state.service.store
        for n in range(4):
            store.add_document(parking(f"P{n}", 2))
        store.add_document(parking("RIENG", 2, title="Chế độ riêng", visible_to=frozenset({"hr"})))
        response = post(client, AI_TEAM)

    unchecked = response.json()["unchecked"]
    assert any(item["reason"] == HIDDEN_REASON for item in unchecked)
    assert any("của P" in item["reason"] for item in unchecked)
    assert not any("RIENG" in item["reason"] for item in unchecked)
    assert "Chế độ riêng" not in response.text


def test_alert_says_whether_its_source_was_confirmed(client: TestClient) -> None:
    assert {alert["source_official"] for alert in post(client).json()["alerts"]} == {False}

    client.app.state.service.store.set_authority("B", "v1", True, "HR")

    confirmed = {a["source"]["doc_id"]: a["source_official"] for a in post(client).json()["alerts"]}
    assert confirmed == {"B": True, "A": False}


def confirm(client: TestClient, doc_id: str, confirmed: bool = True, **kwargs: object):  # noqa: ANN201
    path = f"/api/documents/{doc_id}/versions/v1/authority"
    return client.put(path, json={"confirmed": confirmed}, **kwargs)


def test_confirming_a_source_from_the_library_and_taking_it_back(client: TestClient) -> None:
    post(client)

    assert confirm(client, "B").json()["confirmed"] is True
    alerts = {a["target"]["doc_id"]: a for a in post(client).json()["alerts"] if a["source"]["doc_id"] == "B"}
    assert alerts["A"]["source_official"] is True
    assert alerts["A"]["proposed_text"] == "Nhân viên được gửi xe tối đa 3 ngày mỗi tuần."

    assert confirm(client, "B", False).json()["confirmed"] is False
    listed = {doc["doc_id"]: doc["confirmed"] for doc in client.get("/api/documents").json()}
    assert listed == {"A": False, "B": False, "BOD": False}


def test_only_hr_and_owners_who_can_read_it_confirm_a_source(client: TestClient) -> None:
    owner = {"X-KG-User": quote("Chủ B"), "X-KG-Role": "doc_owner"}
    stranger = {"X-KG-User": quote("Chủ A"), "X-KG-Role": "doc_owner"}

    assert confirm(client, "B", headers=STAFF).status_code == 403
    assert confirm(client, "B", headers=AI_TEAM).status_code == 403
    assert confirm(client, "BOD", headers=owner).status_code == 403
    assert confirm(client, "B", headers=stranger).status_code == 403
    assert confirm(client, "B", headers={**HR, "X-KG-User": ""}).status_code == 403
    assert confirm(client, "KHONG-CO").status_code == 404
    assert confirm(client, "B", headers=owner).status_code == 200
    assert not client.app.state.service.store.is_authoritative("BOD", "v1")


def test_staff_may_not_start_an_audit(client: TestClient) -> None:
    response = post(client, STAFF)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


def test_audit_alert_can_be_decided_and_compared_on_another_date(client: TestClient) -> None:
    ids = {
        frozenset((alert["source"]["doc_id"], alert["target"]["doc_id"])): alert["alert_id"]
        for alert in post(client).json()["alerts"]
    }
    path = f"/api/alerts/{ids[frozenset('AB')]}"

    evaluated = client.post(f"{path}/evaluate", json={"as_of": "2027-02-01"}).json()
    decided = client.post(f"{path}/decisions", json={"decision": "exception", "note": "bãi riêng"}).json()

    assert evaluated["label"] == "CONFLICT"
    assert decided["status"] == "exception"
    again = {alert["alert_id"]: alert["status"] for alert in post(client).json()["alerts"]}
    assert again[ids[frozenset("AB")]] == "exception"
    assert len(client.get("/api/alerts").json()) == 3


def test_impossible_dates_are_refused(client: TestClient) -> None:
    assert post(client, as_of="mai").status_code == 422
    empty = post(client, as_of="2020-01-01")
    assert empty.status_code == 400
    assert "01/01/2020" in empty.json()["error"]["message"]


def test_library_shows_who_confirmed_a_source_and_when(client: TestClient) -> None:
    owner = {"X-KG-User": quote("Chủ B"), "X-KG-Role": "doc_owner"}
    for headers, confirmed in ((owner, True), (owner, True), (HR, False), (HR, False)):
        assert confirm(client, "B", confirmed, headers=headers).status_code == 200

    changes = client.get("/api/documents/B/versions/v1").json()["document"]["authority_changes"]

    assert [(c["changed_by"], c["confirmed"]) for c in changes] == [("Chủ B", True), ("Phòng Nhân sự", False)]
    assert all(datetime.fromisoformat(c["changed_at"]).tzinfo for c in changes)


def test_history_of_a_hidden_source_stays_hidden(client: TestClient) -> None:
    confirm(client, "BOD")

    [hidden] = [d for d in client.get("/api/documents", headers=STAFF).json() if d["doc_id"] == "BOD"]

    assert hidden["authority_changes"] == []
