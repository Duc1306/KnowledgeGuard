"""Vụ việc: gom mọi cảnh báo và lần quan sát của một vấn đề, để mỗi vấn đề chỉ có một việc mở.

Cùng vụ việc khi quy định nguồn còn nguyên lời văn (cùng giai đoạn hiệu lực) và đoạn đích là cùng một mục,
kể cả khi tài liệu đã sửa mà vẫn sai. Khi chỉ biết hai đoạn ở cùng tài liệu thì gợi ý cho người duyệt.
"""

import hashlib
import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import date
from functools import cache
from typing import Protocol

from knowledgeguard.case_store import Case, CaseFacts, Sighting, root_of
from knowledgeguard.coverage import unproven
from knowledgeguard.diff import ClausePair, align_clauses, title_of
from knowledgeguard.models import Alert, AlertStatus, Chunk, DocVersion, Label, Observation
from knowledgeguard.rule_reader import plain_text, scope_of
from knowledgeguard.store import Decision, Store

UPCOMING = "upcoming"
OPEN = frozenset({AlertStatus.PENDING, AlertStatus.APPROVED, AlertStatus.VERIFYING})
_MOVED_WORDS = 5  # đoạn ngắn hơn có thể nằm trong nhiều câu khác, nên chưa đủ để nói là câu cũ chuyển chỗ
_NEEDS_PERSON_FIRST = {AlertStatus.PENDING: 2, AlertStatus.VERIFYING: 1}


class Clauses(Protocol):
    """Phần của `pipeline.Lineage` mà việc gom vụ việc cần tới."""

    def first_stated(self, clause: Chunk, across_changes: bool = False) -> Chunk: ...
    def removed_by(self, source: Chunk, as_of: date) -> DocVersion | None: ...
    def current_source(self, source: Chunk, as_of: date) -> Chunk: ...


@dataclass
class CaseState:
    """Một vụ việc, gồm cả các vụ việc đã được gộp vào nó."""

    case: Case
    sightings: list[Sighting] = field(default_factory=list)  # lần gần nhất đứng cuối
    alerts: dict[str, Alert] = field(default_factory=dict)
    merged: list[Case] = field(default_factory=list)
    current: Alert | None = None  # cảnh báo đại diện, nơi người duyệt đọc bằng chứng và quyết định

    @property
    def case_id(self) -> str:
        return self.case.case_id

    @property
    def case_ids(self) -> list[str]:
        return [self.case_id, *(case.case_id for case in self.merged)]

    @property
    def last(self) -> Sighting:
        return self.sightings[-1]

    @property
    def status(self) -> str:
        """Trạng thái của cảnh báo đại diện, hoặc `upcoming` khi vấn đề mới chỉ sắp xảy ra."""
        if self.current and self.current.status is not AlertStatus.RESOLVED:
            return self.current.status
        is_coming = self.last.applies_from is not None and self.last.label is not Label.COMPATIBLE
        return UPCOMING if is_coming else AlertStatus.RESOLVED

    @property
    def is_live(self) -> bool:
        return self.status != AlertStatus.RESOLVED

    @property
    def open_alerts(self) -> list[Alert]:
        return [alert for alert in self.alerts.values() if alert.status in OPEN]

    @property
    def due_on(self) -> date | None:
        return min((alert.due_on for alert in self.open_alerts), default=None)


@dataclass(frozen=True)
class Match:
    state: CaseState | None
    similar: tuple[CaseState, ...] = ()  # có thể là cùng vấn đề, cần người duyệt trả lời


class CaseBook:
    """Mọi vụ việc trong kho, đủ để tìm vụ việc của một cặp đoạn và ghi thêm lần quan sát.

    Dùng trong một lượt quét hoặc một yêu cầu API, vì sau đó kho có thể đã đổi. Cảnh báo có từ trước khi kho
    có vụ việc được đưa vào vụ việc ngay khi mở sổ, trong một giao dịch.
    """

    def __init__(self, store: Store, lineage: Clauses) -> None:
        self._store = store
        self._lineage = lineage
        self._aligned: dict[tuple[str, str, str], list[ClausePair]] = {}
        self._versions: dict[str, list[DocVersion]] = {}
        self._rules: dict[tuple[str, date], tuple[str, bool]] = {}
        self._chunk = cache(store.get_chunk)  # nội dung một phiên bản không đổi trong một lượt
        self._load()
        if store.unobserved_alerts():
            with store.transaction():
                self._load()
                for alert in store.unobserved_alerts():
                    self._adopt(alert)

    def _load(self) -> None:
        """Đọc ba bảng tại cùng một thời điểm, vì một lượt quét khác có thể đang ghi vụ việc mới."""
        with self._store.transaction():
            self._read_all()

    def _read_all(self) -> None:
        alerts = {alert.alert_id: alert for alert in self._store.list_alerts()}
        cases = {case.case_id: case for case in self._store.cases()}
        merged = {case.case_id: case.merged_into for case in cases.values()}
        self.states: dict[str, CaseState] = {}
        self._root = {case_id: root_of(case_id, merged) for case_id in cases}
        for case_id, case in cases.items():
            if self._root[case_id] == case_id:
                self.states[case_id] = CaseState(case)
        for case_id, case in cases.items():
            if self._root[case_id] != case_id:
                self.states[self._root[case_id]].merged.append(case)
        for seen in self._store.sightings():
            state = self.states[self._root[seen.case_id]]
            state.sightings.append(seen)
            if seen.alert_id:
                state.alerts[seen.alert_id] = alerts[seen.alert_id]
        for state in self.states.values():
            state.current = self._representative(state)

    def _adopt(self, alert: Alert) -> None:
        removed_by = self._lineage.removed_by(alert.source, alert.as_of)
        seen = Observation(
            alert.source,
            alert.target,
            alert.as_of,
            alert.verdict,
            alert.judge,
            problems=alert.problems,
            read_docs=alert.read_docs,
            dropped_by=(removed_by.doc_id, removed_by.version) if removed_by else None,
            alert_id=alert.alert_id,
        )
        self.record(self.match(alert.source, alert.target, alert.as_of), seen)

    def get(self, case_id: str) -> CaseState | None:
        """Vụ việc đã gộp trả về vụ việc mà nó được gộp vào."""
        return self.states.get(self._root.get(case_id, ""))

    def of_alert(self, alert_id: str) -> CaseState | None:
        return next((state for state in self.states.values() if alert_id in state.alerts), None)

    # Tìm vụ việc

    def match(self, source: Chunk, target: Chunk, on: date) -> Match:
        """Vụ việc của cặp đoạn này. Chỉ vụ việc còn việc hoặc còn ngoại lệ mới nhận thêm đoạn khác."""
        rule = self._rule(source, on)
        same_pair = [state for state in self.states.values() if self._has_pair(state, source, target, rule)]
        if same_pair:
            return Match(max(same_pair, key=lambda state: (state.is_live, state.last.last_id)))
        same_rule = [state for state in self._live_about(target) if self._has_rule(state, rule)]
        # Ngoại lệ là sự đồng ý với đúng lời văn cũ, nên khi điều khoản nguồn đổi thì chính nó phải xét lại.
        line = self._lineage.first_stated(source, across_changes=True)
        excused = [
            state
            for state in self._live_about(target)
            if state not in same_rule and self._is_excused(state) and self._has_line(state, line)
        ]
        candidates = [*same_rule, *excused]
        if known := [state for state in candidates if self._has_place(state, target)]:
            return Match(max(known, key=lambda state: state.last.last_id))
        moved = [state for state in same_rule if any(self._moved(t, target) for t in self._targets(state))]
        if len(moved) == 1:
            return Match(moved[0])
        similar = moved or [
            state for state in same_rule if any(self._is_revision(t, target) for t in self._targets(state))
        ]
        return Match(None, tuple(similar))

    def concerning(self, source: Chunk, target: Chunk) -> list[CaseState]:
        """Mọi vụ việc đang mở về cùng điều khoản, ở bất kỳ giai đoạn nào, và cùng đoạn đích."""
        line = self._lineage.first_stated(source, across_changes=True)
        return [
            state
            for state in self._live_about(target)
            if self._has_line(state, line) and self._has_place(state, target)
        ]

    def _is_excused(self, state: CaseState) -> bool:
        """Quyết định cuối là ngoại lệ, kể cả khi nó vừa được mở lại và chưa ai xét."""
        history = self._store.decisions(state.current.alert_id) if state.current else []
        return last_exception(history) is not None

    def _live_about(self, target: Chunk) -> list[CaseState]:
        about = f"{target.doc_id}@"
        return [
            state
            for state in self.states.values()
            if state.is_live and any(seen.target_id.startswith(about) for seen in state.sightings)
        ]

    def _has_pair(self, state: CaseState, source: Chunk, target: Chunk, rule: tuple[str, bool]) -> bool:
        for seen in state.sightings:
            if (seen.source_id, seen.target_id) == (source.chunk_id, target.chunk_id):
                if self._rule_of(seen) == rule:
                    return True
            elif (seen.target_id, seen.source_id) == (source.chunk_id, target.chunk_id):
                return True  # hai bên ngang quyền, lượt rà soát sau chọn bên kia làm nguồn
        return False

    def _has_rule(self, state: CaseState, rule: tuple[str, bool] | None) -> bool:
        return any(self._rule_of(seen) == rule for seen in state.sightings)

    def _has_line(self, state: CaseState, line: Chunk) -> bool:
        sources = {seen.source_id for seen in state.sightings}
        return any(
            self._lineage.first_stated(source, across_changes=True) == line
            for source in self._chunks(sources)
        )

    def _has_place(self, state: CaseState, target: Chunk) -> bool:
        return any(self._same_place(known, target) for known in self._targets(state))

    def _rule(self, source: Chunk, on: date) -> tuple[str, bool]:
        """Quy định và giai đoạn hiệu lực của nó: nơi nêu lần đầu với lời văn này, và đã bị bỏ hay chưa."""
        key = source.chunk_id, on
        if key not in self._rules:
            dropped = self._lineage.removed_by(source, on) is not None
            self._rules[key] = self._lineage.first_stated(source).chunk_id, dropped
        return self._rules[key]

    def _rule_of(self, seen: Sighting) -> tuple[str, bool] | None:
        source = self._chunk(seen.source_id)
        return self._rule(source, seen.applies_from or seen.as_of) if source else None

    def _targets(self, state: CaseState) -> list[Chunk]:
        return self._chunks({seen.target_id for seen in state.sightings})

    def _chunks(self, chunk_ids: Iterable[str]) -> list[Chunk]:
        return [chunk for chunk_id in sorted(chunk_ids) if (chunk := self._chunk(chunk_id))]

    # So đoạn đích giữa các phiên bản

    def _same_place(self, one: Chunk, other: Chunk) -> bool:
        """Cùng một mục, dù lời văn đã sửa."""
        if one.doc_id != other.doc_id or one.version == other.version:
            return one.chunk_id == other.chunk_id
        old, new = (one, other) if self._order(one) < self._order(other) else (other, one)
        after = self._after(old, new.version)
        return after is not None and after.chunk_id == new.chunk_id

    def _moved(self, old: Chunk, new: Chunk) -> bool:
        """Câu cũ nằm nguyên văn ở mục khác của bản mới, và chỗ cũ không còn giữ nó."""
        if old.doc_id != new.doc_id or self._order(old) >= self._order(new):
            return False
        before, now = f" {_plain(old.quote)} ", f" {_plain(new.quote)} "
        shorter, longer = sorted((before, now), key=len)
        if len(shorter.split()) < _MOVED_WORDS or shorter not in longer:
            return False
        left = self._after(old, new.version)
        return left is None or shorter not in f" {_plain(left.quote)} "

    def _is_revision(self, old: Chunk, new: Chunk) -> bool:
        """`new` được thêm hoặc sửa trong bản ra sau `old`, nên có thể là chỗ câu sai chuyển tới."""
        if old.doc_id != new.doc_id or self._order(old) >= self._order(new):
            return False
        pairs = self._alignment(new.doc_id, old.version, new.version)
        return any(pair.new and pair.new.chunk_id == new.chunk_id and pair.changed for pair in pairs)

    def _after(self, old: Chunk, version: str) -> Chunk | None:
        pairs = self._alignment(old.doc_id, old.version, version)
        return next((pair.new for pair in pairs if pair.old and pair.old.chunk_id == old.chunk_id), None)

    def _alignment(self, doc_id: str, old: str, new: str) -> list[ClausePair]:
        key = doc_id, old, new
        if key not in self._aligned:
            self._aligned[key] = align_clauses(
                self._store.chunks(doc_id, old), self._store.chunks(doc_id, new)
            )
        return self._aligned[key]

    def _order(self, chunk: Chunk) -> int:
        if chunk.doc_id not in self._versions:
            self._versions[chunk.doc_id] = self._store.versions(chunk.doc_id)
        return [doc.version for doc in self._versions[chunk.doc_id]].index(chunk.version)

    # Ghi

    def record(self, match: Match, seen: Observation) -> CaseState:
        """Ghi một lần quan sát. Mở vụ việc mới khi chưa có, kèm gợi ý liên kết."""
        facts = self._facts(seen)
        state = match.state
        if state is None:
            state = CaseState(self._store.open_case(facts))
            self.states[state.case_id] = state
            self._root[state.case_id] = state.case_id
            for other in match.similar:
                self._store.suggest_link(state.case_id, other.case_id)
        elif state.case.facts != facts and seen.verdict.label is not Label.COMPATIBLE:
            self._store.describe_case(state.case_id, facts)
            state.case = replace(state.case, facts=facts, continued_in=None)
        if number := self._store.add_observation(state.case_id, seen):
            self._note(state, seen, number)
        self.reload_alerts(state, seen.alert_id)
        return state

    def _note(self, state: CaseState, seen: Observation, number: int) -> None:
        """Cập nhật bản trong bộ nhớ, để không phải đọc lại cả kho sau mỗi lần ghi."""
        key = seen.alert_id, seen.source.chunk_id, seen.target.chunk_id
        before = [s for s in state.sightings if (s.alert_id, s.source_id, s.target_id) == key]
        state.sightings = [s for s in state.sightings if s not in before]
        state.sightings.append(
            Sighting(
                state.case_id,
                *key,
                number,
                seen.as_of,
                seen.applies_from,
                seen.verdict.label,
                1 + sum(s.count for s in before),
                min([seen.as_of, *(s.first_as_of for s in before)]),
                max([seen.as_of, *(s.last_as_of for s in before)]),
            )
        )

    def reload_alerts(self, state: CaseState, *alert_ids: str | None) -> None:
        for alert_id in (*state.alerts, *alert_ids):
            if alert_id and (alert := self._store.get_alert(alert_id)):
                state.alerts[alert_id] = alert
        state.current = self._representative(state)

    def _facts(self, seen: Observation) -> CaseFacts:
        source = self._document(seen.source)
        start = self._document(self._lineage.first_stated(seen.source))
        if seen.dropped_by and (policy := self._store.get_version(*seen.dropped_by)):
            source = start = policy
        scope = scope_of(plain_text(seen.source.quote))
        return CaseFacts(
            policy=self._lineage.first_stated(seen.source, across_changes=True).doc_id,
            clause=self._lineage.first_stated(seen.source).chunk_id,
            target_doc=seen.target.doc_id,
            scope="; ".join(f"{name}: {', '.join(sorted(values))}" for name, values in scope.items()),
            period_from=start.effective_from,
            period_to=source.effective_to,
        )

    def _document(self, chunk: Chunk) -> DocVersion:
        doc = self._store.get_version(chunk.doc_id, chunk.version)
        if doc is None:
            raise LookupError(f"Không có {chunk.doc_id} {chunk.version} trong kho")
        return doc

    # Cảnh báo đại diện

    def _representative(self, state: CaseState) -> Alert | None:
        """Cảnh báo còn mở trên phiên bản mới nhất. Không còn việc mở thì lấy cảnh báo cuối cùng."""
        by_pair: dict[tuple[str, str], list[Alert]] = {}
        for alert in state.alerts.values():
            by_pair.setdefault((alert.source.chunk_id, alert.target.chunk_id), []).append(alert)
        chosen = [standing(self._store, alerts) or alerts[-1] for alerts in by_pair.values()]
        if not chosen:
            return None
        last = {seen.alert_id: seen.last_id for seen in state.sightings}

        def rank(alert: Alert) -> tuple[object, ...]:
            is_open = alert.status in OPEN
            versions = self._started(alert.target), self._started(alert.source)
            urgency = _NEEDS_PERSON_FIRST.get(alert.status, 0) if is_open else 0
            return is_open, *versions, urgency, last.get(alert.alert_id, 0)

        return max(chosen, key=rank)

    def _started(self, chunk: Chunk) -> tuple[date, int]:
        return self._document(chunk).effective_from, self._order(chunk)

    # Ngày trôi qua

    def refresh(self, today: date, due_after: Callable[[date], date]) -> None:
        """Mở lại ngoại lệ không còn giá trị và khép việc thuộc giai đoạn chính sách đã qua.

        `due_after` cho hạn xử lý tính từ một ngày. Gọi nhiều lần thì lần sau không đổi gì thêm.
        """
        in_force = cache(self._store.versions_in_force)
        for state in list(self.states.values()):
            if state.current and state.current.status is AlertStatus.EXCEPTION:
                self._reopen_exception(state, state.current.alert_id, today, in_force(today), due_after)
            for alert in state.open_alerts:
                day = max(today, alert.as_of)  # cảnh báo xem trước được xét vào chính ngày của nó
                self._close_past_period(state, alert, day, in_force(day))

    def _reopen_exception(
        self,
        state: CaseState,
        alert_id: str,
        today: date,
        in_force: dict[str, DocVersion],
        due_after: Callable[[date], date],
    ) -> None:
        def over_since() -> date | None:
            alert = self._store.get_alert(alert_id)
            if alert is None or alert.status is not AlertStatus.EXCEPTION:
                return None
            decided = last_exception(self._store.decisions(alert_id))
            if decided and decided.expires_on and decided.expires_on < today:
                return decided.expires_on
            is_reworded = any(self._is_reworded(c, today, in_force) for c in (alert.source, alert.target))
            return today if is_reworded else None

        if over_since() is None:
            return
        with self._store.transaction():  # người khác có thể vừa gia hạn ngoại lệ này
            if since := over_since():
                self._store.set_due(alert_id, due_after(since), reopen=True)
        self.reload_alerts(state)

    def _is_reworded(self, chunk: Chunk, today: date, in_force: dict[str, DocVersion]) -> bool:
        """Bản đang áp dụng ra sau `chunk` và không còn đoạn nào giữ đúng tên mục và lời văn đó."""
        now = in_force.get(chunk.doc_id)
        if now is None or self._document(chunk).effective_from > today:
            return False
        if now.version == chunk.version or self._order(chunk) > self._version_order(now):
            return False
        return not any(
            (title_of(c), _plain(c.quote)) == (title_of(chunk), _plain(chunk.quote))
            for c in self._store.chunks(now.doc_id, now.version)
        )

    def _version_order(self, doc: DocVersion) -> int:
        return self._order(Chunk(doc.doc_id, doc.version, "", "", ""))

    def _close_past_period(
        self, state: CaseState, alert: Alert, on: date, in_force: dict[str, DocVersion]
    ) -> None:
        """Bản chính sách làm căn cứ đã hết hiệu lực và đoạn đích đã được đối chiếu với bản đang áp dụng."""
        policy = self._document(alert.source)
        if in_force.get(policy.doc_id) == policy:
            return
        now = self._lineage.current_source(alert.source, on)
        rule = self._rule(now, on)
        if now == alert.source and rule == self._rule(alert.source, alert.as_of):
            return
        later = [
            (other, seen)
            for other in self.states.values()
            for seen in other.sightings
            if seen.source_id == now.chunk_id
            and seen.applies_from is None
            and self._rule_of(seen) == rule
            and (target := self._store.get_chunk(seen.target_id))
            and in_force.get(target.doc_id) == self._document(target)
            and self._same_place(alert.target, target)
        ]
        if not later:
            return
        other, seen = max(later, key=lambda item: item[1].last_id)
        if seen.label is Label.COMPATIBLE:
            sides = in_force[alert.target.doc_id], self._document(now)
            is_proven = not any(unproven(self._store, doc) for doc in sides)
            if seen.target_id != alert.target.chunk_id or not is_proven:
                return
        with self._store.transaction():
            if self._store.resolve_alert(alert, self._store.decision_count(alert.alert_id)):
                if other is not state:
                    self._store.continue_case(state.case_id, other.case_id)
                    state.case = replace(state.case, continued_in=other.case_id)
        self.reload_alerts(state)


def standing(store: Store, alerts: Iterable[Alert]) -> Alert | None:
    """Cảnh báo còn giá trị trong các cảnh báo về cùng một cặp đoạn. Kho cũ có thể có nhiều bản lặp.

    Bản có quyết định mới nhất đứng đầu, vì đó là câu trả lời của người duyệt về đúng hai đoạn này.
    """
    found = [alert for alert in alerts if alert.status is not AlertStatus.RESOLVED]
    if len(found) < 2:
        return found[0] if found else None

    def decided_at(alert: Alert) -> str:
        history = store.decisions(alert.alert_id)
        return history[-1].decided_at.isoformat() if history else ""

    return max(reversed(found), key=decided_at)


def last_exception(history: list[Decision]) -> Decision | None:
    """Ngoại lệ đang là quyết định cuối cùng, dù còn hạn hay không."""
    return history[-1] if history and history[-1].decision is AlertStatus.EXCEPTION else None


# Duyệt đúng bản


def evidence_mark(alert: Alert | Observation) -> str:
    """Dấu nhận dạng của những gì người duyệt đọc. Không tính ngày, vì quét lại không đổi bằng chứng."""
    verdict = alert.verdict
    seen = [
        *(alert.source.chunk_id, alert.source.quote, alert.target.chunk_id, alert.target.quote),
        *(verdict.label.value, verdict.reason, verdict.proposed_text, verdict.question),
        *alert.problems,
    ]
    return hashlib.sha256(json.dumps(seen, ensure_ascii=False).encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Newer:
    """Bản đang áp dụng thay cho nguồn (`source`) hoặc đích (`target`) của một cảnh báo."""

    side: str
    old: Chunk
    doc: DocVersion


def newer_versions(
    store: Store, alert: Alert, today: date, in_force_on: Callable[[date], dict[str, DocVersion]]
) -> list[Newer]:
    """Các bản khác đang áp dụng, nên quyết định dựa trên cảnh báo này đã muộn.

    Cảnh báo tạo cho một ngày sắp tới được xét vào chính ngày đó.
    """
    in_force = in_force_on(max(today, alert.as_of))
    found = []
    for side, chunk in (("source", alert.source), ("target", alert.target)):
        now = in_force.get(chunk.doc_id)
        if now and now.version == chunk.version:
            continue
        heirs = (
            [now] if now else [d for d in in_force.values() if chunk.doc_id in store.predecessors(d.doc_id)]
        )
        if side == "source" and heirs:
            # Điều khoản đã bị bỏ thì căn cứ là bản đã bỏ nó, không phải bản còn ghi nó.
            history = store.observations_of_alert(alert.alert_id)
            dropped_by = history[-1].dropped_by if history else None
            heirs = [doc for doc in heirs if (doc.doc_id, doc.version) != dropped_by]
        found += [Newer(side, chunk, doc) for doc in heirs]
    return found


def _heirs(store: Store, doc_id: str, in_force: dict[str, DocVersion]) -> list[DocVersion]:
    """Tài liệu đang áp dụng đã thay thế `doc_id`, trực tiếp hoặc qua tài liệu khác."""
    return [doc for doc in in_force.values() if doc_id in store.predecessors(doc.doc_id)]


def is_same_evidence(store: Store, alert: Alert, mark: str | None) -> bool:
    """Người duyệt đang xem đúng bằng chứng hiện có.

    Không có dấu thì chỉ chấp nhận khi bằng chứng chưa từng đổi từ lúc cảnh báo được tạo, vì khi đó mọi người
    đã mở cảnh báo đều thấy cùng một nội dung.
    """
    if mark is not None:
        return mark == evidence_mark(alert)
    history = store.observations_of_alert(alert.alert_id)
    is_known = bool(history) and all(seen.observed_at for seen in history)
    return is_known and {evidence_mark(seen) for seen in history} == {evidence_mark(alert)}


def _plain(text: str) -> str:
    return " ".join(text.split())
