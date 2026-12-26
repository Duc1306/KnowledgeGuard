"""Rà soát toàn kho: tìm các đoạn đang trái nhau giữa những tài liệu cùng áp dụng vào một ngày."""

import sys
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date
from functools import cache

from knowledgeguard.cases import standing
from knowledgeguard.coverage import Unread, unread
from knowledgeguard.llm_judge import Budget, BudgetExceeded
from knowledgeguard.models import TOP_K, Alert, AlertStatus, Chunk, DocVersion, Judge
from knowledgeguard.observability import fields_of, observed
from knowledgeguard.outbound import OutboundBlocked
from knowledgeguard.pipeline import (
    LABEL_ORDER,
    MAX_CANDIDATES,
    ON_TOPIC,
    Assessment,
    Assessor,
    Finding,
    Lineage,
    Run,
    ScanError,
    Unchecked,
    has_failed,
    is_context_only,
    is_policy,
    passage_words,
    past_exception,
    save_alerts,
    text_key,
    topic_coverage,
    topics_of,
)
from knowledgeguard.retrieve import RetrievalError, Retriever
from knowledgeguard.store import Store
from knowledgeguard.units import comparable, parse_quantities

_NO_RULE = "Điều khoản chỉ nêu phạm vi hoặc hiệu lực, không đặt ra quy định để đối chiếu."
_NO_RELATED = "Không tìm thấy đoạn liên quan trong các tài liệu khác nên chưa có gì để đối chiếu."
_DECIDED = frozenset({AlertStatus.APPROVED, AlertStatus.VERIFYING})


@dataclass(frozen=True)
class SkippedDocument:
    """Tài liệu không áp dụng vào ngày đối chiếu nên không được rà soát."""

    doc: DocVersion
    reason: str


@dataclass(frozen=True)
class AuditResult:
    as_of: date
    judge: str
    duration_ms: int
    cost_usd: float | None
    documents: int  # số tài liệu đang áp dụng
    clauses: int  # số điều khoản có quy định trong các tài liệu đó
    pairs: int  # số cặp đoạn đã có kết luận, không tính cặp bộ đối chiếu trả lời lỗi
    related_pairs: int  # số cặp đoạn liên quan tìm được, gồm cả cặp chưa đối chiếu
    alerts: tuple[Alert, ...]
    compatible: tuple[Finding, ...]
    unchecked: tuple[Unchecked, ...]
    skipped: tuple[SkippedDocument, ...]
    out_of_budget: bool  # chạy lại cùng ngày thì làm tiếp phần còn lại
    unread: tuple[Unread, ...] = ()  # tài liệu có phần chưa đọc được, nên chưa được đối chiếu hết


@dataclass(frozen=True)
class _Pair:
    """Hai đoạn liên quan ở hai tài liệu, không phân biệt bên nào là nguồn. `left` có mã đoạn nhỏ hơn."""

    left: Chunk
    right: Chunk
    overlap: float  # tỷ lệ chữ chung, lấy chiều cao hơn
    is_over_cap: bool

    @property
    def reading_order(self) -> tuple[bool, bool, float, str, str]:
        """Cùng chủ đề trước, rồi đến cặp ghi hai mức khác nhau, rồi đến cặp có nhiều chữ chung."""
        ids = self.left.chunk_id, self.right.chunk_id
        return self.overlap < ON_TOPIC, not _states_other_value(*self.sides), -self.overlap, *ids

    @property
    def sides(self) -> tuple[Chunk, Chunk]:
        return self.left, self.right


@dataclass
class _Compared:
    """Những gì đã làm được trước khi hết cặp hoặc chạm giới hạn."""

    assessments: list[Assessment] = field(default_factory=list)
    unreached: list[Unchecked] = field(default_factory=list)
    out_of_budget: bool = False


@observed("kg.audit", fields_of("documents", "clauses", "pairs", "alerts", "unchecked", "out_of_budget"))
def audit(
    store: Store, retriever: Retriever, judge: Judge, as_of: date, budget: Budget | None = None
) -> AuditResult:
    """Đối chiếu mọi điều khoản đang áp dụng vào `as_of` với đoạn liên quan trong tài liệu khác.

    `retriever` lấy từ `build_retriever` với cùng ngày. Mỗi cặp đoạn được đối chiếu nhiều nhất một lần.
    Cặp chưa tới lượt vì chạm giới hạn nằm trong `unchecked`.
    """
    run = Run("audit", judge, budget)
    lineage = Lineage(store)
    assessor = Assessor(store, judge, as_of, run, lineage)
    in_force = assessor.in_force
    skipped = [
        SkippedDocument(doc, assessor.why_not_in_force(doc))
        for doc in store.list_documents()
        if doc.doc_id not in in_force
    ]
    chunks = [chunk for doc in in_force.values() for chunk in store.chunks(doc.doc_id, doc.version)]
    clauses = [chunk for chunk in chunks if not is_context_only(chunk)]
    try:
        if not in_force:
            raise ScanError(f"Không có tài liệu nào áp dụng vào ngày {as_of:%d/%m/%Y}")
        pairs = _related_pairs(clauses, retriever)
    except (ScanError, RetrievalError) as error:
        run.finish(store, str(error))
        raise
    sides = _Sides(store, as_of, in_force)
    done = _compare(sorted(pairs, key=lambda pair: pair.reading_order), assessor, sides, run)
    alerts = save_alerts(store, judge, done.assessments, run.key)
    sides.close_reversed(done.assessments)
    paired = {chunk for pair in pairs for chunk in pair.sides}
    return AuditResult(
        as_of=as_of,
        judge=judge.name,
        duration_ms=run.finish(store),
        cost_usd=run.cost,
        documents=len(in_force),
        clauses=len(clauses),
        pairs=sum(not has_failed(item.problems) for item in done.assessments),
        related_pairs=len(pairs),
        alerts=tuple(sorted(alerts, key=lambda alert: LABEL_ORDER.index(alert.verdict.label))),
        compatible=tuple(
            Finding(item.source, item.target, item.verdict.reason, item.cited)
            for item in done.assessments
            if not item.is_alert
        ),
        unchecked=(
            *done.unreached,
            *(Unchecked(clause, _NO_RELATED) for clause in clauses if clause not in paired),
            *(Unchecked(chunk, _NO_RULE) for chunk in chunks if is_context_only(chunk)),
        ),
        skipped=tuple(skipped),
        out_of_budget=done.out_of_budget,
        unread=unread(store, in_force.values()),
    )


def _related_pairs(clauses: list[Chunk], retriever: Retriever) -> list[_Pair]:
    """Với mỗi điều khoản, lấy `TOP_K` đoạn đứng đầu và mọi đoạn cùng chủ đề ở tài liệu khác.

    Cặp chỉ vượt giới hạn khi nó nằm ngoài `MAX_CANDIDATES` đoạn đầu của cả hai điều khoản.
    """
    words = {clause: passage_words(clause) for clause in clauses}
    found: dict[tuple[Chunk, Chunk], _Pair] = {}
    for clause in clauses:
        ranked = [
            candidate.chunk
            for candidate in retriever.search(clause.quote, sys.maxsize, frozenset({clause.doc_id}))
            if candidate.chunk in words
        ]
        topics = topics_of(clause.quote)
        overlaps = {chunk: topic_coverage(topics, words[chunk]) for chunk in ranked}
        first = ranked[:TOP_K]
        related = [*first, *(chunk for chunk in ranked[TOP_K:] if overlaps[chunk] >= ON_TOPIC)]
        for position, chunk in enumerate(related):
            left, right = sorted((clause, chunk), key=lambda side: side.chunk_id)
            pair = _Pair(left, right, overlaps[chunk], position >= MAX_CANDIDATES)
            if known := found.get((left, right)):
                pair = replace(
                    pair,
                    overlap=max(pair.overlap, known.overlap),
                    is_over_cap=pair.is_over_cap and known.is_over_cap,
                )
            found[left, right] = pair
    return list(found.values())


def _states_other_value(left: Chunk, right: Chunk) -> bool:
    return any(
        comparable(ours, theirs) and ours.value != theirs.value
        for ours in parse_quantities(left.quote)
        for theirs in parse_quantities(right.quote)
    )


def _compare(pairs: Iterable[_Pair], assessor: Assessor, sides: "_Sides", run: Run) -> _Compared:
    """Dừng khi hết ngân sách, hoặc khi bộ đối chiếu lỗi `TOP_K` cặp liền nhau."""
    done = _Compared()
    stopped, failures = "", 0
    for pair in pairs:
        source, target = sides.orient(pair)
        why = stopped or (f"mỗi điều khoản chỉ đọc {MAX_CANDIDATES} đoạn" if pair.is_over_cap else "")
        if not why:
            try:
                item = assessor.compare(source, target)
            except BudgetExceeded as error:
                run.failures.append(f"Dừng trước {source.chunk_id} và {target.chunk_id}: {error}")
                why = stopped = "lượt rà soát đã hết ngân sách"
                done.out_of_budget = True
            except OutboundBlocked as error:
                run.failures.append(f"{source.chunk_id} và {target.chunk_id}: {error}")
                why = str(error)
            else:
                failures = failures + 1 if has_failed(item.problems) else 0
                if failures == TOP_K:
                    stopped = f"bộ đối chiếu gặp lỗi {TOP_K} cặp liền nhau"
                done.assessments.append(item)
        if why:
            reason = f"Chưa đối chiếu với {source.locator} của {source.doc_id} vì {why}."
            done.unreached.append(Unchecked(target, reason, source))
    return done


class _Sides:
    """Chọn bên làm nguồn cho mỗi cặp, sao cho lượt sau chọn lại đúng như lượt trước.

    Cặp đã có người quyết định giữ nguyên chiều của quyết định đó, để lịch sử duyệt không tách làm hai.
    """

    def __init__(self, store: Store, as_of: date, in_force: dict[str, DocVersion]) -> None:
        self._store = store
        self._as_of = as_of
        self._in_force = in_force
        self._same_text: dict[tuple[str, ...], list[Alert]] = {}
        self._known: dict[tuple[str, str], tuple[Alert, int]] = {}
        same_pair: dict[tuple[str, str], list[Alert]] = {}
        for alert in store.list_alerts():
            self._same_text.setdefault(text_key(alert.source, alert.target), []).append(alert)
            same_pair.setdefault((alert.source.chunk_id, alert.target.chunk_id), []).append(alert)
        for key, alerts in same_pair.items():
            if alert := standing(store, alerts):
                self._known[key] = alert, store.decision_count(alert.alert_id)
        self._is_official = cache(store.is_official)

    def orient(self, pair: _Pair) -> tuple[Chunk, Chunk]:
        """Trả về nguồn rồi đến đoạn cần kiểm tra."""
        both = [pair.sides, pair.sides[::-1]]
        for is_settled in (self._is_decided, self._is_exception):
            if chosen := next((sides for sides in both if is_settled(*sides)), None):
                return chosen
        if len({self._is_official(self._doc(side)) for side in pair.sides}) == 1:
            # Hai bên ngang quyền nên chiều nào cũng được. Giữ chiều của cảnh báo đang mở.
            if chosen := next((sides for sides in both if self._status(*sides) is AlertStatus.PENDING), None):
                return chosen
        return min(both, key=lambda sides: self._rank(sides[0]))

    def _rank(self, chunk: Chunk) -> tuple[bool, bool, str]:
        doc = self._doc(chunk)
        return not self._is_official(doc), not is_policy(self._store, doc), doc.doc_id

    def _is_decided(self, source: Chunk, target: Chunk) -> bool:
        return self._status(source, target) in _DECIDED

    def _is_exception(self, source: Chunk, target: Chunk) -> bool:
        same_text = self._same_text.get(text_key(source, target), [])
        return past_exception(self._store, same_text, source, target, self._as_of) is not None

    def _status(self, source: Chunk, target: Chunk) -> AlertStatus | None:
        known = self._known.get((source.chunk_id, target.chunk_id))
        return known[0].status if known else None

    def _doc(self, chunk: Chunk) -> DocVersion:
        return self._in_force[chunk.doc_id]

    def close_reversed(self, assessments: Iterable[Assessment]) -> None:
        """Đóng cảnh báo chưa ai quyết định mà lượt này đã thay bằng cảnh báo theo chiều ngược lại.

        Việc này xảy ra khi có người xác nhận nguồn chuẩn sau khi cảnh báo cũ được tạo.
        """
        for item in assessments:
            known = self._known.get((item.target.chunk_id, item.source.chunk_id))
            if known is None:
                continue
            alert, decisions = known
            if alert.status is AlertStatus.PENDING and (item.is_alert or has_failed(alert.problems)):
                self._store.resolve_alert(alert, decisions)
