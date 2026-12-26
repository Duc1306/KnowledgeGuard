"""KG-14: lượt quét nói đúng đã đối chiếu bao nhiêu cặp, còn thiếu bao nhiêu và vì sao.

Tài liệu đều do test tự viết. LLM là bản giả, không test nào gọi ra ngoài.
"""

import json
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_access import AS_OF
from test_departments import (
    NS,
    TC,
    Prepared,
    Site,
    open_copy,
    prepared,  # noqa: F401  pytest tìm fixture theo tên
)
from test_jobs import Caller, create, get, no_waiting, open_app, work  # noqa: F401
from test_outbound import ON, restrict
from test_pipeline import NEW_YEAR, REMOTE, FakeJudge, document, faq, remote_policy, run, store_of

from knowledgeguard.api import scan_view
from knowledgeguard.llm_judge import BudgetExceeded, JudgeError
from knowledgeguard.models import JudgeInput, Label, Verdict
from knowledgeguard.pipeline import MAX_CANDIDATES, ScanResult
from knowledgeguard.settings import Settings
from knowledgeguard.store import Store

from test_api import AFTER, add, markdown, remote  # isort: skip

BEFORE_NEW_YEAR = "2026-12-28"
NONE_MISSING = {"failed": 0, "blocked": 0, "unreached": 0}


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(db=str(tmp_path / "x.db"), today=date(2027, 1, 5))


@pytest.fixture
def rules(settings: Settings) -> Iterator[TestClient]:
    client = open_app(settings)
    yield client
    client.app.state.service.store.close()


@pytest.fixture
def llm() -> Caller:
    caller = Caller()
    caller.label = "COMPATIBLE"
    return caller


def policy(days: int = 1, version: str = "v1", starts: str = "2026-01-01", **fields: str) -> str:
    return markdown("POL", {"Mục 1. Hạn mức": remote(days)}, version, starts, **fields)


def handbook(doc_id: str, days: int = 1, version: str = "v1", starts: str = "2026-01-01") -> str:
    return markdown(doc_id, {"Câu 1. Remote": remote(days)}, version, starts)


def scan(client: TestClient, as_of: str = AFTER, doc_id: str = "POL") -> dict:
    response = client.post("/api/scans", json={"doc_id": doc_id, "as_of": as_of})
    assert response.status_code == 200, response.text
    return response.json()


def scan_job(client: TestClient, as_of: str = AFTER, doc_id: str = "POL") -> str:
    job_id = create(client, {"kind": "scan", "doc_id": doc_id, "as_of": as_of})
    work(client)
    return job_id


def counts(result: dict) -> tuple[int | None, dict | None]:
    return result["compared_pairs"], result["missing_pairs"]


def missing(**counted: int) -> dict[str, int]:
    return NONE_MISSING | counted


# Kho không có gì để đối chiếu


def test_store_with_only_the_policy_has_no_compared_pair(rules: TestClient) -> None:
    scope = {"Mục 1. Phạm vi": "Chính sách này áp dụng cho nhân viên.", "Mục 2. Hạn mức": remote(1)}
    add(rules, markdown("POL", scope))

    result = scan(rules)

    assert counts(result) == (0, NONE_MISSING)
    assert result["alerts"] == result["compatible"] == []
    assert result["unchecked"], "điều khoản chỉ nêu phạm vi vẫn được liệt kê, nhưng không phải cặp còn thiếu"


def test_own_old_versions_and_expired_documents_are_not_compared_pairs(rules: TestClient) -> None:
    add(rules, markdown("P-00", {"Mục 1. Hạn mức": remote(3)}))
    add(rules, policy(2, supersedes="P-00"), policy(1, "v2", "2027-01-01"))
    add(rules, markdown("CU", {"Mục 1. Hạn mức": remote(2)}, effective_to="2026-06-30"))

    assert counts(scan(rules)) == (0, NONE_MISSING)


def test_unchanged_clause_is_not_a_missing_pair(rules: TestClient) -> None:
    leave = "Nhân viên chính thức được nghỉ phép 12 ngày mỗi năm."
    add(rules, markdown("POL", {"Mục 1. Hạn mức": remote(2), "Mục 2. Nghỉ phép": leave}))
    add(rules, markdown("POL", {"Mục 1. Hạn mức": remote(1), "Mục 2. Nghỉ phép": leave}, "v2", "2027-01-01"))
    add(rules, handbook("FAQ"))

    result = scan(rules)

    assert any("Không đổi" in item["reason"] for item in result["unchecked"])
    assert counts(result) == (1, NONE_MISSING)


# Cặp đã đối chiếu


def test_compatible_documents_count_as_one_compared_pair(rules: TestClient) -> None:
    add(rules, policy(), handbook("FAQ"))

    result = scan(rules)

    assert counts(result) == (1, NONE_MISSING)
    assert (result["alerts"], len(result["compatible"])) == ([], 1)


def test_scanning_again_does_not_add_up(rules: TestClient) -> None:
    add(rules, policy(), handbook("FAQ"), handbook("HB", 2))

    assert [counts(scan(rules)) for _ in range(3)] == [(2, NONE_MISSING)] * 3


def test_approved_exception_is_still_a_compared_pair(rules: TestClient) -> None:
    add(rules, policy(), handbook("FAQ", 2))
    [alert] = scan(rules)["alerts"]
    rules.post(
        f"/api/alerts/{alert['alert_id']}/decisions", json={"decision": "exception", "note": "Có phép"}
    )

    result = scan(rules)

    assert [item["status"] for item in result["alerts"]] == ["exception"]
    assert counts(result) == (1, NONE_MISSING)


def test_pair_judged_for_today_and_for_a_future_date_counts_once(rules: TestClient) -> None:
    add(rules, markdown("P-01", {"Mục 1. Hạn mức": remote(2)}), handbook("FAQ", 2))
    add(rules, policy(1, starts="2027-01-01", supersedes="P-01"))

    result = scan(rules, BEFORE_NEW_YEAR)

    assert (result["alerts"], len(result["upcoming"])) == ([], 1)
    assert result["upcoming"][0]["applies_from"] == "2027-01-01"
    assert counts(result) == (1, NONE_MISSING)
    reopened = get(rules, scan_job(rules, BEFORE_NEW_YEAR))["result"]
    assert (reopened["upcoming"], counts(reopened)) == (result["upcoming"], counts(result))


def test_current_and_coming_version_of_one_clause_make_one_pair_per_passage(rules: TestClient) -> None:
    """HB đang trái với v1 nên lượt quét không xét tiếp với v2. Không được đếm như đã xét cả hai bản."""
    add(rules, policy(1), policy(3, "v2", "2027-03-01"), handbook("FAQ", 1), handbook("HB", 2))

    result = scan(rules)

    assert (len(result["alerts"]), len(result["upcoming"])) == (1, 1)
    assert counts(result) == (2, NONE_MISSING)


def test_two_coming_versions_of_one_clause_still_make_one_pair(rules: TestClient) -> None:
    add(rules, markdown("P-00", {"Mục 1. Hạn mức": remote(4)}), policy(1, supersedes="P-00"))
    add(rules, policy(2, "v2", "2027-02-01"), policy(3, "v3", "2027-03-01"), handbook("FAQ", 1))

    result = scan(rules)

    assert len(result["upcoming"]) == 2
    assert counts(result) == (1, NONE_MISSING)


def test_policy_not_yet_in_force_is_compared_for_its_first_day(rules: TestClient) -> None:
    """Hôm nay chưa so được, nhưng cặp đã được xét thật cho ngày chính sách bắt đầu."""
    add(rules, policy(1, starts="2027-01-01"), handbook("FAQ", 1))

    result = scan(rules, BEFORE_NEW_YEAR)

    assert (result["alerts"], result["upcoming"]) == ([], [])
    assert counts(result) == (1, NONE_MISSING)


def test_passage_checked_against_a_dropped_clause_is_compared(rules: TestClient) -> None:
    parking = "Bãi xe mở cửa lúc bảy giờ sáng."
    add(rules, markdown("POL", {"Mục 1. Hạn mức": remote(2), "Mục 2. Gửi xe": parking}))
    add(rules, markdown("POL", {"Mục 2. Gửi xe": parking}, "v2", "2027-01-01"), handbook("FAQ", 2))

    result = scan(rules)

    assert [alert["label"] for alert in result["alerts"]] == ["NEEDS_REVIEW"]
    assert counts(result) == (1, NONE_MISSING)


# Cặp còn thiếu


def test_blocked_pair_is_missing_and_not_compared(settings: Settings, llm: Caller) -> None:
    client = open_app(replace(settings, judge="llm", outbound=ON), llm)
    add(client, policy(), handbook("FAQ"), handbook("HB"))
    restrict(client, "HB", local_only=True)

    result = scan(client)

    assert result["alerts"] == []
    assert counts(result) == (1, missing(blocked=1))


def judged(answer: Callable[[JudgeInput], Verdict], names: list[str]) -> ScanResult:
    store = remote_policy(*[faq(name, 1) for name in names])
    return run(store, judge=FakeJudge(answer), doc_id="P-02")


def outcomes(result: ScanResult) -> dict[str, str]:
    return {pair.target.doc_id: pair.outcome.value for pair in result.pairs or ()}


def test_pair_without_a_valid_conclusion_is_failed() -> None:
    def answer(pair: JudgeInput) -> Verdict:
        if pair.target.doc_id == "FAQ-LOI":
            raise JudgeError("LLM không trả lời")
        if pair.target.doc_id == "FAQ-HOI":
            return Verdict(Label.COMPATIBLE, "tạm", context_query="phạm vi áp dụng")
        if pair.target.doc_id == "FAQ-SAI":
            return Verdict(Label.NEEDS_REVIEW, "Chưa rõ.")  # thiếu câu hỏi và người cần hỏi
        return Verdict(Label.COMPATIBLE, "Không trái nhau.")

    result = judged(answer, ["FAQ-LOI", "FAQ-HOI", "FAQ-SAI", "FAQ-DUNG"])

    expected = {"FAQ-LOI": "failed", "FAQ-HOI": "failed", "FAQ-SAI": "failed", "FAQ-DUNG": "compared"}
    assert outcomes(result) == expected


def test_failure_about_a_future_date_keeps_the_pair_from_being_compared() -> None:
    def answer(pair: JudgeInput) -> Verdict:
        if pair.as_of >= NEW_YEAR:
            raise JudgeError("LLM không trả lời")
        return Verdict(Label.COMPATIBLE, "Không trái nhau.")

    store = remote_policy(faq("FAQ", 2))

    assert outcomes(run(store, date(2026, 12, 28), FakeJudge(answer), "P-02")) == {"FAQ": "failed"}


def test_running_out_of_budget_leaves_pairs_unreached() -> None:
    def answer(_: JudgeInput) -> Verdict:
        raise BudgetExceeded("Đã dùng hết 0 lần gọi LLM.")

    names = [f"FAQ-{number:02}" for number in range(12)]

    assert outcomes(judged(answer, names)) == dict.fromkeys(names, "unreached")


def test_passages_beyond_the_cap_are_unreached() -> None:
    names = [f"FAQ-{number:02}" for number in range(MAX_CANDIDATES + 3)]

    found = list(outcomes(judged(lambda _: Verdict(Label.COMPATIBLE, "Không trái nhau."), names)).values())

    assert (found.count("compared"), found.count("unreached")) == (MAX_CANDIDATES, 3)


def test_replaced_policy_beyond_the_cap_is_not_a_missing_pair() -> None:
    """Khi quét bản v2, bước tìm kiếm vẫn trả về P-01, tài liệu đã bị chính P-02 thay thế."""
    long = REMOTE.format(2) + " Quản lý trực tiếp xếp lịch và báo lại phòng Nhân sự vào đầu mỗi tháng."
    old = document("P-01", {"Mục 1": long})
    first = document("P-02", {"Mục 1": REMOTE.format(3)}, effective_from=NEW_YEAR, supersedes="P-01")
    later = document(
        "P-02", {"Mục 1": REMOTE.format(1)}, "v2", effective_from=date(2027, 3, 1), supersedes="P-01"
    )
    others = [faq(f"FAQ-{number:02}", 1) for number in range(MAX_CANDIDATES + 3)]

    result = run(store_of(old, first, later, *others), date(2026, 12, 28), doc_id="P-02")

    assert "P-01" in {item.passage.doc_id for item in result.unchecked}
    assert "P-01" not in outcomes(result)


def test_paused_job_shows_what_is_left_and_resuming_does_not_add_up(settings: Settings, llm: Caller) -> None:
    client = open_app(replace(settings, judge="llm", outbound=ON, max_calls=2), llm)
    names = [f"FAQ-{number}" for number in range(1, 5)]
    add(client, policy(), *[handbook(name) for name in names])

    job_id = scan_job(client)
    paused = get(client, job_id)
    assert paused["status"] == "paused"
    assert counts(paused["result"]) == (2, missing(unreached=2))

    client.post(f"/api/jobs/{job_id}/resume")
    work(client)
    done = get(client, job_id)
    assert done["status"] == "done"
    assert counts(done["result"]) == (4, NONE_MISSING)


# Kết quả trực tiếp và kết quả mở lại


def test_reopened_job_agrees_with_the_direct_scan(settings: Settings, llm: Caller) -> None:
    client = open_app(replace(settings, judge="llm", outbound=ON), llm)
    add(
        client,
        markdown("P-01", {"Mục 1. Hạn mức": f"{remote(1)} Báo quản lý trước."}),
        policy(1, "v1", "2027-01-01", supersedes="P-01"),
    )
    add(client, handbook("FAQ"), handbook("HB"), handbook("SO-TAY", starts="2027-02-01"))
    restrict(client, "HB", local_only=True)

    for as_of in (BEFORE_NEW_YEAR, AFTER):
        direct = scan(client, as_of)
        reopened = get(client, scan_job(client, as_of))["result"]

        assert counts(direct) == (2, missing(blocked=1))
        assert counts(reopened) == counts(direct)


def test_result_saved_before_the_change_has_unknown_counts(rules: TestClient) -> None:
    add(rules, markdown("P-01", {"Mục 1. Hạn mức": remote(2)}), handbook("FAQ", 2))
    add(rules, policy(1, starts="2027-01-01", supersedes="P-01"))
    job_id = scan_job(rules, BEFORE_NEW_YEAR)
    store: Store = rules.app.state.service.store
    [row] = store.rows("SELECT result FROM jobs WHERE job_id = ?", job_id)
    saved = json.loads(row["result"])
    saved.pop("pairs", None)
    saved["upcoming"] = [finding[:4] for finding in saved["upcoming"]]
    with store.transaction() as db:
        db.execute("UPDATE jobs SET result = ? WHERE job_id = ?", (json.dumps(saved), job_id))

    result = get(rules, job_id)["result"]

    assert counts(result) == (None, None)
    assert [item["applies_from"] for item in result["upcoming"]] == [None]


# Hai phòng ban


@pytest.fixture
def site(prepared: Prepared, tmp_path: Path) -> Iterator[Site]:  # noqa: F811
    yield from open_copy(prepared, tmp_path, None)


def test_document_of_another_department_does_not_change_the_numbers(site: Site) -> None:
    """Kho có TC-02 và TC-FAQ của phòng Tài chính, cùng chủ đề với NS-02."""
    hr = site["ns-hr"]
    job_id = scan_job(hr, AS_OF, "NS-02")
    assert counts(scan(hr, AS_OF, "NS-02")) == counts(get(hr, job_id)["result"]) == (1, NONE_MISSING)

    assert site.share("tc-hr", "TC-FAQ", TC, NS).status_code == 204
    assert counts(get(hr, job_id)["result"]) == (2, NONE_MISSING)

    assert site.share("ns-hr", "NS-02", NS, TC).status_code == 204
    # Phòng Tài chính thấy cặp với hai tài liệu của họ, không thấy cặp với NS-FAQ.
    assert counts(get(site["tc-hr"], job_id)["result"]) == (2, NONE_MISSING)
    assert counts(get(hr, job_id)["result"]) == (2, NONE_MISSING)


def test_missing_pair_of_another_department_is_not_counted(site: Site) -> None:
    service = site.app.state.service
    result = run(service.store, date(2027, 1, 4), FakeJudge(_fail), "NS-02")
    accounts = {account.username: account for account in site.app.state.accounts.all()}

    view = scan_view(service, result, service.account_viewer(accounts["ns-hr"]))

    assert counts(view) == (0, missing(failed=1))


def _fail(_: JudgeInput) -> Verdict:
    raise JudgeError("LLM không trả lời")
