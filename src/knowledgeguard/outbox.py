"""Hộp thư đi: mỗi thông báo cho mỗi người được ghi cùng giao dịch với thay đổi của việc, rồi mới gửi.

Thông báo trong ứng dụng coi như đã gửi ngay khi ghi. Email chờ luồng nền gửi, và người nhận được xét lại ngay
trước khi gửi: việc đã xong, đã chuyển hay người đó mất quyền thì bỏ, không gửi nữa.
"""

import hashlib
import sqlite3
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from knowledgeguard.accounts import Account
from knowledgeguard.mailer import Mailer, MailError, MailLine
from knowledgeguard.outbound_control import Clock, utc_now
from knowledgeguard.store import Store

MAX_ATTEMPTS = 4
RETRY_AFTER = timedelta(minutes=2)  # gấp đôi sau mỗi lần thử
LISTED = 100
WAIT_WHEN_STOPPED = 60.0  # giây, giữa hai lần xem công tắc dừng đã được mở lại chưa


class Channel(StrEnum):
    APP = "app"
    EMAIL = "email"


class SendStatus(StrEnum):
    WAITING = "waiting"
    SENT = "sent"
    FAILED = "failed"
    DROPPED = "dropped"  # không gửi nữa, vì người nhận không còn liên quan


@dataclass(frozen=True)
class Message:
    id: int
    channel: Channel
    username: str
    status: SendStatus
    problem: str | None
    attempts: int
    created_at: datetime  # UTC
    sent_at: datetime | None
    read_at: datetime | None
    kind: str  # `tasks.EventKind`
    case_id: str


class Outbox:
    def __init__(self, store: Store, clock: Clock = utc_now) -> None:
        self._store = store
        self._clock = clock
        self.sends_email = False  # chỉ bật khi có máy chủ thư và chính sách cho phép
        self.on_email: Callable[[], None] = lambda: None  # đánh thức luồng gửi

    def add(self, event_id: int, people: Iterable[Account]) -> None:
        """Ghi thông báo về một sự kiện. Gọi lại với cùng người thì không ghi thêm."""
        has_email = False
        with self._store.transaction() as db:
            for account in people:
                channels = [(Channel.APP, SendStatus.SENT)]
                if self.sends_email and account.email:
                    channels.append((Channel.EMAIL, SendStatus.WAITING))
                    has_email = True
                for channel, status in channels:
                    db.execute(
                        "INSERT INTO outbox (dedupe_key, event_id, channel, username, status, created_at,"
                        " sent_at) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (dedupe_key) DO NOTHING",
                        (
                            f"{event_id}|{channel}|{account.username}",
                            *(event_id, channel.value, account.username, status.value, self._now()),
                            self._now() if status is SendStatus.SENT else None,
                        ),
                    )
        if has_email:
            self.on_email()

    # Trong ứng dụng

    def of_person(self, username: str) -> list[Message]:
        """Thông báo trong ứng dụng, mới nhất trước."""
        return self._where("o.username = ? AND o.channel = 'app'", username)

    def mark_read(self, username: str, ids: Sequence[int]) -> None:
        with self._store.transaction() as db:
            db.executemany(
                "UPDATE outbox SET read_at = ? WHERE id = ? AND username = ? AND channel = 'app'"
                " AND read_at IS NULL",
                [(self._now(), number, username) for number in ids],
            )

    # Email

    def due_emails(self) -> list[Message]:
        """Các email đến lượt của một người, để gộp vào một thư."""
        found = self._where(
            "o.channel = 'email' AND o.status = 'waiting' AND (o.next_try_at IS NULL OR o.next_try_at <= ?)"
            " AND o.username = (SELECT username FROM outbox WHERE channel = 'email' AND status = 'waiting'"
            " AND (next_try_at IS NULL OR next_try_at <= ?) ORDER BY id LIMIT 1)",
            self._now(),
            self._now(),
        )
        return found[::-1]

    def begin(self, ids: Sequence[int]) -> None:
        """Tính một lần thử trước khi gửi, để máy chủ hỏng giữa chừng không làm thư được gửi lặp mãi."""
        with self._store.transaction() as db:
            for number in ids:
                [row] = self._store.rows("SELECT attempts FROM outbox WHERE id = ?", number)
                at = self._clock() + RETRY_AFTER * 2 ** row["attempts"]
                db.execute(
                    "UPDATE outbox SET attempts = attempts + 1, next_try_at = ? WHERE id = ?",
                    (at.astimezone(UTC).isoformat(), number),
                )

    def finish(self, number: int, status: SendStatus, problem: str | None = None) -> None:
        with self._store.transaction() as db:
            db.execute(
                "UPDATE outbox SET status = ?, problem = ?, sent_at = ?, next_try_at = NULL"
                " WHERE id = ? AND status = 'waiting'",
                (status.value, problem, self._now() if status is SendStatus.SENT else None, number),
            )

    def postpone(self, number: int, problem: str) -> None:
        """Chờ lần thử sau. Hết lượt thử thì báo lỗi và chờ người quản trị bấm gửi lại."""
        [row] = self._store.rows("SELECT attempts FROM outbox WHERE id = ?", number)
        if row["attempts"] >= MAX_ATTEMPTS:
            self.finish(number, SendStatus.FAILED, problem)
            return
        with self._store.transaction() as db:
            db.execute("UPDATE outbox SET problem = ? WHERE id = ?", (problem, number))

    def drop_waiting(self, problem: str) -> None:
        """Email đã tắt thì không giữ thư cũ lại, để lần bật sau không gửi dồn việc của nhiều tuần trước."""
        with self._store.transaction() as db:
            db.execute(
                "UPDATE outbox SET status = 'dropped', problem = ?, next_try_at = NULL"
                " WHERE channel = 'email' AND status = 'waiting'",
                (problem,),
            )

    def retry(self, number: int) -> bool:
        with self._store.transaction() as db:
            updated = db.execute(
                "UPDATE outbox SET status = 'waiting', attempts = 0, next_try_at = NULL, problem = NULL"
                " WHERE id = ? AND channel = 'email' AND status = 'failed'",
                (number,),
            )
        if updated.rowcount:
            self.on_email()
        return updated.rowcount == 1

    def seconds_to_next(self) -> float | None:
        """Số giây tới email chờ gần nhất. None khi không có email nào chờ."""
        rows = self._store.rows(
            "SELECT MIN(COALESCE(next_try_at, '')) AS at FROM outbox"
            " WHERE channel = 'email' AND status = 'waiting'"
        )
        if rows[0]["at"] is None:
            return None
        if not rows[0]["at"]:
            return 0.0
        return max((datetime.fromisoformat(rows[0]["at"]) - self._clock()).total_seconds(), 0.0)

    def email_counts(self) -> dict[SendStatus, int]:
        rows = self._store.rows(
            "SELECT status, COUNT(*) AS n FROM outbox WHERE channel = 'email' GROUP BY status"
        )
        found = {row["status"]: row["n"] for row in rows}
        return {status: found.get(status, 0) for status in SendStatus}

    def email_problems(self) -> list[Message]:
        return self._where(
            "o.channel = 'email' AND o.status IN ('failed', 'waiting') AND o.problem IS NOT NULL"
        )

    def _where(self, condition: str, *params: object) -> list[Message]:
        rows = self._store.rows(
            "SELECT o.*, e.kind, e.case_id FROM outbox o JOIN task_events e ON e.id = o.event_id"
            f" WHERE {condition} ORDER BY o.id DESC LIMIT {LISTED}",
            *params,
        )
        return [_message(row) for row in rows]

    def _now(self) -> str:
        return self._clock().astimezone(UTC).isoformat()


Check = Callable[[Message], tuple[str, MailLine] | str]


class Courier:
    """Gửi các email đang chờ. `check` trả về địa chỉ và dòng cần gửi, hoặc lý do không gửi nữa."""

    def __init__(self, outbox: Outbox, mailer: Mailer, check: Check, is_stopped: Callable[[], bool]) -> None:
        self._outbox = outbox
        self._mailer = mailer
        self._check = check
        self._is_stopped = is_stopped

    def step(self) -> float | None:
        """Gửi hết thư đến lượt. Trả về số giây tới lần cần chạy tiếp, None khi không còn thư nào chờ."""
        while messages := self._outbox.due_emails():
            if self._is_stopped():
                return WAIT_WHEN_STOPPED
            self._send(messages)
        return self._outbox.seconds_to_next()

    def _send(self, messages: list[Message]) -> None:
        letters: dict[str, dict[int, MailLine]] = {}
        for message in messages:
            if message.attempts >= MAX_ATTEMPTS:  # máy chủ tắt giữa chừng ở mọi lần thử trước
                problem = f"Đã thử {message.attempts} lần mà chưa gửi xong."
                self._outbox.finish(message.id, SendStatus.FAILED, problem)
                continue
            checked = self._check(message)
            if isinstance(checked, str):
                self._outbox.finish(message.id, SendStatus.DROPPED, checked)
            else:
                address, line = checked
                letters.setdefault(address, {})[message.id] = line
        for address, lines in letters.items():
            self._outbox.begin([*lines])
            # Cùng một thư gửi lại sau sự cố giữ nguyên mã, để hộp thư nhận ra bản trùng.
            key = hashlib.sha256("|".join(map(str, lines)).encode()).hexdigest()[:24]
            try:
                self._mailer.send(address, key, [*dict.fromkeys(lines.values())])
            except MailError as error:
                for number in lines:
                    if error.is_final:
                        self._outbox.finish(number, SendStatus.FAILED, str(error))
                    else:
                        self._outbox.postpone(number, str(error))
            else:
                for number in lines:
                    self._outbox.finish(number, SendStatus.SENT)


def _message(row: sqlite3.Row) -> Message:
    def at(name: str) -> datetime | None:
        return datetime.fromisoformat(row[name]) if row[name] else None

    return Message(
        id=row["id"],
        channel=Channel(row["channel"]),
        username=row["username"],
        status=SendStatus(row["status"]),
        problem=row["problem"],
        attempts=row["attempts"],
        created_at=datetime.fromisoformat(row["created_at"]),
        sent_at=at("sent_at"),
        read_at=at("read_at"),
        kind=row["kind"],
        case_id=row["case_id"],
    )
