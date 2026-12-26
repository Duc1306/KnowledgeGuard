"""Phần tính điểm dùng chung cho eval_judge.py và eval_real.py. Không in, không đọc file.

Mỗi cặp có hai trục. Trục xử lý cho biết hệ thống đã xét cặp đó tới đâu. Trục nghiệp vụ là một trong bốn nhãn
và chỉ có khi đã xét, nên cặp chưa được xét không bao giờ được tính là đúng.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from knowledgeguard.llm_judge import BudgetExceeded
from knowledgeguard.models import Label
from knowledgeguard.outbound import OutboundBlocked
from knowledgeguard.pipeline import Assessment, ScanResult

ALERT_LABELS = frozenset({Label.CONFLICT, Label.STALE})
NOT_ASSESSED_ERRORS = (
    BudgetExceeded,
    OutboundBlocked,
)  # lỗi nghĩa là cặp chưa được gửi đi, không phải bộ đối chiếu hỏng
_Z95 = 1.959964


class Processing(StrEnum):
    NOT_FOUND = "not_found"
    NOT_ASSESSED = "not_assessed"
    ERROR = "error"
    ASSESSED = "assessed"


@dataclass(frozen=True)
class PairResult:
    """Kết quả của một cặp có trong đáp án."""

    pair_id: str
    policy: str
    as_of: str
    source: str
    target: str
    expected: Label
    processing: Processing
    label: Label | None
    reason: str
    shown: Label | None = None  # nhãn của cảnh báo mà người dùng thấy, có cả khi cặp bị lỗi

    def __post_init__(self) -> None:
        if (self.processing is Processing.ASSESSED) != (self.label is not None):
            raise ValueError(f"{self.pair_id}: chỉ cặp đã xét mới có nhãn, và cặp đã xét phải có nhãn")


@dataclass(frozen=True)
class Unlisted:
    """Cảnh báo ngoài đáp án. Chưa ai chấm nên không tính vào điểm nào."""

    as_of: str
    source: str
    target: str
    processing: Processing
    label: Label | None
    quote: str
    reason: str


@dataclass(frozen=True)
class Ratio:
    count: int
    total: int

    def __str__(self) -> str:
        return f"{self.count}/{self.total}"

    @property
    def interval(self) -> tuple[float, float] | None:
        """Khoảng tin cậy Wilson 95%. None khi mẫu số là 0."""
        if self.total == 0:
            return None
        n, share, z2 = self.total, self.count / self.total, _Z95**2
        center = (share + z2 / (2 * n)) / (1 + z2 / n)
        margin = _Z95 * math.sqrt(share * (1 - share) / n + z2 / (4 * n * n)) / (1 + z2 / n)
        return max(0.0, center - margin), min(1.0, center + margin)

    def meets(self, floor: "Ratio") -> bool:
        """Tỷ lệ không thấp hơn ngưỡng và mẫu số không nhỏ hơn, để bớt cặp không làm điểm đạt ngưỡng."""
        return self.total >= floor.total and self.count * floor.total >= floor.count * self.total


@dataclass(frozen=True)
class Scorecard:
    correct: Ratio  # đúng nhãn / mọi cặp
    detected: Ratio  # cặp STALE hoặc CONFLICT được báo một trong hai nhãn / mọi cặp như vậy
    swapped: Ratio  # nhầm STALE với CONFLICT / số cặp đã phát hiện
    precision: Ratio  # cảnh báo đúng nhóm / cảnh báo STALE hoặc CONFLICT trên cặp có đáp án
    reviewed: Ratio  # ca cần xác minh được chuyển đúng / mọi ca cần xác minh
    over_reviewed: Ratio  # ca không cần nhưng vẫn chuyển xác minh / mọi ca không cần xác minh
    coverage: Ratio  # cặp đã xét / mọi cặp trong đáp án
    # Định nghĩa dùng tới ngày 25/12/2026, giữ lại để so với số đã công bố. Phải đúng hệt nhãn, cặp không có
    # cảnh báo được coi là COMPATIBLE, và cặp lỗi hiện thành NEEDS_REVIEW được tính là xác minh đúng.
    old_recall: Ratio
    old_precision: Ratio
    old_reviewed: Ratio


def score(results: Sequence[PairResult]) -> Scorecard:
    issues = [r for r in results if r.expected in ALERT_LABELS]
    detected = [r for r in issues if r.label in ALERT_LABELS]
    alerts = [r for r in results if r.label in ALERT_LABELS]
    unclear = [r for r in results if r.expected is Label.NEEDS_REVIEW]
    clear = [r for r in results if r.expected is not Label.NEEDS_REVIEW]
    old_alerts = [r for r in results if r.shown in ALERT_LABELS]
    return Scorecard(
        correct=Ratio(sum(r.label is r.expected for r in results), len(results)),
        detected=Ratio(len(detected), len(issues)),
        swapped=Ratio(sum(r.label is not r.expected for r in detected), len(detected)),
        precision=Ratio(len(detected), len(alerts)),
        reviewed=Ratio(sum(r.label is Label.NEEDS_REVIEW for r in unclear), len(unclear)),
        over_reviewed=Ratio(sum(r.label is Label.NEEDS_REVIEW for r in clear), len(clear)),
        coverage=Ratio(sum(r.processing is Processing.ASSESSED for r in results), len(results)),
        old_recall=Ratio(sum(r.shown is r.expected for r in issues), len(issues)),
        old_precision=Ratio(sum(r.shown is r.expected for r in old_alerts), len(old_alerts)),
        old_reviewed=Ratio(sum(r.shown is Label.NEEDS_REVIEW for r in unclear), len(unclear)),
    )


def by_policy(results: Sequence[PairResult]) -> dict[str, Scorecard]:
    names = sorted({r.policy for r in results})
    return {name: score([r for r in results if r.policy == name]) for name in names}


def shortfalls(card: Scorecard, floors: dict[str, Ratio]) -> list[str]:
    """Tên các trường của Scorecard thấp hơn ngưỡng. Đã đặt ngưỡng thì mọi cặp trong đáp án phải được xét."""
    if not floors:
        return []
    full = Ratio(1, 1)
    return [
        name for name, floor in {**floors, "coverage": full}.items() if not getattr(card, name).meets(floor)
    ]


def grade_scan(cases: Sequence[dict], result: ScanResult) -> tuple[list[PairResult], list[Unlisted]]:
    """Đối chiếu một lượt quét với các cặp trong đáp án có cùng ngày đối chiếu."""
    assessed = {(a.source.chunk_id, a.target.chunk_id): a for a in result.assessments}
    shown = {(a.source.chunk_id, a.target.chunk_id): a.verdict.label for a in result.alerts}
    expected = [(_chunk_id(case["source"]), _chunk_id(case["target"])) for case in cases]
    pairs = []
    for case, key in zip(cases, expected, strict=True):
        if key in assessed:
            processing, label, reason = _conclusion(assessed[key])
        else:
            processing, reason = _why_missing(result, *key)
            label = None
        pairs.append(pair_result(case, processing, label, reason, shown.get(key)))
    unlisted = []
    for key, item in assessed.items():
        if item.is_alert and key not in expected:
            processing, label, reason = _conclusion(item)
            quote = item.target.quote
            unlisted.append(Unlisted(result.as_of.isoformat(), *key, processing, label, quote, reason))
    return pairs, unlisted


def pair_result(
    case: dict, processing: Processing, label: Label | None, reason: str, shown: Label | None
) -> PairResult:
    source, target = _chunk_id(case["source"]), _chunk_id(case["target"])
    policy, expected = case["source"]["doc"], Label(case["label"])
    return PairResult(
        case["id"], policy, case["as_of"], source, target, expected, processing, label, reason, shown
    )


def failure(error: Exception) -> Processing:
    return Processing.NOT_ASSESSED if isinstance(error, NOT_ASSESSED_ERRORS) else Processing.ERROR


def _conclusion(item: Assessment) -> tuple[Processing, Label | None, str]:
    if item.error:
        return failure(item.error), None, str(item.error)
    return Processing.ASSESSED, item.verdict.label, item.verdict.reason


def _why_missing(result: ScanResult, source: str, target: str) -> tuple[Processing, str]:
    for item in result.unchecked:
        clause = item.clause.chunk_id if item.clause else None
        if item.passage.chunk_id == source or (clause, item.passage.chunk_id) == (source, target):
            return Processing.NOT_ASSESSED, item.reason
    return Processing.NOT_FOUND, "Bước tìm kiếm không đưa đoạn này ra đối chiếu."


def _chunk_id(ref: dict) -> str:
    return f"{ref['doc']}@{ref['version']}#{ref['locator']}"
