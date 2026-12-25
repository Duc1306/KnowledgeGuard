"""Chấm toàn bộ luồng quét trên tập dev. Chạy: python scripts/eval_judge.py --judge rules"""

import argparse
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from check_dataset import read_jsonl
from dotenv import load_dotenv

from knowledgeguard.ingest import parse_dir, parse_file
from knowledgeguard.llm_judge import (
    BaselineJudge,
    Budget,
    LLMClient,
    LLMJudge,
    MissingAPIKeyError,
    client_from_env,
)
from knowledgeguard.models import Alert, Chunk, Judge, Label
from knowledgeguard.pipeline import ScanResult, build_retriever, scan
from knowledgeguard.retrieve import Embedder, FastEmbedder
from knowledgeguard.rules_judge import RulesJudge
from knowledgeguard.store import Store

ROOT = Path(__file__).resolve().parent.parent
ALERT_LABELS = (Label.CONFLICT, Label.STALE)

Key = tuple[str, str]


@dataclass
class Score:
    """Kết quả gộp của mọi lượt quét. Cảnh báo ngoài đáp án được tách riêng để người đọc xét."""

    issues: int = 0
    found: int = 0
    listed: int = 0
    correct: int = 0
    alerts: int = 0
    cited: int = 0
    reviews: int = 0
    reviewed: int = 0
    wrong: list[str] = field(default_factory=list)
    missed: list[str] = field(default_factory=list)
    unlisted: list[str] = field(default_factory=list)

    def grade(self, cases: list[dict], result: ScanResult, store: Store) -> None:
        produced = {_key(alert): alert for alert in result.alerts}
        expected = {(_ref(case["source"]), _ref(case["target"])): case for case in cases}
        for key, case in expected.items():
            self._grade_case(case, produced.get(key), result, key)
        for key, alert in produced.items():
            if alert.verdict.label in ALERT_LABELS:
                self.alerts += 1
                self.cited += _is_cited_exactly(alert, store)
            if key not in expected:
                self.unlisted.append(_describe(alert))

    def _grade_case(self, case: dict, alert: Alert | None, result: ScanResult, key: Key) -> None:
        wanted = Label(case["label"])
        actual = alert.verdict.label if alert else Label.COMPATIBLE
        self.issues += wanted in ALERT_LABELS
        self.found += wanted in ALERT_LABELS and actual is wanted
        self.reviews += wanted is Label.NEEDS_REVIEW
        self.reviewed += wanted is Label.NEEDS_REVIEW and actual is wanted
        self.listed += actual in ALERT_LABELS
        self.correct += actual in ALERT_LABELS and actual is wanted
        if actual is wanted:
            return
        line = f"{case['id']} {key[0]} -> {key[1]}: cần {wanted}, nhận {_outcome(alert, result, key)}"
        (self.wrong if alert else self.missed).append(line)


def _ref(ref: dict) -> str:
    return f"{ref['doc']}@{ref['version']}#{ref['locator']}"


def _key(alert: Alert) -> Key:
    return alert.source.chunk_id, alert.target.chunk_id


def _outcome(alert: Alert | None, result: ScanResult, key: Key) -> str:
    if alert:
        return f"{alert.verdict.label} ({alert.verdict.reason})"
    for finding in result.compatible:
        if (finding.source.chunk_id, finding.target.chunk_id) == key:
            return f"COMPATIBLE ({finding.reason})"
    for item in result.unchecked:
        skipped = (item.clause.chunk_id, item.passage.chunk_id) if item.clause else item.passage.chunk_id
        if skipped in (key, key[0]):
            return f"chưa đối chiếu ({item.reason})"
    return "không tìm thấy đoạn này khi truy xuất"


def _is_cited_exactly(alert: Alert, store: Store) -> bool:
    chunks: tuple[Chunk, Chunk] = (alert.source, alert.target)
    return not alert.problems and all(store.get_chunk(chunk.chunk_id) == chunk for chunk in chunks)


def _describe(alert: Alert) -> str:
    source, target = _key(alert)
    return f"{alert.verdict.label} {source} -> {target}: “{alert.target.quote}” ({alert.verdict.reason})"


def make_judge(name: str, client: LLMClient | None, budget: Budget) -> Judge:
    if name == "rules" or client is None:
        return RulesJudge()
    return LLMJudge(client, budget) if name == "llm" else BaselineJudge(client, budget)


def run(split: str, judge_name: str, embedder: Embedder | None, max_usd: float) -> tuple[Score, float]:
    client = None if judge_name == "rules" else client_from_env()
    cases = read_jsonl(ROOT / f"eval/answers/{split}.jsonl")
    score, cost = Score(), 0.0
    for path in sorted((ROOT / "data/updates" / split).glob("*.md")):
        store = Store(":memory:")
        for doc in parse_dir(ROOT / "data/docs" / split):
            store.add_document(doc)
        policy = parse_file(path)
        store.add_document(policy)
        store.set_authority(policy.version.doc_id, policy.version.version, True, "Người chấm")
        mine = [case for case in cases if case["source"]["doc"] == policy.version.doc_id]
        for as_of in sorted({date.fromisoformat(case["as_of"]) for case in mine}):
            budget = Budget(max_calls=200, max_usd=max_usd - cost, max_seconds=900)
            judge = make_judge(judge_name, client, budget)
            result = scan(
                store, build_retriever(store, as_of, embedder), judge, policy.version.doc_id, as_of, budget
            )
            cost += budget.usd
            print(f"{result.doc_id} ngày {as_of}: {len(result.alerts)} cảnh báo, {result.duration_ms} ms")
            score.grade([case for case in mine if case["as_of"] == as_of.isoformat()], result, store)
    return score, cost


def report(score: Score) -> None:
    print(f"\nRecall: {score.found}/{score.issues}")
    print(f"Precision trên các cặp có đáp án: {score.correct}/{score.listed}")
    print(f"Trích dẫn đúng: {score.cited}/{score.alerts}")
    print(f"Chuyển xác minh đúng: {score.reviewed}/{score.reviews}")
    sections = (
        ("Sai nhãn", score.wrong),
        ("Bỏ sót", score.missed),
        ("Ngoài đáp án, người đánh giá cần xét trước khi chốt Precision", score.unlisted),
    )
    for title, lines in sections:
        print(f"\n{title}: {len(lines)}")
        for line in lines:
            print(f"  {line}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--judge", choices=("rules", "llm", "baseline"), default="rules")
    parser.add_argument("--split", choices=("dev", "holdout"), default="dev")
    parser.add_argument("--final", action="store_true", help="bắt buộc khi chạy tập holdout")
    parser.add_argument("--embeddings", choices=("on", "off"), default="off")
    parser.add_argument("--max-usd", type=float, default=2.0, help="giới hạn chi phí cho toàn bộ lần chấm")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    if args.split == "holdout" and not args.final:
        parser.error("tập holdout chỉ dùng cho lần đánh giá cuối. Thêm --final nếu đúng là lần đó.")
    embedder = FastEmbedder() if args.embeddings == "on" else None
    try:
        score, cost = run(args.split, args.judge, embedder, args.max_usd)
    except MissingAPIKeyError as error:
        parser.error(str(error))
    print(f"Tập {args.split}, judge {args.judge}, embedding {args.embeddings}, chi phí {cost:.4f} USD")
    report(score)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
