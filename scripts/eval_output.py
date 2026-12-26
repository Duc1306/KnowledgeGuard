"""Phần dòng lệnh dùng chung cho eval_judge.py và eval_real.py: tham số, bảng điểm, file JSON và mã thoát."""

import hashlib
import json
import re
from argparse import ArgumentParser, ArgumentTypeError, Namespace
from collections.abc import Iterable
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from scoring import (
    ALERT_LABELS,
    PairResult,
    Processing,
    Ratio,
    Scorecard,
    Unlisted,
    by_policy,
    score,
    shortfalls,
)

STATES = {
    Processing.NOT_FOUND: "chưa tìm thấy",
    Processing.NOT_ASSESSED: "đã tìm nhưng chưa xét",
    Processing.ERROR: "lỗi",
    Processing.ASSESSED: "đã xét",
}
FLOORS = {
    "min_label": ("correct", "đúng nhãn"),
    "min_recall": ("detected", "phát hiện, gồm cả báo nhầm giữa STALE và CONFLICT"),
    "min_precision": ("precision", "cảnh báo đúng nhóm"),
    "min_review": ("reviewed", "chuyển xác minh đúng"),
}


@dataclass(frozen=True)
class Evaluation:
    pairs: list[PairResult]
    unlisted: list[Unlisted]
    info: dict  # model, mã băm prompt, tham số, số lần gọi và chi phí của lần chạy


def add_options(parser: ArgumentParser) -> None:
    for option, (_, meaning) in FLOORS.items():
        parser.add_argument(
            f"--{option.replace('_', '-')}",
            type=_ratio,
            metavar="A/B",
            help=f"ngưỡng {meaning}. Trả mã 1 khi thấp hơn hoặc khi còn cặp chưa được xét",
        )
    parser.add_argument("--json", type=Path, metavar="FILE", help="ghi chi tiết từng cặp vào file này")


def check_options(parser: ArgumentParser, args: Namespace) -> None:
    """Báo ngay file không ghi được, trước khi trả tiền cho LLM."""
    if args.json and (args.json.is_dir() or not args.json.parent.is_dir()):
        parser.error(f"không ghi được {args.json}. Chọn tên file trong một thư mục đã có.")


def _ratio(text: str) -> Ratio:
    match = re.fullmatch(r"(\d+)/(\d+)", text)
    if match and int(match[1]) <= int(match[2]) and int(match[2]) > 0:
        return Ratio(int(match[1]), int(match[2]))
    raise ArgumentTypeError(f"ngưỡng phải có dạng 6/6, đang là {text}")


def data_hash(paths: Iterable[Path]) -> str:
    """Mã băm của đáp án và tài liệu, để biết hai lần chạy có cùng đầu vào không."""
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.name.encode() + b"\0" + path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()


def finish(evaluation: Evaluation, args: Namespace, *, details: bool, old_lines: Iterable[str] = ()) -> int:
    """In bảng điểm, ghi file JSON và trả về mã thoát. `details=False` không in gì về từng cặp."""
    card = score(evaluation.pairs)
    if args.json:
        args.json.write_text(json.dumps(_as_json(evaluation, card), ensure_ascii=False, indent=1), "utf-8")
    print("\n".join(_summary(evaluation, card)))
    print("\nCách tính cũ, chỉ để so với số công bố tới ngày 25/12/2026:")
    print(f"  Recall cũ, phải đúng hệt nhãn: {_plain(card.old_recall)}")
    print(f"  Precision cũ, phải đúng hệt nhãn: {_plain(card.old_precision)}")
    print(f"  Chuyển xác minh cũ, tính cả cặp bị lỗi: {_plain(card.old_reviewed)}")
    for line in old_lines:
        print(f"  {line}")
    if details:
        print("\n".join(_details(evaluation)))
    if args.json:
        print(f"\nĐã ghi chi tiết vào {args.json}")
    floors = {field: getattr(args, option) for option, (field, _) in FLOORS.items() if getattr(args, option)}
    failed = shortfalls(card, floors)
    for field, meaning in FLOORS.values():
        if field in failed:
            print(f"KHÔNG ĐẠT: {meaning} {_plain(getattr(card, field))}, ngưỡng {floors[field]}")
    if "coverage" in failed:
        print(f"KHÔNG ĐẠT: mới xét {card.coverage} cặp có đáp án, cần xét đủ khi đã đặt ngưỡng")
    return 1 if failed else 0


def _summary(evaluation: Evaluation, card: Scorecard) -> list[str]:
    missing = [r.processing for r in evaluation.pairs if r.processing is not Processing.ASSESSED]
    why = ", ".join(f"{missing.count(s)} {name}" for s, name in STATES.items() if s in missing)
    outside = [item.label for item in evaluation.unlisted]
    alerts = sum(label in ALERT_LABELS for label in outside)
    failed = outside.count(None)
    return [
        "",
        f"Độ phủ trên cặp có đáp án: {_with_interval(card.coverage)}" + (f". Còn lại: {why}" if why else ""),
        f"Đúng nhãn: {_with_interval(card.correct)}",
        f"Phát hiện STALE hoặc CONFLICT: {_with_interval(card.detected)}",
        f"  Trong đó nhầm giữa hai nhãn: {_plain(card.swapped)}",
        f"Cảnh báo đúng nhóm, trên cặp có đáp án: {_with_interval(card.precision)}",
        f"Chuyển xác minh đúng: {_with_interval(card.reviewed)}",
        f"  Chuyển xác minh thừa: {_plain(card.over_reviewed)}",
        f"Ngoài đáp án, chưa chấm: {len(outside)}, gồm {alerts} STALE hoặc CONFLICT,"
        f" {len(outside) - alerts - failed} cần xác minh, {failed} chưa có kết luận",
    ]


def _details(evaluation: Evaluation) -> list[str]:
    lines = ["\nTheo từng chính sách:"]
    for policy, card in by_policy(evaluation.pairs).items():
        lines.append(
            f"  {policy}: đúng nhãn {_plain(card.correct)}, phát hiện {_plain(card.detected)},"
            f" cảnh báo đúng nhóm {_plain(card.precision)}, xác minh {_plain(card.reviewed)},"
            f" độ phủ {_plain(card.coverage)}"
        )
    missing = [r for r in evaluation.pairs if r.label is None]
    wrong = [r for r in evaluation.pairs if r.label not in (None, r.expected)]
    lines.append(f"\nThiếu độ phủ: {len(missing)}")
    lines += [f"  {_place(r)}: cần {r.expected}, {STATES[r.processing]} ({r.reason})" for r in missing]
    lines.append(f"\nSai nhãn: {len(wrong)}")
    lines += [f"  {_place(r)}: cần {r.expected}, nhận {r.label} ({r.reason})" for r in wrong]
    lines.append(
        f"\nNgoài đáp án, người đánh giá cần xét trước khi chốt Precision: {len(evaluation.unlisted)}"
    )
    for item in evaluation.unlisted:
        outcome = item.label or STATES[item.processing]
        lines.append(f"  {outcome} {item.source} -> {item.target}: “{item.quote}” ({item.reason})")
    return lines


def _place(result: PairResult) -> str:
    return f"{result.pair_id} {result.source} -> {result.target}"


def _plain(ratio: Ratio) -> str:
    return str(ratio) if ratio.total else "chưa tính được"


def _with_interval(ratio: Ratio) -> str:
    if ratio.interval is None:
        return _plain(ratio)
    low, high = ratio.interval
    return f"{ratio} (khoảng tin cậy 95%: {low:.0%} đến {high:.0%})"


def _as_json(evaluation: Evaluation, card: Scorecard) -> dict:
    return {
        "run": evaluation.info,
        "scores": _scores(card),
        "policies": {name: _scores(part) for name, part in by_policy(evaluation.pairs).items()},
        "pairs": [asdict(result) for result in evaluation.pairs],
        "unlisted": [asdict(item) for item in evaluation.unlisted],
    }


def _scores(card: Scorecard) -> dict:
    ratios = {field.name: getattr(card, field.name) for field in fields(card)}
    return {name: asdict(ratio) | {"interval95": ratio.interval} for name, ratio in ratios.items()}
