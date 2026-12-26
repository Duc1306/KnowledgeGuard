"""Chấm toàn bộ luồng quét trên tập dev. Chạy: python scripts/eval_judge.py --judge rules

Trả mã 1 khi điểm thấp hơn ngưỡng đặt bằng --min-label, --min-recall, --min-precision hoặc --min-review.
"""

import argparse
import sys
from datetime import date, datetime
from pathlib import Path

from check_dataset import read_jsonl
from dotenv import load_dotenv
from eval_output import Evaluation, add_options, check_options, data_hash, finish
from scoring import ALERT_LABELS, PairResult, Unlisted, grade_scan

from knowledgeguard.ingest import parse_dir, parse_file
from knowledgeguard.llm_judge import (
    BaselineJudge,
    Budget,
    JudgeError,
    LLMClient,
    LLMJudge,
    client_from_env,
    prompt_hash,
)
from knowledgeguard.models import MAX_CONTEXT_ROUNDS, TOP_K, Alert, Chunk, Judge
from knowledgeguard.pipeline import MAX_CANDIDATES, build_retriever, scan
from knowledgeguard.retrieve import Embedder, FastEmbedder
from knowledgeguard.rules_judge import RulesJudge
from knowledgeguard.store import Store

ROOT = Path(__file__).resolve().parent.parent
MAX_CALLS = 200  # cho mỗi lượt quét
MAX_SECONDS = 900


def _is_cited_exactly(alert: Alert, store: Store) -> bool:
    chunks: tuple[Chunk, Chunk] = (alert.source, alert.target)
    return not alert.problems and all(store.get_chunk(chunk.chunk_id) == chunk for chunk in chunks)


def make_judge(name: str, client: LLMClient | None, budget: Budget) -> Judge:
    if name == "rules" or client is None:
        return RulesJudge()
    return LLMJudge(client, budget) if name == "llm" else BaselineJudge(client, budget)


def run(split: str, judge_name: str, embedder: Embedder | None, max_usd: float) -> Evaluation:
    client = None if judge_name == "rules" else client_from_env()
    answers = ROOT / f"eval/answers/{split}.jsonl"
    docs, updates = ROOT / "data/docs" / split, ROOT / "data/updates" / split
    cases = read_jsonl(answers)
    pairs: list[PairResult] = []
    unlisted: list[Unlisted] = []
    scans: list[dict] = []
    alerts = cited = calls = 0
    cost = 0.0
    for path in sorted(updates.glob("*.md")):
        store = Store(":memory:")
        for doc in parse_dir(docs):
            store.add_document(doc)
        policy = parse_file(path)
        store.add_document(policy)
        store.set_authority(policy.version.doc_id, policy.version.version, True, "Người chấm")
        mine = [case for case in cases if case["source"]["doc"] == policy.version.doc_id]
        for as_of in sorted({date.fromisoformat(case["as_of"]) for case in mine}):
            budget = Budget(max_calls=MAX_CALLS, max_usd=max_usd - cost, max_seconds=MAX_SECONDS)
            judge = make_judge(judge_name, client, budget)
            result = scan(
                store, build_retriever(store, as_of, embedder), judge, policy.version.doc_id, as_of, budget
            )
            cost += budget.usd
            calls += budget.calls
            graded, extra = grade_scan([case for case in mine if case["as_of"] == as_of.isoformat()], result)
            pairs += graded
            unlisted += extra
            shown = [alert for alert in result.alerts if alert.verdict.label in ALERT_LABELS]
            alerts += len(shown)
            cited += sum(_is_cited_exactly(alert, store) for alert in shown)
            scans.append(
                {
                    "policy": result.doc_id,
                    "as_of": as_of.isoformat(),
                    "alerts": len(result.alerts),
                    "duration_ms": result.duration_ms,
                }
            )
    info = {
        "script": "eval_judge.py",
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "split": split,
        "judge": judge_name,
        "model": client.model if client else None,
        "prompt_hash": prompt_hash(judge_name),
        "data_hash": data_hash([answers, *docs.glob("*"), *updates.glob("*")]),
        "parameters": {
            "embedding_model": getattr(embedder, "model_name", None),
            "top_k": TOP_K,
            "max_candidates": MAX_CANDIDATES,
            "max_context_rounds": MAX_CONTEXT_ROUNDS,
            "max_output_tokens": client.max_tokens if client else None,
            "max_calls_per_scan": MAX_CALLS,
            "max_seconds_per_scan": MAX_SECONDS,
            "max_usd": max_usd,
        },
        "calls": calls,
        "cost_usd": cost,
        "scans": scans,
        "cited": {"count": cited, "total": alerts},
    }
    return Evaluation(pairs, unlisted, info)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--judge", choices=("rules", "llm", "baseline"), default="rules")
    parser.add_argument("--split", choices=("dev", "holdout"), default="dev")
    parser.add_argument("--final", action="store_true", help="bắt buộc khi chạy tập holdout")
    parser.add_argument("--embeddings", choices=("on", "off"), default="off")
    parser.add_argument("--max-usd", type=float, default=2.0, help="giới hạn chi phí cho toàn bộ lần chấm")
    add_options(parser)
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    is_holdout = args.split == "holdout"
    if is_holdout and not args.final:
        parser.error("tập holdout chỉ dùng cho lần đánh giá cuối. Thêm --final nếu đúng là lần đó.")
    if is_holdout and not args.json:
        parser.error("tập holdout không in chi tiết ra màn hình. Thêm --json <file> để giữ lại chi tiết.")
    check_options(parser, args)
    embedder = FastEmbedder() if args.embeddings == "on" else None
    try:
        evaluation = run(args.split, args.judge, embedder, args.max_usd)
    except JudgeError as error:
        parser.error(str(error))
    info = evaluation.info
    print(
        f"Tập {args.split}, judge {args.judge}, model {info['model'] or 'không dùng'},"
        f" embedding {args.embeddings}, {info['calls']} lần gọi LLM, chi phí {info['cost_usd']:.4f} USD"
    )
    if not is_holdout:
        for item in info["scans"]:
            print(
                f"{item['policy']} ngày {item['as_of']}: {item['alerts']} cảnh báo, {item['duration_ms']} ms"
            )
    cited = f"Trích dẫn đúng: {info['cited']['count']}/{info['cited']['total']}"
    return finish(evaluation, args, details=not is_holdout, old_lines=[cited])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
