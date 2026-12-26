"""Giao việc: ai đang giữ mỗi vụ việc, vì sao, và các sự kiện đã đổi điều đó.

Người giữ việc được tính lại mỗi lần hỏi, từ người phụ trách và tài khoản đang có trong kho. Nhờ vậy tài khoản
bị khóa, đổi đơn vị hay mất quyền đọc thì việc quay về hàng chờ của người phân xử ngay.
"""

import json
import sqlite3
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from enum import StrEnum
from functools import cached_property
from typing import Any, Protocol

from knowledgeguard.access import DECIDERS, Viewer
from knowledgeguard.accounts import Account, same_unit
from knowledgeguard.case_store import root_of
from knowledgeguard.cases import OPEN, CaseBook
from knowledgeguard.errors import ApiError
from knowledgeguard.models import Alert, AlertStatus, DocVersion, Label, Observation, Recipient
from knowledgeguard.outbound_control import Clock
from knowledgeguard.outbox import Outbox
from knowledgeguard.pipeline import Lineage
from knowledgeguard.store import Store


class EventKind(StrEnum):
    OPENED = "opened"
    REOPENED = "reopened"
    EXCUSED = "excused"  # người duyệt đánh dấu ngoại lệ
    CLOSED = "closed"
    TRANSFERRED = "transferred"
    ESCALATED = "escalated"  # quá hạn, chuyển cho người phụ trách chính sách
    UNATTENDED = "unattended"  # không còn ai nhận, chuyển cho người phân xử
    ATTENDED = "attended"  # lại có người nhận, nên lần mất người sau là một đợt mới. Không báo cho ai


_STARTS = (EventKind.OPENED, EventKind.REOPENED)
_LIFECYCLE = (*_STARTS, EventKind.EXCUSED, EventKind.CLOSED)
_ATTENDANCE = (EventKind.UNATTENDED, EventKind.ATTENDED)
_HISTORY = (EventKind.REOPENED, EventKind.TRANSFERRED, EventKind.ESCALATED)


@dataclass(frozen=True)
class TaskEvent:
    id: int
    case_id: str
    kind: EventKind
    alert_id: str | None
    day: date | None  # ngày làm việc của máy chủ. None khi việc có từ trước lúc kho giữ lịch sử này
    at: datetime | None  # UTC
    actor: str | None
    recipient: str | None  # tên đăng nhập
    recipient_name: str | None
    reason: str | None


@dataclass(frozen=True)
class Task:
    """Ai đang giữ một việc vào lúc này."""

    text: str  # tên hiển thị, viết như trước khi có tài khoản
    units: tuple[str, ...]
    people: tuple[Account, ...] | None  # None ở bản demo, nơi không có tài khoản
    reason: str
    attention: str | None  # vì sao người phân xử phải giao lại
    transfer: TaskEvent | None  # lần chuyển đang có hiệu lực
    history: tuple[TaskEvent, ...] = ()

    @property
    def revision(self) -> int:
        """Đổi mỗi khi có người chuyển việc, để hai người không chuyển đè lên nhau."""
        return max((event.id for event in self.history if event.kind is EventKind.TRANSFERRED), default=0)


class Host(Protocol):
    """Phần của máy chủ mà việc giao cần tới. `api.Service` đáp ứng giao diện này."""

    store: Store
    clock: Clock
    outbox: Outbox

    @property
    def today(self) -> date: ...

    def directory(self) -> list[Account] | None: ...

    def account_viewer(self, account: Account) -> Viewer: ...

    def alert_evidence(self, lineage: Lineage, alert: Alert | Observation) -> list[DocVersion]: ...


def name_of(account: Account) -> str:
    return f"{account.display_name} ({account.unit})" if account.unit else account.display_name


class Board:
    """Tính người giữ việc. Dùng trong một yêu cầu, vì sau đó tài khoản và quyền có thể đã đổi."""

    def __init__(self, host: Host, lineage: Lineage | None = None) -> None:
        self._host = host
        self._store = host.store
        self._lineage = lineage or Lineage(host.store)
        self._merged: dict[str, str | None] = {
            row["case_id"]: row["merged_into"]
            for row in self._store.rows(
                "SELECT case_id, merged_into FROM cases WHERE merged_into IS NOT NULL"
            )
        }
        self._events: dict[str, list[TaskEvent]] = {}
        self._evidence: dict[object, list[DocVersion]] = {}

    @cached_property
    def _accounts(self) -> list[Account] | None:
        return self._host.directory()

    # Vụ việc

    def case_of(self, alert_id: str) -> str | None:
        rows = self._store.rows(
            "SELECT case_id FROM observations WHERE alert_id = ? ORDER BY id DESC LIMIT 1", alert_id
        )
        return root_of(rows[0]["case_id"], self._merged) if rows else None

    def root(self, case_id: str) -> str:
        """Vụ việc mà `case_id` đã được gộp vào, hoặc chính nó."""
        return root_of(case_id, self._merged)

    def group(self, case_id: str) -> str:
        """Mã của vụ việc và mọi vụ việc đã gộp vào nó, dạng JSON để truyền vào câu truy vấn."""
        joined = [known for known in self._merged if root_of(known, self._merged) == case_id]
        return json.dumps([case_id, *joined])

    def events(self, case_id: str) -> list[TaskEvent]:
        if case_id not in self._events:
            rows = self._store.rows(
                "SELECT * FROM task_events WHERE case_id IN (SELECT value FROM json_each(?)) ORDER BY id",
                self.group(case_id),
            )
            self._events[case_id] = [_event(row) for row in rows]
        return self._events[case_id]

    def cycle(self, case_id: str) -> int:
        """Số của lần mở hoặc mở lại gần nhất, để mỗi lần mở lại được nhắc như một việc mới."""
        return max((event.id for event in self.events(case_id) if event.kind in _STARTS), default=0)

    def forget(self, case_id: str) -> None:
        """Đọc lại sự kiện của vụ việc ở lần hỏi sau, vì vừa có sự kiện mới."""
        self._events.pop(case_id, None)

    def open_alert(self, case_id: str) -> Alert | None:
        """Cảnh báo còn mở được tạo sau cùng của vụ việc."""
        rows = self._store.rows(
            "SELECT alert_id FROM alerts WHERE status IN (SELECT value FROM json_each(?)) AND alert_id IN"
            " (SELECT alert_id FROM observations WHERE case_id IN (SELECT value FROM json_each(?)))"
            " ORDER BY rowid DESC LIMIT 1",
            json.dumps(sorted(OPEN)),
            self.group(case_id),
        )
        return self._store.get_alert(rows[0]["alert_id"]) if rows else None

    # Người giữ việc

    def task(self, shown: Alert | Observation, case_id: str | None) -> Task:
        events = self.events(case_id) if case_id else []
        history = tuple(event for event in events if event.kind in _HISTORY)
        target = shown.target.doc_id
        if isinstance(shown, Observation):
            owner = self._version(shown.target.doc_id, shown.target.version).owner
            reason = f"Phụ trách {target}, cần sửa trước ngày bản mới có hiệu lực."
            return self._for_units((Recipient(owner, (target,)),), reason, shown, history, is_open=False)
        is_open = shown.status in OPEN
        is_late = is_open and shown.due_on < self._host.today
        moved = next((event for event in reversed(events) if event.kind is EventKind.TRANSFERRED), None)
        if moved and not (is_late and moved.day and moved.day <= shown.due_on):
            return self._for_person(moved, shown, history, is_open)
        if is_late:
            source = shown.source
            owner = self._version(source.doc_id, source.version).owner
            reason = (
                f"Quá hạn từ ngày {shown.due_on:%d/%m/%Y}, nên chuyển cho người phụ trách {source.doc_id}."
            )
            return self._for_units((Recipient(owner, (source.doc_id,)),), reason, shown, history, is_open)
        recipients = self._recipients(shown)
        return self._for_units(recipients, _reason(shown, recipients), shown, history, is_open)

    def _recipients(self, alert: Alert) -> tuple[Recipient, ...]:
        """Cảnh báo lưu từ trước chỉ có tên ghép. So cả cụm với tên trong tài liệu, không tách ở chữ "và"."""
        if alert.recipients:
            return alert.recipients
        sides = [
            Recipient(self._version(chunk.doc_id, chunk.version).owner, (chunk.doc_id,))
            for chunk in (alert.source, alert.target)
        ]
        for found in ((sides[1],), (sides[0],), tuple(sides)):
            if " và ".join(item.unit for item in found) == alert.assignee:
                return found
        return (Recipient(alert.assignee),)

    def _for_units(
        self,
        recipients: Iterable[Recipient],
        reason: str,
        shown: Alert | Observation,
        history: tuple[TaskEvent, ...],
        is_open: bool,
    ) -> Task:
        units: dict[str, bool] = {}  # đơn vị nhận, và có tìm được tài liệu ghi tên họ không
        for item in recipients:
            for unit in self._units_now(item) if is_open else (item.unit,):
                units[unit] = units.get(unit, False) or bool(item.doc_ids)
        text = " và ".join(units)
        if self._accounts is None:
            return Task(text, tuple(units), None, reason, None, None, history)
        people = {
            unit: [
                account
                for account in self._accounts
                if is_known and same_unit(account.unit, unit) and self.can_take(account, shown)
            ]
            for unit, is_known in units.items()
        }
        empty = " và ".join(unit for unit, found in people.items() if not found)
        attention = f"{empty} chưa có tài khoản nào xử lý được việc này." if empty and is_open else None
        found = {account.username: account for accounts in people.values() for account in accounts}
        return Task(text, tuple(units), tuple(found.values()), reason, attention, None, history)

    def _for_person(
        self,
        moved: TaskEvent,
        shown: Alert,
        history: tuple[TaskEvent, ...],
        is_open: bool,
    ) -> Task:
        account = self.account(moved.recipient)
        name = name_of(account) if account else (moved.recipient_name or "")
        attention = None
        if account is None or not account.active:
            attention = f"Tài khoản {name} đã bị khóa."
        elif not self.can_take(account, shown):
            attention = f"{name} không còn quyền quyết định, hoặc không còn đọc được đủ tài liệu."
        people = (account,) if account and attention is None else ()
        return Task(
            name,
            (),
            people,
            f"{moved.actor} đã chuyển việc này.",
            attention if is_open else None,
            moved,
            history,
        )

    def _units_now(self, item: Recipient) -> tuple[str, ...]:
        """Người đang phụ trách. Tài liệu đổi chủ thì việc đi theo tài liệu."""
        docs = map(self._store.current_version, item.doc_ids)
        return tuple(dict.fromkeys(doc.owner for doc in docs if doc)) or (item.unit,)

    def account(self, username: str | None) -> Account | None:
        return next((known for known in self._accounts or () if known.username == username), None)

    def can_take(self, account: Account, shown: Alert | Observation) -> bool:
        viewer = self._host.account_viewer(account)
        return account.active and viewer.may_take(shown, self.evidence(shown))

    def evidence(self, shown: Alert | Observation) -> list[DocVersion]:
        key = shown.alert_id if isinstance(shown, Alert) else shown
        if key not in self._evidence:
            self._evidence[key] = self._host.alert_evidence(self._lineage, shown)
        return self._evidence[key]

    def candidates(self, alert: Alert, task: Task) -> list[Account]:
        """Tài khoản nhận được việc này, trừ người đang giữ nó."""
        holder = task.transfer.recipient if task.transfer and task.attention is None else None
        return [
            account
            for account in self._accounts or ()
            if account.username != holder and self.can_take(account, alert)
        ]

    def arbiters(self, alert: Alert) -> list[Account]:
        return [
            account
            for account in self._accounts or ()
            if account.active and self._host.account_viewer(account).arbitrates(alert)
        ]

    def is_mine(self, task: Task, shown: Alert | Observation, viewer: Viewer) -> bool:
        if task.people is None:
            return viewer.role in DECIDERS and any(same_unit(viewer.unit, unit) for unit in task.units)
        if any(account.username == viewer.account for account in task.people):
            return True
        return task.attention is not None and viewer.arbitrates(shown)

    def view(self, task: Task, shown: Alert | Observation, viewer: Viewer, hidden: bool) -> dict[str, Any]:
        """Người không đọc được bằng chứng chỉ thấy đơn vị, vì lý do chuyển có thể nhắc lại nội dung."""
        is_open = isinstance(shown, Alert) and shown.status in OPEN
        is_private = hidden and task.transfer is not None
        people = None if hidden or task.people is None else [name_of(account) for account in task.people]
        return {
            "people": people,
            "reason": "Việc đã được chuyển cho người khác." if is_private else task.reason,
            "attention": "Chưa có ai xử lý được việc này." if hidden and task.attention else task.attention,
            "mine": self.is_mine(task, shown, viewer),
            "can_transfer": is_open
            and self._accounts is not None
            and viewer.may_take(shown, self.evidence(shown)),
            "revision": task.revision,
            "history": [] if hidden else [_event_view(event) for event in task.history],
        }

    def shown_name(self, task: Task, shown: Alert, hidden: bool) -> str:
        """Tên người giữ việc. Người không đọc được bằng chứng chỉ thấy tên đơn vị."""
        return shown.assignee if hidden and task.transfer is not None else task.text

    def _version(self, doc_id: str, version: str) -> DocVersion:
        doc = self._store.get_version(doc_id, version)
        if doc is None:
            raise LookupError(f"Không có {doc_id} {version} trong kho")
        return doc


def _reason(alert: Alert, recipients: tuple[Recipient, ...]) -> str:
    if alert.verdict.label is Label.NEEDS_REVIEW:
        return "Được hỏi để xác minh, vì chưa đủ căn cứ kết luận."
    if len({doc_id for item in recipients for doc_id in item.doc_ids}) > 1:
        return "Hai tài liệu trái nhau mà chưa rõ bên nào phải sửa, nên cả hai bên cùng xem."
    return f"Phụ trách {alert.target.doc_id}, tài liệu có đoạn cần xem lại."


class Desk:
    """Ghi các sự kiện của việc và báo cho đúng người, trong cùng giao dịch với thay đổi gây ra chúng."""

    def __init__(self, host: Host) -> None:
        self._host = host
        self._store = host.store
        self._store.before_commit = self._follow_changes

    def board(self, lineage: Lineage | None = None) -> Board:
        return Board(self._host, lineage)

    # Mở, mở lại và khép. Chạy ngay trước khi chốt mỗi giao dịch

    def _follow_changes(self) -> None:
        waiting = self._store.rows("SELECT id, alert_id FROM alert_changes WHERE is_handled = 0 ORDER BY id")
        if not waiting:
            return
        board = self.board()
        changed: dict[str, None] = {}
        with self._store.transaction() as db:
            for row in waiting:
                case_id = board.case_of(row["alert_id"])
                if case_id is None:  # chưa thuộc vụ việc nào, sẽ xét khi mở sổ vụ việc lần sau
                    continue
                db.execute("UPDATE alert_changes SET is_handled = 1 WHERE id = ?", (row["id"],))
                changed[case_id] = None
            for case_id in changed:
                self._follow_case(board, case_id)

    def _follow_case(self, board: Board, case_id: str) -> None:
        alerts = self._store.rows(
            "SELECT a.status, EXISTS (SELECT 1 FROM alert_changes c WHERE c.alert_id = a.alert_id"
            " AND c.before IS NULL) AS is_known FROM alerts a WHERE a.alert_id IN"
            " (SELECT alert_id FROM observations WHERE case_id IN (SELECT value FROM json_each(?)))",
            board.group(case_id),
        )
        statuses = {row["status"] for row in alerts}
        is_open = bool(statuses & OPEN)
        last = next((e.kind for e in reversed(board.events(case_id)) if e.kind in _LIFECYCLE), None)
        started: int | None = None
        if last is None:
            # Việc có từ trước khi kho giữ lịch sử này thì không rõ ngày mở, và không ai được báo lại.
            is_new = all(row["is_known"] for row in alerts)
            opened = self._record(
                board, case_id, EventKind.OPENED, is_dated=is_new, notify=is_new and is_open
            )
            started = opened if is_new else None
        elif is_open and last not in _STARTS:
            started = self._record(board, case_id, EventKind.REOPENED, notify=True)
        if not is_open:
            now = EventKind.EXCUSED if AlertStatus.EXCEPTION in statuses else EventKind.CLOSED
            if last is not now:
                self._record(board, case_id, now)
        elif started and (alert := board.open_alert(case_id)):
            self._watch(board, case_id, alert)

    # Quá hạn và không còn ai nhận

    def escalate(self, book: CaseBook) -> None:
        """Ghi một lần cho mỗi việc vừa quá hạn. Gọi mỗi khi đọc danh sách việc."""
        late = [
            (state.case_id, state.current)
            for state in book.states.values()
            if state.current and state.current.status in OPEN and state.current.due_on < self._host.today
        ]
        if not late:
            return
        board, known = self.board(), self._known_keys()
        for case_id, alert in late:
            key = f"{EventKind.ESCALATED}|{case_id}|{board.cycle(case_id)}"
            if key not in known:
                self._record(board, case_id, EventKind.ESCALATED, key, alert, notify=True)

    def watch(self, book: CaseBook) -> None:
        """Báo cho người phân xử về các việc không còn ai nhận. Luồng nền gọi, vì phải xét quyền từng việc."""
        board = self.board()
        for state in book.states.values():
            if state.current and state.current.status in OPEN:
                self._watch(board, state.case_id, state.current)

    def _known_keys(self) -> set[str | None]:
        return {row["event_key"] for row in self._store.rows("SELECT event_key FROM task_events")}

    def _watch(self, board: Board, case_id: str, alert: Alert) -> None:
        """Báo cho người phân xử một lần cho mỗi đợt việc không còn ai nhận.

        Đợt kết thúc khi lại có người nhận. Lần mở lại hoặc lần chuyển việc cũng bắt đầu đợt mới.
        """
        task, cycle = board.task(alert, case_id), board.cycle(case_id)
        since = max(cycle, task.revision)
        seen = [e for e in board.events(case_id) if e.kind in _ATTENDANCE and e.id > since]
        last = seen[-1] if seen else None
        is_told = last is not None and last.kind is EventKind.UNATTENDED
        # Chưa có người phân xử nào thì để lần xét sau, nếu không đợt này coi như đã báo mà chẳng ai biết.
        if task.attention and not is_told and (arbiters := board.arbiters(alert)):
            # Đợt đầu giữ dạng khóa cũ, để kho có từ trước không bị báo lại.
            key = "|".join(map(str, (EventKind.UNATTENDED, case_id, cycle, task.revision)))
            key += f"|{last.id}" if last else ""
            with self._store.transaction():
                event_id = self._record(
                    board, case_id, EventKind.UNATTENDED, key, alert, reason=task.attention
                )
                if event_id is not None:
                    self._host.outbox.add(event_id, arbiters)
        elif is_told and not task.attention:
            self._record(
                board, case_id, EventKind.ATTENDED, f"{EventKind.ATTENDED}|{case_id}|{last.id}", alert
            )

    # Chuyển việc

    def transfer(
        self, board: Board, case_id: str, alert: Alert, to: str, reason: str, revision: int, viewer: Viewer
    ) -> None:
        """Giao việc cho một tài khoản. Hạn xử lý giữ nguyên. Gọi trong giao dịch."""
        evidence = board.evidence(alert)
        viewer.require_transfer(alert, evidence)
        if self._host.directory() is None:
            raise ApiError(409, "blocked", "Bản demo không có tài khoản nên không chuyển việc cho ai được.")
        if alert.status not in OPEN:
            raise ApiError(409, "blocked", "Việc này không còn mở nên không chuyển được. Tải lại hàng chờ.")
        task = board.task(alert, case_id)
        if revision != task.revision:
            raise ApiError(
                409, "task_changed", "Người khác vừa chuyển việc này. Tải lại để xem ai đang giữ nó."
            )
        account = board.account(to)
        taker = self._host.account_viewer(account) if account else None
        if account is None or taker is None or not taker.may_see(alert):
            raise _refused(f"Không có tài khoản {to} nào nhận được việc này. Chọn người khác.")
        name = name_of(account)
        if not account.active:
            raise _refused(f"Tài khoản {name} đang bị khóa. Chọn người khác.")
        if task.transfer and task.transfer.recipient == to and task.attention is None:
            raise _refused(f"{name} đang giữ việc này rồi.")
        if taker.role not in DECIDERS or not taker.may_decide(alert):
            raise _refused(f"{name} không có quyền quyết định cảnh báo này. Chọn người phụ trách tài liệu.")
        if closed := next((doc for doc in evidence if not taker.can_read(doc)), None):
            raise _refused(f"{name} chưa được xem {closed.doc_id}. Mở quyền xem trước, hoặc chọn người khác.")
        event_id = self._record(
            board, case_id, EventKind.TRANSFERRED, alert=alert, actor=viewer.user, to=account, reason=reason
        )
        if event_id is not None and to != viewer.account:
            self._host.outbox.add(event_id, [account])

    def _record(
        self,
        board: Board,
        case_id: str,
        kind: EventKind,
        key: str | None = None,
        alert: Alert | None = None,
        *,
        actor: str | None = None,
        to: Account | None = None,
        reason: str | None = None,
        is_dated: bool = True,
        notify: bool = False,
    ) -> int | None:
        """Ghi một sự kiện. Sự kiện có khóa chỉ được ghi một lần, lần sau trả về None."""
        alert = alert or board.open_alert(case_id)
        task = board.task(alert, case_id) if alert and notify else None
        with self._store.transaction() as db:
            added = db.execute(
                "INSERT INTO task_events (event_key, case_id, kind, alert_id, day, at, actor, recipient,"
                " recipient_name, reason) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT (event_key) DO NOTHING",
                (
                    *(key, case_id, kind.value, alert.alert_id if alert else None),
                    self._host.today.isoformat() if is_dated else None,
                    self._host.clock().astimezone(UTC).isoformat() if is_dated else None,
                    actor,
                    to.username if to else None,
                    name_of(to) if to else task.text if task else None,
                    reason or (task.reason if task else None),
                ),
            )
            event_id = added.lastrowid if added.rowcount == 1 else None
            board.forget(case_id)
            if event_id is not None and task:
                self._host.outbox.add(event_id, task.people or ())
        return event_id


def _refused(message: str) -> ApiError:
    return ApiError(400, "invalid_recipient", message)


def _event(row: sqlite3.Row) -> TaskEvent:
    return TaskEvent(
        row["id"],
        row["case_id"],
        EventKind(row["kind"]),
        row["alert_id"],
        date.fromisoformat(row["day"]) if row["day"] else None,
        datetime.fromisoformat(row["at"]) if row["at"] else None,
        row["actor"],
        row["recipient"],
        row["recipient_name"],
        row["reason"],
    )


def _event_view(event: TaskEvent) -> dict[str, Any]:
    shown = asdict(event)
    return {name: shown[name] for name in ("kind", "day", "at", "actor", "recipient_name", "reason")}
