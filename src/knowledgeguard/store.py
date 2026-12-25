"""Lưu phiên bản tài liệu, cảnh báo, lịch sử quyết định và lượt chạy trên SQLite."""

import json
import sqlite3
import threading
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from knowledgeguard.models import (
    Alert,
    AlertStatus,
    Chunk,
    DocStatus,
    DocVersion,
    Label,
    ParsedDoc,
    Verdict,
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id TEXT NOT NULL, version TEXT NOT NULL, title TEXT NOT NULL, owner TEXT NOT NULL,
    status TEXT NOT NULL, effective_from TEXT NOT NULL, effective_to TEXT, supersedes TEXT,
    visible_to TEXT NOT NULL, raw_text TEXT NOT NULL,
    UNIQUE (doc_id, version)
);
CREATE TABLE IF NOT EXISTS chunks (
    doc_id TEXT NOT NULL, version TEXT NOT NULL, position INTEGER NOT NULL,
    locator TEXT NOT NULL, heading TEXT NOT NULL, quote TEXT NOT NULL,
    PRIMARY KEY (doc_id, version, locator),
    FOREIGN KEY (doc_id, version) REFERENCES documents (doc_id, version)
);
CREATE TABLE IF NOT EXISTS alerts (
    alert_id TEXT PRIMARY KEY, status TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_id TEXT NOT NULL REFERENCES alerts (alert_id),
    decision TEXT NOT NULL, decided_by TEXT NOT NULL, note TEXT NOT NULL, decided_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL, judge TEXT NOT NULL, duration_ms INTEGER NOT NULL, cost_usd REAL,
    status TEXT NOT NULL, error TEXT, recorded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS authorities (
    doc_id TEXT NOT NULL, version TEXT NOT NULL,
    PRIMARY KEY (doc_id, version),
    FOREIGN KEY (doc_id, version) REFERENCES documents (doc_id, version)
);
CREATE TABLE IF NOT EXISTS authority_changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id TEXT NOT NULL, version TEXT NOT NULL,
    confirmed INTEGER NOT NULL, changed_by TEXT NOT NULL, changed_at TEXT NOT NULL,
    FOREIGN KEY (doc_id, version) REFERENCES documents (doc_id, version)
);
CREATE TABLE IF NOT EXISTS chat_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS llm_replies (key TEXT PRIMARY KEY, reply TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS originals (
    doc_id TEXT NOT NULL, version TEXT NOT NULL, content BLOB NOT NULL,
    PRIMARY KEY (doc_id, version),
    FOREIGN KEY (doc_id, version) REFERENCES documents (doc_id, version)
);
CREATE TABLE IF NOT EXISTS demo_marker (id INTEGER PRIMARY KEY CHECK (id = 1));
"""

_DEMO_TABLES = (
    "chat_runs",
    "llm_replies",
    "decisions",
    "alerts",
    "runs",
    "authorities",
    "authority_changes",
    "originals",
    "chunks",
    "documents",
    "demo_marker",
)
# Bản có ngày hiệu lực muộn nhất của mỗi tài liệu. Cùng ngày thì lấy bản được thêm sau.
_CURRENT = (
    "SELECT * FROM documents d WHERE NOT EXISTS (SELECT 1 FROM documents n WHERE n.doc_id = d.doc_id"
    " AND (n.effective_from, n.seq) > (d.effective_from, d.seq))"
)


class StoreError(Exception):
    """Thao tác lưu trữ không hợp lệ."""


@dataclass(frozen=True)
class Decision:
    alert_id: str
    decision: AlertStatus
    decided_by: str
    note: str
    decided_at: datetime  # UTC


@dataclass(frozen=True)
class AuthorityChange:
    """Một lần xác nhận hoặc bỏ xác nhận nguồn chuẩn."""

    confirmed: bool
    changed_by: str
    changed_at: datetime  # UTC


@dataclass(frozen=True)
class Run:
    kind: str
    judge: str
    duration_ms: int
    cost_usd: float | None  # None khi không biết chi phí
    status: str
    error: str | None
    recorded_at: datetime  # UTC


class Store:
    """Kho SQLite dùng chung được giữa nhiều luồng."""

    def __init__(self, path: str | Path) -> None:
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(_SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock, self._db:
            yield self._db

    def _rows(self, sql: str, *params: object) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, params).fetchall()

    def add_document(self, parsed: ParsedDoc) -> None:
        """Thêm một phiên bản mới. Thêm lại nội dung y hệt thì không làm gì."""
        v = parsed.version
        with self._transaction() as db:
            stored = self._stored(v.doc_id, v.version)
            if stored is not None:
                if stored != parsed:
                    raise StoreError(f"{v.doc_id} phiên bản {v.version} đã tồn tại với nội dung khác")
                return
            self._insert(db, parsed)

    @staticmethod
    def _insert(db: sqlite3.Connection, parsed: ParsedDoc) -> None:
        v = parsed.version
        db.execute(
            "INSERT INTO documents (doc_id, version, title, owner, status, effective_from,"
            " effective_to, supersedes, visible_to, raw_text) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                v.doc_id,
                v.version,
                v.title,
                v.owner,
                v.status.value,
                v.effective_from.isoformat(),
                v.effective_to.isoformat() if v.effective_to else None,
                v.supersedes,
                json.dumps(sorted(v.visible_to), ensure_ascii=False),
                parsed.raw_text,
            ),
        )
        db.executemany(
            "INSERT INTO chunks VALUES (?, ?, ?, ?, ?, ?)",
            [
                (c.doc_id, c.version, position, c.locator, c.heading, c.quote)
                for position, c in enumerate(parsed.chunks)
            ],
        )

    def _stored(self, doc_id: str, version: str) -> ParsedDoc | None:
        found = self.get_version(doc_id, version)
        if found is None:
            return None
        return ParsedDoc(found, tuple(self.chunks(doc_id, version)), self.raw_text(doc_id, version))

    def current_version(self, doc_id: str) -> DocVersion | None:
        """Phiên bản có ngày hiệu lực muộn nhất. Cùng ngày thì lấy bản được thêm sau."""
        rows = self._rows(f"{_CURRENT} AND doc_id = ?", doc_id)
        return _version(rows[0]) if rows else None

    def get_version(self, doc_id: str, version: str) -> DocVersion | None:
        rows = self._rows("SELECT * FROM documents WHERE doc_id = ? AND version = ?", doc_id, version)
        return _version(rows[0]) if rows else None

    def versions_in_force(self, on: date) -> dict[str, DocVersion]:
        """Phiên bản áp dụng vào ngày `on` của từng tài liệu.

        Khi nhiều phiên bản cùng có hiệu lực, bản có ngày hiệu lực muộn nhất áp dụng. Thứ tự tải lên chỉ
        dùng khi trùng ngày. Tài liệu đã bị một tài liệu đang có hiệu lực thay thế, trực tiếp hoặc qua tài
        liệu khác, thì không còn áp dụng. Bản lưu trữ không ghi ngày kết thúc chỉ áp dụng khi kho có bản
        hoặc tài liệu nối tiếp nó. Nếu không thì coi như bị rút lại, và tài liệu nó thay thế vẫn áp dụng.
        """
        versions = [
            _version(row) for row in self._rows("SELECT * FROM documents ORDER BY effective_from, seq")
        ]
        last = {version.doc_id: version for version in versions}
        inherited = {version.supersedes for version in versions if version.supersedes != version.doc_id}
        latest = {version.doc_id: version for version in versions if version.in_force(on)}
        applying = {
            doc_id: version
            for doc_id, version in latest.items()
            if not (_has_unknown_end(version) and version == last[doc_id] and doc_id not in inherited)
        }
        started = [version for version in versions if version.effective_from <= on]
        replaced = {old for doc_id in applying for old in _predecessors(started, doc_id)}
        return {doc_id: version for doc_id, version in applying.items() if doc_id not in replaced}

    def predecessors(self, doc_id: str) -> set[str]:
        """Mã mọi tài liệu mà `doc_id` thay thế, trực tiếp hoặc qua tài liệu khác."""
        return _predecessors([_version(row) for row in self._rows("SELECT * FROM documents")], doc_id)

    def set_authority(self, doc_id: str, version: str, confirmed: bool, changed_by: str) -> None:
        """Xác nhận hoặc bỏ xác nhận nguồn chuẩn. Chỉ ghi nhật ký khi trạng thái thật sự đổi."""
        if not changed_by.strip():
            raise StoreError("Thiếu người xác nhận nguồn chuẩn")
        change = (
            "INSERT OR IGNORE INTO authorities VALUES (?, ?)"
            if confirmed
            else "DELETE FROM authorities WHERE doc_id = ? AND version = ?"
        )
        with self._transaction() as db:
            if db.execute(change, (doc_id, version)).rowcount:
                db.execute(
                    "INSERT INTO authority_changes (doc_id, version, confirmed, changed_by, changed_at)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (doc_id, version, confirmed, changed_by, _now()),
                )

    def authority_changes(self, doc_id: str, version: str) -> list[AuthorityChange]:
        """Lịch sử xác nhận, cũ nhất trước. Trống với lần xác nhận có từ trước khi kho giữ lịch sử này."""
        rows = self._rows(
            "SELECT * FROM authority_changes WHERE doc_id = ? AND version = ? ORDER BY id", doc_id, version
        )
        return [
            AuthorityChange(
                bool(row["confirmed"]), row["changed_by"], datetime.fromisoformat(row["changed_at"])
            )
            for row in rows
        ]

    def is_authoritative(self, doc_id: str, version: str) -> bool:
        return bool(self._rows("SELECT 1 FROM authorities WHERE doc_id = ? AND version = ?", doc_id, version))

    def is_official(self, doc: DocVersion) -> bool:
        """`doc` là nguồn chuẩn trong thời gian nó có hiệu lực.

        Đúng khi người dùng đã xác nhận chính `doc`, hoặc đã xác nhận bản nối tiếp nó: một phiên bản sau của
        cùng tài liệu, hay một tài liệu khai báo thay thế nó, trực tiếp hoặc qua tài liệu khác.
        """
        versions = [_version(row) for row in self._rows("SELECT * FROM documents")]
        for confirmed in versions:
            if not self.is_authoritative(confirmed.doc_id, confirmed.version):
                continue
            if confirmed.doc_id == doc.doc_id:
                if confirmed.version == doc.version or doc.effective_from < confirmed.effective_from:
                    return True
            elif confirmed.supersedes and (
                doc.doc_id == confirmed.supersedes
                or doc.doc_id in _predecessors(versions, confirmed.supersedes)
            ):
                return True
        return False

    def list_documents(self) -> list[DocVersion]:
        return [_version(row) for row in self._rows(f"{_CURRENT} ORDER BY doc_id")]

    def versions(self, doc_id: str) -> list[DocVersion]:
        """Mọi phiên bản theo ngày hiệu lực, cùng ngày thì theo thứ tự được thêm."""
        rows = self._rows("SELECT * FROM documents WHERE doc_id = ? ORDER BY effective_from, seq", doc_id)
        return [_version(row) for row in rows]

    def superseding(self, doc_id: str) -> list[str]:
        """Mã các tài liệu khác có ít nhất một phiên bản khai báo thay thế `doc_id`."""
        rows = self._rows(
            "SELECT DISTINCT doc_id FROM documents WHERE supersedes = ? AND doc_id <> ? ORDER BY doc_id",
            doc_id,
            doc_id,
        )
        return [row["doc_id"] for row in rows]

    def chunks(self, doc_id: str, version: str) -> list[Chunk]:
        rows = self._rows(
            "SELECT * FROM chunks WHERE doc_id = ? AND version = ? ORDER BY position", doc_id, version
        )
        return [_chunk(row) for row in rows]

    def get_chunk(self, chunk_id: str) -> Chunk | None:
        doc_id, _, rest = chunk_id.partition("@")
        version, _, locator = rest.partition("#")
        rows = self._rows(
            "SELECT * FROM chunks WHERE doc_id = ? AND version = ? AND locator = ?", doc_id, version, locator
        )
        return _chunk(rows[0]) if rows else None

    def current_chunks(self) -> list[Chunk]:
        rows = self._rows(
            f"SELECT c.* FROM chunks c JOIN ({_CURRENT}) d USING (doc_id, version)"
            " ORDER BY c.doc_id, c.position"
        )
        return [_chunk(row) for row in rows]

    def raw_text(self, doc_id: str, version: str) -> str:
        rows = self._rows("SELECT raw_text FROM documents WHERE doc_id = ? AND version = ?", doc_id, version)
        if not rows:
            raise StoreError(f"Không có tài liệu {doc_id} phiên bản {version}")
        return rows[0]["raw_text"]

    def save_original(self, doc_id: str, version: str, content: bytes, may_replace: bool) -> None:
        """Giữ file Word gốc để dựng bản sửa. File mới có cùng chữ nhưng có thể khác hình hoặc định dạng."""
        action = "REPLACE" if may_replace else "IGNORE"
        with self._transaction() as db:
            db.execute(f"INSERT OR {action} INTO originals VALUES (?, ?, ?)", (doc_id, version, content))

    def original(self, doc_id: str, version: str) -> bytes | None:
        rows = self._rows("SELECT content FROM originals WHERE doc_id = ? AND version = ?", doc_id, version)
        return rows[0]["content"] if rows else None

    def save_alert(self, alert: Alert) -> None:
        """Lưu cảnh báo theo `alert_id`.

        Quét lại cập nhật nội dung của cảnh báo còn mở (chờ duyệt hoặc chờ xác minh) và giữ nguyên
        trạng thái. Cảnh báo đã đóng được mở lại. Cảnh báo người dùng đã đồng ý hoặc đánh dấu ngoại lệ được
        giữ nguyên để lịch sử duyệt đúng với bằng chứng.
        """
        with self._transaction() as db:
            db.execute(
                "INSERT INTO alerts (alert_id, status, payload) VALUES (?, ?, ?)"
                " ON CONFLICT (alert_id) DO UPDATE SET payload = excluded.payload,"
                " status = CASE alerts.status WHEN 'resolved' THEN 'pending' ELSE alerts.status END"
                " WHERE alerts.status IN ('pending', 'verifying', 'resolved')",
                (alert.alert_id, alert.status.value, _dump_alert(alert)),
            )

    def list_alerts(self, status: AlertStatus | None = None) -> list[Alert]:
        if status is None:
            rows = self._rows("SELECT * FROM alerts ORDER BY rowid")
        else:
            rows = self._rows("SELECT * FROM alerts WHERE status = ? ORDER BY rowid", status.value)
        return [_alert(row) for row in rows]

    def get_alert(self, alert_id: str) -> Alert | None:
        rows = self._rows("SELECT * FROM alerts WHERE alert_id = ?", alert_id)
        return _alert(rows[0]) if rows else None

    def resolve_alert(self, seen: Alert, decision_count: int) -> bool:
        """Đóng cảnh báo nếu nó vẫn đúng như lúc bắt đầu đối chiếu.

        Trả về False khi có người ghi quyết định trong lúc đó, quyết định ấy được giữ nguyên.
        """
        with self._transaction() as db:
            updated = db.execute(
                "UPDATE alerts SET status = ? WHERE alert_id = ? AND status = ?"
                " AND (SELECT COUNT(*) FROM decisions d WHERE d.alert_id = alerts.alert_id) = ?",
                (AlertStatus.RESOLVED.value, seen.alert_id, seen.status.value, decision_count),
            )
            return updated.rowcount == 1

    def carry_exception(self, from_id: str, to_id: str) -> None:
        """Chép ngoại lệ và lịch sử của nó sang cảnh báo chưa ai quyết định."""
        with self._transaction() as db:
            updated = db.execute(
                "UPDATE alerts SET status = ? WHERE alert_id = ? AND status = ?",
                (AlertStatus.EXCEPTION.value, to_id, AlertStatus.PENDING.value),
            )
            if updated.rowcount:
                db.execute(
                    "INSERT INTO decisions (alert_id, decision, decided_by, note, decided_at)"
                    " SELECT ?, decision, decided_by, note, decided_at FROM decisions"
                    " WHERE alert_id = ? ORDER BY id",
                    (to_id, from_id),
                )

    def _check_transition(self, alert_id: str, status: AlertStatus) -> None:
        alert = self.get_alert(alert_id)
        if alert is None:
            raise StoreError(f"Không có cảnh báo {alert_id}")
        if alert.status is AlertStatus.RESOLVED:
            raise StoreError(f"Cảnh báo {alert_id} đã xử lý xong nên không nhận thêm quyết định")
        if status is AlertStatus.APPROVED and not alert.can_approve:
            raise StoreError(f"Không được duyệt cảnh báo {alert_id}: {'; '.join(alert.problems)}")

    def record_decision(self, alert_id: str, decision: AlertStatus, decided_by: str, note: str = "") -> None:
        """Ghi quyết định vào lịch sử và chuyển trạng thái cảnh báo trong cùng một giao dịch."""
        if not decided_by.strip():
            raise StoreError("Thiếu người quyết định")
        with self._transaction() as db:
            self._check_transition(alert_id, decision)
            db.execute("UPDATE alerts SET status = ? WHERE alert_id = ?", (decision.value, alert_id))
            db.execute(
                "INSERT INTO decisions (alert_id, decision, decided_by, note, decided_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (alert_id, decision.value, decided_by, note, _now()),
            )

    def decision_count(self, alert_id: str) -> int:
        return self._rows("SELECT COUNT(*) AS n FROM decisions WHERE alert_id = ?", alert_id)[0]["n"]

    def decisions(self, alert_id: str) -> list[Decision]:
        """Lịch sử quyết định, cũ nhất trước."""
        rows = self._rows("SELECT * FROM decisions WHERE alert_id = ? ORDER BY decided_at, id", alert_id)
        return [
            Decision(
                alert_id=row["alert_id"],
                decision=AlertStatus(row["decision"]),
                decided_by=row["decided_by"],
                note=row["note"],
                decided_at=datetime.fromisoformat(row["decided_at"]),
            )
            for row in rows
        ]

    def record_run(
        self,
        kind: str,
        judge: str,
        duration_ms: int,
        cost_usd: float | None,
        status: str,
        error: str | None = None,
    ) -> None:
        with self._transaction() as db:
            db.execute(
                "INSERT INTO runs (kind, judge, duration_ms, cost_usd, status, error, recorded_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (kind, judge, duration_ms, cost_usd, status, error, _now()),
            )

    def list_runs(self) -> list[Run]:
        """Các lượt chạy, cũ nhất trước."""
        return [
            Run(
                kind=row["kind"],
                judge=row["judge"],
                duration_ms=row["duration_ms"],
                cost_usd=row["cost_usd"],
                status=row["status"],
                error=row["error"],
                recorded_at=datetime.fromisoformat(row["recorded_at"]),
            )
            for row in self._rows("SELECT * FROM runs ORDER BY id")
        ]

    def save_chat_run(self, payload: str) -> None:
        with self._transaction() as db:
            db.execute("INSERT INTO chat_runs (payload) VALUES (?)", (payload,))

    def list_chat_runs(self) -> list[str]:
        """Nội dung JSON của các lượt hỏi chatbot, mới nhất trước."""
        return [row["payload"] for row in self._rows("SELECT payload FROM chat_runs ORDER BY id DESC")]

    def llm_reply(self, key: str) -> str | None:
        rows = self._rows("SELECT reply FROM llm_replies WHERE key = ?", key)
        return rows[0]["reply"] if rows else None

    def save_llm_reply(self, key: str, reply: str) -> None:
        with self._transaction() as db:
            db.execute("INSERT OR REPLACE INTO llm_replies VALUES (?, ?)", (key, reply))

    def reset_demo(self, docs: Sequence[ParsedDoc]) -> None:
        """Thay toàn bộ kho bằng `docs`. Chỉ chạy trên kho trống hoặc kho đã được tạo bởi hàm này."""
        with self._transaction() as db:
            is_demo = self._rows("SELECT 1 FROM demo_marker")
            if not is_demo and self._rows("SELECT 1 FROM documents LIMIT 1"):
                raise StoreError("Kho này không phải kho demo nên không được nạp lại")
            for table in _DEMO_TABLES:
                db.execute(f"DELETE FROM {table}")
            db.execute("INSERT INTO demo_marker VALUES (1)")
            for doc in docs:
                self._insert(db, doc)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _predecessors(versions: Iterable[DocVersion], doc_id: str) -> set[str]:
    replaces: dict[str, set[str]] = {}
    for version in versions:
        if version.supersedes and version.supersedes != version.doc_id:
            replaces.setdefault(version.doc_id, set()).add(version.supersedes)
    found: set[str] = set()
    waiting = [doc_id]
    while waiting:
        fresh = replaces.get(waiting.pop(), set()) - found
        found |= fresh
        waiting.extend(fresh)
    return found


def _has_unknown_end(version: DocVersion) -> bool:
    return version.status is DocStatus.ARCHIVED and version.effective_to is None


def _version(row: sqlite3.Row) -> DocVersion:
    return DocVersion(
        doc_id=row["doc_id"],
        version=row["version"],
        title=row["title"],
        owner=row["owner"],
        status=DocStatus(row["status"]),
        effective_from=date.fromisoformat(row["effective_from"]),
        effective_to=date.fromisoformat(row["effective_to"]) if row["effective_to"] else None,
        supersedes=row["supersedes"],
        visible_to=frozenset(json.loads(row["visible_to"])),
    )


def _chunk(row: sqlite3.Row) -> Chunk:
    return Chunk(row["doc_id"], row["version"], row["locator"], row["heading"], row["quote"])


def _dump_alert(alert: Alert) -> str:
    data = asdict(alert)
    del data["alert_id"], data["status"]  # hai cột riêng là nguồn chuẩn
    data["as_of"] = alert.as_of.isoformat()
    data["due_on"] = alert.due_on.isoformat()
    return json.dumps(data, ensure_ascii=False)


def _alert(row: sqlite3.Row) -> Alert:
    data = json.loads(row["payload"])
    verdict = data["verdict"]
    return Alert(
        alert_id=row["alert_id"],
        source=Chunk(**data["source"]),
        target=Chunk(**data["target"]),
        as_of=date.fromisoformat(data["as_of"]),
        verdict=Verdict(**{**verdict, "label": Label(verdict["label"])}),
        judge=data["judge"],
        assignee=data["assignee"],
        due_on=date.fromisoformat(data["due_on"]),
        status=AlertStatus(row["status"]),
        problems=tuple(data["problems"]),
    )
