"""Chấm một bộ giữ kín nằm ngoài dự án, mỗi cặp chỉ với hai đoạn của nó.

Chạy: python scripts/eval_closed.py --questions Q.jsonl --answers A.csv --judge rules --json ket-qua.json

Script đưa thẳng cặp đoạn vào bộ đối chiếu, nên không đo bước tìm kiếm. Màn hình chỉ hiện điểm tổng. Chi tiết
từng cặp nằm trong file JSON. Đừng sửa luật hoặc prompt theo file đó rồi chấm lại trên chính bộ này.
"""

import argparse
import csv
import json
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

from dotenv import load_dotenv
from eval_output import Evaluation, add_options, check_options, data_hash, finish
from scoring import PairResult, Processing, failure, pair_result

from knowledgeguard.llm_judge import (
    Budget,
    BudgetExceeded,
    JudgeError,
    LLMJudge,
    client_from_env,
    prompt_hash,
)
from knowledgeguard.models import Chunk, DocStatus, DocVersion, Judge, JudgeInput, Label
from knowledgeguard.rules_judge import RulesJudge

ROOT = Path(__file__).resolve().parent.parent
LABELS = {
    "Lỗi thời": Label.STALE,
    "Mâu thuẫn": Label.CONFLICT,
    "Không mâu thuẫn": Label.COMPATIBLE,
    "Cần xác minh": Label.NEEDS_REVIEW,
}
WORKERS = 5
WAIT_SECONDS = 180.0


class SharedBudget(Budget):
    """Ngân sách dùng chung cho nhiều luồng.

    Mỗi lần gọi giữ trước chi phí tối đa, cao hơn nhiều so với chi phí thật. Khi các lần gọi đang chạy giữ hết
    phần còn lại, lần gọi mới chờ chúng tính lại tiền thay vì báo hết ngân sách.
    """

    def __init__(self, max_calls: int, max_usd: float, max_seconds: float) -> None:
        super().__init__(max_calls, max_usd, max_seconds)
        self._turn = threading.Condition()
        self._held = 0.0

    def reserve(self, worst_usd: float) -> None:
        with self._turn:
            self._turn.wait_for(
                lambda: self.usd + worst_usd <= self.max_usd or self._held <= 1e-9, timeout=WAIT_SECONDS
            )
            super().reserve(worst_usd)
            self._held += worst_usd

    def settle(self, reserved_usd: float, actual_usd: float) -> None:
        with self._turn:
            super().settle(reserved_usd, actual_usd)
            self._held -= reserved_usd
            self._turn.notify_all()


class FileCache:
    """Giữ câu trả lời hợp lệ trong một file, để chạy tiếp sau khi đứt mạng mà không trả tiền hai lần."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        lines = path.read_text("utf-8").splitlines() if path.exists() else []
        self._replies: dict[str, str] = dict(json.loads(line) for line in lines)

    @property
    def size(self) -> int:
        """Không dùng `__len__`, vì khi đó kho trống bị `if cache` coi là không có kho."""
        return len(self._replies)

    def llm_reply(self, key: str) -> str | None:
        return self._replies.get(key)

    def save_llm_reply(self, key: str, reply: str) -> None:
        with self._lock, self._path.open("a", encoding="utf-8") as file:
            self._replies[key] = reply
            file.write(json.dumps([key, reply], ensure_ascii=False) + "\n")


def to_case(row: dict) -> JudgeInput:
    """Ngày ban hành của B không đưa vào được, vì hệ thống chỉ có ngày hiệu lực."""
    replaces = _given(row["a_replaces"])
    old_text = _given(row["old_policy_text"])
    source, source_doc = _passage(row, "a", replaces)
    target, target_doc = _passage(row, "b", None)
    old = Chunk(f"{row['id']}-cu", "v1", row["a_section"], replaces or row["a_section"], old_text or "")
    return JudgeInput(
        source, source_doc, target, target_doc, _day(row["comparison_date"]), old if old_text else None
    )


def _passage(row: dict, side: str, supersedes: str | None) -> tuple[Chunk, DocVersion]:
    doc_id, section = f"{row['id']}-{side.upper()}", row[f"{side}_section"]
    title, starts = row[f"{side}_title"], _day(row[f"{side}_eff"])
    doc = DocVersion(doc_id, "v1", title, "Phòng Nhân sự", DocStatus.PUBLISHED, starts, supersedes=supersedes)
    return Chunk(doc_id, "v1", section, section, row[f"{side}_quote"]), doc


def _given(text: str) -> str | None:
    return None if text.strip().rstrip(".").lower() in ("", "không có") else text.strip()


def _day(text: str) -> date:
    return datetime.strptime(text.strip(), "%d/%m/%Y").date()


def grade(judge: Judge, row: dict, expected: Label) -> PairResult:
    case = to_case(row)
    refs = [
        {"doc": chunk.doc_id, "version": chunk.version, "locator": chunk.locator}
        for chunk in (case.source, case.target)
    ]
    pair = {"id": row["id"], "source": refs[0], "target": refs[1], "as_of": case.as_of.isoformat()}
    pair["label"] = expected.value
    try:
        verdict = judge.judge(case)
    except (JudgeError, BudgetExceeded) as error:
        return pair_result(pair, failure(error), None, str(error), None)
    shown = None if verdict.label is Label.COMPATIBLE else verdict.label
    return pair_result(pair, Processing.ASSESSED, verdict.label, verdict.reason, shown)


def read_set(questions: Path, answers: Path) -> list[tuple[dict, Label]]:
    rows = [json.loads(line) for line in questions.read_text("utf-8-sig").splitlines() if line.strip()]
    with answers.open(encoding="utf-8-sig", newline="") as file:
        labels = {row["id"]: LABELS[row["label"]] for row in csv.DictReader(file)}
    if len(rows) != len(labels) or {row["id"] for row in rows} != set(labels):
        raise ValueError("Mã cặp trong file câu hỏi và file đáp án không khớp nhau.")
    return [(row, labels[row["id"]]) for row in rows]


def matrix(results: list[PairResult]) -> list[str]:
    """Số cặp theo đáp án và nhãn nhận được. Không nêu mã cặp nào."""
    seen = Counter((r.expected, r.label) for r in results)
    columns = [*LABELS.values(), None]
    lines = ["Hàng là đáp án, cột là nhãn nhận được: STALE, CONFLICT, COMPATIBLE, NEEDS_REVIEW, chưa xét"]
    return lines + [f"  {row}: {[seen[row, column] for column in columns]}" for row in LABELS.values()]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--answers", type=Path, required=True)
    parser.add_argument("--judge", choices=("rules", "llm"), default="rules")
    parser.add_argument("--max-usd", type=float, default=1.0, help="giới hạn chi phí cho cả lần chấm")
    add_options(parser)
    args = parser.parse_args()
    if not args.json:
        parser.error("bộ giữ kín không in chi tiết ra màn hình. Thêm --json <file> để giữ lại chi tiết.")
    check_options(parser, args)
    if args.json.exists():
        parser.error(f"{args.json} đã có. Mỗi cách chấm chỉ chạy một lần trên bộ giữ kín.")
    pairs = read_set(args.questions, args.answers)
    load_dotenv(ROOT / ".env")
    budget = SharedBudget(max_calls=2 * len(pairs), max_usd=args.max_usd, max_seconds=540)
    try:
        client = client_from_env() if args.judge == "llm" else None
    except JudgeError as error:
        parser.error(str(error))
    cache = FileCache(args.json.with_suffix(".cache.jsonl")) if client else None
    reused = cache.size if cache else 0
    judge = LLMJudge(client, budget, cache) if client else RulesJudge()
    with ThreadPoolExecutor(WORKERS if client else 1) as pool:
        results = list(pool.map(lambda pair: grade(judge, *pair), pairs))
    info = {
        "script": "eval_closed.py",
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "split": args.questions.stem,
        "judge": args.judge,
        "model": client.model if client else None,
        "prompt_hash": prompt_hash(args.judge),
        "data_hash": data_hash([args.questions, args.answers]),
        "parameters": {"max_usd": args.max_usd, "workers": WORKERS, "reused_replies": reused},
        "calls": budget.calls,
        "cost_usd": budget.usd,
    }
    print(
        f"Bộ {info['split']}, {len(pairs)} cặp, judge {args.judge}, model {info['model'] or 'không dùng'},"
        f" {budget.calls} lần gọi LLM, chi phí ước tính {budget.usd:.4f} USD"
    )
    code = finish(Evaluation(results, [], info), args, details=False)
    print("\n".join(matrix(results)))
    return code


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
