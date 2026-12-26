"""Một vấn đề chỉ có một việc mở, dù quét nhiều ngày, và không ai duyệt nhầm bằng chứng đã đổi."""

import sqlite3
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from knowledgeguard.api import create_app
from knowledgeguard.audit import audit
from knowledgeguard.cases import UPCOMING, CaseBook, CaseState
from knowledgeguard.llm_judge import Budget, JudgeError, LLMJudge, LLMReply, LLMRequest, prompt_hash
from knowledgeguard.models import (
    Alert,
    AlertStatus,
    Chunk,
    DocStatus,
    DocVersion,
    Label,
    ParsedDoc,
    Reading,
)
from knowledgeguard.pipeline import OPEN_STATUSES, Lineage, build_retriever, refresh_cases, rescan, scan
from knowledgeguard.rules_judge import RulesJudge
from knowledgeguard.settings import Settings
from knowledgeguard.store import Store, StoreError

OLD_YEAR = date(2026, 1, 1)
NEW_YEAR = date(2027, 1, 1)
BEFORE = date(2026, 12, 28)
DAYS = (date(2027, 1, 4), date(2027, 1, 5), date(2027, 1, 6))
REMOTE = "Nhân viên chính thức khối văn phòng Hà Nội được làm việc từ xa tối đa {} ngày/tuần."
HOME = "Mỗi tuần, người lao động chính thức khối văn phòng Hà Nội làm tại nhà không quá {} ngày/tuần."
PARKING = "Nhân viên được gửi xe tối đa {} ngày mỗi tuần."


def document(doc_id: str, clauses: dict[str, str], version: str = "v1", **fields: object) -> ParsedDoc:
    defaults = {
        "title": f"Tài liệu {doc_id}",
        "owner": f"Chủ {doc_id}",
        "status": DocStatus.PUBLISHED,
        "effective_from": OLD_YEAR if version == "v1" else NEW_YEAR,
    }
    info = DocVersion(doc_id=doc_id, version=version, **{**defaults, **fields})
    chunks = tuple(Chunk(doc_id, version, name, name, text) for name, text in clauses.items())
    return ParsedDoc(info, chunks, "\n".join(clauses.values()), Reading("test"))


def store_of(*docs: ParsedDoc, path: str | Path = ":memory:") -> Store:
    store = Store(path)
    for doc in docs:
        store.add_document(doc)
    return store


def policy_store(*others: ParsedDoc, path: str | Path = ":memory:") -> Store:
    """P-01 cho 2 ngày, P-02 thay thế từ đầu năm 2027 và chỉ cho 1 ngày."""
    old = document("P-01", {"Mục 1": REMOTE.format(2)})
    new = document("P-02", {"Mục 1": REMOTE.format(1)}, effective_from=NEW_YEAR, supersedes="P-01")
    store = store_of(old, new, *others, path=path)
    store.set_authority("P-02", "v1", True, "HR")
    return store


def faq(days: int, version: str = "v1", **fields: object) -> ParsedDoc:
    return document("FAQ", {"Câu 1": REMOTE.format(days)}, version, **fields)


def look(store: Store, day: date, doc_id: str = "P-02") -> list[Alert]:
    return list(scan(store, build_retriever(store, day, None), RulesJudge(), doc_id, day).alerts)


def review(store: Store, day: date) -> list[Alert]:
    return list(audit(store, build_retriever(store, day, None), RulesJudge(), day).alerts)


def recheck(store: Store, day: date, doc_id: str = "FAQ") -> None:
    rescan(store, RulesJudge(), doc_id, day)


def open_alerts(store: Store) -> list[Alert]:
    return [alert for alert in store.list_alerts() if alert.status in OPEN_STATUSES]


def cases(store: Store, today: date | None = None) -> list[CaseState]:
    book = refresh_cases(store, today) if today else CaseBook(store, Lineage(store))
    return list(book.states.values())


def live(store: Store, today: date | None = None) -> list[CaseState]:
    return [state for state in cases(store, today) if state.is_live]


# Quét nhiều ngày


@pytest.mark.parametrize("decision", [None, AlertStatus.APPROVED, AlertStatus.VERIFYING])
def test_three_days_of_scanning_leave_one_open_case(decision: AlertStatus | None) -> None:
    store = policy_store(faq(2))
    [first] = look(store, DAYS[0])
    if decision:
        store.record_decision(first.alert_id, decision, "An")
    for day in DAYS[1:]:
        [again] = look(store, day)
        assert (again.alert_id, again.due_on) == (first.alert_id, first.due_on)

    assert len(open_alerts(store)) == 1
    [case] = cases(store)
    seen = store.observations(case.case_ids)
    assert [item.as_of for item, _ in seen] == list(DAYS)
    assert [run_id for _, run_id in seen] == [1, 2, 3]
    assert (case.due_on, case.status) == (first.due_on, decision or AlertStatus.PENDING)


def test_observation_says_what_was_compared_and_by_whom() -> None:
    store = policy_store(faq(2))
    look(store, DAYS[0])

    [case] = cases(store)
    [(seen, _)] = store.observations(case.case_ids)

    assert (seen.source.chunk_id, seen.target.chunk_id) == ("P-02@v1#Mục 1", "FAQ@v1#Câu 1")
    assert (seen.verdict.label, seen.judge, seen.model, seen.prompt_hash) == (
        Label.STALE,
        "rules",
        None,
        None,
    )
    facts = case.case.facts
    assert (facts.policy, facts.clause, facts.target_doc) == ("P-01", "P-02@v1#Mục 1", "FAQ")
    assert facts.period_from == NEW_YEAR
    assert "Hà Nội" in facts.scope


def test_observation_names_the_model_and_prompt() -> None:
    class Offline:
        model = "claude-opus-5-6"
        max_tokens = 100

        def complete(self, request: LLMRequest) -> LLMReply:
            raise JudgeError("mất mạng")

    store = policy_store(faq(2))
    judge = LLMJudge(Offline(), Budget(1000, 100.0, 60))
    scan(store, build_retriever(store, DAYS[0], None), judge, "P-02", DAYS[0])

    [case] = cases(store)
    [(seen, _)] = store.observations(case.case_ids)

    assert (seen.judge, seen.model, seen.prompt_hash) == ("llm", "claude-opus-5-6", prompt_hash("llm"))
    assert "mất mạng" in seen.problems[0]


def test_an_observation_can_not_be_rewritten(tmp_path: Path) -> None:
    store = policy_store(faq(2), path=tmp_path / "kho.db")
    look(store, DAYS[0])

    with (
        sqlite3.connect(tmp_path / "kho.db") as db,
        pytest.raises(sqlite3.IntegrityError, match="không được"),
    ):
        db.execute("UPDATE observations SET label = 'COMPATIBLE'")


def test_a_run_that_is_repeated_records_each_pair_once() -> None:
    store = policy_store(faq(2))
    look(store, DAYS[0])
    [case] = cases(store)
    [(seen, _)] = store.observations(case.case_ids)

    assert store.add_observation(case.case_id, seen) is None
    assert len(store.observations(case.case_ids)) == 1


def test_approved_conflict_keeps_its_direction_on_a_later_day() -> None:
    store = store_of(document("A", {"Mục 1": PARKING.format(2)}), document("B", {"Mục 1": PARKING.format(3)}))
    [first] = review(store, DAYS[0])
    store.record_decision(first.alert_id, AlertStatus.VERIFYING, "An")
    store.set_authority("B", "v1", True, "HR")

    [again] = review(store, DAYS[1])

    assert again.alert_id == first.alert_id


def test_alert_that_changes_direction_stays_in_its_case() -> None:
    store = store_of(document("A", {"Mục 1": PARKING.format(2)}), document("B", {"Mục 1": PARKING.format(3)}))
    [first] = review(store, DAYS[0])
    store.set_authority("B", "v1", True, "HR")

    [after] = review(store, DAYS[1])

    assert after.source.doc_id == "B" and first.source.doc_id == "A"
    [case] = cases(store)
    assert (case.current, case.due_on) == (after, first.due_on)


def test_two_wrong_passages_of_one_document_are_two_cases() -> None:
    store = policy_store(document("FAQ", {"Câu 1": REMOTE.format(2), "Câu 5": HOME.format(4)}))

    assert len(look(store, DAYS[0])) == len(live(store)) == 2


# Bản sửa vẫn sai


def test_a_fix_that_is_still_wrong_keeps_the_case_its_deadline_and_history() -> None:
    store = policy_store(faq(2))
    [first] = look(store, DAYS[0])
    store.record_decision(first.alert_id, AlertStatus.APPROVED, "An")
    store.add_document(faq(4, "v2"))

    recheck(store, date(2027, 1, 20))

    [case] = cases(store)
    assert (case.current.target.version, case.status) == ("v2", AlertStatus.PENDING)
    assert case.current.due_on == case.due_on == first.due_on
    assert store.decisions(first.alert_id)

    store.add_document(faq(1, "v3", effective_from=date(2027, 1, 2)))
    recheck(store, date(2027, 1, 21))
    [case] = cases(store)
    assert case.status == AlertStatus.RESOLVED
    assert [seen.verdict.label for seen, _ in store.observations(case.case_ids)][-1] is Label.COMPATIBLE


def test_wrong_sentence_moved_word_for_word_stays_in_its_case() -> None:
    store = policy_store(faq(2))
    [first] = look(store, DAYS[0])
    moved = {"Câu 1": REMOTE.format(1), "Câu 9": f"Lưu ý thêm. {REMOTE.format(2)}"}
    store.add_document(document("FAQ", moved, "v2"))

    recheck(store, date(2027, 1, 20))

    [case] = live(store)
    assert (case.current.target.locator, case.due_on) == ("Câu 9", first.due_on)
    assert store.case_links() == []


def rewritten_elsewhere() -> Store:
    """Ca 08: đoạn cũ đã sửa đúng, nhưng bản mới thêm một đoạn khác vẫn trái chính sách."""
    store = policy_store(faq(2))
    look(store, DAYS[0])
    store.add_document(document("FAQ", {"Câu 1": REMOTE.format(1), "Câu 9": HOME.format(4)}, "v2"))
    recheck(store, date(2027, 1, 20))
    return store


def test_another_wrong_passage_in_the_fix_is_suggested_not_merged() -> None:
    store = rewritten_elsewhere()

    first, second = live(store)
    assert [case.current.target.chunk_id for case in (first, second)] == ["FAQ@v1#Câu 1", "FAQ@v2#Câu 9"]
    [link] = store.case_links()
    assert (link.case_id, link.other_id, link.state) == (second.case_id, first.case_id, "suggested")


def test_unchanged_passage_found_later_is_not_suggested() -> None:
    """Đoạn đã có từ bản trước thì không phải do lần sửa tạo ra."""
    store = policy_store(document("FAQ", {"Câu 1": REMOTE.format(2), "Câu 5": "Xem nội quy."}))
    look(store, DAYS[0])
    store.add_document(document("FAQ", {"Câu 1": REMOTE.format(2), "Câu 5": "Xem nội quy."}, "v2"))
    look(store, DAYS[1])

    assert len(live(store)) == 1
    assert store.case_links() == []


# Giai đoạn hiệu lực


def test_two_effective_periods_are_two_cases_and_the_past_one_is_closed() -> None:
    store = store_of(
        document("P", {"Mục 1": REMOTE.format(2)}),
        document("P", {"Mục 1": REMOTE.format(1)}, "v2"),
        faq(3),
    )
    look(store, BEFORE, "P")
    look(store, DAYS[0], "P")

    old, new = live(store, today=BEFORE)
    assert (old.case.facts.period_from, new.case.facts.period_from) == (OLD_YEAR, NEW_YEAR)

    old, new = cases(store, today=DAYS[0])
    assert (old.status, old.case.continued_in) == (AlertStatus.RESOLVED, new.case_id)
    assert (new.status, new.current.source.version) == (AlertStatus.PENDING, "v2")
    assert [case.status for case in cases(store, today=DAYS[1])] == [old.status, new.status]


def test_case_is_closed_when_the_next_period_allows_what_the_document_says() -> None:
    store = store_of(
        document("P", {"Mục 1": REMOTE.format(2)}),
        document("P", {"Mục 1": REMOTE.format(3)}, "v2"),
        faq(3),
    )
    look(store, BEFORE, "P")
    assert look(store, DAYS[0], "P") == []

    assert len(live(store, today=BEFORE)) == 1
    [case] = cases(store, today=DAYS[0])
    assert (case.status, case.case.continued_in) == (AlertStatus.RESOLVED, None)


def test_period_is_not_closed_before_the_new_policy_was_compared() -> None:
    store = store_of(document("P", {"Mục 1": REMOTE.format(2)}), faq(3))
    look(store, BEFORE, "P")
    store.add_document(document("P", {"Mục 1": REMOTE.format(3)}, "v2"))

    assert len(live(store, today=DAYS[0])) == 1


def test_policy_version_that_keeps_the_clause_stays_in_one_case() -> None:
    clauses = {"Mục 1": REMOTE.format(1)}
    store = policy_store(faq(2))
    [first] = look(store, DAYS[0])
    store.add_document(
        document("P-02", clauses | {"Mục 2": "Bổ sung quy trình đăng ký."}, "v2", effective_from=DAYS[1])
    )

    [second] = look(store, DAYS[1])

    assert second.alert_id != first.alert_id
    [case] = live(store, today=DAYS[1])
    assert (case.current, case.due_on, case.open_alerts) == (second, first.due_on, [second])


def test_clause_that_was_dropped_is_another_period_even_with_the_same_two_passages() -> None:
    store = store_of(document("P", {"Mục 1": REMOTE.format(2), "Mục 2": "Khác."}), faq(3))
    [conflict] = look(store, BEFORE, "P")
    store.add_document(document("P", {"Mục 2": "Khác."}, "v2"))

    [question] = look(store, DAYS[0], "P")

    assert (conflict.source, conflict.target) == (question.source, question.target)
    assert conflict.alert_id != question.alert_id
    old, new = cases(store, today=DAYS[0])
    assert (old.status, old.case.continued_in) == (AlertStatus.RESOLVED, new.case_id)
    assert (new.current.verdict.label, new.case.facts.period_from) == (Label.NEEDS_REVIEW, NEW_YEAR)


# Ca 01: tải chính sách trước ngày hiệu lực


def test_policy_loaded_early_is_upcoming_then_active_in_the_same_case() -> None:
    store = policy_store(faq(2))

    assert look(store, BEFORE) == []
    [case] = cases(store, today=BEFORE)
    assert (case.status, case.last.applies_from, case.due_on) == (UPCOMING, NEW_YEAR, None)
    assert store.list_alerts() == []

    [alert] = look(store, NEW_YEAR)
    [active] = cases(store, today=NEW_YEAR)
    assert (active.case_id, active.status, active.current) == (case.case_id, AlertStatus.PENDING, alert)
    assert [seen.applies_from for seen, _ in store.observations(active.case_ids)] == [NEW_YEAR, None]


def test_upcoming_case_ends_when_the_document_is_fixed_in_time() -> None:
    store = policy_store(faq(2))
    look(store, BEFORE)
    store.add_document(faq(1, "v2"))

    look(store, BEFORE)

    assert [case.status for case in cases(store)] == [AlertStatus.RESOLVED]


# Ca 02: hai nguồn cùng thẩm quyền


def test_newer_of_two_equal_sources_is_not_taken_as_the_right_one() -> None:
    store = store_of(
        document("A", {"Mục 1": PARKING.format(2)}),
        document("B", {"Mục 1": PARKING.format(3)}, effective_from=date(2026, 12, 1)),
    )

    [alert] = review(store, DAYS[0])

    assert (alert.verdict.label, alert.verdict.proposed_text) == (Label.CONFLICT, None)
    assert alert.assignee == "Chủ A và Chủ B"
    assert "Chưa ai xác nhận" in alert.verdict.reason


# Ca 03: ngoại lệ có hạn


def excused(store: Store, until: date | None = None, day: date = DAYS[0]) -> str:
    [alert] = [alert for alert in look(store, day) if alert.target.doc_id == "FAQ"]
    store.record_decision(alert.alert_id, AlertStatus.EXCEPTION, "An", "đã ký", "Chi nhánh A", "CV-12", until)
    return alert.alert_id


def test_exception_covers_only_its_own_document_and_reopens_after_its_last_day() -> None:
    other = document("FAQ-B", {"Câu 1": REMOTE.format(2)})
    store = policy_store(faq(2), other)
    alert_id = excused(store, until=date(2027, 3, 31))

    status = {alert.target.doc_id: alert.status for alert in look(store, DAYS[1])}
    assert status == {"FAQ": AlertStatus.EXCEPTION, "FAQ-B": AlertStatus.PENDING}

    def state(today: date) -> CaseState:
        return next(case for case in cases(store, today) if alert_id in case.alerts)

    assert state(date(2027, 3, 31)).status == AlertStatus.EXCEPTION
    reopened = state(date(2027, 4, 1))
    assert (reopened.status, reopened.due_on) == (AlertStatus.PENDING, date(2027, 4, 7))
    assert state(date(2027, 4, 20)).due_on == date(2027, 4, 7)
    [decision] = store.decisions(alert_id)
    assert (decision.scope, decision.basis, decision.expires_on) == (
        "Chi nhánh A",
        "CV-12",
        date(2027, 3, 31),
    )


def test_scan_after_the_last_day_reopens_the_same_alert() -> None:
    store = policy_store(faq(2))
    alert_id = excused(store, until=date(2027, 3, 31))

    [alert] = look(store, date(2027, 4, 1))

    assert (alert.alert_id, alert.status) == (alert_id, AlertStatus.PENDING)
    [again] = look(store, date(2027, 3, 30))
    assert again.status is AlertStatus.EXCEPTION
    assert len(store.decisions(alert_id)) == 1


def test_expired_exception_is_not_carried_to_a_version_that_keeps_the_text() -> None:
    store = policy_store(faq(2))
    excused(store, until=date(2027, 3, 31))
    kept = {"Câu 1": REMOTE.format(2), "Câu 2": "Thêm mục mới."}
    store.add_document(document("FAQ", kept, "v2"))

    assert look(store, date(2027, 3, 31))[0].status is AlertStatus.EXCEPTION
    assert look(store, date(2027, 4, 1))[0].status is AlertStatus.PENDING


def test_exception_without_an_end_stays() -> None:
    store = policy_store(faq(2))
    excused(store)

    assert [case.status for case in cases(store, today=date(2030, 1, 1))] == [AlertStatus.EXCEPTION]


@pytest.mark.parametrize("changed", ["source", "target"])
def test_exception_reopens_in_its_case_when_either_side_is_reworded(changed: str) -> None:
    store = policy_store(faq(2))
    alert_id = excused(store)
    if changed == "source":
        store.add_document(document("P-02", {"Mục 1": REMOTE.format(0)}, "v2", effective_from=DAYS[1]))
    else:
        store.add_document(faq(5, "v2", effective_from=DAYS[1]))

    [before] = cases(store, today=DAYS[0])
    assert before.status == AlertStatus.EXCEPTION
    [case] = cases(store, today=DAYS[1])
    assert case.status == AlertStatus.PENDING

    look(store, DAYS[1])
    [case] = cases(store, today=DAYS[1])
    assert case.status == AlertStatus.PENDING
    assert getattr(case.current, changed).version == "v2"
    assert [d.note for d in store.decisions(alert_id)] == ["đã ký"]


# Kho cũ


def forget_cases(path: Path) -> None:
    """Đưa kho về dạng có từ trước khi có vụ việc."""
    with sqlite3.connect(path) as db:
        for table in ("case_links", "observations", "cases"):
            db.execute(f"DROP TABLE {table}")
        db.execute("DROP INDEX runs_by_key")
        db.execute("ALTER TABLE runs DROP COLUMN run_key")
        for column in ("scope", "basis", "expires_on"):
            db.execute(f"ALTER TABLE decisions DROP COLUMN {column}")


def test_older_store_gets_its_cases_once(tmp_path: Path) -> None:
    path = tmp_path / "kho.db"
    store = policy_store(faq(2), document("HB", {"Mục 1": REMOTE.format(3)}), path=path)
    alerts = look(store, DAYS[0])
    store.record_decision(alerts[0].alert_id, AlertStatus.APPROVED, "An")
    # Bản cũ tạo thêm một cảnh báo khi quét lại cặp đã duyệt vào ngày khác.
    store.save_alert(Alert(**{**vars(alerts[0]), "alert_id": "KG-lap", "as_of": DAYS[1]}))
    store.close()
    forget_cases(path)

    for _ in range(3):
        store = Store(path)
        found = cases(store)
        assert [sorted(case.alerts) for case in found] == [
            sorted([alerts[0].alert_id, "KG-lap"]),
            [alerts[1].alert_id],
        ]
        assert [case.current.alert_id for case in found] == [alert.alert_id for alert in alerts]
        assert sum(len(store.observations(case.case_ids)) for case in found) == 3
        store.close()


def test_failed_upgrade_leaves_nothing_behind(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "kho.db"
    store = policy_store(faq(2), document("HB", {"Mục 1": REMOTE.format(3)}), path=path)
    look(store, DAYS[0])
    store.close()
    forget_cases(path)
    store, add = Store(path), Store.add_observation
    added = []

    def stop_halfway(self: Store, *args: object) -> int | None:
        if added:
            raise StoreError("mất điện")
        added.append(args)
        return add(self, *args)

    monkeypatch.setattr(Store, "add_observation", stop_halfway)
    with pytest.raises(StoreError, match="mất điện"):
        cases(store)
    assert (store.cases(), store.sightings()) == ([], [])

    monkeypatch.undo()
    assert len(cases(store)) == 2


# Qua API: quyền xem, duyệt đúng bản, gộp vụ việc, tổng quan

HR = {"X-KG-User": quote("Phòng Nhân sự"), "X-KG-Role": "hr"}
STAFF = {"X-KG-User": quote("Nhân viên"), "X-KG-Role": "staff"}
AS_OF = "2027-01-04"
TODAY = date(2027, 1, 5)


def markdown(
    doc_id: str, clauses: dict[str, str], version: str = "v1", starts: str = "2026-01-01", **fields: str
) -> str:
    meta = {"id": doc_id, "version": version, "title": f"Tài liệu {doc_id}", "owner": f"Chủ {doc_id}"}
    meta |= {"status": "published", "effective_from": starts, "effective_to": "", "supersedes": "", **fields}
    head = "\n".join(f"{key}: {value}" for key, value in meta.items())
    body = "\n\n".join(f"## {name}. Hạn mức\n\n{text}" for name, text in clauses.items())
    return f"---\n{head}\n---\n\n{body}\n"


class Site:
    """API thật trên một kho tạm. Đổi `today` là khởi động lại máy chủ vào ngày khác."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self.client: TestClient
        self.open(TODAY)

    def open(self, today: date) -> None:
        self.client = TestClient(create_app(Settings(db=str(self._path), today=today)), headers=HR)

    def add(self, *texts: str, authoritative: bool = False) -> None:
        for text in texts:
            data = {"authoritative": str(authoritative).lower()}
            files = {"file": ("x.md", text.encode(), "text/markdown")}
            response = self.client.post("/api/documents", files=files, data=data)
            assert response.status_code == 200, response.text

    def scan(self, doc_id: str = "P-02", as_of: str = AS_OF) -> list[dict]:
        response = self.client.post("/api/scans", json={"doc_id": doc_id, "as_of": as_of})
        assert response.status_code == 200, response.text
        return response.json()["alerts"]

    def cases(self, **kwargs: object) -> list[dict]:
        return self.client.get("/api/cases", **kwargs).json()

    def case(self, case_id: str, **kwargs: object) -> dict:
        return self.client.get(f"/api/cases/{case_id}", **kwargs).json()

    def decide(self, alert: dict, decision: str = "approve", **body: object):  # noqa: ANN201
        url = f"/api/alerts/{alert['alert_id']}/decisions"
        return self.client.post(url, json={"decision": decision, **body})


@pytest.fixture
def site(tmp_path: Path) -> Iterator[Site]:
    site = Site(tmp_path / "kho.db")
    site.add(markdown("P-01", {"Mục 1": REMOTE.format(2)}))
    new = markdown("P-02", {"Mục 1": REMOTE.format(1)}, starts="2027-01-01", supersedes="P-01")
    site.add(new, authoritative=True)
    site.add(markdown("FAQ", {"Câu 1": REMOTE.format(2)}))
    yield site


def refusal(response) -> tuple[int, str]:  # noqa: ANN001
    return response.status_code, response.json()["error"]["code"]


def test_decision_on_a_replaced_version_is_refused_and_nothing_is_recorded(site: Site) -> None:
    """Ca 04: người duyệt mở bản v1, trong lúc đó xuất hiện bản v2."""
    [alert] = site.scan()
    site.add(markdown("FAQ", {"Câu 1": REMOTE.format(3)}, "v2", starts="2027-01-02"))

    refused = site.decide(alert, evidence=alert["evidence"])

    assert refusal(refused) == (409, "evidence_changed")
    message = refused.json()["error"]["message"]
    assert "FAQ v2" in message and "Kiểm tra lại cảnh báo của FAQ" in message
    shown = site.client.get(f"/api/alerts/{alert['alert_id']}").json()
    assert (shown["decisions"], shown["status"]) == ([], "pending")
    assert shown["outdated"] == [{"side": "target", "doc_id": "FAQ", "version": "v2"}]

    site.client.post("/api/rescans", json={"doc_id": "FAQ", "as_of": AS_OF})
    [case] = site.cases()
    assert case["alert"]["target"]["version"] == "v2"
    assert site.decide(case["alert"], evidence=case["alert"]["evidence"]).status_code == 200


def test_decision_is_refused_when_the_policy_changed_and_scanning_settles_it(site: Site) -> None:
    [alert] = site.scan()
    site.add(
        markdown("P-02", {"Mục 1": REMOTE.format(3)}, "v2", "2027-01-02", supersedes="P-01"),
        authoritative=True,
    )

    refused = site.decide(alert, evidence=alert["evidence"])

    assert refusal(refused) == (409, "evidence_changed")
    assert "Quét kho theo P-02" in refused.json()["error"]["message"]
    [again] = site.scan()
    open_cases = [case for case in site.cases() if case["status"] == "pending"]
    assert [case["alert"]["alert_id"] for case in open_cases] == [again["alert_id"]]


def test_version_that_does_not_apply_yet_does_not_block_a_decision(site: Site) -> None:
    [alert] = site.scan()
    site.add(markdown("FAQ", {"Câu 1": REMOTE.format(1)}, "v2", starts="2027-06-01"))

    assert site.decide(alert, evidence=alert["evidence"]).status_code == 200


def test_question_about_a_dropped_clause_can_be_decided(site: Site) -> None:
    """Nguồn ở đây là điều khoản đã bị bỏ, nên bản chính sách mới không làm cảnh báo lỗi thời."""
    site.add(markdown("P-02", {"Mục 7": "Quy định khác."}, "v2", "2027-01-02", supersedes="P-01"))
    [alert] = [alert for alert in site.scan() if alert["source"]["locator"] == "Mục 1"]

    assert alert["outdated"] == []
    assert site.decide(alert, "verify", evidence=alert["evidence"]).status_code == 200


def unconfirmed_conflict(site: Site) -> dict:
    site.add(markdown("A", {"Mục 1": PARKING.format(2)}), markdown("B", {"Mục 1": PARKING.format(3)}))
    found = site.client.post("/api/audits", json={"as_of": AS_OF}).json()["alerts"]
    return next(alert for alert in found if alert["target"]["doc_id"] == "B")


def test_decision_needs_the_evidence_that_was_read(site: Site) -> None:
    """Xác nhận nguồn chuẩn làm cảnh báo có thêm câu thay thế mà người duyệt chưa đọc."""
    alert = unconfirmed_conflict(site)
    assert alert["proposed_text"] is None
    site.client.put("/api/documents/A/versions/v1/authority", json={"confirmed": True})
    found = site.client.post("/api/audits", json={"as_of": AS_OF}).json()["alerts"]
    [updated] = [item for item in found if item["alert_id"] == alert["alert_id"]]
    assert updated["proposed_text"] and updated["evidence"] != alert["evidence"]

    assert refusal(site.decide(alert, evidence=alert["evidence"])) == (409, "evidence_changed")
    assert refusal(site.decide(alert)) == (409, "evidence_changed")
    assert site.decide(alert, evidence=updated["evidence"]).status_code == 200


def test_older_client_may_decide_while_the_evidence_never_changed(site: Site) -> None:
    [alert] = site.scan()
    site.scan(as_of="2027-01-05")

    assert site.decide(alert).status_code == 200


def test_exception_terms_reach_the_viewer_and_the_report(site: Site) -> None:
    [alert] = site.scan()
    terms = {"scope": "Chi nhánh A", "basis": "CV-12", "expires_on": "2027-03-31"}

    assert refusal(site.decide(alert, "verify", expires_on="2027-03-31")) == (400, "invalid_decision")
    late = site.decide(alert, "exception", expires_on="2027-01-04")
    assert refusal(late) == (400, "invalid_decision")
    decided = site.decide(alert, "exception", evidence=alert["evidence"], **terms).json()

    assert {name: decided["decisions"][-1][name] for name in terms} == terms
    assert site.client.get("/api/overview").json()["unfinished"] == 0

    site.open(date(2027, 4, 1))
    overview = site.client.get("/api/overview").json()
    assert (overview["unfinished"], overview["statuses"]["exception"]) == (1, 0)
    assert site.decide(alert, "exception").json()["status"] == "exception"


def test_same_exception_given_again_after_it_was_reopened_is_recorded(site: Site) -> None:
    [alert] = site.scan()
    given = {"note": "đã ký", "expires_on": "2027-03-31"}
    site.decide(alert, "exception", **given)
    [reopened] = site.scan(as_of="2027-04-01")
    assert reopened["status"] == "pending"

    again = site.decide(reopened, "exception", evidence=reopened["evidence"], **given).json()

    assert (again["status"], len(again["decisions"])) == ("exception", 2)


def test_older_store_has_its_cases_as_soon_as_the_server_starts(tmp_path: Path) -> None:
    path = tmp_path / "kho.db"
    store = policy_store(faq(2), path=path)
    look(store, DAYS[0])
    store.close()
    forget_cases(path)

    create_app(Settings(db=str(path), today=TODAY))

    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM observations").fetchone() == (1,)


def test_overview_counts_a_problem_once_and_lists_what_is_coming(site: Site) -> None:
    site.scan()
    site.add(markdown("FAQ", {"Câu 1": REMOTE.format(3)}, "v2", starts="2027-01-02"))
    site.client.post("/api/rescans", json={"doc_id": "FAQ", "as_of": AS_OF})
    site.add(
        markdown("P-02", {"Mục 1": REMOTE.format(0)}, "v2", "2027-02-01", supersedes="P-01"),
        markdown("HB", {"Mục 1": REMOTE.format(1)}),
        authoritative=False,
    )
    site.scan()

    overview = site.client.get("/api/overview").json()

    assert len(site.client.get("/api/alerts?status=pending").json()) == 2
    assert (overview["unfinished"], overview["statuses"]["pending"], overview["upcoming"]) == (1, 1, 1)
    [coming] = site.cases(params={"status": "upcoming"})
    assert (coming["target"]["doc_id"], coming["applies_from"], coming["needs_check"]) == (
        "HB",
        "2027-02-01",
        False,
    )
    site.open(date(2027, 2, 1))
    assert site.cases(params={"status": "upcoming"})[0]["needs_check"] is True


def fix_with_another_mistake(site: Site) -> tuple[dict, dict]:
    site.scan()
    clauses = {"Câu 1": REMOTE.format(1), "Câu 9": HOME.format(4)}
    site.add(markdown("FAQ", clauses, "v2", starts="2027-01-02"))
    site.client.post("/api/rescans", json={"doc_id": "FAQ", "as_of": "2027-01-20"})
    by_place = {case["target"]["locator"]: case for case in site.cases()}
    return by_place["Câu 1"], by_place["Câu 9"]


def test_reviewer_joins_two_cases_and_can_take_it_back(site: Site) -> None:
    """Ca 08: sửa đúng đoạn cũ nhưng thêm đoạn khác trái chính sách."""
    first, second = fix_with_another_mistake(site)
    [link] = second["links"]
    assert (link["state"], link["passage"]["locator"], link["can_decide"]) == ("suggested", "Câu 1", True)
    assert first["links"][0]["passage"]["locator"] == "Câu 9"
    assert second["due_on"] > first["due_on"]
    url, other = f"/api/cases/{link['case_id']}/links", {"other_id": link["other_id"]}

    assert site.client.post(url, json=other | {"same": True}, headers=STAFF).status_code == 403
    joined = site.client.post(url, json=other | {"same": True}).json()

    [case] = site.cases()
    assert joined["case_id"] == case["case_id"] == first["case_id"]
    assert (case["target"]["locator"], case["due_on"]) == ("Câu 9", first["due_on"])
    assert case["links"][0]["state"] == "linked"
    assert site.client.get("/api/overview").json()["unfinished"] == 1

    site.client.post(url, json=other | {"same": False})
    assert {case["case_id"] for case in site.cases()} == {first["case_id"], second["case_id"]}
    assert all(case["links"] == [] for case in site.cases())


def test_history_hides_what_the_viewer_may_not_read(site: Site) -> None:
    """Bản v1 chỉ HR xem được, bản v2 thì mọi người. Lịch sử không được mở lại nội dung bản v1."""
    secret = "Riêng tổ trực đêm."
    open_to_all = "hr, doc_owner, ai_team, staff"
    site.add(markdown("NB", {"Câu 1": f"{REMOTE.format(2)} {secret}"}, visible_to="hr"))
    alert = next(alert for alert in site.scan() if alert["target"]["doc_id"] == "NB")
    note = {"scope": "Tổ kín", "basis": "Căn cứ kín", "note": "Ghi chú kín"}
    site.decide(alert, "exception", evidence=alert["evidence"], **note)
    site.add(
        markdown("NB", {"Câu 1": REMOTE.format(3)}, "v2", "2027-01-02", visible_to=open_to_all),
    )
    site.scan()

    [case] = [case for case in site.cases(headers=STAFF) if case["target"]["doc_id"] == "NB"]
    assert (case["hidden"], case["alert"]["target"]["version"]) == (False, "v2")
    shown = site.client.get(f"/api/cases/{case['case_id']}", headers=STAFF)
    history = shown.json()["history"]

    assert [item["hidden"] for item in history["observations"]] == [True, False]
    assert history["observations"][0]["target"]["locator"] is None
    [decision] = history["decisions"]
    assert (decision["hidden"], decision["note"], decision["scope"]) == (True, "", "")
    for text in (secret, "kín"):
        assert text not in shown.text
    assert secret in site.client.get(f"/api/cases/{case['case_id']}").text


def test_unknown_case_is_a_clear_error(site: Site) -> None:
    assert refusal(site.client.get("/api/cases/VV-x")) == (404, "not_found")
