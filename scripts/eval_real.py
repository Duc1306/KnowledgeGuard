"""Chấm 12 cặp thật, mỗi cặp chỉ với hai tài liệu của nó. Chạy: python scripts/eval_real.py --judge rules

Script đưa thẳng cặp đoạn vào bộ đối chiếu, nên không đo bước tìm kiếm. Đừng chỉnh luật theo bộ này,
vì sau đó điểm không còn là thước đo độc lập.
"""

import argparse
import sys
from collections import Counter
from datetime import date
from pathlib import Path

from check_dataset import read_jsonl
from dotenv import load_dotenv

from knowledgeguard.ingest import parse_dir
from knowledgeguard.llm_judge import Budget, BudgetExceeded, JudgeError, LLMJudge, client_from_env
from knowledgeguard.models import Chunk, DocVersion, JudgeInput, Label
from knowledgeguard.rules_judge import RulesJudge

ROOT = Path(__file__).resolve().parent.parent
ALERTS = {Label.CONFLICT, Label.STALE}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--judge", choices=("rules", "llm"), default="rules")
    parser.add_argument("--max-usd", type=float, default=1.0, help="giới hạn chi phí cho cả 12 cặp")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    budget = Budget(max_calls=30, max_usd=args.max_usd, max_seconds=900)
    try:
        judge = LLMJudge(client_from_env(), budget) if args.judge == "llm" else RulesJudge()
    except JudgeError as error:
        parser.error(str(error))

    parsed = [doc for folder in ("gitlab", "vbpl") for doc in parse_dir(ROOT / "data/real" / folder)]
    versions = {(doc.version.doc_id, doc.version.version): doc.version for doc in parsed}
    chunks = {(c.doc_id, c.version, c.locator): c for doc in parsed for c in doc.chunks}

    def passage(ref: dict) -> tuple[Chunk, DocVersion]:
        return chunks[ref["doc"], ref["version"], ref["locator"]], versions[ref["doc"], ref["version"]]

    outcomes: Counter[str] = Counter()
    for pair in read_jsonl(ROOT / "eval/answers/real.jsonl"):
        case = JudgeInput(
            *passage(pair["source"]), *passage(pair["target"]), as_of=date.fromisoformat(pair["as_of"])
        )
        expected = Label(pair["label"])
        try:
            verdict = judge.judge(case)
        except (JudgeError, BudgetExceeded) as error:
            outcomes["lỗi"] += 1
            print(f"{pair['id']} đáp án {expected}, KHÔNG CHẤM ĐƯỢC: {error}")
            continue
        missed = expected is not Label.COMPATIBLE and verdict.label is Label.COMPATIBLE
        outcomes["đúng"] += verdict.label is expected
        outcomes["bỏ sót"] += missed
        outcomes["báo nhầm"] += expected is Label.COMPATIBLE and verdict.label in ALERTS
        mark = "đúng" if verdict.label is expected else "BỎ SÓT" if missed else "sai"
        print(f"{pair['id']} đáp án {expected}, {args.judge} {verdict.label}, {mark}: {verdict.reason}")
    print(
        f"\nĐúng nhãn: {outcomes['đúng']}/12. Bỏ sót: {outcomes['bỏ sót']}. Báo nhầm: {outcomes['báo nhầm']}."
        f" Không chấm được: {outcomes['lỗi']}. Chi phí ước tính: {budget.usd:.4f} USD."
    )
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
