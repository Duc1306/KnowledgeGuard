"""Phần chấm điểm: cặp chưa được xét phải hiện ra, và ngưỡng phải làm lệnh thất bại."""

import importlib
import json
import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest

from knowledgeguard import llm_judge
from knowledgeguard.ingest import parse_dir, parse_file
from knowledgeguard.llm_judge import Budget, BudgetExceeded, JudgeError, prompt_hash
from knowledgeguard.models import Candidate, Chunk, JudgeInput, Label, Verdict
from knowledgeguard.pipeline import ScanResult, build_retriever, scan
from knowledgeguard.retrieve import Retriever
from knowledgeguard.rules_judge import RulesJudge
from knowledgeguard.store import Store

ROOT = Path(__file__).parents[1]
sys.path.append(str(ROOT / "scripts"))
eval_judge = importlib.import_module("eval_judge")
eval_output = importlib.import_module("eval_output")
eval_real = importlib.import_module("eval_real")
eval_retrieval = importlib.import_module("eval_retrieval")
scoring = importlib.import_module("scoring")
Processing, Ratio = scoring.Processing, scoring.Ratio

DAY = date(2027, 1, 4)
LIMIT = "HR-02@v2#Mục 2.1"
OLD_LIMIT = "HR-01@v1#Mục 2"
HANDBOOK = "HB-04@v3#Mục 4.2"
DANANG = "FAQ-DN@v1#Câu 3"
ONBOARDING = "OB-REMOTE@v1#Trang 2"
CI_FLOORS = ["--min-label", "15/15", "--min-recall", "6/6", "--min-precision", "6/6", "--min-review", "3/3"]


class Failing:
    """Bộ luật, nhưng ném lỗi hoặc trả lời khác ở những đoạn đích được chọn."""

    name = "fake"

    def __init__(self, target: str, answer: Callable[[JudgeInput], Verdict]) -> None:
        self.target, self.answer = target, answer

    def judge(self, pair: JudgeInput) -> Verdict:
        if pair.target.chunk_id == self.target:
            return self.answer(pair)
        return RulesJudge().judge(pair)


class Blind:
    """Bộ truy xuất không tìm thấy một đoạn."""

    def __init__(self, inner: Retriever, hidden: str) -> None:
        self.inner, self.hidden = inner, hidden

    def search(self, *args: object) -> list[Candidate]:
        return [found for found in self.inner.search(*args) if found.chunk.chunk_id != self.hidden]


def stop(error: Exception) -> Callable[[JudgeInput], Verdict]:
    def answer(_: JudgeInput) -> Verdict:
        raise error

    return answer


def case(pair_id: str, target: str, label: Label, source: str = LIMIT, as_of: date = DAY) -> dict:
    def ref(chunk_id: str) -> dict:
        name, locator = chunk_id.split("#")
        doc, version = name.split("@")
        return {"doc": doc, "version": version, "locator": locator}

    return {
        "id": pair_id,
        "as_of": as_of.isoformat(),
        "source": ref(source),
        "target": ref(target),
        "label": label.value,
    }


GOLD = [
    case("A", HANDBOOK, Label.STALE),
    case("B", DANANG, Label.COMPATIBLE),
    case("C", ONBOARDING, Label.NEEDS_REVIEW),
]


def run_scan(judge: object = None, hidden: str = "", as_of: date = DAY, budget: Budget | None = None):
    store = Store(":memory:")
    for doc in parse_dir(ROOT / "data/docs/dev"):
        store.add_document(doc)
    store.add_document(parse_file(ROOT / "data/updates/dev/HR-02.md"))
    store.set_authority("HR-02", "v2", True, "Người chấm")
    retriever = Blind(build_retriever(store, as_of, None), hidden)
    return scan(store, retriever, judge or RulesJudge(), "HR-02", as_of, budget)


def grade(result: ScanResult, cases: list[dict] = GOLD) -> dict:
    return {pair.pair_id: pair for pair in scoring.grade_scan(cases, result)[0]}


def summary(results: dict, capsys: pytest.CaptureFixture[str], *options: str) -> tuple[int, str]:
    parser = eval_judge.argparse.ArgumentParser()
    eval_output.add_options(parser)
    evaluation = eval_output.Evaluation(list(results.values()), [], {})
    code = eval_output.finish(evaluation, parser.parse_args(options), details=True)
    return code, capsys.readouterr().out


def test_every_pair_has_a_label_when_all_were_assessed():
    results = grade(run_scan())
    assert {pair.processing for pair in results.values()} == {Processing.ASSESSED}
    assert scoring.score(list(results.values())).correct == Ratio(3, 3)


def test_compatible_pair_that_was_never_retrieved_is_a_coverage_gap(capsys):
    results = grade(run_scan(hidden=DANANG))
    assert (results["B"].processing, results["B"].label) == (Processing.NOT_FOUND, None)
    card = scoring.score(list(results.values()))
    assert (card.correct, card.coverage) == (Ratio(2, 3), Ratio(2, 3))
    code, text = summary(results, capsys)
    assert code == 0
    assert "Độ phủ trên cặp có đáp án: 2/3" in text and "Còn lại: 1 chưa tìm thấy" in text
    assert f"Thiếu độ phủ: 1\n  B {LIMIT} -> {DANANG}: cần COMPATIBLE, chưa tìm thấy" in text


def test_pair_stopped_by_the_budget_is_a_coverage_gap(capsys):
    results = grade(run_scan(Failing(DANANG, stop(BudgetExceeded("Đã dùng hết 5 lần gọi LLM.")))))
    assert (results["B"].processing, results["B"].label) == (Processing.NOT_ASSESSED, None)
    assert scoring.score(list(results.values())).coverage == Ratio(2, 3)
    _, text = summary(results, capsys)
    assert "Thiếu độ phủ: 1" in text and "đã tìm nhưng chưa xét (Đã dùng hết 5 lần gọi LLM.)" in text


def test_pairs_left_in_the_queue_when_the_budget_runs_out_are_not_assessed():
    budget = Budget(max_calls=0, max_usd=1, max_seconds=60)

    class Paid(RulesJudge):
        def judge(self, pair: JudgeInput) -> Verdict:
            budget.reserve(0)
            return super().judge(pair)

    result = run_scan(Paid(), budget=budget)
    waiting = [item for item in result.unchecked if item.clause and item.clause.chunk_id == LIMIT]
    assert waiting
    left = grade(result, [case("D", waiting[0].passage.chunk_id, Label.COMPATIBLE)])["D"]
    assert (left.processing, left.label) == (Processing.NOT_ASSESSED, None)
    assert "hết ngân sách" in left.reason


def test_failed_pair_is_not_a_correct_review():
    results = list(grade(run_scan(Failing(ONBOARDING, stop(JudgeError("LLM trả về HTTP 500."))))).values())
    card = scoring.score(results)
    assert results[2].processing is Processing.ERROR
    assert (card.reviewed, card.coverage) == (Ratio(0, 1), Ratio(2, 3))
    assert card.old_reviewed == Ratio(1, 1)  # cách tính cũ coi lời nhờ người đọc là xác minh đúng


def test_conclusion_rejected_by_the_checks_is_an_error():
    invented = Verdict(Label.COMPATIBLE, "Không trái nhau.", target_quote="Câu không có trong tài liệu.")
    results = list(grade(run_scan(Failing(ONBOARDING, lambda _: invented))).values())
    assert results[2].processing is Processing.ERROR
    assert scoring.score(results).reviewed == Ratio(0, 1)


def test_pair_that_only_needs_preparing_counts_as_assessed():
    before = date(2026, 12, 23)
    result = run_scan(as_of=before)
    assert any(item.target.chunk_id == HANDBOOK for item in result.upcoming)
    found = grade(result, [case("T", HANDBOOK, Label.COMPATIBLE, OLD_LIMIT, before)])["T"]
    assert (found.processing, found.label) == (Processing.ASSESSED, Label.COMPATIBLE)


def test_alert_outside_the_answers_is_listed_but_not_scored():
    pairs, unlisted = scoring.grade_scan(GOLD[1:], run_scan())
    assert HANDBOOK in {item.target for item in unlisted}
    assert scoring.score(pairs).precision == Ratio(0, 0)


def pair(expected: Label, label: Label | None, state: str = Processing.ASSESSED) -> object:
    shown = None if label is Label.COMPATIBLE else label
    return scoring.pair_result(case("X", HANDBOOK, expected), state, label, "", shown)


def test_swapped_alert_is_detected_but_not_correct():
    card = scoring.score(
        [
            pair(Label.STALE, Label.CONFLICT),
            pair(Label.CONFLICT, Label.CONFLICT),
            pair(Label.STALE, Label.COMPATIBLE),
            pair(Label.COMPATIBLE, Label.STALE),
            pair(Label.COMPATIBLE, Label.NEEDS_REVIEW),
            pair(Label.NEEDS_REVIEW, Label.NEEDS_REVIEW),
            pair(Label.CONFLICT, None, Processing.ERROR),
        ]
    )
    assert (card.detected, card.swapped, card.correct) == (Ratio(2, 4), Ratio(1, 2), Ratio(2, 7))
    assert (card.precision, card.old_precision, card.old_recall) == (Ratio(2, 3), Ratio(1, 3), Ratio(1, 4))
    assert (card.reviewed, card.over_reviewed, card.coverage) == (Ratio(1, 1), Ratio(1, 6), Ratio(6, 7))


def test_pair_cannot_have_a_label_without_being_assessed():
    with pytest.raises(ValueError, match="chỉ cặp đã xét mới có nhãn"):
        pair(Label.COMPATIBLE, Label.COMPATIBLE, Processing.NOT_FOUND)


@pytest.mark.parametrize(
    ("ratio", "low", "high"),
    [(Ratio(6, 6), 0.6097, 1.0), (Ratio(3, 12), 0.0889, 0.5323), (Ratio(0, 3), 0.0, 0.5615)],
)
def test_wilson_interval(ratio, low, high):
    assert ratio.interval == pytest.approx((low, high), abs=1e-4)


def test_empty_denominator_is_not_a_score(capsys):
    assert Ratio(0, 0).interval is None
    results = {"X": pair(Label.COMPATIBLE, Label.COMPATIBLE)}
    code, text = summary(results, capsys, "--min-recall", "1/1")
    assert "Phát hiện STALE hoặc CONFLICT: chưa tính được\n" in text
    assert code == 1


def test_floor_is_not_met_by_dropping_pairs():
    assert Ratio(9, 10).meets(Ratio(8, 10))
    assert not Ratio(7, 10).meets(Ratio(8, 10))
    assert not Ratio(5, 5).meets(Ratio(6, 6))


def run_main(script: object, monkeypatch: pytest.MonkeyPatch, *options: str) -> int:
    monkeypatch.setattr(script, "load_dotenv", lambda _: None)
    monkeypatch.setattr(sys, "argv", ["eval", *options])
    return script.main()


def test_dev_set_meets_the_floors_used_in_ci(monkeypatch, capsys):
    workflow = (ROOT / ".github/workflows/kiem-tra.yml").read_text(encoding="utf-8")
    assert " ".join(CI_FLOORS) in " ".join(workflow.split())
    assert run_main(eval_judge, monkeypatch, *CI_FLOORS) == 0
    assert "KHÔNG ĐẠT" not in capsys.readouterr().out


def test_missed_floor_fails_the_command(monkeypatch, capsys):
    assert run_main(eval_judge, monkeypatch, "--min-recall", "7/7") == 1
    assert "KHÔNG ĐẠT: phát hiện" in capsys.readouterr().out
    assert run_main(eval_judge, monkeypatch) == 0


def test_missing_coverage_fails_the_command_even_when_the_floor_is_met(capsys):
    results = grade(run_scan(hidden=DANANG))
    code, text = summary(results, capsys, "--min-recall", "1/1")
    assert code == 1
    assert "KHÔNG ĐẠT: mới xét 2/3 cặp có đáp án" in text


@pytest.mark.parametrize("floor", ["6", "7/6", "0/0", "100%"])
def test_malformed_floor_is_rejected(floor, monkeypatch, capsys):
    with pytest.raises(SystemExit) as stopped:
        run_main(eval_judge, monkeypatch, "--min-recall", floor)
    assert stopped.value.code == 2
    assert "ngưỡng phải có dạng 6/6" in capsys.readouterr().err


def test_json_keeps_what_is_needed_to_compare_two_runs(monkeypatch, tmp_path):
    path = tmp_path / "dev.json"
    assert run_main(eval_judge, monkeypatch, "--json", str(path)) == 0
    data = json.loads(path.read_text(encoding="utf-8"))
    assert {"model", "prompt_hash", "data_hash", "parameters", "calls", "cost_usd"} <= data["run"].keys()
    assert len(data["pairs"]) == data["scores"]["coverage"]["total"] == 15
    assert {"pair_id", "expected", "processing", "label", "reason"} <= data["pairs"][0].keys()
    assert set(data["policies"]) == {"CT-02", "HR-02", "LV-02"}


def test_holdout_details_go_to_the_file_and_not_to_the_screen(monkeypatch, tmp_path, capsys):
    pairs, unlisted = scoring.grade_scan(GOLD[:2], run_scan(hidden=DANANG))
    info = {"model": None, "calls": 0, "cost_usd": 0.0, "cited": {"count": 1, "total": 1}}
    info["scans"] = [{"policy": "HR-02", "as_of": "2027-01-04", "alerts": 3, "duration_ms": 1}]
    monkeypatch.setattr(eval_judge, "run", lambda *_: eval_output.Evaluation(pairs, unlisted, info))
    path = tmp_path / "chi-tiet.json"
    assert run_main(eval_judge, monkeypatch, "--split", "holdout", "--final", "--json", str(path)) == 0
    text = capsys.readouterr().out
    assert "Độ phủ trên cặp có đáp án: 1/2" in text
    assert not [name for name in ("HR-02", "HB-04", "FAQ-DN", "Theo từng chính sách") if name in text]
    assert [item["pair_id"] for item in json.loads(path.read_text(encoding="utf-8"))["pairs"]] == ["A", "B"]


def test_holdout_needs_a_file_for_the_details(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(eval_judge, "run", lambda *_: pytest.fail("không được chạy"))
    for options in ([], ["--json", str(tmp_path / "chua-co" / "a.json")]):
        with pytest.raises(SystemExit) as stopped:
            run_main(eval_judge, monkeypatch, "--split", "holdout", "--final", *options)
        assert stopped.value.code == 2
    assert "Thêm --json" in capsys.readouterr().err


def test_real_pairs_without_a_conclusion_are_reported_separately(monkeypatch, capsys):
    class Broken(RulesJudge):
        def judge(self, pair: JudgeInput) -> Verdict:
            if pair.source.doc_id == "GL-EXP-202607":
                raise BudgetExceeded("Đã dùng hết 1 lần gọi LLM.")
            if pair.source.doc_id == "GL-LINUX-202602":
                raise JudgeError("LLM từ chối xử lý cặp này.")
            return super().judge(pair)

    monkeypatch.setattr(eval_real, "RulesJudge", Broken)
    assert run_main(eval_real, monkeypatch) == 0
    text = capsys.readouterr().out
    assert "Độ phủ trên cặp có đáp án: 10/12" in text
    assert "1 đã tìm nhưng chưa xét, 1 lỗi" in text
    assert "Không chấm được: 2." in text


def test_recall_is_reported_at_both_depths():
    chunk = Chunk("A", "v1", "Mục 1", "Mục 1", "Nội dung")
    ranks = [1, 6, 50, 51, None]
    outcomes = [eval_retrieval.Outcome({"id": chunk.doc_id}, rank, False) for rank in ranks]
    assert eval_retrieval.recall(outcomes, 5) == Ratio(1, 5)
    assert eval_retrieval.recall(outcomes, 50) == Ratio(3, 5)


def test_prompt_hash_changes_with_the_prompt(monkeypatch):
    before = prompt_hash("llm")
    assert before != prompt_hash("baseline")
    assert prompt_hash("rules") is None
    monkeypatch.setattr(llm_judge, "_FINAL_RULES", "\n- Luôn hỏi lại.")
    assert prompt_hash("llm") != before
