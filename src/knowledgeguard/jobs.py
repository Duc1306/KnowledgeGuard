"""Tác vụ nền được lưu trong kho: quét, rà soát và quét lại, cùng các bước đã xong của từng tác vụ."""

import json
import sqlite3
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum

from knowledgeguard.ingest import Role
from knowledgeguard.judge_config import JudgeConfig
from knowledgeguard.outbound_control import Clock, utc_now
from knowledgeguard.store import Store

MAX_ATTEMPTS = 4
RETRY_AFTER = timedelta(seconds=30)  # gấp đôi sau mỗi lần thử
LISTED = 50


class JobKind(StrEnum):
    SCAN = "scan"
    AUDIT = "audit"
    RESCAN = "rescan"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    PAUSED = "paused"  # chờ người bấm tiếp tục
    FAILED = "failed"
    CANCELED = "canceled"
    OUTDATED = "outdated"  # tài liệu, quyền hoặc cách đối chiếu đã đổi, `replaced_by` là lượt mới
    DONE = "done"


class StopCode(StrEnum):
    BUDGET = "budget"
    DAILY_BUDGET = "daily_budget"
    OUTBOUND_STOPPED = "outbound_stopped"
    JUDGE_CHANGED = "judge_changed"
    JUDGE_UNKNOWN = "judge_unknown"  # tác vụ cũ, không rõ các cặp đã xét dùng cấu hình nào
    FORBIDDEN = "forbidden"
    INVALID_DATA = "invalid_data"
    LLM_ACCESS = "llm_access"
    TEMPORARY = "temporary"
    INTERNAL = "internal"


ACTIVE = frozenset({JobStatus.QUEUED, JobStatus.RUNNING, JobStatus.PAUSED})
RESUMABLE = frozenset({JobStatus.PAUSED, JobStatus.FAILED})
NEEDS_NEW_RUN = frozenset({StopCode.JUDGE_CHANGED, StopCode.JUDGE_UNKNOWN})


@dataclass(frozen=True)
class Requester:
    """Người yêu cầu. Quyền được đọc lại từ tài khoản ở mỗi bước, không lấy từ lúc tạo tác vụ."""

    name: str
    role: Role
    account: str | None = None  # tên đăng nhập, None ở bản demo và với tác vụ do hệ thống tự xếp


@dataclass(frozen=True)
class NewJob:
    kind: JobKind
    doc_id: str | None  # None khi rà soát toàn kho
    as_of: date
    config: JudgeConfig
    requester: Requester
    event_key: str | None = None  # sự kiện đã sinh ra tác vụ. Mỗi sự kiện chỉ có một tác vụ


@dataclass(frozen=True)
class Job:
    job_id: str
    kind: JobKind
    doc_id: str | None
    as_of: date
    judge: str
    status: JobStatus
    stop_code: StopCode | None
    stop_reason: str | None
    event_key: str | None
    requester: Requester
    attempts: int  # số lần chạy kể từ khi có thêm cặp được xét
    next_try_at: datetime | None
    budget_from: int  # ngân sách của lượt tính từ sau dòng này của sổ chi phí
    versions_key: str | None  # ảnh chụp phiên bản và quyền của đầu vào, None khi chưa chạy
    inputs: tuple[tuple[str, str], ...]  # mã và phiên bản tài liệu trong ảnh chụp đó
    planned: int | None  # số cặp cần xét đã biết, None khi chưa biết
    judged: int
    failed: int  # cặp mà bộ đối chiếu không trả lời hợp lệ
    active_ms: int
    reported_usd: float  # phần chi phí đã ghi vào lịch sử lượt chạy
    result: str | None
    trace_id: str | None
    replaced_by: str | None
    config: JudgeConfig | None  # None với tác vụ được tạo trước khi kho ghi cấu hình đối chiếu
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    @property
    def remaining(self) -> int | None:
        return None if self.planned is None else max(self.planned - self.judged - self.failed, 0)

    @property
    def is_resumable(self) -> bool:
        return self.status in RESUMABLE and self.stop_code is not StopCode.JUDGE_UNKNOWN

    @property
    def needs_new_run(self) -> bool:
        return self.status is JobStatus.PAUSED and self.stop_code in NEEDS_NEW_RUN


@dataclass(frozen=True)
class Step:
    """Kết quả của một lần hỏi bộ đối chiếu. Giữ lại để chạy tiếp mà không hỏi lại."""

    key: str
    pair: str  # hai đoạn và ngày. Một cặp có thể cần vài lần hỏi vì xin thêm ngữ cảnh
    outcome: str  # JSON


class Jobs:
    def __init__(self, store: Store, clock: Clock = utc_now) -> None:
        self._store = store
        self._clock = clock

    # Phía người dùng

    def add(self, new: NewJob, budget_from: int) -> Job:
        """Xếp tác vụ. Trả về tác vụ đang có khi cùng sự kiện, hoặc khi người này đã xếp đúng việc đó."""
        with self._store.transaction() as db:
            if new.event_key and (known := self._where("event_key = ?", new.event_key)):
                return known[0]
            if not new.event_key and (waiting := self._same(new)):
                return waiting
            job_id = uuid.uuid4().hex
            db.execute(
                "INSERT INTO jobs (job_id, kind, doc_id, as_of, judge, status, event_key, requested_by,"
                " account, role, budget_from, config, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    job_id,
                    new.kind.value,
                    new.doc_id,
                    new.as_of.isoformat(),
                    new.config.judge,
                    JobStatus.QUEUED.value,
                    new.event_key,
                    new.requester.name,
                    new.requester.account,
                    new.requester.role.value,
                    budget_from,
                    new.config.dump(),
                    self._now(),
                ),
            )
            return self._existing(job_id)

    def _same(self, new: NewJob) -> Job | None:
        """Tác vụ dừng dưới cấu hình khác không chạy tiếp được, nên không phải là đúng việc này."""
        found = self._where(
            "kind = ? AND doc_id IS ? AND as_of = ? AND config = ? AND requested_by = ? AND account IS ?"
            f" AND event_key IS NULL AND status IN ({_listed(ACTIVE)})",
            new.kind.value,
            new.doc_id,
            new.as_of.isoformat(),
            new.config.dump(),
            new.requester.name,
            new.requester.account,
        )
        return found[0] if found else None

    def get(self, job_id: str) -> Job | None:
        found = self._where("job_id = ?", job_id)
        return found[0] if found else None

    def recent(self) -> list[Job]:
        """Mới nhất trước. Tác vụ chưa xong luôn có mặt."""
        rows = self._store.rows(
            f"SELECT * FROM jobs WHERE status IN ({_listed(ACTIVE)})"
            " OR seq IN (SELECT seq FROM jobs ORDER BY seq DESC LIMIT ?) ORDER BY seq DESC",
            LISTED,
        )
        return [_job(row) for row in rows]

    def cancel(self, job_id: str) -> bool:
        """Có hiệu lực ngay với tác vụ đang chờ. Tác vụ đang chạy dừng trước cặp tiếp theo."""
        with self._store.transaction() as db:
            canceled = db.execute(
                "UPDATE jobs SET status = 'canceled', finished_at = ?, next_try_at = NULL,"
                f" stop_code = NULL, stop_reason = NULL WHERE job_id = ? AND status IN ({_listed(ACTIVE)})",
                (self._now(), job_id),
            )
            if canceled.rowcount:
                db.execute("DELETE FROM job_steps WHERE job_id = ?", (job_id,))
            return canceled.rowcount == 1

    def resume(self, job_id: str, budget_from: int) -> bool:
        """Chạy tiếp với ngân sách mới cho lượt này. Các cặp đã xét được giữ nguyên."""
        with self._store.transaction() as db:
            if not self._existing(job_id).is_resumable:
                return False
            db.execute(
                "UPDATE jobs SET status = 'queued', attempts = 0, next_try_at = NULL, budget_from = ?,"
                " stop_code = NULL, stop_reason = NULL, finished_at = NULL WHERE job_id = ?",
                (budget_from, job_id),
            )
            return True

    def start_over(self, job_id: str, new: NewJob, budget_from: int) -> Job | None:
        """Xếp lượt mới thay cho tác vụ dừng vì cách đối chiếu đã đổi. None khi tác vụ không dừng vì lý do đó.

        Tác vụ cũ giữ kết quả, các bước đã xét, chi phí và lý do dừng. Gọi lại thì nhận đúng lượt mới đã có.
        """
        with self._store.transaction() as db:
            old = self._existing(job_id)
            if old.replaced_by:
                return self._existing(old.replaced_by)
            if not old.needs_new_run:
                return None
            # Đóng tác vụ cũ trước, nếu không `add` sẽ trả lại chính nó.
            db.execute(
                "UPDATE jobs SET status = 'outdated', finished_at = ? WHERE job_id = ?", (self._now(), job_id)
            )
            fresh = self.add(new, budget_from)
            db.execute("UPDATE jobs SET replaced_by = ? WHERE job_id = ?", (fresh.job_id, job_id))
            return fresh

    # Phía worker

    def recover(self) -> int:
        """Đưa tác vụ bị ngắt khi chương trình tắt về hàng chờ. Gọi một lần lúc khởi động."""
        with self._store.transaction() as db:
            return db.execute("UPDATE jobs SET status = 'queued' WHERE status = 'running'").rowcount

    def claim(self) -> Job | None:
        """Nhận tác vụ đến lượt. Tính một lần thử ngay lúc nhận, để tác vụ làm sập máy chủ không lặp mãi."""
        now = self._now()
        with self._store.transaction() as db:
            db.execute(
                "UPDATE jobs SET status = 'failed', stop_code = ?, stop_reason = ?, finished_at = ?"
                " WHERE status = 'queued' AND attempts >= ?",
                (
                    StopCode.INTERNAL.value,
                    f"Đã chạy {MAX_ATTEMPTS} lần mà không xét thêm được cặp nào. Xem nhật ký của máy chủ rồi"
                    " bấm Chạy tiếp.",
                    now,
                    MAX_ATTEMPTS,
                ),
            )
            due = self._where("status = 'queued' AND (next_try_at IS NULL OR next_try_at <= ?)", now)
            if not due:
                return None
            db.execute(
                "UPDATE jobs SET status = 'running', attempts = attempts + 1, next_try_at = NULL,"
                " started_at = COALESCE(started_at, ?) WHERE job_id = ?",
                (now, due[0].job_id),
            )
            return self._existing(due[0].job_id)

    def seconds_to_next(self) -> float | None:
        """Số giây tới lần thử lại gần nhất. None khi không có tác vụ nào chờ."""
        rows = self._store.rows(
            "SELECT MIN(COALESCE(next_try_at, '')) AS at FROM jobs WHERE status = 'queued'"
        )
        if rows[0]["at"] is None:
            return None
        if not rows[0]["at"]:
            return 0.0
        return max((datetime.fromisoformat(rows[0]["at"]) - self._clock()).total_seconds(), 0.0)

    def is_running(self, job_id: str) -> bool:
        return bool(self._store.rows("SELECT 1 FROM jobs WHERE job_id = ? AND status = 'running'", job_id))

    def adopt(self, job_id: str, config: JudgeConfig) -> Job:
        """Ghi cấu hình cho tác vụ cũ chưa xét cặp nào."""
        with self._store.transaction() as db:
            db.execute("UPDATE jobs SET config = ? WHERE job_id = ?", (config.dump(), job_id))
            return self._existing(job_id)

    def begin(self, job_id: str, versions_key: str, inputs: Sequence[tuple[str, str]]) -> None:
        with self._store.transaction() as db:
            db.execute(
                "UPDATE jobs SET versions_key = ?, inputs = ? WHERE job_id = ?",
                (versions_key, json.dumps(inputs, ensure_ascii=False), job_id),
            )

    def steps(self, job_id: str) -> list[Step]:
        rows = self._store.rows("SELECT * FROM job_steps WHERE job_id = ?", job_id)
        return [Step(row["key"], row["pair"], row["outcome"]) for row in rows]

    def save_steps(self, job_id: str, steps: Sequence[Step], judged: int, failed: int) -> bool:
        """Lưu các bước vừa xong cùng số cặp. False khi tác vụ không còn chạy, khi đó không lưu gì."""
        with self._store.transaction() as db:
            saved = db.execute(
                "UPDATE jobs SET judged = ?, failed = ?, attempts = 1"
                " WHERE job_id = ? AND status = 'running'",
                (judged, failed, job_id),
            )
            if saved.rowcount:
                db.executemany(
                    "INSERT OR REPLACE INTO job_steps (job_id, key, pair, outcome) VALUES (?, ?, ?, ?)",
                    [(job_id, step.key, step.pair, step.outcome) for step in steps],
                )
            return saved.rowcount == 1

    def plan(self, job_id: str, pairs: int) -> None:
        with self._store.transaction() as db:
            db.execute("UPDATE jobs SET planned = ? WHERE job_id = ?", (pairs, job_id))

    def last_run(self) -> int:
        return self._store.rows("SELECT COALESCE(MAX(id), 0) AS id FROM runs")[0]["id"]

    def worked(self, job_id: str, milliseconds: int, trace_id: str | None, run_id: int | None) -> None:
        """Ghi thời gian của lần chạy này, cho tác vụ và cho dòng `runs` mà nó vừa tạo.

        Lượt lưu chỉ chạy lại các kết quả đã có, nên thời gian tự đo của `runs` ngắn hơn nhiều so với thật.
        """
        with self._store.transaction() as db:
            db.execute(
                "UPDATE jobs SET active_ms = active_ms + ?, trace_id = COALESCE(?, trace_id)"
                " WHERE job_id = ?",
                (milliseconds, trace_id, job_id),
            )
            if run_id is not None:
                db.execute("UPDATE runs SET duration_ms = ? WHERE id = ?", (milliseconds, run_id))
                if trace_id:
                    db.execute("INSERT OR IGNORE INTO run_traces VALUES (?, ?)", (run_id, trace_id))

    def save_result(self, job_id: str, result: str, reported_usd: float) -> None:
        """`reported_usd` là phần chi phí đã nằm trong các dòng `runs` của tác vụ này."""
        with self._store.transaction() as db:
            db.execute(
                "UPDATE jobs SET result = ?, reported_usd = ? WHERE job_id = ?",
                (result, reported_usd, job_id),
            )

    def finish(self, job_id: str) -> None:
        """Ghi là xong, kể cả khi có người vừa bấm hủy: kết quả đã nằm trong kho."""
        with self._store.transaction() as db:
            db.execute(
                "UPDATE jobs SET status = 'done', planned = judged + failed, finished_at = ?, attempts = 0,"
                " stop_code = NULL, stop_reason = NULL"
                " WHERE job_id = ? AND status IN ('running', 'canceled')",
                (self._now(), job_id),
            )
            db.execute("DELETE FROM job_steps WHERE job_id = ?", (job_id,))

    def stop(self, job_id: str, status: JobStatus, code: StopCode, reason: str) -> None:
        """Tạm dừng hoặc báo hỏng. Các cặp đã xét được giữ để chạy tiếp."""
        with self._store.transaction() as db:
            db.execute(
                "UPDATE jobs SET status = ?, stop_code = ?, stop_reason = ?, finished_at = ?"
                " WHERE job_id = ? AND status = 'running'",
                (
                    status.value,
                    code.value,
                    reason,
                    None if status is JobStatus.PAUSED else self._now(),
                    job_id,
                ),
            )

    def retry_later(self, job: Job, reason: str) -> None:
        """Xếp lại sau lỗi tạm thời, chờ lâu gấp đôi sau mỗi lần. Hết lượt thử thì báo hỏng."""
        attempts = (self.get(job.job_id) or job).attempts
        if attempts >= MAX_ATTEMPTS:
            message = f"{reason} Đã thử {attempts} lần. Bấm Chạy tiếp khi dịch vụ ổn định."
            self.stop(job.job_id, JobStatus.FAILED, StopCode.TEMPORARY, message)
            return
        at = self._clock() + RETRY_AFTER * 2 ** (attempts - 1)
        with self._store.transaction() as db:
            db.execute(
                "UPDATE jobs SET status = 'queued', next_try_at = ?, stop_code = ?, stop_reason = ?"
                " WHERE job_id = ? AND status = 'running'",
                (at.astimezone(UTC).isoformat(), StopCode.TEMPORARY.value, reason, job.job_id),
            )

    def hand_back(self, job_id: str) -> None:
        """Trả về hàng chờ khi máy chủ tắt bình thường. Lần chạy này không tính là một lần thử."""
        with self._store.transaction() as db:
            db.execute(
                "UPDATE jobs SET status = 'queued', attempts = MAX(attempts - 1, 0)"
                " WHERE job_id = ? AND status = 'running'",
                (job_id,),
            )

    def replace(self, job: Job, config: JudgeConfig, budget_from: int) -> Job | None:
        """Đánh dấu kết quả đang làm là cũ và xếp lượt mới trên phiên bản hiện tại."""
        with self._store.transaction() as db:
            if not self.is_running(job.job_id):
                return None
            # Sự kiện ban đầu chuyển sang lượt mới, vì khóa của nó chỉ được có một tác vụ.
            db.execute(
                "UPDATE jobs SET status = 'outdated', finished_at = ?, event_key = NULL,"
                " stop_code = NULL, stop_reason = NULL WHERE job_id = ?",
                (self._now(), job.job_id),
            )
            db.execute("DELETE FROM job_steps WHERE job_id = ?", (job.job_id,))
            fresh = self.add(
                NewJob(job.kind, job.doc_id, job.as_of, config, job.requester, job.event_key), budget_from
            )
            db.execute("UPDATE jobs SET replaced_by = ? WHERE job_id = ?", (fresh.job_id, job.job_id))
            return fresh

    def _existing(self, job_id: str) -> Job:
        return self._where("job_id = ?", job_id)[0]

    def _where(self, condition: str, *params: object) -> list[Job]:
        rows = self._store.rows(f"SELECT * FROM jobs WHERE {condition} ORDER BY seq", *params)
        return [_job(row) for row in rows]

    def _now(self) -> str:
        return self._clock().astimezone(UTC).isoformat()


def _listed(statuses: frozenset[JobStatus]) -> str:
    return ", ".join(f"'{status.value}'" for status in sorted(statuses))


def _at(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _job(row: sqlite3.Row) -> Job:
    return Job(
        job_id=row["job_id"],
        kind=JobKind(row["kind"]),
        doc_id=row["doc_id"],
        as_of=date.fromisoformat(row["as_of"]),
        judge=row["judge"],
        status=JobStatus(row["status"]),
        stop_code=StopCode(row["stop_code"]) if row["stop_code"] else None,
        stop_reason=row["stop_reason"],
        event_key=row["event_key"],
        requester=Requester(row["requested_by"], Role(row["role"]), row["account"]),
        attempts=row["attempts"],
        next_try_at=_at(row["next_try_at"]),
        budget_from=row["budget_from"],
        versions_key=row["versions_key"],
        inputs=tuple((doc_id, version) for doc_id, version in json.loads(row["inputs"])),
        planned=row["planned"],
        judged=row["judged"],
        failed=row["failed"],
        active_ms=row["active_ms"],
        reported_usd=row["reported_usd"],
        result=row["result"],
        trace_id=row["trace_id"],
        replaced_by=row["replaced_by"],
        config=JudgeConfig.load(row["config"]) if row["config"] else None,
        created_at=datetime.fromisoformat(row["created_at"]),
        started_at=_at(row["started_at"]),
        finished_at=_at(row["finished_at"]),
    )
