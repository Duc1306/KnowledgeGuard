"""Quét một chính sách thay đổi: tìm đoạn liên quan, đối chiếu, kiểm tra và lưu cảnh báo."""

import hashlib
import re
import sys
import time
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from functools import cache, cached_property

from knowledgeguard import verify
from knowledgeguard.diff import align_clauses, title_of
from knowledgeguard.llm_judge import Budget, BudgetExceeded, JudgeError
from knowledgeguard.models import (
    MAX_CONTEXT_ROUNDS,
    TOP_K,
    Alert,
    AlertStatus,
    Chunk,
    DocStatus,
    DocVersion,
    Judge,
    JudgeInput,
    Label,
    Verdict,
)
from knowledgeguard.retrieve import MIN_TOPIC_WORDS, Embedder, RetrievalError, Retriever, tokenize, topic_of
from knowledgeguard.store import Store
from knowledgeguard.units import normalize, parse_quantities

WORKING_DAYS_TO_ACT = 5
MAX_CANDIDATES = 50  # số đoạn tối đa được đối chiếu với một điều khoản trong một lượt quét
JUDGE_FAILED = "Chưa đối chiếu được cặp này"
OPEN_STATUSES = frozenset({AlertStatus.PENDING, AlertStatus.APPROVED, AlertStatus.VERIFYING})

_REPEAT_OVERLAP = 0.6  # tỷ lệ từ của điều khoản đã bỏ mà một đoạn phải có để được coi là nhắc lại nó
_REPEAT_OVERLAP_OTHER_VALUE = 0.8  # khi hai bên ghi mức khác nhau
ON_TOPIC = 0.5  # tỷ lệ từ của điều khoản mà một đoạn phải có để được coi là cùng chủ đề
_SCOPE_HEADING = re.compile(r"phạm vi|hiệu lực|đối tượng|thi hành")
_EXCEPTION_HEADING = re.compile(r"ngoại lệ")
_APPENDIX = re.compile(r"phụ lục")
_STATES_RULE = re.compile(
    r"(?<!\w)(?:phải|cấm|bắt buộc|không cho phép"
    r"|được(?! (?:áp dụng|ban hành|thay thế|công bố|sửa đổi|quy định|lập|hiểu)))(?!\w)"
)
# Từ thuộc khuôn câu của một quy định, không cho biết quy định nói về việc gì.
_PATTERN_WORDS = frozenset(
    "được phải không quá tối đa thiểu ít nhất là và hoặc của cho với theo trong khi từ đến mỗi các".split()
)
_STATEMENT = re.compile(r"\n+|(?<=[.;!?])\s+")
_POLICY_TITLE = re.compile(r"^(?:chính sách|quy định|quy chế|nội quy)")
LABEL_ORDER = (Label.STALE, Label.CONFLICT, Label.NEEDS_REVIEW)


class ScanError(Exception):
    """Không thể quét với tài liệu hoặc ngày đã chọn."""


@dataclass(frozen=True)
class Rule:
    """Một điều khoản ở bản mới và bản bị thay thế."""

    new_doc: DocVersion
    new: Chunk | None  # None khi bản mới đã bỏ điều khoản
    old_doc: DocVersion | None = None
    old: Chunk | None = None  # None khi điều khoản mới thêm
    changed: bool = True

    @property
    def anchor(self) -> Chunk:
        chunk = self.new or self.old
        if chunk is None:
            raise ScanError("Điều khoản không có ở cả hai phiên bản")
        return chunk


@dataclass(frozen=True)
class Upcoming:
    """Việc cần chuẩn bị trước ngày chính sách mới hoặc bản mới của đoạn đích có hiệu lực."""

    source: Chunk
    target: Chunk
    reason: str
    policy: DocVersion  # bản chính sách được nhắc tới trong `reason`


@dataclass(frozen=True)
class Assessment:
    """Kết luận về một đoạn vào một ngày."""

    source: Chunk
    source_doc: DocVersion
    target: Chunk
    target_doc: DocVersion
    as_of: date
    verdict: Verdict
    problems: tuple[str, ...] = ()
    upcoming: tuple[Upcoming, ...] = ()
    dropped_by: DocVersion | None = None  # bản chính sách đã bỏ điều khoản nguồn

    @property
    def is_alert(self) -> bool:
        return self.verdict.label is not Label.COMPATIBLE

    @property
    def cited(self) -> tuple[DocVersion, ...]:
        """Tài liệu được nhắc tới trong phần giải thích, ngoài hai đoạn."""
        policies = [item.policy for item in self.upcoming]
        return tuple(dict.fromkeys([*([self.dropped_by] if self.dropped_by else []), *policies]))


@dataclass(frozen=True)
class Finding:
    source: Chunk
    target: Chunk
    reason: str
    cited: tuple[DocVersion, ...] = ()


@dataclass(frozen=True)
class Unchecked:
    """Một đoạn chưa được kiểm tra trong lượt quét."""

    passage: Chunk
    reason: str
    clause: Chunk | None = None  # đoạn khác được nhắc tới trong `reason`


@dataclass(frozen=True)
class ScanResult:
    doc_id: str
    as_of: date
    judge: str
    duration_ms: int
    cost_usd: float | None
    alerts: tuple[Alert, ...]
    compatible: tuple[Finding, ...]
    upcoming: tuple[Finding, ...]
    unchecked: tuple[Unchecked, ...]


@dataclass(frozen=True)
class RescanResult:
    resolved: tuple[Alert, ...]
    remaining: tuple[Alert, ...]


@dataclass
class Run:
    """Ghi một lượt chạy, gồm cả các cặp bị lỗi."""

    kind: str
    judge: Judge
    budget: Budget | None
    started: float = field(default_factory=time.monotonic)
    failures: list[str] = field(default_factory=list)
    unchecked: list[Unchecked] = field(default_factory=list)
    judged: dict[tuple[Chunk, Chunk, date], Assessment] = field(default_factory=dict)

    @property
    def cost(self) -> float | None:
        return self.budget.usd if self.budget else None

    def finish(self, store: Store, error: str | None = None) -> int:
        duration = round((time.monotonic() - self.started) * 1000)
        status = "error" if error else "partial" if self.failures else "ok"
        details = error or "\n".join(self.failures) or None
        store.record_run(self.kind, self.judge.name, duration, self.cost, status, details)
        return duration


def build_retriever(store: Store, as_of: date, embedder: Embedder | None) -> Retriever:
    """Lập chỉ mục phiên bản áp dụng vào `as_of`, hoặc phiên bản hiện tại nếu chưa bản nào áp dụng."""
    chunks = [c for doc in _corpus(store, as_of) for c in store.chunks(doc.doc_id, doc.version)]
    return Retriever(chunks, embedder)


def _corpus(store: Store, as_of: date) -> list[DocVersion]:
    in_force = store.versions_in_force(as_of)
    return [in_force.get(doc.doc_id, doc) for doc in store.list_documents()]


def scan(
    store: Store,
    retriever: Retriever,
    judge: Judge,
    doc_id: str,
    as_of: date,
    budget: Budget | None = None,
) -> ScanResult:
    """Tìm các đoạn trái với điều khoản đã thay đổi trong `doc_id` vào ngày `as_of`.

    Quét bản đang áp dụng vào ngày đó và mọi bản sẽ áp dụng sau đó. `retriever` lấy từ `build_retriever`
    với cùng ngày. Cặp mà `judge` không trả lời được trở thành cảnh báo NEEDS_REVIEW bị khóa duyệt và được
    ghi vào lượt chạy.
    """
    run = Run("scan", judge, budget)
    try:
        assessments = list(_scan_assessments(store, retriever, judge, doc_id, as_of, run))
    except (ScanError, RetrievalError) as error:
        run.finish(store, str(error))
        raise
    alerts = save_alerts(store, judge, assessments)
    return ScanResult(
        doc_id=doc_id,
        as_of=as_of,
        judge=judge.name,
        duration_ms=run.finish(store),
        cost_usd=run.cost,
        alerts=tuple(sorted(alerts, key=lambda a: LABEL_ORDER.index(a.verdict.label))),
        compatible=tuple(
            Finding(a.source, a.target, a.verdict.reason, a.cited)
            for a in assessments
            if not a.is_alert and not a.upcoming
        ),
        upcoming=tuple(
            dict.fromkeys(
                Finding(item.source, item.target, item.reason, (item.policy,))
                for a in assessments
                if not a.is_alert
                for item in a.upcoming
            )
        ),
        unchecked=tuple(dict.fromkeys(run.unchecked)),
    )


def _scan_assessments(
    store: Store, retriever: Retriever, judge: Judge, doc_id: str, as_of: date, run: Run
) -> Iterable[Assessment]:
    """Mỗi cặp đoạn chỉ có một kết luận. Kết luận kèm việc cần chuẩn bị được ưu tiên giữ lại."""
    lineage = Lineage(store)
    assessor = Assessor(store, judge, as_of, run, lineage)
    active = assessor.in_force.get(doc_id)
    pairs: dict[tuple[str, str], Assessment] = {}
    for doc in _versions_to_scan(store, doc_id, as_of):
        settled = frozenset() if doc == active else frozenset(assessor.in_force.values())
        rules = lineage.changes(doc, settled)
        scope_changed = not lineage.is_first(doc) and any(r.changed and _names_scope(r.anchor) for r in rules)
        for rule in rules:
            if not rule.changed and not scope_changed:
                if rule.old_doc != active or doc == active:
                    run.unchecked.append(_unchanged(rule))
                continue
            if is_context_only(rule.anchor):
                reason = "Điều khoản chỉ nêu phạm vi hoặc hiệu lực, không đặt ra quy định để đối chiếu."
                run.unchecked.append(Unchecked(rule.anchor, reason))
                continue
            for assessment in assessor.assess_candidates(rule, retriever):
                pair = (assessment.source.chunk_id, assessment.target.chunk_id)
                if pair not in pairs or (assessment.upcoming and not pairs[pair].upcoming):
                    pairs[pair] = assessment
    return pairs.values()


def _versions_to_scan(store: Store, doc_id: str, as_of: date) -> list[DocVersion]:
    versions = store.versions(doc_id)
    if not versions:
        raise ScanError(f"Không có tài liệu {doc_id} trong kho")
    active = store.versions_in_force(as_of).get(doc_id)
    coming = [
        doc
        for doc in versions
        if doc.effective_from > as_of and store.versions_in_force(doc.effective_from).get(doc_id) == doc
    ]
    chosen = [*([active] if active else []), *coming]
    if not chosen:
        raise ScanError(f"{doc_id} không còn hiệu lực vào ngày {as_of:%d/%m/%Y}")
    for doc in chosen:
        if doc.supersedes and not store.versions(doc.supersedes):
            raise ScanError(f"{doc_id} thay thế {doc.supersedes} nhưng kho chưa có {doc.supersedes}")
    return chosen


def _unchanged(rule: Rule) -> Unchecked:
    since = f" so với {rule.old_doc.doc_id} {rule.old_doc.version}" if rule.old_doc else ""
    return Unchecked(rule.anchor, f"Không đổi{since} nên không quét lại.", rule.old)


def evaluate(store: Store, judge: Judge, alert: Alert, as_of: date) -> Assessment:
    """Đối chiếu lại một cảnh báo vào ngày khác. Không lưu gì vào kho."""
    lineage = Lineage(store)
    assessor = Assessor(store, judge, as_of, Run("evaluate", judge, None), lineage)
    return assessor.assess(lineage.trace(alert.source, as_of), alert.target)


def rescan(
    store: Store, judge: Judge, doc_id: str, as_of: date, budget: Budget | None = None
) -> RescanResult:
    """Đối chiếu lại các cảnh báo còn mở của tài liệu vừa sửa.

    Khi chưa ai xác nhận nguồn chuẩn, bên được sửa có thể là bên đang làm nguồn, nên xét cả cảnh báo đó.

    Cảnh báo chỉ được đóng khi mọi đoạn đã sửa hoặc thêm trong phiên bản mới đều phù hợp và không ai ghi
    quyết định trong lúc đối chiếu. Đoạn mới vẫn sai tạo cảnh báo riêng, để lịch sử duyệt của cảnh báo cũ
    giữ nguyên bằng chứng.
    """
    if store.current_version(doc_id) is None:
        raise ScanError(f"Không có tài liệu {doc_id} trong kho")
    run = Run("rescan", judge, budget)
    lineage = Lineage(store)
    affected = [
        alert
        for alert in store.list_alerts()
        if alert.status in OPEN_STATUSES
        and (alert.target.doc_id == doc_id or _is_doubtful_source(store, alert, doc_id))
    ]
    decisions = {alert.alert_id: store.decision_count(alert.alert_id) for alert in affected}
    resolved: dict[str, Alert] = {}
    remaining: dict[str, Alert] = {}
    for alert in affected:
        assessor = Assessor(store, judge, max(as_of, alert.as_of), run, lineage)
        if alert.target.doc_id == doc_id:
            still_wrong = _recheck(store, assessor, lineage, alert)
        else:
            still_wrong = _recheck_source(store, assessor, lineage, alert)
        if still_wrong == [] and store.resolve_alert(alert, decisions[alert.alert_id]):
            resolved[alert.alert_id] = replace(alert, status=AlertStatus.RESOLVED)
            continue
        latest = store.get_alert(alert.alert_id)
        if latest and latest.status in OPEN_STATUSES:
            remaining[alert.alert_id] = latest
        remaining.update({new.alert_id: new for new in save_alerts(store, judge, still_wrong or [])})
    run.finish(store)
    return RescanResult(
        tuple(resolved.values()), tuple(a for a in remaining.values() if a.alert_id not in resolved)
    )


def _recheck(store: Store, assessor: "Assessor", lineage: "Lineage", alert: Alert) -> list[Assessment] | None:
    """Trả về các đoạn mới vẫn còn vấn đề. None khi tài liệu chưa có phiên bản khác để đối chiếu."""
    target, on = alert.target, assessor.as_of
    current = assessor.in_force.get(target.doc_id)
    if current is None:
        latest = store.current_version(target.doc_id)
        is_retired = latest and latest.version != target.version and latest.effective_from <= on
        return [] if is_retired else None
    if current.version == target.version:
        return None
    rule = lineage.trace(alert.source, on)
    results = [assessor.assess(rule, chunk) for chunk in _replacements(store, target, current)]
    return [result for result in results if result.is_alert]


def _is_doubtful_source(store: Store, alert: Alert, doc_id: str) -> bool:
    return alert.source.doc_id == doc_id and not store.is_official(_document_of(store, alert.source))


def _recheck_source(
    store: Store, assessor: "Assessor", lineage: "Lineage", alert: Alert
) -> list[Assessment] | None:
    """Như `_recheck` khi bên được sửa là nguồn. None khi nguồn chưa đổi hoặc đích đã có bản khác."""
    rule = lineage.trace(alert.source, assessor.as_of)
    if rule.new == alert.source or not assessor.applies(_document_of(store, alert.target)):
        return None
    if rule.new is None:
        return [] if assessor.applies(rule.new_doc) else None
    result = assessor.assess(rule, alert.target)
    return [result] if result.is_alert else []


def _replacements(store: Store, target: Chunk, current: DocVersion) -> list[Chunk]:
    """Đoạn thay cho `target` và mọi đoạn đã sửa hoặc thêm, vì câu sai có thể đã chuyển sang mục khác."""
    before = store.chunks(target.doc_id, target.version)
    pairs = align_clauses(before, store.chunks(current.doc_id, current.version))
    return [pair.new for pair in pairs if pair.new and (pair.changed or pair.old == target)]


class Assessor:
    """Đối chiếu các đoạn với một điều khoản vào một ngày cố định."""

    def __init__(self, store: Store, judge: Judge, as_of: date, run: Run, lineage: "Lineage") -> None:
        self._store = store
        self._judge = judge
        self.as_of = as_of
        self._run = run
        self._lineage = lineage
        self.in_force = store.versions_in_force(as_of)
        self._later: dict[date, Assessor] = {}
        self._inactive = {doc.doc_id for doc in store.list_documents()} - self.in_force.keys()

    @cached_property
    def _known_alerts(self) -> list[Alert]:
        return self._store.list_alerts()

    def applies(self, doc: DocVersion) -> bool:
        return self.in_force.get(doc.doc_id) == doc

    def assess_candidates(self, rule: Rule, retriever: Retriever) -> Iterator[Assessment]:
        """Đối chiếu đoạn bị thay thế, rồi đọc từng trang đoạn đang có hiệu lực.

        Đọc tiếp khi trang trước còn đoạn cần xử lý hoặc trang sau còn đoạn cùng chủ đề. Đoạn cùng chủ đề
        chưa đọc tới được ghi vào `unchecked`. Đoạn ngoài hiệu lực chỉ được nêu khi nó lọt vào trang đầu
        của cả kho.
        """
        own = {doc.doc_id for doc in (rule.new_doc, rule.old_doc) if doc}
        if self.applies(rule.new_doc) and rule.new and rule.old:
            yield self.assess(rule, rule.old)
        query = rule.anchor.quote
        found = retriever.search(query, sys.maxsize, frozenset(self._inactive | own))
        relevant = _on_topic(query, [candidate.chunk for candidate in found])
        ranked = self._reading_order(rule, [candidate.chunk for candidate in found], relevant)
        read, is_useful, is_failing = 0, True, False
        while read < min(len(ranked), MAX_CANDIDATES) and not is_failing:
            page = ranked[read : read + TOP_K]
            if not is_useful and relevant.isdisjoint(page):
                break
            results = [self.assess(rule, chunk) for chunk in page]
            yield from results
            failed = [has_failed(result.problems) for result in results]
            is_failing = all(failed)
            is_useful = any(
                (result.is_alert and not has_failed) or result.upcoming
                for result, has_failed in zip(results, failed, strict=True)
            )
            read += len(page)
        name = f"{rule.anchor.locator} của {rule.anchor.doc_id}"
        why = "bộ đối chiếu gặp lỗi hoặc hết ngân sách" if is_failing else f"đủ {MAX_CANDIDATES} đoạn"
        for chunk in ranked[read:]:
            if chunk in relevant:
                reason = f"Chưa đối chiếu với {name} vì {why} trong lượt quét này."
                self._run.unchecked.append(Unchecked(chunk, reason, rule.anchor))
        nearest = retriever.search(query, TOP_K, frozenset(own))
        for candidate in nearest:
            if candidate.chunk.doc_id in self._inactive:
                yield self.assess(rule, candidate.chunk)

    def _reading_order(self, rule: Rule, ranked: list[Chunk], relevant: set[Chunk]) -> list[Chunk]:
        """Giữ trang đầu theo điểm truy xuất, sau đó đọc các đoạn cùng chủ đề.

        Khi vượt giới hạn, tài liệu đã sửa sau cảnh báo trước được đọc sau để lượt này tới được phần còn lại.
        """
        if len(relevant) <= MAX_CANDIDATES:
            return [*ranked[:TOP_K], *sorted(ranked[TOP_K:], key=lambda chunk: chunk not in relevant)]
        handled = {
            alert.target.doc_id
            for alert in self._known_alerts
            if alert.source == rule.anchor
            and (alert.status is AlertStatus.EXCEPTION or not self.applies(self._document(alert.target)))
        }
        return sorted(ranked, key=lambda chunk: (chunk not in relevant, chunk.doc_id in handled))

    def assess(self, rule: Rule, target: Chunk) -> Assessment:
        target_doc = self._document(target)
        now = self._assess_now(rule, target, target_doc)
        return now if now.is_alert else replace(now, upcoming=self._look_ahead(rule, target, target_doc))

    def _assess_now(self, rule: Rule, target: Chunk, target_doc: DocVersion) -> Assessment:
        started = self.as_of >= rule.new_doc.effective_from
        if not started and rule.old and rule.old_doc:
            source, source_doc = rule.old, rule.old_doc
        else:
            source, source_doc = rule.anchor, self._document(rule.anchor)
        superseded = self._lineage.superseded(source)
        pair = JudgeInput(source, source_doc, target, target_doc, self.as_of, superseded)
        standard = source_doc if rule.new or not started else rule.new_doc
        for doc in (target_doc, standard):
            if not self.applies(doc):
                return self._conclude(pair, Verdict(Label.COMPATIBLE, self.why_not_in_force(doc)))
        if started and rule.new is None:
            return replace(self._conclude(pair, _removed_verdict(rule, target)), dropped_by=rule.new_doc)
        key = (source, target, self.as_of)
        if key not in self._run.judged:
            try:
                self._run.judged[key] = self._judge_pair(pair)
            except BudgetExceeded as error:
                self._run.judged[key] = self._fail(pair, error)
        return self._run.judged[key]

    def compare(self, source: Chunk, target: Chunk) -> Assessment:
        """Đối chiếu hai đoạn cùng áp dụng vào ngày này. Ném BudgetExceeded để nơi gọi dừng lượt chạy."""
        docs = self._document(source), self._document(target)
        superseded = self._lineage.superseded(source)
        return self._judge_pair(JudgeInput(source, docs[0], target, docs[1], self.as_of, superseded))

    def _look_ahead(self, rule: Rule, target: Chunk, target_doc: DocVersion) -> tuple[Upcoming, ...]:
        """Kết luận vào ngày chính sách mới bắt đầu và vào ngày từng bản mới của đoạn đích bắt đầu."""
        policy = rule.new_doc
        starts = {version.effective_from for version in self._store.versions(target.doc_id)}
        for day in sorted(starts | {policy.effective_from}):
            if day <= self.as_of or day < policy.effective_from:
                continue
            later = self._at(day)
            version = later.in_force.get(target.doc_id)
            if version is None or not later.applies(policy):
                continue
            is_same = version == target_doc
            chunks = [target] if is_same else _replacements(self._store, target, version)
            found = [later._assess_now(rule, chunk, version) for chunk in chunks]
            name = policy.doc_id if day == policy.effective_from else f"{version.doc_id} {version.version}"
            if coming := tuple(
                Upcoming(
                    rule.anchor,
                    item.target,
                    f"{name} có hiệu lực từ {day:%d/%m/%Y}, cần chuẩn bị cập nhật. "
                    + " ".join((item.verdict.reason, *item.problems)),
                    policy,
                )
                for item in found
                if item.is_alert
            ):
                return coming
        return ()

    def _at(self, day: date) -> "Assessor":
        if day not in self._later:
            self._later[day] = Assessor(self._store, self._judge, day, self._run, self._lineage)
        return self._later[day]

    def _judge_pair(self, pair: JudgeInput) -> Assessment:
        try:
            verdict, pair = _ask_judge(self._store, self._judge, pair)
        except (JudgeError, ValueError) as error:
            return self._fail(pair, error)
        problems = verify.check_label(verdict, pair)
        verdict = self._limit_proposal(verdict, pair)
        if note := verify.caution(verdict, pair):
            verdict = replace(verdict, reason=f"{verdict.reason} {note}")
        if verdict.label in verify.ALERT_LABELS and not self._has_official_side(pair):
            verdict = replace(verdict, reason=f"{verdict.reason} {_unconfirmed_note(pair.source)}")
        return self._conclude(pair, verdict, *problems)

    def _fail(self, pair: JudgeInput, error: Exception) -> Assessment:
        self._run.failures.append(f"{pair.source.chunk_id} và {pair.target.chunk_id}: {error}")
        return self._conclude(pair, _failed_verdict(pair), f"{JUDGE_FAILED}: {error}")

    def _conclude(self, pair: JudgeInput, verdict: Verdict, *problems: str) -> Assessment:
        problems = (*problems, *verify.check(verdict, pair, self._store.get_chunk))
        if problems and verdict.label is Label.COMPATIBLE:
            self._run.failures.append(f"{pair.source.chunk_id} và {pair.target.chunk_id}: {problems[0]}")
            verdict = _failed_verdict(pair)
        return Assessment(
            pair.source, pair.source_doc, pair.target, pair.target_doc, pair.as_of, verdict, problems
        )

    def _limit_proposal(self, verdict: Verdict, pair: JudgeInput) -> Verdict:
        """Chỉ giữ bản sửa đề xuất khi đúng phiên bản được trích đã được xác nhận là nguồn chuẩn."""
        if verdict.proposed_text is None:
            return verdict
        if not self._store.is_authoritative(pair.source.doc_id, pair.source.version):
            if not self._has_official_side(pair):
                return replace(verdict, proposed_text=None)  # `_unconfirmed_note` đã nêu lý do
            note = "Chưa có người xác nhận nguồn chuẩn nên không đề xuất nội dung thay thế."
            return replace(verdict, proposed_text=None, reason=f"{verdict.reason} {note}")
        if verdict.label is Label.CONFLICT and is_policy(self._store, pair.target_doc):
            return replace(verdict, proposed_text=None)
        return verdict

    def _has_official_side(self, pair: JudgeInput) -> bool:
        return any(map(self._store.is_official, (pair.source_doc, pair.target_doc)))

    def _document(self, chunk: Chunk) -> DocVersion:
        return _document_of(self._store, chunk)

    def why_not_in_force(self, doc: DocVersion) -> str:
        on = f"{self.as_of:%d/%m/%Y}"
        if self.as_of < doc.effective_from:
            return f"{doc.doc_id} đến {doc.effective_from:%d/%m/%Y} mới có hiệu lực, sau ngày đối chiếu {on}."
        if doc.effective_to and doc.effective_to < self.as_of:
            return f"{doc.doc_id} hết hiệu lực ngày {doc.effective_to:%d/%m/%Y}, trước ngày đối chiếu {on}."
        current = self.in_force.get(doc.doc_id)
        is_replaced = any(other.supersedes == doc.doc_id for other in self.in_force.values())
        if doc.status is DocStatus.ARCHIVED and doc.effective_to is None and not (current or is_replaced):
            return f"{doc.doc_id} {doc.version} đã lưu trữ và không ghi ngày kết thúc nên không còn áp dụng."
        by = f"phiên bản {current.version}" if current else "tài liệu khác"
        return f"{doc.doc_id} {doc.version} đã được thay bằng {by} vào ngày {on}."


def _ask_judge(store: Store, judge: Judge, pair: JudgeInput) -> tuple[Verdict, JudgeInput]:
    """Gọi `judge`, cho xin thêm ngữ cảnh tối đa `MAX_CONTEXT_ROUNDS` lượt. Trả về cả ngữ cảnh đã đọc."""
    for used in range(MAX_CONTEXT_ROUNDS):
        verdict = judge.judge(replace(pair, can_request_context=True))
        if verdict.context_query is None:
            return verdict, pair
        extra = _find_context(store, pair, verdict.context_query, include_scope=used == 0)
        pair = replace(pair, context=(*pair.context, *extra))
    verdict = judge.judge(replace(pair, can_request_context=False))
    if verdict.context_query is None:
        return verdict, pair
    limit = f"Đã đọc thêm {MAX_CONTEXT_ROUNDS} lượt nhưng vẫn chưa đủ căn cứ để kết luận."
    question = verdict.question or _default_question(pair)
    return replace(_failed_verdict(pair), reason=limit, question=question), pair


def _find_context(store: Store, pair: JudgeInput, query: str, include_scope: bool) -> list[Chunk]:
    """Tìm trong tài liệu của hai đoạn và phụ lục mà tài liệu đích dẫn chiếu."""
    own = store.chunks(pair.target.doc_id, pair.target.version)
    pool = [*own, *store.chunks(pair.source.doc_id, pair.source.version)]
    for doc in _cited_documents(store, own, pair):
        pool.extend(store.chunks(doc.doc_id, doc.version))
    known = {pair.source, pair.target, *pair.context}
    pool = [chunk for chunk in dict.fromkeys(pool) if chunk not in known]
    found = [candidate.chunk for candidate in Retriever(pool, None).search(query, TOP_K)]
    background = [c for c in pool if include_scope and (is_background(c) or _is_parent(c, pair.target))]
    return list(dict.fromkeys([*background, *found]))


def _cited_documents(store: Store, chunks: Iterable[Chunk], pair: JudgeInput) -> Iterator[DocVersion]:
    text = "\n".join(f"{chunk.heading}\n{chunk.quote}" for chunk in chunks)
    readers = _shared_readers(pair.source_doc, pair.target_doc)
    for doc in store.versions_in_force(pair.as_of).values():
        if doc.doc_id in (pair.source.doc_id, pair.target.doc_id):
            continue
        # Lý do cảnh báo có thể nhắc lại ngữ cảnh, nên không đọc tài liệu kín hơn hai nguồn.
        if cites(text, doc.doc_id) and (not doc.visible_to or (readers and readers <= doc.visible_to)):
            yield doc


def _shared_readers(left: DocVersion, right: DocVersion) -> frozenset[str]:
    """Vai trò xem được cả hai tài liệu. Rỗng khi mọi vai trò đều xem được."""
    if left.visible_to and right.visible_to:
        return left.visible_to & right.visible_to
    return left.visible_to or right.visible_to


def _is_parent(chunk: Chunk, target: Chunk) -> bool:
    return chunk.doc_id == target.doc_id and target.locator.startswith(f"{chunk.locator}.")


def cites(text: str, doc_id: str) -> bool:
    """`text` có nhắc đúng mã tài liệu này, không phải một mã dài hơn chứa nó."""
    return re.search(rf"(?<![\w-]){re.escape(doc_id)}(?![\w-])", text) is not None


def is_context_only(chunk: Chunk) -> bool:
    """Điều khoản chỉ nêu phạm vi, hiệu lực hoặc dẫn sang phụ lục, không đặt ra mức hay quy định nào."""
    return is_background(chunk) and not _STATES_RULE.search(normalize(chunk.quote).lower())


def is_background(chunk: Chunk) -> bool:
    """Điều khoản không có mức nào và giúp hiểu phạm vi của các điều khoản khác."""
    if parse_quantities(chunk.quote):
        return False
    heading, quote = normalize(chunk.heading).lower(), normalize(chunk.quote).lower()
    return bool(
        _SCOPE_HEADING.search(heading) or (_EXCEPTION_HEADING.search(heading) and _APPENDIX.search(quote))
    )


def _names_scope(chunk: Chunk) -> bool:
    """Điều khoản mà khi đổi thì các điều khoản khác áp dụng cho nhóm khác."""
    heading = normalize(chunk.heading).lower()
    return bool(_SCOPE_HEADING.search(heading) or _EXCEPTION_HEADING.search(heading))


def _on_topic(query: str, chunks: Iterable[Chunk]) -> set[Chunk]:
    """Các đoạn có đủ nhiều từ của điều khoản, hoặc của một câu hay gạch đầu dòng trong đó."""
    return {chunk for chunk in chunks if _coverage(query, chunk) >= ON_TOPIC}


def _coverage(clause: str, passage: Chunk) -> float:
    return topic_coverage(topics_of(clause), passage_words(passage))


def topics_of(clause: str) -> list[set[str]]:
    """Từ chỉ nội dung của cả điều khoản, rồi của từng câu hay gạch đầu dòng đủ dài."""
    whole, *statements = map(_topic_words, (clause, *_STATEMENT.split(clause)))
    return [words for words in (whole, *(w for w in statements if len(w) >= MIN_TOPIC_WORDS)) if words]


def passage_words(passage: Chunk) -> set[str]:
    return set(tokenize(f"{passage.heading}\n{passage.quote}"))


def topic_coverage(topics: Iterable[set[str]], found: set[str]) -> float:
    """Tỷ lệ từ của điều khoản có trong đoạn, lấy câu được nhắc lại nhiều nhất."""
    return max((len(words & found) / len(words) for words in topics), default=0.0)


def _topic_words(text: str) -> set[str]:
    """Từ chỉ nội dung, không gồm con số, đơn vị đi kèm, đối tượng, địa điểm và từ thuộc khuôn câu."""
    text = normalize(text)
    for quantity in parse_quantities(text):
        text = text[: quantity.start] + " " * (quantity.end - quantity.start) + text[quantity.end :]
    words = {word for word in tokenize(topic_of(text)) if "_" not in word and not word.isdigit()}
    return words - _PATTERN_WORDS or words


def _removed_verdict(rule: Rule, target: Chunk) -> Verdict:
    removed, policy = rule.anchor, rule.new_doc
    name = f"{removed.locator} của {removed.doc_id} {removed.version}"
    if not _repeats(removed, target):
        return Verdict(Label.COMPATIBLE, f"Đoạn này không nhắc lại {name}, điều khoản đã bị bỏ.")
    return Verdict(
        Label.NEEDS_REVIEW,
        f"{policy.doc_id} {policy.version} đã bỏ {name}, nhưng đoạn này vẫn nhắc lại nội dung đó.",
        question=f"Nội dung tại {name} còn áp dụng sau khi có {policy.doc_id} {policy.version} không?",
        ask=policy.owner,
    )


def _repeats(removed: Chunk, passage: Chunk) -> bool:
    """Đoạn ghi mức khác vẫn có thể nói về quyền lợi đã bỏ, nhưng phải giống phần chữ nhiều hơn."""
    ours, theirs = parse_quantities(removed.quote), parse_quantities(passage.quote)
    has_other_value = ours and theirs and not {q.value for q in ours} & {q.value for q in theirs}
    needed = _REPEAT_OVERLAP_OTHER_VALUE if has_other_value else _REPEAT_OVERLAP
    return _coverage(removed.quote, passage) >= needed


def _failed_verdict(pair: JudgeInput) -> Verdict:
    return Verdict(
        Label.NEEDS_REVIEW,
        "Hệ thống chưa có kết luận hợp lệ cho cặp này, cần người đọc đối chiếu.",
        question=_default_question(pair),
        ask=pair.target_doc.owner,
    )


def _unconfirmed_note(source: Chunk) -> str:
    """Bộ đối chiếu luôn gọi một bên là nguồn chuẩn, nên phải nói rõ khi chưa ai xác nhận bên đó."""
    return (
        "Chưa ai xác nhận bên nào là nguồn chuẩn nên chưa biết đoạn nào đúng và chưa có câu thay thế."
        f" Phần trên tạm coi {source.locator} của {source.doc_id} là nguồn chuẩn."
    )


def _default_question(pair: JudgeInput) -> str:
    source, target = pair.source, pair.target
    return f"{target.locator} của {target.doc_id} có trái với {source.locator} của {source.doc_id} không?"


def save_alerts(store: Store, judge: Judge, assessments: Iterable[Assessment]) -> list[Alert]:
    """Lưu cảnh báo và trả về bản đang có trong kho, gồm cả trạng thái đã duyệt trước đó.

    Cảnh báo chưa ai quyết định về đúng hai đoạn này được cập nhật, dù nó được tạo ở ngày đối chiếu khác.
    """
    saved: list[Alert] = []
    known: dict[tuple[str, ...], list[Alert]] = {}
    undecided: dict[tuple[str, str], Alert] = {}
    for alert in store.list_alerts():
        known.setdefault(text_key(alert.source, alert.target), []).append(alert)
        if alert.status is AlertStatus.PENDING:
            undecided.setdefault((alert.source.chunk_id, alert.target.chunk_id), alert)
    for item in assessments:
        alert_id = _alert_id(item.source, item.target, item.as_of)
        stored = store.get_alert(alert_id)
        if stored is None or stored.status is AlertStatus.RESOLVED:
            stored = undecided.get((item.source.chunk_id, item.target.chunk_id), stored)
        waiting = stored if stored and stored.status is AlertStatus.PENDING else None
        if not item.is_alert:
            if waiting and has_failed(waiting.problems):
                store.resolve_alert(waiting, store.decision_count(waiting.alert_id))
            continue
        new = _new_alert(store, judge, alert_id, item)
        if waiting:
            if has_failed(new.problems) and not has_failed(waiting.problems):
                saved.append(waiting)  # bộ đối chiếu gặp lỗi thì giữ kết luận đã có
                continue
            alert_id = waiting.alert_id
            new = replace(new, alert_id=alert_id, due_on=min(new.due_on, waiting.due_on))
        store.save_alert(new)
        same_text = known.get(text_key(item.source, item.target), [])
        if exception := past_exception(store, same_text, item.source, item.target):
            store.carry_exception(exception, alert_id)
        alert = store.get_alert(alert_id)
        if alert is not None:
            saved.append(alert)
    return saved


def text_key(source: Chunk, target: Chunk) -> tuple[str, ...]:
    return source.doc_id, title_of(source), source.quote, target.doc_id, title_of(target), target.quote


def past_exception(store: Store, same_text: list[Alert], source: Chunk, target: Chunk) -> str | None:
    """Mã cảnh báo có quyết định mới nhất về đúng hai đoạn này, nếu quyết định đó là ngoại lệ."""
    latest = [
        (history[-1].decided_at, alert)
        for alert in same_text
        if _is_same_place(store, alert.source, source)
        and _is_same_place(store, alert.target, target)
        and (history := store.decisions(alert.alert_id))
    ]
    if not latest:
        return None
    _, alert = max(latest, key=lambda entry: entry[0])
    return alert.alert_id if alert.status is AlertStatus.EXCEPTION else None


def _is_same_place(store: Store, before: Chunk, after: Chunk) -> bool:
    """Hai đoạn cùng tài liệu và nguyên văn. Khác vị trí thì vị trí cũ phải không còn giữ đoạn đó."""
    if before.locator == after.locator:
        return True
    in_old_place = store.get_chunk(f"{after.doc_id}@{after.version}#{before.locator}")
    return in_old_place is None or in_old_place.quote != before.quote


def has_failed(problems: Iterable[str]) -> bool:
    return any(problem.startswith(JUDGE_FAILED) for problem in problems)


def _new_alert(store: Store, judge: Judge, alert_id: str, item: Assessment) -> Alert:
    return Alert(
        alert_id=alert_id,
        source=item.source,
        target=item.target,
        as_of=item.as_of,
        verdict=item.verdict,
        judge=judge.name,
        assignee=_assignee(store, item),
        due_on=add_working_days(item.as_of, WORKING_DAYS_TO_ACT),
        problems=item.problems,
    )


def _alert_id(source: Chunk, target: Chunk, as_of: date) -> str:
    key = f"{source.chunk_id}|{target.chunk_id}|{as_of.isoformat()}"
    return f"KG-{hashlib.sha256(key.encode()).hexdigest()[:10]}"


def _assignee(store: Store, item: Assessment) -> str:
    """Người nhận theo bảng ở mục 5 PRD."""
    owner = item.target_doc.owner
    if item.verdict.label is Label.NEEDS_REVIEW:
        return item.verdict.ask or owner
    if item.verdict.label is Label.CONFLICT and (
        is_policy(store, item.target_doc) or not store.is_official(item.source_doc)
    ):
        return " và ".join(dict.fromkeys((item.source_doc.owner, owner)))
    return owner


def add_working_days(start: date, days: int) -> date:
    """Cộng ngày làm việc, bỏ qua thứ Bảy và Chủ nhật. Chưa trừ ngày lễ."""
    current = start
    while days > 0:
        current += timedelta(days=1)
        if current.weekday() < 5:
            days -= 1
    return current


def is_policy(store: Store, doc: DocVersion) -> bool:
    """Tài liệu cùng cấp với chính sách, nên không được mặc định là bên phải sửa."""
    return (
        store.is_authoritative(doc.doc_id, doc.version)
        or doc.supersedes is not None
        or _POLICY_TITLE.search(normalize(doc.title).lower()) is not None
    )


def _document_of(store: Store, chunk: Chunk) -> DocVersion:
    doc = store.get_version(chunk.doc_id, chunk.version)
    if doc is None:
        raise ScanError(f"Không có tài liệu {chunk.doc_id} phiên bản {chunk.version} trong kho")
    return doc


class Lineage:
    """Quan hệ giữa các bản của chính sách, chỉ so sánh mỗi bản một lần.

    Dùng trong một lượt quét hoặc một yêu cầu API, vì sau đó kho có thể có thêm phiên bản.
    """

    def __init__(self, store: Store) -> None:
        self._store = store
        self._transitions: dict[DocVersion, tuple[Rule, ...]] = {}
        self._sources: dict[Chunk, list[Rule]] = {}
        self.is_official = cache(store.is_official)

    def transitions(self, doc: DocVersion) -> tuple[Rule, ...]:
        """So `doc` với từng bản đứng ngay trước nó. Bản đầu tiên có mọi điều khoản là mới."""
        if doc not in self._transitions:
            new = self._store.chunks(doc.doc_id, doc.version)
            self._transitions[doc] = tuple(
                Rule(doc, pair.new, before, pair.old, pair.changed)
                for before in self._baselines(doc) or [None]
                for pair in align_clauses(
                    self._store.chunks(before.doc_id, before.version) if before else [], new
                )
            )
            for rule in self._transitions[doc]:
                if rule.new:
                    self._sources.setdefault(rule.new, []).append(rule)
        return self._transitions[doc]

    def is_first(self, doc: DocVersion) -> bool:
        return all(rule.old_doc is None for rule in self.transitions(doc))

    def changes(self, doc: DocVersion, settled: frozenset[DocVersion]) -> list[Rule]:
        """Mỗi điều khoản kèm lần đổi gần nhất, rồi các điều khoản đã bị bỏ.

        Nhìn qua mọi bản trước để thay đổi từ nhiều bản trước không bị che. Dừng ở các bản `settled`.
        """
        rules = [self._last_change(clause, settled) for clause in self._store.chunks(doc.doc_id, doc.version)]
        return [*rules, *self._removed(doc, settled)]

    def superseded(self, source: Chunk) -> Chunk | None:
        """Nguyên văn cũ mà điều khoản `source` thay thế. Lần chỉ đổi tên mục thì tìm tiếp về trước."""
        rule = self._last_change(source, frozenset())
        seen = {source}
        while rule.changed and rule.old and rule.old not in seen and rule.old.quote == source.quote:
            seen.add(rule.old)
            earlier = self._last_change(rule.old, frozenset())
            if not (earlier.changed and earlier.old):
                break
            rule = earlier
        return rule.old if rule.changed else None

    def dropped_by(self, source: Chunk, as_of: date) -> DocVersion | None:
        """Bản chính sách đã bỏ điều khoản `source` và đang được dùng làm căn cứ vào ngày `as_of`."""
        rule = self.trace(source, as_of)
        return rule.new_doc if rule.new is None else None

    def trace(self, source: Chunk, as_of: date) -> Rule:
        """Lần theo các bản của điều khoản `source` để chọn cặp cũ và mới phù hợp với ngày `as_of`."""
        chain = [min(self._rules_of(source), key=lambda rule: (rule.old is None, not rule.changed))]
        seen = {chain[0].new_doc}
        while (tail := chain[-1]).new and (step := self._next(tail)) and step.new_doc not in seen:
            seen.add(step.new_doc)
            chain.append(step)
        while (head := chain[0]).old and head.old_doc and head.old_doc not in seen:
            seen.add(head.old_doc)
            chain.insert(
                0, min(self._rules_of(head.old), key=lambda rule: (rule.old is None, not rule.changed))
            )
        steps = _merge_same_day(chain)
        started = [rule for rule in steps if rule.old_doc and rule.old_doc.effective_from <= as_of]
        return started[-1] if started else steps[0]

    def _baselines(self, doc: DocVersion) -> list[DocVersion]:
        """Phiên bản liền trước, và tài liệu mà `doc` là bản đầu tiên khai báo thay thế."""
        versions = self._store.versions(doc.doc_id)
        earlier = versions[: versions.index(doc)]
        found = earlier[-1:]
        if doc.supersedes and doc.supersedes not in {doc.doc_id, *(v.supersedes for v in earlier)}:
            replaced = self._store.versions(doc.supersedes)
            started = [version for version in replaced if version.effective_from <= doc.effective_from]
            found += (started or replaced)[-1:]
        return found

    def _rules_of(self, clause: Chunk) -> list[Rule]:
        self.transitions(_document_of(self._store, clause))
        if clause not in self._sources:
            raise ScanError(f"Không tìm thấy điều khoản {clause.chunk_id} trong kho")
        return self._sources[clause]

    def _last_change(self, clause: Chunk, settled: frozenset[DocVersion]) -> Rule:
        rule = first = self._latest_change_step(clause)
        seen = {first.new_doc}
        while not rule.changed and rule.old and rule.old_doc and rule.old_doc not in seen | settled:
            if self.is_first(rule.old_doc):
                break
            seen.add(rule.old_doc)
            rule = self._latest_change_step(rule.old)
        return replace(rule, new_doc=first.new_doc, new=clause)

    def _latest_change_step(self, clause: Chunk) -> Rule:
        return min(self._rules_of(clause), key=lambda rule: (not rule.changed, rule.old is None))

    def _removed(self, doc: DocVersion, settled: frozenset[DocVersion]) -> list[Rule]:
        """Điều khoản bị bỏ ở `doc` hoặc ở một bản trước và chưa được đưa trở lại."""
        kept = {" ".join(chunk.quote.split()) for chunk in self._store.chunks(doc.doc_id, doc.version)}
        found: dict[str, Rule] = {}
        waiting, seen = [doc], {doc}
        while waiting:
            for rule in self.transitions(waiting.pop(0)):
                if rule.old_doc and rule.old_doc not in seen | settled:
                    seen.add(rule.old_doc)
                    waiting.append(rule.old_doc)
                if rule.new is None and rule.old and (text := " ".join(rule.old.quote.split())) not in kept:
                    found.setdefault(text, replace(rule, new_doc=doc))
        return list(found.values())

    def _next(self, rule: Rule) -> Rule | None:
        """Bước tiếp theo của điều khoản: ở tài liệu thay thế nếu có, nếu không thì ở phiên bản sau."""
        doc = rule.new_doc
        versions = self._store.versions(doc.doc_id)
        heirs = [
            next(version for version in self._store.versions(doc_id) if version.supersedes == doc.doc_id)
            for doc_id in self._store.superseding(doc.doc_id)
        ]
        for later in (heirs, versions[versions.index(doc) + 1 :][:1]):
            steps = [step for heir in later for step in self.transitions(heir) if step.old == rule.new]
            if steps:
                return min(steps, key=lambda step: step.new is None)
        return None


def _merge_same_day(chain: list[Rule]) -> list[Rule]:
    """Bản bị thay ngay trong ngày nó bắt đầu chưa từng áp dụng, nên bỏ qua bản đó."""
    steps: list[Rule] = []
    for rule in chain:
        if steps and steps[-1].new_doc.effective_from == rule.new_doc.effective_from:
            before = steps.pop()
            rule = replace(rule, old_doc=before.old_doc, old=before.old)
        steps.append(rule)
    return steps
