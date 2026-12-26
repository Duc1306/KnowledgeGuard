from collections.abc import Callable
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from knowledgeguard.ingest import parse_dir, parse_file
from knowledgeguard.llm_judge import BudgetExceeded, JudgeError
from knowledgeguard.models import (
    AlertStatus,
    Candidate,
    Chunk,
    DocStatus,
    DocVersion,
    JudgeInput,
    Label,
    ParsedDoc,
    Reading,
    Verdict,
)
from knowledgeguard.pipeline import (
    MAX_CANDIDATES,
    Finding,
    ScanError,
    ScanResult,
    add_working_days,
    build_retriever,
    evaluate,
    rescan,
    scan,
)
from knowledgeguard.rules_judge import RulesJudge
from knowledgeguard.store import Store

DATA = Path(__file__).parents[1] / "data"
AFTER = date(2027, 1, 4)
BEFORE = date(2026, 12, 23)
LIMIT = "HR-02@v2#Mục 2.1"
OLD_LIMIT = "HR-01@v1#Mục 2"
HANDBOOK = "HB-04@v3#Mục 4.2"
FAQ = "FAQ-HN@v2#Câu 8"
ONBOARDING = "OB-REMOTE@v1#Trang 2"
DANANG = "FAQ-DN@v1#Câu 3"


class FakeJudge:
    name = "fake"

    def __init__(self, answer: Callable[[JudgeInput], Verdict]) -> None:
        self.answer = answer
        self.pairs: list[JudgeInput] = []

    def judge(self, pair: JudgeInput) -> Verdict:
        self.pairs.append(pair)
        return self.answer(pair)


def compatible(_: JudgeInput) -> Verdict:
    return Verdict(Label.COMPATIBLE, "Không trái nhau.")


def document(doc_id: str, clauses: dict[str, str], version: str = "v1", **fields: object) -> ParsedDoc:
    defaults = {
        "title": f"Tài liệu {doc_id}",
        "owner": f"Chủ {doc_id}",
        "status": DocStatus.PUBLISHED,
        "effective_from": date(2026, 1, 1),
    }
    info = DocVersion(doc_id=doc_id, version=version, **{**defaults, **fields})
    chunks = tuple(Chunk(doc_id, version, name, name, quote) for name, quote in clauses.items())
    return ParsedDoc(info, chunks, "\n".join(clauses.values()), Reading("test"))


@pytest.fixture
def store() -> Store:
    """Kho dev sau khi HR tải HR-02 lên và xác nhận đây là nguồn chuẩn."""
    store = Store(":memory:")
    for doc in parse_dir(DATA / "docs" / "dev"):
        store.add_document(doc)
    store.add_document(parse_file(DATA / "updates" / "dev" / "HR-02.md"))
    store.set_authority("HR-02", "v2", True, "HR")
    return store


def run(store: Store, as_of: date = AFTER, judge: object = None, doc_id: str = "HR-02") -> ScanResult:
    return scan(store, build_retriever(store, as_of, None), judge or RulesJudge(), doc_id, as_of)


def labels(result: ScanResult) -> dict[str, Label]:
    return {alert.target.chunk_id: alert.verdict.label for alert in result.alerts}


def targets(findings: tuple[Finding, ...]) -> dict[str, Finding]:
    return {finding.target.chunk_id: finding for finding in findings}


def test_prd_story_after_the_policy_takes_effect(store: Store) -> None:
    result = run(store)

    assert labels(result) == {
        HANDBOOK: Label.STALE,
        FAQ: Label.CONFLICT,
        ONBOARDING: Label.NEEDS_REVIEW,
    }
    assert DANANG in targets(result.compatible)
    handbook = result.alerts[0]
    assert handbook.source.chunk_id == LIMIT
    assert handbook.verdict.proposed_text == (
        "Nhân viên chính thức khối văn phòng Hà Nội được làm việc từ xa tối đa 1 ngày/tuần."
    )
    assert (handbook.assignee, handbook.due_on) == ("Chủ tài liệu Handbook", date(2027, 1, 11))
    assert result.alerts[2].assignee == "Nhóm Onboarding"
    assert result.upcoming == ()


def test_superseded_clause_is_kept_because_it_expired(store: Store) -> None:
    kept = targets(run(store).compatible)

    assert "31/12/2026" in kept[OLD_LIMIT].reason


@pytest.mark.parametrize(("days", "group"), [(2, "compatible"), (3, "upcoming")])
def test_document_that_has_not_started_is_listed_with_its_date(days: int, group: str) -> None:
    store = Store(":memory:")
    text = "Nhân viên được gửi xe tối đa {} ngày mỗi tuần."
    store.add_document(document("P", {"Mục 1": text.format(2)}))
    store.add_document(document("N", {"Mục 1": text.format(days)}, effective_from=date(2027, 6, 1)))

    result = run(store, doc_id="P")

    assert result.alerts == ()
    assert "01/06/2027" in targets(getattr(result, group))["N@v1#Mục 1"].reason


def test_before_the_effective_date_old_text_is_only_a_reminder(store: Store) -> None:
    result = run(store, BEFORE)

    assert labels(result) == {FAQ: Label.CONFLICT, ONBOARDING: Label.NEEDS_REVIEW}
    assert {alert.source.chunk_id for alert in result.alerts} == {OLD_LIMIT}
    reminder = targets(result.upcoming)[HANDBOOK]
    assert reminder.source.chunk_id == LIMIT
    assert "01/01/2027" in reminder.reason
    assert DANANG in targets(result.compatible)


def test_running_twice_changes_nothing(store: Store) -> None:
    first = run(store)
    second = run(store)

    assert second.alerts == first.alerts
    assert len(store.list_alerts()) == 3


def test_rescanning_keeps_a_human_decision(store: Store) -> None:
    alert = run(store).alerts[0]
    store.record_decision(alert.alert_id, AlertStatus.APPROVED, "an")

    assert run(store).alerts[0].status is AlertStatus.APPROVED


def test_judge_failing_on_one_pair_is_reported_and_others_continue(store: Store) -> None:
    def answer(pair: JudgeInput) -> Verdict:
        if pair.target.chunk_id == HANDBOOK:
            raise JudgeError("hết giờ")
        return RulesJudge().judge(pair)

    result = run(store, judge=FakeJudge(answer))

    assert labels(result)[FAQ] is Label.CONFLICT
    [failed] = [alert for alert in result.alerts if alert.target.chunk_id == HANDBOOK]
    assert failed.verdict.label is Label.NEEDS_REVIEW
    assert not failed.can_approve
    assert "hết giờ" in failed.problems[0]
    [record] = store.list_runs()
    assert record.status == "partial"
    assert HANDBOOK in (record.error or "")


def test_failed_pair_gets_its_real_verdict_on_the_next_scan(store: Store) -> None:
    def fail(_: JudgeInput) -> Verdict:
        raise JudgeError("mất mạng")

    failed = run(store, judge=FakeJudge(fail))
    assert set(labels(failed).values()) == {Label.NEEDS_REVIEW}

    assert labels(run(store))[HANDBOOK] is Label.STALE
    open_alerts = {alert.target.chunk_id for alert in store.list_alerts(AlertStatus.PENDING)}
    assert open_alerts == {HANDBOOK, FAQ, ONBOARDING}


def test_judge_that_always_wants_more_context_is_stopped(store: Store) -> None:
    judge = FakeJudge(lambda _: Verdict(Label.COMPATIBLE, "tạm", context_query="phạm vi áp dụng"))

    result = run(store, judge=judge)

    asked = [
        pair.can_request_context
        for pair in judge.pairs
        if (pair.source.chunk_id, pair.target.chunk_id) == (LIMIT, HANDBOOK)
    ]
    assert asked == [True, True, False]
    assert labels(result)[HANDBOOK] is Label.NEEDS_REVIEW


def test_context_comes_from_the_two_documents(store: Store) -> None:
    seen: list[JudgeInput] = []

    def answer(pair: JudgeInput) -> Verdict:
        if pair.target.chunk_id == HANDBOOK and not pair.context:
            return Verdict(
                Label.NEEDS_REVIEW, "?", question="?", ask="?", context_query="quy định riêng Đà Nẵng"
            )
        seen.append(pair)
        return compatible(pair)

    run(store, judge=FakeJudge(answer))

    [pair] = [pair for pair in seen if pair.target.chunk_id == HANDBOOK]
    found = {chunk.chunk_id for chunk in pair.context}
    assert {"HR-02@v2#Mục 1", "HB-04@v3#Mục 4.4"} <= found
    assert {chunk.doc_id for chunk in pair.context} == {"HR-02", "HB-04"}


@pytest.mark.parametrize(("visible_to", "is_read"), [(frozenset(), True), (frozenset({"hr"}), False)])
def test_cited_appendix_is_read_only_when_no_more_restricted(
    visible_to: frozenset[str], is_read: bool
) -> None:
    store = Store(":memory:")
    policy = {"Mục 1": "Nhân viên được gửi xe tối đa 2 ngày mỗi tuần."}
    store.add_document(document("P", policy))
    note = {"Mục 1": "Gửi xe tối đa 3 ngày mỗi tuần.", "Mục 2": "Xem thêm phụ lục P-A."}
    store.add_document(document("N", note))
    store.add_document(document("P-A", {"Mục 1": "Gửi xe cho nhóm trực ca."}, visible_to=visible_to))
    judge = FakeJudge(
        lambda pair: Verdict(
            Label.COMPATIBLE, "tạm", context_query="nhóm trực ca" if not pair.context else None
        )
    )

    run(store, judge=judge, doc_id="P")

    context = {chunk.doc_id for pair in judge.pairs if pair.target.doc_id == "N" for chunk in pair.context}
    assert ("P-A" in context) is is_read


def test_quote_that_is_not_in_the_store_blocks_approval(store: Store) -> None:
    class TamperingRetriever:
        def search(self, query: str, k: int, exclude_docs: frozenset[str]) -> list[Candidate]:
            chunk = store.get_chunk(HANDBOOK)
            assert chunk is not None
            return [Candidate(replace(chunk, quote=chunk.quote.replace("2 ngày", "4 ngày")), 1.0)]

    alerts = scan(store, TamperingRetriever(), RulesJudge(), "HR-02", AFTER).alerts

    assert LIMIT in {alert.source.chunk_id for alert in alerts}
    for alert in alerts:
        assert not alert.can_approve
        assert "HB-04" in alert.problems[0]


def test_unconfirmed_source_gives_no_replacement_text() -> None:
    store = Store(":memory:")
    for doc in parse_dir(DATA / "docs" / "dev"):
        store.add_document(doc)
    store.add_document(parse_file(DATA / "updates" / "dev" / "HR-02.md"))

    result = run(store)

    assert labels(result)[HANDBOOK] is Label.STALE
    assert {alert.verdict.proposed_text for alert in result.alerts} == {None}


def test_conflict_between_two_policies_goes_to_both_owners() -> None:
    store = Store(":memory:")
    text = "Nhân viên được gửi xe miễn phí tối đa {} ngày mỗi tuần."
    store.add_document(document("P1", {"Mục 1": text.format(2)}, title="Quy định gửi xe"))
    store.add_document(document("P2", {"Mục 1": text.format(4)}, title="Quy định khu văn phòng"))
    store.set_authority("P1", "v1", True, "HR")

    [alert] = run(store, doc_id="P1").alerts

    assert alert.verdict.label is Label.CONFLICT
    assert alert.assignee == "Chủ P1 và Chủ P2"
    assert alert.verdict.proposed_text is None


def removed_clause_store(starts: date) -> Store:
    store = Store(":memory:")
    parking = "Công ty hỗ trợ tiền gửi xe 200.000 đồng mỗi tháng."
    old = document("P1", {"Mục 1": "Đi làm muộn tối đa 15 phút.", "Mục 2": parking})
    new = document("P2", {"Mục 1": "Đi làm muộn tối đa 10 phút."}, supersedes="P1", effective_from=starts)
    faq = {"Câu 1": "Nhân viên được công ty hỗ trợ tiền gửi xe 200.000 đồng mỗi tháng."}
    for doc in (old, new, document("FAQ", faq)):
        store.add_document(doc)
    return store


def test_passage_repeating_a_removed_clause_goes_to_the_policy_owner() -> None:
    [alert] = run(removed_clause_store(date(2027, 1, 1)), doc_id="P2").alerts

    assert (alert.source.chunk_id, alert.target.chunk_id) == ("P1@v1#Mục 2", "FAQ@v1#Câu 1")
    assert alert.verdict.label is Label.NEEDS_REVIEW
    assert (alert.assignee, alert.verdict.ask) == ("Chủ P2", "Chủ P2")
    assert alert.problems == ()


def test_removed_clause_is_only_a_reminder_before_the_policy_starts() -> None:
    result = run(removed_clause_store(date(2027, 1, 1)), BEFORE, doc_id="P2")

    assert result.alerts == ()
    assert "FAQ@v1#Câu 1" in targets(result.upcoming)


def test_evaluating_another_date_uses_the_standard_of_that_date(store: Store) -> None:
    alert = run(store).alerts[0]
    saved = store.list_alerts()

    earlier = evaluate(store, RulesJudge(), alert, BEFORE)

    assert earlier.source.chunk_id == OLD_LIMIT
    assert earlier.verdict.label is Label.COMPATIBLE
    assert earlier.upcoming
    same_day = evaluate(store, RulesJudge(), alert, AFTER)
    assert (same_day.source.chunk_id, same_day.verdict.label) == (LIMIT, Label.STALE)
    assert store.list_alerts() == saved


def test_alert_raised_before_the_change_moves_to_the_new_standard(store: Store) -> None:
    [alert] = [a for a in run(store, BEFORE).alerts if a.target.chunk_id == FAQ]

    later = evaluate(store, RulesJudge(), alert, AFTER)

    assert (later.source.chunk_id, later.verdict.label) == (LIMIT, Label.CONFLICT)


def test_rescan_resolves_only_the_fixed_document(store: Store) -> None:
    run(store)
    store.add_document(parse_file(DATA / "fixes" / "dev" / "HB-04.md"))

    result = rescan(store, RulesJudge(), "HB-04", AFTER)

    assert [alert.target.chunk_id for alert in result.resolved] == [HANDBOOK]
    assert result.remaining == ()
    statuses = {alert.target.chunk_id: alert.status for alert in store.list_alerts()}
    assert statuses == {
        HANDBOOK: AlertStatus.RESOLVED,
        FAQ: AlertStatus.PENDING,
        ONBOARDING: AlertStatus.PENDING,
    }
    again = rescan(store, RulesJudge(), "HB-04", AFTER)
    assert (again.resolved, again.remaining) == ((), ())
    assert HANDBOOK not in labels(run(store))


def test_rescan_without_a_new_version_resolves_nothing(store: Store) -> None:
    run(store)

    result = rescan(store, FakeJudge(compatible), "HB-04", AFTER)

    assert result.resolved == ()
    assert [alert.target.chunk_id for alert in result.remaining] == [HANDBOOK]


def test_rescan_keeps_the_alert_when_the_new_version_is_still_wrong(store: Store) -> None:
    run(store)
    fixed = parse_file(DATA / "fixes" / "dev" / "HB-04.md")
    wrong = tuple(replace(c, quote=c.quote.replace("1 ngày/tuần", "4 ngày/tuần")) for c in fixed.chunks)
    store.add_document(replace(fixed, chunks=wrong))

    result = rescan(store, RulesJudge(), "HB-04", AFTER)

    assert result.resolved == ()
    assert [alert.target.version for alert in result.remaining] == ["v3", "v4"]
    assert result.remaining[1].verdict.label is Label.CONFLICT


def test_rescan_finds_the_wrong_rule_moved_to_a_new_section(store: Store) -> None:
    run(store)
    wrong = "Hằng tuần, người lao động chính thức khối văn phòng Hà Nội làm tại nhà không quá 5 ngày/tuần."
    moved = document("HB-04", {"Mục 9": wrong}, version="v4", effective_from=date(2027, 1, 1))
    store.add_document(moved)

    result = rescan(store, RulesJudge(), "HB-04", AFTER)

    assert result.resolved == ()
    assert "HB-04@v4#Mục 9" in {alert.target.chunk_id for alert in result.remaining}


def test_rescan_with_a_failing_judge_resolves_nothing(store: Store) -> None:
    def fail(_: JudgeInput) -> Verdict:
        raise JudgeError("mất mạng")

    run(store)
    store.add_document(parse_file(DATA / "fixes" / "dev" / "HB-04.md"))

    result = rescan(store, FakeJudge(fail), "HB-04", AFTER)

    assert result.resolved == ()
    assert any("mất mạng" in problem for alert in result.remaining for problem in alert.problems)
    assert store.list_runs()[-1].status == "partial"


@pytest.mark.parametrize(
    ("doc_id", "as_of", "missing"), [("X", AFTER, None), ("HR-01", AFTER, None), ("HR-02", AFTER, "HR-01")]
)
def test_scan_that_cannot_be_trusted_is_refused(doc_id: str, as_of: date, missing: str | None) -> None:
    store = Store(":memory:")
    for doc in [*parse_dir(DATA / "docs" / "dev"), parse_file(DATA / "updates" / "dev" / "HR-02.md")]:
        if doc.version.doc_id != missing:
            store.add_document(doc)

    with pytest.raises(ScanError):
        run(store, as_of, doc_id=doc_id)

    assert store.list_runs()[-1].status == "error"


@pytest.mark.parametrize(
    ("start", "expected"),
    [
        (date(2027, 1, 4), date(2027, 1, 11)),
        (date(2027, 1, 8), date(2027, 1, 15)),
        (date(2027, 1, 9), date(2027, 1, 15)),
    ],
)
def test_five_working_days_skip_weekends(start: date, expected: date) -> None:
    assert add_working_days(start, 5) == expected


NEW_YEAR = date(2027, 1, 1)
REMOTE = "Nhân viên chính thức khối văn phòng Hà Nội được làm việc từ xa tối đa {} ngày/tuần."
LEAVE = "Nhân viên chính thức được nghỉ phép năm {} ngày mỗi năm."
MEDICAL = "Nhân viên nộp hồ sơ khám sức khỏe định kỳ tại quầy lễ tân."


def store_of(*docs: ParsedDoc) -> Store:
    store = Store(":memory:")
    for doc in docs:
        store.add_document(doc)
    return store


def remote_policy(*others: ParsedDoc) -> Store:
    """P-01 cho 2 ngày, P-02 thay thế từ đầu năm 2027 và chỉ cho 1 ngày."""
    old = document("P-01", {"Mục 1": REMOTE.format(2)})
    new = document("P-02", {"Mục 1": REMOTE.format(1)}, effective_from=NEW_YEAR, supersedes="P-01")
    return store_of(old, new, *others)


def faq(name: str, days: int, version: str = "v1") -> ParsedDoc:
    starts = date(2026, 1, 1) if version == "v1" else NEW_YEAR
    return document(name, {"Câu 1": REMOTE.format(days)}, version, effective_from=starts)


def alerted(result: ScanResult) -> set[str]:
    return {alert.target.chunk_id for alert in result.alerts}


def skipped(result: ScanResult) -> dict[str, str]:
    return {item.passage.chunk_id: item.reason for item in result.unchecked}


def test_every_wrong_document_is_found_even_beyond_the_first_page() -> None:
    names = [f"FAQ-{number:02}" for number in range(8)]
    store = remote_policy(*[faq(name, 2) for name in names])

    assert alerted(run(store, doc_id="P-02")) == {f"{name}@v1#Câu 1" for name in names}


def test_wrong_document_ranked_after_a_page_of_correct_ones_is_found() -> None:
    right = [faq(f"FAQ-{number:02}", 1) for number in range(12)]
    wrong = "Nhân viên chính thức khối văn phòng Hà Nội được làm tại nhà không quá 4 ngày/tuần."
    store = remote_policy(*right, document("HB", {"Mục 9": wrong}))

    assert alerted(run(store, doc_id="P-02")) == {"HB@v1#Mục 9"}


def test_passages_beyond_the_cap_are_reported_and_reached_after_the_first_are_fixed() -> None:
    names = [f"FAQ-{number:02}" for number in range(MAX_CANDIDATES + 3)]
    store = remote_policy(*[faq(name, 2) for name in names])

    first = run(store, doc_id="P-02")

    found = {alert.target.doc_id for alert in first.alerts}
    assert len(found) == MAX_CANDIDATES
    waiting = {name for name in names if name not in found}
    assert {item.passage.doc_id for item in first.unchecked} == waiting
    assert all(str(MAX_CANDIDATES) in item.reason for item in first.unchecked)
    for name in found:
        store.add_document(faq(name, 1, "v2"))
        rescan(store, RulesJudge(), name, AFTER)
    assert {alert.target.doc_id for alert in run(store, doc_id="P-02").alerts} == waiting


def test_unrelated_passages_are_not_read_or_reported() -> None:
    others = [document(f"X-{n}", {"Mục 1": f"Bãi xe số {n} mở cửa lúc bảy giờ sáng."}) for n in range(30)]
    judge = FakeJudge(compatible)

    result = run(remote_policy(*others), judge=judge, doc_id="P-02")

    assert len({pair.target.doc_id for pair in judge.pairs}) <= 5
    assert result.unchecked == ()


def test_no_further_page_is_read_once_the_budget_is_gone() -> None:
    def stop(_: JudgeInput) -> Verdict:
        raise BudgetExceeded("Đã dùng hết 0 lần gọi LLM.")

    judge = FakeJudge(stop)
    result = run(remote_policy(*[faq(f"FAQ-{n:02}", 2) for n in range(12)]), judge=judge, doc_id="P-02")

    assert len(judge.pairs) == 5
    assert len(result.alerts) == 5
    assert len(result.unchecked) == 7
    assert all("ngân sách" in item.reason for item in result.unchecked)


def updated_twice() -> Store:
    def policy(version: str, remote: int, leave: int, starts: date) -> ParsedDoc:
        clauses = {"Mục 1": REMOTE.format(remote), "Mục 2": LEAVE.format(leave), "Mục 3": MEDICAL}
        return document("P", clauses, version, effective_from=starts)

    return store_of(
        policy("v1", 2, 12, date(2026, 1, 1)),
        policy("v2", 1, 12, NEW_YEAR),
        policy("v3", 1, 14, date(2027, 3, 1)),
        faq("FAQ", 2),
    )


@pytest.mark.parametrize(("as_of", "version"), [(AFTER, "v2"), (date(2027, 3, 4), "v3")])
def test_change_made_two_versions_ago_is_still_compared(as_of: date, version: str) -> None:
    result = run(updated_twice(), as_of, doc_id="P")

    [alert] = result.alerts
    assert (alert.source.chunk_id, alert.verdict.label) == (f"P@{version}#Mục 1", Label.STALE)


def test_unchanged_clause_is_reported_as_not_scanned() -> None:
    result = run(updated_twice(), date(2027, 3, 4), doc_id="P")

    assert "Không đổi" in skipped(result)["P@v3#Mục 3"]


def test_clause_removed_two_versions_ago_is_still_compared() -> None:
    parking = "Công ty hỗ trợ tiền gửi xe 200.000 đồng mỗi tháng."
    store = store_of(
        document("P", {"Mục 1": MEDICAL, "Mục 2": parking}),
        document("P", {"Mục 1": MEDICAL}, "v2", effective_from=NEW_YEAR),
        document("P", {"Mục 1": MEDICAL, "Mục 5": LEAVE.format(14)}, "v3", effective_from=date(2027, 1, 2)),
        document("FAQ", {"Câu 1": parking}),
    )

    [alert] = run(store, doc_id="P").alerts

    assert (alert.source.chunk_id, alert.verdict.label) == ("P@v1#Mục 2", Label.NEEDS_REVIEW)


def test_version_that_only_adds_supersedes_is_compared_with_the_replaced_policy() -> None:
    store = store_of(
        document("P-01", {"Mục 1": REMOTE.format(2)}),
        document("P-02", {"Mục 1": REMOTE.format(1)}, effective_from=NEW_YEAR),
        document("P-02", {"Mục 1": REMOTE.format(1)}, "v2", effective_from=NEW_YEAR, supersedes="P-01"),
        faq("FAQ", 2),
    )

    [alert] = run(store, doc_id="P-02").alerts

    assert (alert.target.doc_id, alert.verdict.label) == ("FAQ", Label.STALE)


def test_policy_version_backfilled_later_does_not_hide_the_change() -> None:
    store = store_of(
        document("P", {"Mục 1": REMOTE.format(1)}, "v2", effective_from=NEW_YEAR),
        document("P", {"Mục 1": REMOTE.format(2)}, "v1"),
        faq("FAQ", 2),
    )

    assert labels(run(store, doc_id="P")) == {"FAQ@v1#Câu 1": Label.STALE}


def test_policy_in_force_is_scanned_while_the_next_version_waits() -> None:
    store = store_of(
        document("P", {"Mục 1": REMOTE.format(2)}),
        document("P", {"Mục 1": REMOTE.format(1)}, "v2", effective_from=NEW_YEAR),
        faq("FAQ", 2),
        faq("HB", 3),
    )

    result = run(store, BEFORE, doc_id="P")

    assert labels(result) == {"HB@v1#Câu 1": Label.CONFLICT}
    assert "FAQ@v1#Câu 1" in targets(result.upcoming)


def test_ban_under_a_scope_heading_is_scanned() -> None:
    ban = Chunk("P-02", "v1", "Mục 3", "Mục 3. Đối tượng", "Nhân viên thử việc không được làm việc từ xa.")
    new = document("P-02", {"Mục 1": "x"}, effective_from=NEW_YEAR, supersedes="P-01")
    allowed = {"Câu 1": "Nhân viên thử việc được làm việc từ xa sau khi quản lý đồng ý."}
    store = store_of(
        document("P-01", {"Mục 1": MEDICAL}), replace(new, chunks=(ban,)), document("FAQ", allowed)
    )

    assert "FAQ@v1#Câu 1" in alerted(run(store, doc_id="P-02"))


def test_widened_scope_makes_the_unchanged_clauses_scanned() -> None:
    limit = "Nhân viên được làm việc từ xa tối đa 1 ngày/tuần."
    before = {"Phạm vi": "Áp dụng cho nhân viên tại Hà Nội.", "Mục 2": limit}
    after = {"Phạm vi": "Áp dụng cho nhân viên tại Hà Nội và Đà Nẵng.", "Mục 2": limit}
    question = {"Câu 1": "Nhân viên tại Đà Nẵng được làm việc từ xa tối đa 3 ngày/tuần."}
    store = store_of(
        document("P-01", before),
        document("P-02", after, effective_from=NEW_YEAR, supersedes="P-01"),
        document("FAQ", question),
    )

    result = run(store, doc_id="P-02")

    assert ("P-02@v1#Mục 2", "FAQ@v1#Câu 1") in {
        (alert.source.chunk_id, alert.target.chunk_id) for alert in result.alerts
    }
    assert "phạm vi" in skipped(result)["P-02@v1#Phạm vi"]


def test_replaced_policy_missing_from_the_store_is_refused_even_in_a_later_version() -> None:
    clauses = {"Mục 1": REMOTE.format(1)}
    store = store_of(document("P-02", clauses), document("P-02", clauses, "v2", supersedes="P-01"))

    with pytest.raises(ScanError, match="P-01"):
        run(store, doc_id="P-02")


def test_archived_document_without_an_end_date_raises_no_alert() -> None:
    archived = replace(faq("OLD", 2), version=replace(faq("OLD", 2).version, status=DocStatus.ARCHIVED))

    result = run(remote_policy(archived), doc_id="P-02")

    assert result.alerts == ()
    assert "lưu trữ" in targets(result.compatible)["OLD@v1#Câu 1"].reason


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ({"Câu 1": MEDICAL, "Câu 2": REMOTE.format(2)}, {"Câu 1": f"{MEDICAL} {REMOTE.format(2)}"}),
        (
            {"Câu 1": MEDICAL, "Câu 2": REMOTE.format(2)},
            {"Câu 1": f"{MEDICAL} {REMOTE.format(2)}", "Câu 2": "Xem Câu 1."},
        ),
        ({"Câu 2": REMOTE.format(2)}, {"Câu 2": REMOTE.format(1), "Câu 3": REMOTE.format(2)}),
    ],
)
def test_wrong_sentence_that_only_moved_keeps_the_alert_open(
    before: dict[str, str], after: dict[str, str]
) -> None:
    store = remote_policy(document("FAQ", before))
    [alert] = run(store, doc_id="P-02").alerts
    store.add_document(document("FAQ", after, "v2", effective_from=NEW_YEAR))

    result = rescan(store, RulesJudge(), "FAQ", AFTER)

    assert result.resolved == ()
    assert store.get_alert(alert.alert_id) == alert
    assert {a.target.version for a in result.remaining} == {"v1", "v2"}


def test_retiring_the_document_resolves_its_alert() -> None:
    store = remote_policy(faq("FAQ", 2))
    [alert] = run(store, doc_id="P-02").alerts
    retired = document(
        "FAQ", {"Câu 1": REMOTE.format(2)}, "v2", status=DocStatus.ARCHIVED, effective_from=NEW_YEAR
    )
    store.add_document(retired)

    assert [a.alert_id for a in rescan(store, RulesJudge(), "FAQ", AFTER).resolved] == [alert.alert_id]
    assert run(store, doc_id="P-02").alerts == ()


def test_rescan_works_after_the_replacing_policy_was_linked_late() -> None:
    store = store_of(document("P-01", {"Mục 1": REMOTE.format(2)}), faq("HB", 3))
    [alert] = run(store, doc_id="P-01").alerts
    clauses = {"Mục 1": REMOTE.format(1)}
    store.add_document(document("P-02", clauses, effective_from=NEW_YEAR))
    store.add_document(document("P-02", clauses, "v2", effective_from=NEW_YEAR, supersedes="P-01"))

    later = evaluate(store, RulesJudge(), alert, AFTER)
    assert (later.source.chunk_id, later.verdict.label) == ("P-02@v2#Mục 1", Label.CONFLICT)
    assert evaluate(store, RulesJudge(), alert, BEFORE).source.chunk_id == "P-01@v1#Mục 1"

    store.add_document(faq("HB", 1, "v2"))
    assert [a.alert_id for a in rescan(store, RulesJudge(), "HB", AFTER).resolved] == [alert.alert_id]


def test_policies_that_replace_each_other_do_not_hang_the_scan() -> None:
    store = store_of(
        document("P-01", {"Mục 1": REMOTE.format(2)}, supersedes="P-02"),
        document("P-02", {"Mục 1": REMOTE.format(2)}, effective_from=NEW_YEAR, supersedes="P-01"),
    )

    with pytest.raises(ScanError):
        run(store, doc_id="P-02")


def test_value_error_on_one_pair_does_not_stop_the_scan() -> None:
    def answer(pair: JudgeInput) -> Verdict:
        if pair.target.doc_id == "BAD":
            raise ValueError("ngày 31/11/2026 không có thật")
        return RulesJudge().judge(pair)

    result = run(remote_policy(faq("BAD", 2), faq("FAQ", 2)), judge=FakeJudge(answer), doc_id="P-02")

    by_doc = {alert.target.doc_id: alert for alert in result.alerts}
    assert by_doc["FAQ"].verdict.label is Label.STALE
    assert by_doc["BAD"].verdict.label is Label.NEEDS_REVIEW
    assert "31/11/2026" in by_doc["BAD"].problems[0]


def decided(store: Store, decision: AlertStatus, note: str = "") -> str:
    [alert] = run(store, doc_id="P-02").alerts
    store.record_decision(alert.alert_id, decision, "An", note)
    return alert.alert_id


def test_exception_carries_over_to_another_date_and_a_version_that_keeps_the_text() -> None:
    store = remote_policy(document("FAQ", {"Câu 1": REMOTE.format(2), "Câu 2": MEDICAL}))
    decided(store, AlertStatus.EXCEPTION, "đã ký")

    [next_day] = run(store, date(2027, 1, 5), doc_id="P-02").alerts
    kept = {"Câu 1": REMOTE.format(2), "Câu 2": MEDICAL + " Hạn cuối tháng."}
    store.add_document(document("FAQ", kept, "v2", effective_from=NEW_YEAR))
    [next_version] = run(store, doc_id="P-02").alerts

    for alert in (next_day, next_version):
        assert alert.status is AlertStatus.EXCEPTION
        assert [(d.decided_by, d.note) for d in store.decisions(alert.alert_id)] == [("An", "đã ký")]


def test_exception_is_not_carried_to_other_text_or_another_place() -> None:
    store = remote_policy(faq("FAQ", 2))
    decided(store, AlertStatus.EXCEPTION)
    store.add_document(faq("HB", 2))
    changed = {"Câu 1": REMOTE.format(2), "Câu 9": REMOTE.format(2)}
    store.add_document(document("FAQ", changed, "v2", effective_from=NEW_YEAR))

    status = {alert.target.chunk_id: alert.status for alert in run(store, doc_id="P-02").alerts}

    assert status == {
        "FAQ@v2#Câu 1": AlertStatus.EXCEPTION,
        "FAQ@v2#Câu 9": AlertStatus.PENDING,
        "HB@v1#Câu 1": AlertStatus.PENDING,
    }


def test_exception_withdrawn_later_is_not_carried() -> None:
    """Quyết định sau cùng được giữ, và ngày quét sau không mở thêm cảnh báo cho cùng hai đoạn."""
    store = remote_policy(faq("FAQ", 2))
    decided(store, AlertStatus.EXCEPTION)
    [other_day] = run(store, date(2027, 1, 5), doc_id="P-02").alerts
    store.record_decision(other_day.alert_id, AlertStatus.VERIFYING, "Bình")

    [third_day] = run(store, date(2027, 1, 6), doc_id="P-02").alerts

    assert third_day.status is AlertStatus.VERIFYING
    assert len(store.list_alerts()) == 1


def test_approved_alert_is_the_same_alert_on_another_date() -> None:
    store = remote_policy(faq("FAQ", 2))
    alert_id = decided(store, AlertStatus.APPROVED)

    [next_day] = run(store, date(2027, 1, 5), doc_id="P-02").alerts

    assert (next_day.alert_id, next_day.status) == (alert_id, AlertStatus.APPROVED)
    assert len(store.list_alerts()) == 1


def test_approval_is_not_carried_to_another_version() -> None:
    store = remote_policy(document("FAQ", {"Câu 1": REMOTE.format(2), "Câu 2": MEDICAL}))
    decided(store, AlertStatus.APPROVED)
    kept = {"Câu 1": REMOTE.format(2), "Câu 2": MEDICAL + " Hạn cuối tháng."}
    store.add_document(document("FAQ", kept, "v2", effective_from=NEW_YEAR))

    [next_version] = run(store, doc_id="P-02").alerts

    assert next_version.status is AlertStatus.PENDING
    assert store.decisions(next_version.alert_id) == []


def test_decision_recorded_during_a_rescan_is_kept() -> None:
    store = remote_policy(faq("FAQ", 2))
    [alert] = run(store, doc_id="P-02").alerts
    store.add_document(faq("FAQ", 1, "v2"))

    def decide_meanwhile(pair: JudgeInput) -> Verdict:
        store.record_decision(alert.alert_id, AlertStatus.EXCEPTION, "An", "giữ nguyên")
        return compatible(pair)

    result = rescan(store, FakeJudge(decide_meanwhile), "FAQ", AFTER)

    assert result.resolved == ()
    assert [a.status for a in store.list_alerts()] == [AlertStatus.EXCEPTION]


def test_text_is_proposed_only_when_the_quoted_version_was_confirmed() -> None:
    store = store_of(
        document("P", {"Mục 1": REMOTE.format(2)}),
        document("P", {"Mục 1": REMOTE.format(1)}, "v2", effective_from=NEW_YEAR),
        faq("FAQ", 2),
    )
    store.set_authority("P", "v1", True, "HR")

    [alert] = run(store, doc_id="P").alerts
    assert alert.verdict.proposed_text is None

    store.set_authority("P", "v2", True, "HR")
    [alert] = run(store, doc_id="P").alerts
    assert alert.verdict.proposed_text == REMOTE.format(1)


def remote_at(place: str, days: int) -> str:
    return f"Nhân viên {place} được làm việc từ xa tối đa {days} ngày/tuần."


def test_withdrawn_policy_does_not_retire_the_one_it_replaced() -> None:
    store = store_of(
        document("HR-01", {"Mục 2": REMOTE.format(2)}),
        document(
            "HR-02",
            {"Mục 2": REMOTE.format(1)},
            status=DocStatus.ARCHIVED,
            effective_from=date(2026, 6, 1),
            supersedes="HR-01",
        ),
        document("CEO", {"Mục 1": REMOTE.format(4)}, effective_from=NEW_YEAR),
    )

    assert alerted(run(store, doc_id="CEO")) == {"HR-01@v1#Mục 2"}


def test_policy_replaced_twice_stays_retired_after_the_middle_one_ends() -> None:
    store = store_of(
        document("HR-01", {"Mục 2": REMOTE.format(3)}, effective_from=date(2025, 1, 1)),
        document("HR-02", {"Mục 2": REMOTE.format(2)}, effective_to=date(2026, 12, 31), supersedes="HR-01"),
        document("HR-03", {"Mục 2": REMOTE.format(1)}, effective_from=NEW_YEAR, supersedes="HR-02"),
    )

    assert store.versions_in_force(AFTER).keys() == {"HR-03"}


def test_wrong_line_about_one_bullet_of_a_long_clause_is_found_after_a_page_of_correct_ones() -> None:
    clause = (
        "Nhân viên chính thức được hưởng các chế độ sau khi đi công tác trong nước:\n"
        "- Phụ cấp ăn 400.000 đồng/ngày.\n"
        "- Tiền khách sạn tối đa 800.000 đồng/đêm.\n"
        "- Vé máy bay hạng phổ thông do phòng Hành chính đặt.\n"
        "- Chi phí taxi giữa sân bay và khách sạn được thanh toán theo hóa đơn."
    )
    right = [
        "Khi đi công tác trong nước, nhân viên chính thức được hưởng tiền khách sạn tối đa 800.000 đồng/đêm.",
        "Vé máy bay hạng phổ thông khi đi công tác trong nước do phòng Hành chính đặt.",
        "Chi phí taxi giữa sân bay và khách sạn khi đi công tác được thanh toán theo hóa đơn.",
    ]
    wrong = "Nhân viên chính thức công tác trong nước nhận phụ cấp ăn 300.000 đồng/ngày."
    store = store_of(
        document("CT-02", {"Mục 3": clause}, effective_from=NEW_YEAR),
        *[document(f"TB-{n}", {"Mục 1": right[n % 3]}) for n in range(9)],
        document("SO-TAY", {"Câu 5": wrong}),
    )

    assert "SO-TAY@v1#Câu 5" in alerted(run(store, doc_id="CT-02"))


def test_clause_whose_heading_names_another_place_is_scanned_again() -> None:
    clause = "Nhân viên được làm việc từ xa tối đa 1 ngày/tuần."
    store = store_of(
        with_heading(document("P", {"Mục 2": clause}), "Mục 2. Làm từ xa tại Đà Nẵng"),
        with_heading(
            document("P", {"Mục 2": clause}, "v2", effective_from=NEW_YEAR), "Mục 2. Làm từ xa tại Hà Nội"
        ),
        document("HB", {"Câu 1": remote_at("tại Hà Nội", 3)}),
    )

    assert alerted(run(store, doc_id="P")) == {"HB@v1#Câu 1"}


def test_exception_is_not_carried_to_a_clause_whose_heading_changed() -> None:
    def policy(version: str, place: str, starts: date) -> ParsedDoc:
        clause = {"Mục 2": "Nhân viên được làm việc từ xa tối đa 1 ngày/tuần."}
        parsed = document("P", clause, version, effective_from=starts)
        return with_heading(parsed, f"Mục 2. Làm từ xa {place}")

    store = store_of(
        policy("v1", "tại Hà Nội", date(2026, 1, 1)), document("HB", {"Câu 1": remote_at("tại Hà Nội", 3)})
    )
    [alert] = run(store, date(2026, 6, 1), doc_id="P").alerts
    store.record_decision(alert.alert_id, AlertStatus.EXCEPTION, "Phòng Nhân sự", "Nhóm trực")
    store.add_document(policy("v2", "toàn quốc", NEW_YEAR))

    [again] = run(store, doc_id="P").alerts
    assert again.status is AlertStatus.PENDING


def with_heading(parsed: ParsedDoc, heading: str) -> ParsedDoc:
    return replace(parsed, chunks=tuple(replace(chunk, heading=heading) for chunk in parsed.chunks))


@pytest.mark.parametrize(
    ("passage", "asked"),
    [
        ("Có, công ty hỗ trợ tiền gửi xe 200k mỗi tháng.", True),
        ("Mỗi tháng công ty hỗ trợ tiền gửi xe là 0,2 triệu đồng.", True),
        ("Công ty hỗ trợ tiền gửi xe 150.000 đồng/tháng cho nhân viên.", True),
        ("Nhân viên được hỗ trợ tiền ăn trưa 30.000 đồng/ngày.", False),
        ("Nhân viên gửi xe ở hầm B2 trước 9 giờ.", False),
    ],
)
def test_passage_still_promising_a_removed_benefit_is_questioned(passage: str, asked: bool) -> None:
    hours = {"Mục 2": "Nhân viên làm việc 8 giờ/ngày."}
    benefit = {"Mục 3": "Nhân viên được hỗ trợ tiền gửi xe 200.000 đồng/tháng."}
    store = store_of(
        document("HR", {**hours, **benefit}),
        document("HR", hours, "v2", effective_from=NEW_YEAR),
        document("FAQ", {"Câu 3": passage}),
    )

    assert alerted(run(store, doc_id="HR")) == ({"FAQ@v1#Câu 3"} if asked else set())


def test_uploaded_future_version_that_will_be_wrong_is_announced() -> None:
    store = store_of(
        document("HR", {"Mục 2": REMOTE.format(1)}, effective_from=NEW_YEAR),
        document("HB", {"Mục 4": REMOTE.format(2)}, "v3"),
        document("HB", {"Mục 4": REMOTE.format(3)}, "v4", effective_from=NEW_YEAR),
    )
    assert "HB@v4#Mục 4" in targets(run(store, BEFORE, doc_id="HR").upcoming)


def test_future_version_is_announced_while_the_policy_already_applies() -> None:
    store = remote_policy(faq("FAQ", 1))
    store.add_document(document("FAQ", {"Câu 1": REMOTE.format(5)}, "v2", effective_from=date(2027, 3, 1)))

    result = run(store, doc_id="P-02")

    assert result.alerts == ()
    assert "01/03/2027" in targets(result.upcoming)["FAQ@v2#Câu 1"].reason


def test_rules_that_only_share_the_sentence_pattern_are_not_reported_as_unchecked() -> None:
    pattern = "Nhân viên chính thức khối văn phòng Hà Nội được {} tối đa 2 ngày/tuần."
    topics = ("làm việc từ xa", "nghỉ chăm con", "học ngoại ngữ", "dự hội thảo", "trực tổng đài")
    others = [document(f"F-{n}-{t}", {"Mục 1": pattern.format(t)}) for n in range(15) for t in topics[1:]]
    store = remote_policy(*others, *[faq(f"FAQ-{n}", 2) for n in range(7)])

    result = run(store, doc_id="P-02")

    assert len(result.alerts) == 7
    assert result.unchecked == ()


def test_compatible_verdict_with_another_value_is_sent_to_a_person() -> None:
    result = run(remote_policy(faq("FAQ", 2)), judge=FakeJudge(compatible), doc_id="P-02")

    [alert] = [alert for alert in result.alerts if alert.target.doc_id == "FAQ"]
    assert (alert.verdict.label, alert.can_approve) == (Label.NEEDS_REVIEW, False)


def test_exception_read_as_context_keeps_the_compatible_verdict() -> None:
    def answer(pair: JudgeInput) -> Verdict:
        query = None if pair.context else "ngoại lệ mức riêng Huế"
        return Verdict(Label.COMPATIBLE, "Huế có mức riêng.", context_query=query)

    parking = "Nhân viên {}nhận tiền gửi xe {} đồng/tháng."
    clauses = {"Mục 1": parking.format("", "150.000"), "Mục 2. Ngoại lệ": "Nhân viên tại Huế có mức riêng."}
    guide = document("GUIDE", {"Mục 1": parking.format("tại Huế ", "100.000")})

    result = run(store_of(document("P-01", clauses), guide), judge=FakeJudge(answer), doc_id="P-01")

    assert "GUIDE" not in {alert.target.doc_id for alert in result.alerts}


def test_stale_without_a_recorded_replacement_warns_the_reviewer_but_can_be_approved() -> None:
    judge = FakeJudge(lambda _: Verdict(Label.STALE, "Mức cũ."))
    policy = document("P-01", {"Mục 1": REMOTE.format(1)})

    [alert] = run(store_of(policy, faq("FAQ", 2)), judge=judge, doc_id="P-01").alerts

    assert alert.can_approve
    assert alert.verdict.reason.startswith("Mức cũ.") and "chưa ghi" in alert.verdict.reason
