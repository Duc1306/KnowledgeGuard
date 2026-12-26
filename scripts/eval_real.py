"""Chấm 12 cặp thật, mỗi cặp chỉ với hai tài liệu của nó. Chạy: python scripts/eval_real.py --judge rules

Script đưa thẳng cặp đoạn vào bộ đối chiếu, nên không đo bước tìm kiếm. Đừng chỉnh luật theo bộ này,
vì sau đó điểm không còn là thước đo độc lập.
"""

import argparse
import sys
from datetime import date, datetime
from pathlib import Path

from check_dataset import read_jsonl
from dotenv import load_dotenv
from eval_output import Evaluation, add_options, check_options, data_hash, finish
from scoring import ALERT_LABELS, PairResult, Processing, failure, pair_result, score

from knowledgeguard.ingest import parse_dir
from knowledgeguard.llm_judge import (
    Budget,
    BudgetExceeded,
    JudgeError,
    LLMJudge,
    client_from_env,
    prompt_hash,
)
from knowledgeguard.models import Chunk, DocVersion, JudgeInput, Label
from knowledgeguard.rules_judge import RulesJudge

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--judge", choices=("rules", "llm"), default="rules")
    parser.add_argument("--max-usd", type=float, default=1.0, help="giới hạn chi phí cho cả 12 cặp")
    add_options(parser)
    args = parser.parse_args()
    check_options(parser, args)
    load_dotenv(ROOT / ".env")
    budget = Budget(max_calls=30, max_usd=args.max_usd, max_seconds=900)
    try:
        client = client_from_env() if args.judge == "llm" else None
    except JudgeError as error:
        parser.error(str(error))
    judge = LLMJudge(client, budget) if client else RulesJudge()

    parsed = [doc for folder in ("gitlab", "vbpl") for doc in parse_dir(ROOT / "data/real" / folder)]
    versions = {(doc.version.doc_id, doc.version.version): doc.version for doc in parsed}
    chunks = {(c.doc_id, c.version, c.locator): c for doc in parsed for c in doc.chunks}

    def passage(ref: dict) -> tuple[Chunk, DocVersion]:
        return chunks[ref["doc"], ref["version"], ref["locator"]], versions[ref["doc"], ref["version"]]

    answers = ROOT / "eval/answers/real.jsonl"
    results: list[PairResult] = []
    for pair in read_jsonl(answers):
        case = JudgeInput(
            *passage(pair["source"]), *passage(pair["target"]), as_of=date.fromisoformat(pair["as_of"])
        )
        try:
            verdict = judge.judge(case)
        except (JudgeError, BudgetExceeded) as error:
            results.append(pair_result(pair, failure(error), None, str(error), None))
            continue
        shown = None if verdict.label is Label.COMPATIBLE else verdict.label
        results.append(pair_result(pair, Processing.ASSESSED, verdict.label, verdict.reason, shown))
    documents = [path for path in (ROOT / "data/real").rglob("*") if path.is_file()]
    info = {
        "script": "eval_real.py",
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "split": "real",
        "judge": args.judge,
        "model": client.model if client else None,
        "prompt_hash": prompt_hash(args.judge),
        "data_hash": data_hash([answers, *documents]),
        "parameters": {
            "max_output_tokens": client.max_tokens if client else None,
            "max_calls": budget.max_calls,
            "max_seconds": budget.max_seconds,
            "max_usd": args.max_usd,
        },
        "calls": budget.calls,
        "cost_usd": budget.usd,
    }
    print(
        f"Dữ liệu thật, judge {args.judge}, model {info['model'] or 'không dùng'},"
        f" {budget.calls} lần gọi LLM, chi phí ước tính {budget.usd:.4f} USD"
    )
    return finish(Evaluation(results, [], info), args, details=True, old_lines=[_old_line(results)])


def _old_line(results: list[PairResult]) -> str:
    """Dòng tổng của script trước ngày 25/12/2026. "Báo nhầm" không tính lần chuyển xác minh thừa."""
    needs_action = [r for r in results if r.expected is not Label.COMPATIBLE]
    missed = sum(r.label is Label.COMPATIBLE for r in needs_action)
    false_alarms = sum(r.expected is Label.COMPATIBLE and r.label in ALERT_LABELS for r in results)
    failed = sum(r.label is None for r in results)
    return (
        f"Đúng nhãn: {score(results).correct}. Bỏ sót: {missed}/{len(needs_action)}."
        f" Báo nhầm: {false_alarms}. Không chấm được: {failed}."
    )


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
