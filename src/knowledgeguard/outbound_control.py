"""Sổ chi phí LLM theo ngày và công tắc dừng gửi nội dung ra ngoài, dùng chung cho mọi tuyến gọi LLM."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from knowledgeguard.llm_judge import Budget, BudgetExceeded
from knowledgeguard.store import Store, StoreError

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(UTC)


class DailyBudgetExceeded(BudgetExceeded):
    """Lần gọi tiếp theo có thể vượt giới hạn trong ngày của cả hệ thống."""


@dataclass(frozen=True)
class Spent:
    calls: int
    usd: float  # gồm cả phần chưa xác định, tính theo mức cao nhất
    uncertain_usd: float  # lần gọi không có câu trả lời, nên không biết đã bị tính tiền chưa


class SpendLog:
    """Ghi khoản tối đa trước mỗi lần gọi và số thật sau đó.

    Tiến trình tắt giữa lúc chờ LLM thì khoản tối đa ở lại, nên lần gọi đó vẫn được tính vào giới hạn.
    """

    def __init__(self, store: Store, max_usd_per_day: float, clock: Clock = utc_now) -> None:
        self._store = store
        self._clock = clock
        self.max_usd_per_day = max_usd_per_day

    def open(self, worst_usd: float, job_id: str | None) -> int:
        now = self._clock()
        day = _local_day(now)
        with self._store.transaction() as db:
            used = self._total("day = ?", day).usd
            if used + worst_usd > self.max_usd_per_day:
                raise DailyBudgetExceeded(
                    f"Hôm nay cả hệ thống đã dùng {used:.4f} USD cho LLM. Lần gọi tiếp theo có thể vượt giới"
                    f" hạn {self.max_usd_per_day:.2f} USD mỗi ngày."
                )
            added = db.execute(
                "INSERT INTO llm_spend (day, job_id, reserved_usd, called_at) VALUES (?, ?, ?, ?)",
                (day, job_id, worst_usd, now.astimezone(UTC).isoformat()),
            )
            return added.lastrowid or 0

    def close(self, call: int, actual_usd: float) -> None:
        with self._store.transaction() as db:
            db.execute("UPDATE llm_spend SET actual_usd = ? WHERE id = ?", (actual_usd, call))

    def today(self) -> Spent:
        return self._total("day = ?", _local_day(self._clock()))

    def of_job(self, job_id: str, after: int = 0) -> Spent:
        """Chi phí của một tác vụ, chỉ tính các lần gọi sau dòng `after` của sổ."""
        return self._total("job_id = ? AND id > ?", job_id, after)

    def last_call(self) -> int:
        return self._store.rows("SELECT COALESCE(MAX(id), 0) AS id FROM llm_spend")[0]["id"]

    def _total(self, condition: str, *params: object) -> Spent:
        row = self._store.rows(
            "SELECT COUNT(*) AS calls, TOTAL(COALESCE(actual_usd, reserved_usd)) AS usd,"
            " TOTAL(CASE WHEN actual_usd IS NULL THEN reserved_usd ELSE 0 END) AS uncertain"
            f" FROM llm_spend WHERE {condition}",
            *params,
        )[0]
        return Spent(row["calls"], row["usd"], row["uncertain"])


def _local_day(at: datetime) -> str:
    return at.astimezone().date().isoformat()


class MeteredBudget(Budget):
    """Ngân sách của một lượt, đồng thời trừ vào giới hạn trong ngày của cả hệ thống."""

    def __init__(
        self,
        max_calls: int,
        max_usd: float,
        max_seconds: float,
        log: SpendLog,
        job_id: str | None = None,
        spent: Spent | None = None,
    ) -> None:
        """`spent` là phần tác vụ đã dùng trước khi chương trình khởi động lại."""
        super().__init__(max_calls, max_usd, max_seconds)
        self._log = log
        self._job_id = job_id
        self._call = 0
        if spent:
            self.calls, self.usd = spent.calls, spent.usd

    def reserve(self, worst_usd: float) -> None:
        super().reserve(worst_usd)
        try:
            self._call = self._log.open(worst_usd, self._job_id)
        except DailyBudgetExceeded:
            self.calls -= 1
            self.usd -= worst_usd
            raise

    def settle(self, reserved_usd: float, actual_usd: float) -> None:
        super().settle(reserved_usd, actual_usd)
        self._log.close(self._call, actual_usd)


@dataclass(frozen=True)
class StopChange:
    """Một lần dừng hoặc mở lại việc gửi ra ngoài."""

    stopped: bool
    changed_by: str
    note: str
    changed_at: datetime  # UTC


class OutboundSwitch:
    """Công tắc bấm được khi hệ thống đang chạy. Chỉ thu hẹp chính sách `KG_OUTBOUND`, không mở rộng thêm."""

    def __init__(self, store: Store, clock: Clock = utc_now) -> None:
        self._store = store
        self._clock = clock

    @property
    def is_stopped(self) -> bool:
        last = self._store.rows("SELECT stopped FROM outbound_stops ORDER BY id DESC LIMIT 1")
        return bool(last and last[0]["stopped"])

    def set(self, stopped: bool, changed_by: str, note: str) -> None:
        """Chỉ ghi lịch sử khi trạng thái thật sự đổi."""
        if not changed_by.strip():
            raise StoreError("Thiếu tên người đổi công tắc gửi ra ngoài")
        with self._store.transaction() as db:
            if self.is_stopped != stopped:
                db.execute(
                    "INSERT INTO outbound_stops (stopped, changed_by, note, changed_at) VALUES (?, ?, ?, ?)",
                    (stopped, changed_by, note, self._clock().astimezone(UTC).isoformat()),
                )

    def history(self) -> list[StopChange]:
        """Mới nhất trước."""
        return [
            StopChange(
                bool(row["stopped"]),
                row["changed_by"],
                row["note"],
                datetime.fromisoformat(row["changed_at"]),
            )
            for row in self._store.rows("SELECT * FROM outbound_stops ORDER BY id DESC")
        ]
