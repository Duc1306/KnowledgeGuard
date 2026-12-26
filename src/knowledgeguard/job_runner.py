"""Chạy tác vụ nền mà không giữ khóa ghi trong lúc chờ bộ đối chiếu.

Mỗi lần chạy có hai phần. Phần đầu đối chiếu trên một bản chép của kho và ghi kết quả từng cặp. Phần sau giữ
khóa ghi trong chốc lát, kiểm tra tài liệu và quyền còn như bản chép, rồi chạy lại đúng luồng quét trên kho
thật với các kết quả đã có, không hỏi lại bộ đối chiếu.
"""

import hashlib
import json
import logging
import threading
import time
from array import array
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Protocol

from knowledgeguard import job_results, observability, pipeline, task_schema
from knowledgeguard.access import Viewer
from knowledgeguard.audit import audit
from knowledgeguard.errors import ApiError
from knowledgeguard.jobs import Job, JobKind, Jobs, JobStatus, Step, StopCode
from knowledgeguard.judge_config import JudgeConfig, judge_change
from knowledgeguard.llm_judge import (
    Budget,
    BudgetExceeded,
    JudgeError,
    LLMAccessError,
    TransientLLMError,
)
from knowledgeguard.models import TOP_K, Candidate, Chunk, Judge, JudgeInput, Label, Verdict
from knowledgeguard.outbound import OutboundBlocked
from knowledgeguard.outbound_control import DailyBudgetExceeded, MeteredBudget, OutboundSwitch, SpendLog
from knowledgeguard.retrieve import RetrievalError, Retriever
from knowledgeguard.store import Store

MAX_ROUNDS = 5  # số lần làm lại khi có người ra quyết định đúng lúc lưu
_log = logging.getLogger(__name__)

# Bảng không ảnh hưởng tới kết luận, hoặc quá lớn để chép cho mỗi lần chạy.
_NOT_COPIED = frozenset(
    {
        *("originals", "llm_replies", "chat_runs", "jobs", "job_steps", "llm_spend", "outbound_stops"),
        *("source_status", "source_files", "source_events", "source_versions", "drafts"),
        *task_schema.DEMO_TABLES,
    }
)


class Host(Protocol):
    """Phần của máy chủ mà worker cần. `api.Service` đáp ứng giao diện này."""

    store: Store
    writing: threading.Lock
    jobs: Jobs
    spending: SpendLog
    switch: OutboundSwitch

    def judge(self, budget: Budget) -> Judge: ...

    def judge_config(self) -> JudgeConfig: ...

    def retriever(self, as_of: date) -> Retriever: ...

    def job_budget(self, job: Job) -> MeteredBudget: ...

    def job_viewer(self, job: Job) -> Viewer: ...


class _Halt(Exception):
    """Dừng lần chạy này. `status` là None khi không phải ghi gì, vì tác vụ đã bị hủy hoặc không còn."""

    def __init__(
        self, status: JobStatus | None = None, code: StopCode | None = None, reason: str = ""
    ) -> None:
        super().__init__(reason)
        self.status = status
        self.code = code
        self.reason = reason


class _ShuttingDown(Exception):
    pass


class _Changed(Exception):
    """Phiên bản hoặc quyền đã đổi so với lúc bắt đầu."""


@dataclass
class _Known:
    """Kết quả đã có của từng lần hỏi, và số cặp tính từ đó."""

    outcomes: dict[str, str] = field(default_factory=dict)
    pairs: dict[str, bool] = field(default_factory=dict)  # cặp đã xét xong, True khi có kết luận hợp lệ

    def add(self, step: Step) -> None:
        self.outcomes[step.key] = step.outcome
        outcome = json.loads(step.outcome)
        if "verdict" not in outcome:
            self.pairs[step.pair] = False
        elif outcome["verdict"]["context_query"] is None:
            self.pairs[step.pair] = True

    @property
    def judged(self) -> int:
        return sum(self.pairs.values())

    @property
    def failed(self) -> int:
        return len(self.pairs) - self.judged


def _pair_id(pair: JudgeInput) -> str:
    return f"{pair.source.chunk_id}|{pair.target.chunk_id}|{pair.as_of.isoformat()}"


def _step_key(judge: str, pair: JudgeInput) -> str:
    """Nội dung của một phiên bản không đổi, nên mã đoạn là đủ. Thêm ngữ cảnh thì thành lần hỏi khác."""
    read = [chunk.chunk_id for chunk in pair.context]
    old = pair.superseded.chunk_id if pair.superseded else None
    parts = [judge, _pair_id(pair), old, read, pair.can_request_context]
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def _replay(outcome: str) -> Verdict:
    data = json.loads(outcome)
    if "blocked" in data:
        raise OutboundBlocked(data["blocked"])
    if "error" in data:
        raise JudgeError(data["error"])
    return Verdict(**{**data["verdict"], "label": Label(data["verdict"]["label"])})


class _Replay:
    """Trả lại kết quả đã có. Cặp chưa có được báo là chưa xét và nhớ trong `missing`."""

    def __init__(self, name: str, known: _Known, reason: str) -> None:
        self.name = name
        self.missing: set[str] = set()
        self._known = known
        self._reason = reason

    def judge(self, pair: JudgeInput) -> Verdict:
        outcome = self._known.outcomes.get(_step_key(self.name, pair))
        if outcome is None:
            self.missing.add(_pair_id(pair))
            raise pipeline.NotReached(self._reason)
        return _replay(outcome)


class _Recording:
    """Hỏi bộ đối chiếu thật cho cặp chưa có kết quả, và lưu lại từng kết quả."""

    def __init__(self, runner: "Runner", job: Job, inner: Judge, known: _Known) -> None:
        self.name = inner.name
        self._runner = runner
        self._job = job
        self._inner = inner
        self._known = known
        self._unsaved: list[Step] = []
        # Bộ luật xét hàng nghìn cặp trong vài giây và chạy lại không tốn gì, nên lưu theo từng giây.
        self._save_every = 1.0 if inner.name == "rules" else 0.0
        self._saved_at = time.monotonic()

    def judge(self, pair: JudgeInput) -> Verdict:
        key = _step_key(self.name, pair)
        if key not in self._known.outcomes:
            step = Step(key, _pair_id(pair), json.dumps(self._ask(pair), ensure_ascii=False))
            self._known.add(step)
            self._unsaved.append(step)
            if time.monotonic() - self._saved_at >= self._save_every:
                self.save()
        return _replay(self._known.outcomes[key])

    def _ask(self, pair: JudgeInput) -> dict[str, object]:
        self._runner.check(self._job)
        try:
            return {"verdict": asdict(self._inner.judge(pair))}
        except TransientLLMError as error:
            raise _Halt(JobStatus.QUEUED, StopCode.TEMPORARY, str(error)) from error
        except LLMAccessError as error:
            raise _Halt(JobStatus.FAILED, StopCode.LLM_ACCESS, str(error)) from error
        except BudgetExceeded as error:
            is_daily = isinstance(error, DailyBudgetExceeded)
            code = StopCode.DAILY_BUDGET if is_daily else StopCode.BUDGET
            raise _Halt(JobStatus.PAUSED, code, str(error)) from error
        except OutboundBlocked as error:
            self._runner.check(self._job)  # công tắc vừa được bấm thì dừng cả tác vụ
            return {"blocked": str(error)}
        except (JudgeError, ValueError) as error:
            return {"error": str(error)}

    def save(self) -> None:
        steps, self._unsaved = self._unsaved, []
        self._saved_at = time.monotonic()
        if steps and not self._runner.jobs.save_steps(
            self._job.job_id, steps, self._known.judged, self._known.failed
        ):
            raise _Halt


class _RememberedSearch:
    """Nhớ kết quả tìm để hai phần của một lần chạy đọc cùng một danh sách mà không tìm lại.

    Mỗi truy vấn trả về gần như cả kho, nên chỉ giữ số thứ tự và điểm.
    """

    def __init__(self, inner: Retriever) -> None:
        self._inner = inner
        self._chunks: list[Chunk] = []
        self._numbers: dict[str, int] = {}
        self._found: dict[tuple[str, int, frozenset[str]], tuple[array, array]] = {}

    def search(
        self, query: str, k: int = TOP_K, exclude_docs: frozenset[str] = frozenset()
    ) -> list[Candidate]:
        key = query, k, exclude_docs
        if key not in self._found:
            found = self._inner.search(query, k, exclude_docs)
            numbers = array("l", (self._number(item.chunk) for item in found))
            self._found[key] = numbers, array("d", (item.score for item in found))
        numbers, scores = self._found[key]
        return [Candidate(self._chunks[i], score) for i, score in zip(numbers, scores, strict=True)]

    def _number(self, chunk: Chunk) -> int:
        if chunk.chunk_id not in self._numbers:
            self._numbers[chunk.chunk_id] = len(self._chunks)
            self._chunks.append(chunk)
        return self._numbers[chunk.chunk_id]


def copy_for_reading(store: Store) -> Store:
    """Chép kho vào bộ nhớ, trừ file gốc và các bảng không dùng khi đối chiếu."""
    copy = Store(":memory:")
    copy.rows("PRAGMA foreign_keys = OFF")  # chép theo thứ tự bất kỳ. Bản chép bị bỏ sau khi đọc
    names = "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    with store.transaction() as source, copy.transaction() as target:
        existing = {row["name"] for row in source.execute(names)}
        for table in [row["name"] for row in target.execute(names)]:
            if table in _NOT_COPIED or table not in existing:
                continue
            columns = [row["name"] for row in target.execute(f"PRAGMA table_info({table})")]
            listed = ", ".join(columns)
            marks = ", ".join("?" * len(columns))
            rows = source.execute(f"SELECT {listed} FROM {table}")
            target.executemany(f"INSERT INTO {table} ({listed}) VALUES ({marks})", map(tuple, rows))
    copy.default_department = store.default_department  # được nhớ sẵn khi mở kho, lúc bản chép còn trống
    return copy


def versions_key(store: Store) -> str:
    """Mã của mọi phiên bản và quyền đang lưu. Đổi mã nghĩa là kết quả đang làm có thể đã cũ."""
    departments = (
        "SELECT doc_id, department FROM document_departments ORDER BY doc_id",
        "SELECT doc_id, department FROM department_shares ORDER BY doc_id, department",
    )
    return _digest(
        store,
        "SELECT doc_id, version, status, effective_from, effective_to, supersedes, visible_to"
        " FROM documents ORDER BY seq",
        "SELECT doc_id, local_only FROM outbound_choices ORDER BY doc_id",
        "SELECT doc_id, version FROM withdrawals ORDER BY doc_id, version",
        *(departments if store.default_department is not None else ()),
    )


def _state_key(store: Store) -> str:
    """Mã của xác nhận nguồn chuẩn và quyết định. Đổi thì chỉ cần làm lại phần bị ảnh hưởng."""
    return _digest(
        store,
        "SELECT doc_id, version FROM authorities ORDER BY doc_id, version",
        "SELECT alert_id, status FROM alerts ORDER BY rowid",
        "SELECT COUNT(*) FROM decisions",
    )


def _digest(store: Store, *queries: str) -> str:
    content = hashlib.sha256()
    with store.transaction():
        for query in queries:
            for row in store.rows(query):
                content.update(repr(tuple(row)).encode())
            content.update(b"|")
    return content.hexdigest()


@dataclass
class _Attempt:
    """Những gì một lần chạy để lại, dùng để nối tác vụ với lịch sử lượt chạy và với trace."""

    trace_id: str | None = None
    run_id: int | None = None


class Runner:
    def __init__(self, host: Host) -> None:
        self.host = host
        self.jobs = host.jobs
        self._stopping = threading.Event()

    def stop(self) -> None:
        """Dừng trước cặp tiếp theo. Tác vụ đang chạy trở về hàng chờ."""
        self._stopping.set()

    def run_next(self) -> bool:
        """Chạy tác vụ đến lượt. False khi không có tác vụ nào."""
        job = self.jobs.claim()
        if job is None:
            return False
        started = time.monotonic()
        attempt = _Attempt()
        ending = self._ending(job, attempt)
        milliseconds = round((time.monotonic() - started) * 1000)
        self.jobs.worked(job.job_id, milliseconds, attempt.trace_id, attempt.run_id)
        ending()
        return True

    def _ending(self, job: Job, attempt: "_Attempt") -> Callable[[], object]:
        """Chạy tác vụ và trả về việc cần ghi lại sau đó."""
        jobs, job_id = self.jobs, job.job_id

        def failed(code: StopCode, reason: str) -> Callable[[], object]:
            return lambda: jobs.stop(job_id, JobStatus.FAILED, code, reason)

        try:
            self._run(job, attempt)
        except _ShuttingDown:
            return lambda: jobs.hand_back(job_id)
        except _Changed:
            return lambda: jobs.replace(job, self.host.judge_config(), self.host.spending.last_call())
        except _Halt as halt:
            status, code, reason = halt.status, halt.code, halt.reason
            if status is JobStatus.QUEUED:
                return lambda: jobs.retry_later(job, reason)
            if status is None or code is None:
                return lambda: None
            return lambda: jobs.stop(job_id, status, code, reason)
        except (pipeline.ScanError, RetrievalError) as error:
            return failed(StopCode.INVALID_DATA, f"{error}. Kiểm tra lại tài liệu và ngày đối chiếu.")
        except Exception as error:  # noqa: BLE001 - lỗi lạ phải thành trạng thái, không được làm chết luồng nền
            _log.exception("Tác vụ %s hỏng.", job_id)
            name = type(error).__name__
            return failed(StopCode.INTERNAL, f"Máy chủ gặp lỗi chưa xử lý ({name}). Xem nhật ký của máy chủ.")
        return lambda: jobs.finish(job_id)

    def check(self, job: Job) -> None:
        """Hỏi lại trước mỗi cặp và trước khi lưu.

        Có đang tắt máy, đã bị hủy, mất quyền, đổi cách đối chiếu hoặc dừng gửi ra ngoài không.
        """
        if self._stopping.is_set():
            raise _ShuttingDown
        if not self.jobs.is_running(job.job_id):
            raise _Halt
        try:
            self._require_rights(job)
        except ApiError as error:
            raise _Halt(JobStatus.FAILED, StopCode.FORBIDDEN, error.message) from error
        self._require_same_config(job)
        if job.judge != "rules" and self.host.switch.is_stopped:
            raise _Halt(
                JobStatus.PAUSED,
                StopCode.OUTBOUND_STOPPED,
                "HR đã dừng việc gửi nội dung ra ngoài. Mở lại rồi bấm Chạy tiếp.",
            )

    def _require_same_config(self, job: Job) -> None:
        now = self.host.judge_config()
        if job.config == now:
            return
        if job.config is None and job.judge == now.judge:
            raise _Halt(
                JobStatus.PAUSED,
                StopCode.JUDGE_UNKNOWN,
                "Tác vụ này được tạo khi kho chưa ghi cấu hình đối chiếu, nên không biết các cặp đã xét dùng"
                " mô hình hay luật nào.",
            )
        changes = job.config.changes_to(now) if job.config else [judge_change(job.judge, now.judge)]
        raise _Halt(
            JobStatus.PAUSED,
            StopCode.JUDGE_CHANGED,
            f"Cách đối chiếu đã đổi so với lúc tạo tác vụ này: {', '.join(changes)}. Kết luận của hai cách"
            " không được gộp chung.",
        )

    def _with_config(self, job: Job) -> Job:
        """Tác vụ cũ chưa xét cặp nào thì nhận cấu hình đang dùng, vì chưa có gì để gộp nhầm."""
        now = self.host.judge_config()
        if job.config or job.judge != now.judge or self.jobs.steps(job.job_id):
            return job
        return self.jobs.adopt(job.job_id, now)

    def _require_rights(self, job: Job) -> None:
        viewer = self.host.job_viewer(job)
        viewer.require_run("chạy tác vụ này")
        if job.doc_id is None:
            return
        doc = self.host.store.current_version(job.doc_id)
        if doc is None:
            raise pipeline.ScanError(f"Không có tài liệu {job.doc_id} trong kho")
        viewer.require_read(doc)
        if job.kind is JobKind.RESCAN:
            viewer.require_rescan(job.doc_id)

    def _run(self, job: Job, attempt: _Attempt) -> None:
        host = self.host
        job = self._with_config(job)
        self.check(job)
        known = _Known()
        for step in self.jobs.steps(job.job_id):
            known.add(step)
        budget = host.job_budget(job)
        judge = host.judge(budget)
        with host.writing:
            before = versions_key(host.store)
            if known.outcomes and job.versions_key != before:
                raise _Changed
            retriever = _RememberedSearch(host.retriever(job.as_of))
            inputs = [(doc.doc_id, doc.version) for doc in host.store.versions_in_force(job.as_of).values()]
            self.jobs.begin(job.job_id, before, inputs)
        for _ in range(MAX_ROUNDS):
            state = self._compare(job, judge, budget, known, retriever, attempt)
            if self._save(job, known, retriever, attempt, before, state):
                return
        reason = "Có người đang quyết định cảnh báo liên tục nên chưa lưu được kết quả."
        raise _Halt(JobStatus.QUEUED, StopCode.TEMPORARY, reason)

    def _compare(
        self,
        job: Job,
        judge: Judge,
        budget: Budget,
        known: _Known,
        retriever: _RememberedSearch,
        attempt: _Attempt,
    ) -> str:
        """Đối chiếu trên bản chép của kho. Trả về mã trạng thái cảnh báo của bản chép đó."""
        copy = copy_for_reading(self.host.store)
        recording = _Recording(self, job, judge, known)
        try:
            state = _state_key(copy)
            if judge.name != "rules":
                self._plan(job, copy, retriever, known)
            with observability.span("kg.api.job") as step:
                attempt.trace_id = observability.trace_id()
                self._pipeline(job, copy, recording, budget, retriever)
                step.note(cost_usd=budget.usd)
            recording.save()
            return state
        except _Halt as halt:
            if halt.status is not None:
                recording.save()
            if halt.status is JobStatus.PAUSED:
                self._save_part(job, known, retriever, attempt, halt.reason)
            raise
        except _ShuttingDown:
            recording.save()
            raise
        finally:
            copy.close()

    def _plan(self, job: Job, copy: Store, retriever: _RememberedSearch, known: _Known) -> None:
        """Đếm số cặp sẽ phải hỏi. Quét theo trang nên với `scan` đây là số ít nhất."""
        counting = _Replay(job.judge, known, "chưa tới lượt")
        self._pipeline(job, copy, counting, None, retriever)
        self.jobs.plan(job.job_id, len(known.pairs.keys() | counting.missing))

    def _save_part(
        self, job: Job, known: _Known, retriever: _RememberedSearch, attempt: _Attempt, why: str
    ) -> None:
        """Lưu phần đã xét khi tạm dừng, để người dùng xử lý trước. Phần còn lại được ghi là chưa kiểm tra.

        Tài liệu, quyền hoặc cách đối chiếu đã đổi thì không lưu, vì phần này không còn khớp với kho.
        """
        before = (self.jobs.get(job.job_id) or job).versions_key
        replay = _Replay(job.judge, known, f"tác vụ đang tạm dừng: {why.rstrip('.')}")
        with self.host.writing:
            is_same = versions_key(self.host.store) == before and self.host.judge_config() == job.config
            if is_same and self.jobs.is_running(job.job_id):
                self._commit(job, retriever, replay, attempt)

    def _save(
        self,
        job: Job,
        known: _Known,
        retriever: _RememberedSearch,
        attempt: _Attempt,
        before: str,
        state: str,
    ) -> bool:
        """Lưu kết luận nếu kho vẫn như lúc đối chiếu. False khi cần đối chiếu thêm."""
        with self.host.writing:
            self.check(job)
            if versions_key(self.host.store) != before:
                raise _Changed
            if _state_key(self.host.store) != state:
                return False
            replay = _Replay(job.judge, known, "cặp này chưa được xét")
            self._commit(job, retriever, replay, attempt)
            return not replay.missing

    def _commit(self, job: Job, retriever: _RememberedSearch, replay: _Replay, attempt: _Attempt) -> None:
        now = self.jobs.get(job.job_id) or job
        total = self.host.spending.of_job(job.job_id).usd
        spent = Budget(0, 0.0, 0.0)  # không cho hỏi thêm, chỉ để ghi phần chi phí chưa nằm trong lịch sử
        spent.usd = total - now.reported_usd
        result = self._pipeline(job, self.host.store, replay, spent, retriever)
        text = job_results.dump(result)
        if job.kind is JobKind.RESCAN:
            text = job_results.merge_resolved(now.result, text)
        attempt.run_id = self.jobs.last_run()
        self.jobs.save_result(job.job_id, text, total)

    def _pipeline(
        self, job: Job, store: Store, judge: Judge, budget: Budget | None, retriever: _RememberedSearch
    ) -> job_results.Result:
        if job.kind is JobKind.AUDIT:
            return audit(store, retriever, judge, job.as_of, budget)  # type: ignore[arg-type]
        if job.doc_id is None:
            raise pipeline.ScanError("Tác vụ quét không ghi tài liệu nào")
        if job.kind is JobKind.RESCAN:
            return pipeline.rescan(store, judge, job.doc_id, job.as_of, budget)
        return pipeline.scan(store, retriever, judge, job.doc_id, job.as_of, budget)  # type: ignore[arg-type]


class Worker:
    """Luồng nền gọi lặp lại `step`. `step` trả về số giây được nghỉ, None là nghỉ tới khi được đánh thức."""

    def __init__(self, name: str, step: Callable[[], float | None]) -> None:
        self._step = step
        self._wake = threading.Event()
        self._stopping = False
        self._thread = threading.Thread(target=self._loop, name=name, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def wake(self) -> None:
        self._wake.set()

    def stop(self, seconds: float) -> bool:
        """Chờ bước đang chạy xong, tối đa `seconds`. False khi nó vẫn đang chờ dịch vụ bên ngoài."""
        self._stopping = True
        self._wake.set()
        self._thread.join(seconds)
        return not self._thread.is_alive()

    def _loop(self) -> None:
        while not self._stopping:
            self._wake.clear()
            try:
                rest = self._step()
            except Exception:  # noqa: BLE001 - luồng nền phải sống tiếp
                if self._stopping:
                    return  # kho đã đóng trong lúc chờ LLM. Lần khởi động sau tiếp tục tác vụ
                _log.exception("Luồng nền %s gặp lỗi, thử lại sau ít phút.", self._thread.name)
                rest = 60.0
            if not self._stopping:
                self._wake.wait(rest)
