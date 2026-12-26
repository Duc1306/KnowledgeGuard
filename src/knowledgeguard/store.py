"""Lưu phiên bản tài liệu, cảnh báo, lịch sử quyết định và lượt chạy trên SQLite."""

import json
import sqlite3
import threading
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from knowledgeguard import background_schema, sync_questions, task_schema
from knowledgeguard.case_store import CASE_SCHEMA, CASE_TABLES, CaseTables
from knowledgeguard.ingest import Role
from knowledgeguard.models import (
    Alert,
    AlertStatus,
    Chunk,
    DocStatus,
    DocVersion,
    Gap,
    GapKind,
    Label,
    ParsedDoc,
    Reading,
    ReadingChange,
    Recipient,
    Verdict,
)
from knowledgeguard.observability import trace_id
from knowledgeguard.sync_questions import ExposedQuestion, RequiredQuestion, Waiver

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
CREATE TABLE IF NOT EXISTS run_traces (
    run_id INTEGER PRIMARY KEY REFERENCES runs (id), trace_id TEXT NOT NULL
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
CREATE TABLE IF NOT EXISTS chat_sync_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target TEXT NOT NULL, doc_id TEXT NOT NULL, as_of TEXT NOT NULL, questions TEXT NOT NULL,
    opened_at TEXT NOT NULL, closed_at TEXT, closed_by TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_sync_task ON chat_sync_tasks (target, doc_id)
    WHERE closed_at IS NULL;
CREATE TABLE IF NOT EXISTS llm_replies (key TEXT PRIMARY KEY, reply TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS originals (
    doc_id TEXT NOT NULL, version TEXT NOT NULL, content BLOB NOT NULL,
    PRIMARY KEY (doc_id, version),
    FOREIGN KEY (doc_id, version) REFERENCES documents (doc_id, version)
);
CREATE TABLE IF NOT EXISTS outbound_choices (doc_id TEXT PRIMARY KEY, local_only INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS access_changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id TEXT NOT NULL, version TEXT NOT NULL, visible_to TEXT NOT NULL, local_only INTEGER NOT NULL,
    changed_by TEXT NOT NULL, changed_at TEXT NOT NULL,
    FOREIGN KEY (doc_id, version) REFERENCES documents (doc_id, version)
);
CREATE TABLE IF NOT EXISTS readings (
    doc_id TEXT NOT NULL, version TEXT NOT NULL,
    parser TEXT NOT NULL, pages INTEGER, blocks INTEGER, gaps TEXT NOT NULL,
    PRIMARY KEY (doc_id, version),
    FOREIGN KEY (doc_id, version) REFERENCES documents (doc_id, version)
);
CREATE TABLE IF NOT EXISTS reading_confirmations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id TEXT NOT NULL, version TEXT NOT NULL, gaps TEXT,
    confirmed INTEGER NOT NULL, changed_by TEXT NOT NULL, note TEXT NOT NULL, changed_at TEXT NOT NULL,
    FOREIGN KEY (doc_id, version) REFERENCES documents (doc_id, version)
);
CREATE TABLE IF NOT EXISTS reading_closures (
    alert_id TEXT NOT NULL REFERENCES alerts (alert_id),
    doc_id TEXT NOT NULL, version TEXT NOT NULL, status_before TEXT NOT NULL,
    PRIMARY KEY (alert_id, doc_id, version),
    FOREIGN KEY (doc_id, version) REFERENCES documents (doc_id, version)
);
CREATE TABLE IF NOT EXISTS department_default (
    id INTEGER PRIMARY KEY CHECK (id = 1), name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS document_departments (doc_id TEXT PRIMARY KEY, department TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS department_shares (
    doc_id TEXT NOT NULL, department TEXT NOT NULL, PRIMARY KEY (doc_id, department)
);
CREATE TABLE IF NOT EXISTS department_changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id TEXT NOT NULL, department TEXT NOT NULL, shared_with TEXT NOT NULL,
    changed_by TEXT NOT NULL, changed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_id TEXT NOT NULL REFERENCES alerts (alert_id),
    doc_id TEXT NOT NULL, version TEXT NOT NULL, channel TEXT NOT NULL, file_name TEXT NOT NULL,
    sha256 TEXT NOT NULL, fingerprint TEXT NOT NULL, acknowledged INTEGER NOT NULL,
    is_written INTEGER NOT NULL DEFAULT 0, published_by TEXT NOT NULL, published_at TEXT NOT NULL,
    undone_by TEXT, undone_at TEXT
);
CREATE TABLE IF NOT EXISTS demo_marker (id INTEGER PRIMARY KEY CHECK (id = 1));
"""

_DEMO_TABLES = (
    *background_schema.DEMO_TABLES,
    *task_schema.DEMO_TABLES,
    *CASE_TABLES,
    "reading_closures",
    "chat_runs",
    "chat_sync_questions",
    "chat_sync_tasks",
    "llm_replies",
    "decisions",
    "drafts",
    "alerts",
    "run_traces",
    "runs",
    "authorities",
    "authority_changes",
    "originals",
    "outbound_choices",
    "access_changes",
    "readings",
    "reading_confirmations",
    "document_departments",
    "department_shares",
    "department_changes",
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
    # Chỉ có khi đánh dấu ngoại lệ. Ngoại lệ ghi trước khi có các trường này không có hạn.
    scope: str = ""
    basis: str = ""
    expires_on: date | None = None  # ngày cuối cùng ngoại lệ còn giá trị


@dataclass(frozen=True)
class AuthorityChange:
    """Một lần xác nhận hoặc bỏ xác nhận nguồn chuẩn."""

    confirmed: bool
    changed_by: str
    changed_at: datetime  # UTC


@dataclass(frozen=True)
class AccessChange:
    """Một lần đổi người được xem hoặc đổi việc được gửi ra ngoài."""

    visible_to: tuple[str, ...]
    local_only: bool
    changed_by: str
    changed_at: datetime  # UTC


@dataclass(frozen=True)
class DepartmentChange:
    """Một lần chuyển tài liệu sang phòng ban khác, hoặc đổi các phòng ban được chia sẻ."""

    department: str
    shared_with: tuple[str, ...]
    changed_by: str
    changed_at: datetime  # UTC


@dataclass(frozen=True)
class Draft:
    """Một bản nháp đã đưa ra ngoài kho. Không phải là phiên bản của tài liệu."""

    id: int
    alert_id: str
    doc_id: str
    version: str  # bản trong kho mà bản nháp dựa vào
    channel: str
    file_name: str
    sha256: str
    fingerprint: str  # mã của lần xem trước đã được xác nhận
    acknowledged: bool  # người đưa ra đã xác nhận nội dung bị giới hạn người xem
    is_written: bool  # False khi máy dừng trước lúc biết chắc file đã ghi xong
    published_by: str
    published_at: datetime  # UTC
    undone_by: str | None
    undone_at: datetime | None


@dataclass(frozen=True)
class Run:
    kind: str
    judge: str
    duration_ms: int
    cost_usd: float | None  # None khi không biết chi phí
    status: str
    error: str | None
    recorded_at: datetime  # UTC


@dataclass(frozen=True)
class SyncTask:
    """Chatbot đích còn dùng bản cũ của `doc_id`. Việc này tách khỏi cảnh báo tài liệu."""

    id: int
    target: str
    doc_id: str
    as_of: date  # ngày hỏi muộn nhất mà bản cũ còn bị dẫn
    questions: tuple[str, ...]  # mã các câu hỏi đã lộ bản cũ
    opened_at: datetime  # UTC
    closed_at: datetime | None
    closed_by: str | None
    # Trống với việc đã đóng từ trước khi kho lưu nội dung từng câu.
    required: tuple[RequiredQuestion, ...] = ()


class Store(CaseTables):
    """Kho SQLite dùng chung được giữa nhiều luồng."""

    def __init__(self, path: str | Path) -> None:
        self._lock = threading.RLock()
        # Chạy ngay trước khi chốt mỗi giao dịch, để việc kéo theo được ghi cùng lúc hoặc không ghi gì.
        self.before_commit: Callable[[], None] | None = None
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(_SCHEMA + background_schema.SCHEMA + CASE_SCHEMA + task_schema.SCHEMA)
        self._db.executescript(sync_questions.SCHEMA)
        # Kho tạo trước khi có cột này. Câu trả lời cũ được tính tuổi từ lúc nâng cấp.
        if "saved_at" not in {row["name"] for row in self._rows("PRAGMA table_info(llm_replies)")}:
            with self._transaction() as db:
                db.execute("ALTER TABLE llm_replies ADD COLUMN saved_at TEXT")
                db.execute("UPDATE llm_replies SET saved_at = ?", (_now(),))
        self._add_columns("runs", run_key="TEXT")
        self._add_columns("decisions", scope="TEXT", basis="TEXT", expires_on="TEXT")
        self._add_columns("jobs", config="TEXT")
        with self._transaction() as db:
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS runs_by_key ON runs (run_key)")
            sync_questions.upgrade(db)

    def _add_columns(self, table: str, **columns: str) -> None:
        """Thêm cột còn thiếu vào kho cũ."""
        with self._transaction() as db:
            known = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
            for name, kind in columns.items():
                if name not in known:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
        # None khi kho không chia phòng ban. Nhớ sẵn, vì mọi phép kiểm tra quyền đều hỏi tới.
        self.default_department = next(
            (r["name"] for r in self._rows("SELECT * FROM department_default")), None
        )

    def close(self) -> None:
        with self._lock:
            self._db.close()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        """Giao dịch ghi. Nằm trong một giao dịch khác thì chỉ giao dịch ngoài cùng mới chốt."""
        with self._lock:
            if self._db.in_transaction:
                yield self._db
                return
            with self._db:
                self._db.execute("BEGIN IMMEDIATE")
                yield self._db
                if self.before_commit:
                    self.before_commit()

    def transaction(self) -> AbstractContextManager[sqlite3.Connection]:
        """Gộp nhiều thao tác đọc và ghi thành một, để không ai chen vào giữa."""
        return self._transaction()

    def _rows(self, sql: str, *params: object) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, params).fetchall()

    # Dành cho module giữ bảng riêng trong cùng kho, như `jobs` và `outbound_control`.
    rows = _rows

    def add_document(self, parsed: ParsedDoc, may_replace_reading: bool = False) -> None:
        """Thêm một phiên bản mới kèm mức đọc của nó. Thêm lại nội dung y hệt thì không tạo bản ghi mới.

        File tải lại có thể cùng chữ nhưng khác hình. Mức đọc đã ghi chỉ đổi theo file mới khi
        `may_replace_reading`. Tài liệu cũ chưa có mức đọc thì được bổ sung.
        """
        v = parsed.version
        with self._transaction() as db:
            stored = self._stored(v.doc_id, v.version)
            if stored is not None:
                if stored != parsed:
                    raise StoreError(f"{v.doc_id} phiên bản {v.version} đã tồn tại với nội dung khác")
                self._save_reading(db, parsed, "REPLACE" if may_replace_reading else "IGNORE")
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
        Store._save_reading(db, parsed, "ABORT")

    @staticmethod
    def _save_reading(db: sqlite3.Connection, parsed: ParsedDoc, on_conflict: str) -> None:
        v, reading = parsed.version, parsed.reading
        if reading is None:
            return
        gaps = json.dumps([asdict(gap) for gap in reading.gaps], ensure_ascii=False)
        db.execute(
            f"INSERT OR {on_conflict} INTO readings (doc_id, version, parser, pages, blocks, gaps)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (v.doc_id, v.version, reading.parser, reading.pages, reading.blocks, gaps),
        )

    def reading(self, doc_id: str, version: str) -> Reading | None:
        """Mức đọc đã ghi. None với tài liệu có từ trước khi kho giữ thông tin này."""
        rows = self._rows("SELECT * FROM readings WHERE doc_id = ? AND version = ?", doc_id, version)
        if not rows:
            return None
        row = rows[0]
        gaps = tuple(Gap(**{**gap, "kind": GapKind(gap["kind"])}) for gap in json.loads(row["gaps"]))
        return Reading(row["parser"], gaps, row["pages"], row["blocks"])

    def add_gap(self, doc_id: str, version: str, gap: Gap) -> None:
        """Ghi thêm một phần thiếu phát hiện sau khi tài liệu đã được lưu."""
        with self._transaction() as db:
            reading = self.reading(doc_id, version)
            if reading is None or gap in reading.gaps:
                return
            gaps = json.dumps([asdict(item) for item in (*reading.gaps, gap)], ensure_ascii=False)
            db.execute(
                "UPDATE readings SET gaps = ? WHERE doc_id = ? AND version = ?", (gaps, doc_id, version)
            )

    def confirm_reading(self, doc_id: str, version: str, confirmed: bool, changed_by: str, note: str) -> None:
        """Ghi lần xác nhận đã tự đọc phần còn thiếu, hoặc lần rút lại, kèm danh sách phần thiếu lúc đó.

        Rút lại thì mở lại các cảnh báo đã đóng nhờ xác nhận này, với trạng thái trước khi đóng.
        """
        if not changed_by.strip():
            raise StoreError("Thiếu người xác nhận đã đọc phần thiếu")
        with self._transaction() as db:
            db.execute(
                "INSERT INTO reading_confirmations"
                " (doc_id, version, confirmed, changed_by, note, changed_at, gaps)"
                " VALUES (?1, ?2, ?3, ?4, ?5, ?6,"
                " (SELECT gaps FROM readings WHERE doc_id = ?1 AND version = ?2))",
                (doc_id, version, confirmed, changed_by, note, _now()),
            )
            if not confirmed:
                closed = db.execute(
                    "SELECT alert_id, status_before FROM reading_closures WHERE doc_id = ? AND version = ?",
                    (doc_id, version),
                ).fetchall()
                db.executemany(
                    "UPDATE alerts SET status = ? WHERE alert_id = ? AND status = 'resolved'",
                    [(row["status_before"], row["alert_id"]) for row in closed],
                )
                db.executemany(
                    "DELETE FROM reading_closures WHERE alert_id = ?", [(row["alert_id"],) for row in closed]
                )

    def reading_history(self, doc_id: str, version: str) -> list[ReadingChange]:
        """Mọi lần xác nhận và rút lại, cũ nhất trước."""
        rows = self._rows(
            "SELECT *, gaps IS (SELECT gaps FROM readings WHERE doc_id = ?1 AND version = ?2) AS is_current"
            " FROM reading_confirmations WHERE doc_id = ?1 AND version = ?2 ORDER BY id",
            doc_id,
            version,
        )
        return [
            ReadingChange(
                bool(row["confirmed"]),
                row["changed_by"],
                row["note"],
                datetime.fromisoformat(row["changed_at"]),
                bool(row["is_current"]),
            )
            for row in rows
        ]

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
        Bản bị thu hồi khỏi kho nguồn không áp dụng, và cũng không làm bản hay tài liệu cũ hơn áp dụng trở
        lại, vì chưa ai quyết định điều đó.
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
        withdrawn = self.withdrawn()
        return {
            doc_id: version
            for doc_id, version in applying.items()
            if doc_id not in replaced and (doc_id, version.version) not in withdrawn
        }

    def withdrawn(self) -> set[tuple[str, str]]:
        """Mã và phiên bản đã bị xóa hoặc thu hồi ở kho nguồn. Chúng chỉ còn trong lịch sử."""
        return {(row["doc_id"], row["version"]) for row in self._rows("SELECT * FROM withdrawals")}

    def is_withdrawn(self, doc: DocVersion) -> bool:
        return bool(
            self._rows("SELECT 1 FROM withdrawals WHERE doc_id = ? AND version = ?", doc.doc_id, doc.version)
        )

    def set_withdrawn(self, doc_id: str, version: str, withdrawn: bool, reason: str) -> None:
        """Chặn hoặc mở lại một phiên bản. Chỉ ghi lịch sử khi trạng thái thật sự đổi."""
        change = (
            "INSERT OR IGNORE INTO withdrawals VALUES (?, ?)"
            if withdrawn
            else "DELETE FROM withdrawals WHERE doc_id = ? AND version = ?"
        )
        with self._transaction() as db:
            if db.execute(change, (doc_id, version)).rowcount:
                db.execute(
                    "INSERT INTO withdrawal_changes (doc_id, version, withdrawn, reason, changed_at)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (doc_id, version, withdrawn, reason, _now()),
                )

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

    def set_access(
        self, doc_id: str, version: str, visible_to: frozenset[str], local_only: bool | None, changed_by: str
    ) -> None:
        """Đặt ai được xem phiên bản này và tài liệu có được gửi ra ngoài không.

        Vai không có trong `visible_to` mất quyền ở mọi phiên bản của tài liệu, vì thu hồi mà bản cũ vẫn mở
        thì nội dung vẫn lộ. Bản chưa phân loại nhận cùng danh sách. Không bản nào khác được mở rộng thêm.
        `local_only` là None khi người đổi không chọn gì về việc gửi ra ngoài.
        """
        if not changed_by.strip():
            raise StoreError("Thiếu người đổi quyền xem")
        if not visible_to:
            raise StoreError("Chưa chọn vai nào được xem")
        with self._transaction() as db:
            if self.get_version(doc_id, version) is None:
                raise StoreError(f"Không có tài liệu {doc_id} phiên bản {version}")
            was_local = self.is_local_only(doc_id)
            if local_only is not None:
                db.execute("INSERT OR REPLACE INTO outbound_choices VALUES (?, ?)", (doc_id, local_only))
            before = self.versions(doc_id)
            for doc in before:
                if doc.version == version or not doc.visible_to:
                    chosen = visible_to
                else:  # không còn vai chung thì chỉ HR xem, chứ không nhận danh sách mới
                    chosen = (doc.visible_to & visible_to) or frozenset({Role.HR.value})
                db.execute(
                    "UPDATE documents SET visible_to = ? WHERE doc_id = ? AND version = ?",
                    (json.dumps(sorted(chosen), ensure_ascii=False), doc_id, doc.version),
                )
            is_local = self.is_local_only(doc_id)
            for old, new in zip(before, self.versions(doc_id), strict=True):
                if old.visible_to == new.visible_to and was_local == is_local:
                    continue
                readers = json.dumps(sorted(new.visible_to), ensure_ascii=False)
                db.execute(
                    "INSERT INTO access_changes (doc_id, version, visible_to, local_only, changed_by,"
                    " changed_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (doc_id, new.version, readers, is_local, changed_by, _now()),
                )

    def access_changes(self, doc_id: str, version: str) -> list[AccessChange]:
        """Lịch sử đổi quyền xem, cũ nhất trước."""
        rows = self._rows(
            "SELECT * FROM access_changes WHERE doc_id = ? AND version = ? ORDER BY id", doc_id, version
        )
        return [
            AccessChange(
                tuple(json.loads(row["visible_to"])),
                bool(row["local_only"]),
                row["changed_by"],
                datetime.fromisoformat(row["changed_at"]),
            )
            for row in rows
        ]

    def is_local_only(self, doc_id: str) -> bool:
        """Tài liệu không được gửi ra dịch vụ bên ngoài.

        Khi chưa ai chọn thì theo người được xem: có một phiên bản không mở cho mọi vai là giữ lại.
        """
        if chosen := self._rows("SELECT local_only FROM outbound_choices WHERE doc_id = ?", doc_id):
            return bool(chosen[0]["local_only"])
        return any(doc.visible_to and doc.visible_to != set(Role) for doc in self.versions(doc_id))

    def copy_local_only(self, from_id: str, to_id: str) -> None:
        """Tài liệu thay thế một tài liệu không được gửi ra ngoài thì cũng không được gửi."""
        with self._transaction() as db:
            if self.is_local_only(from_id):
                db.execute("INSERT OR IGNORE INTO outbound_choices VALUES (?, 1)", (to_id,))

    def unclassified(self) -> list[DocVersion]:
        """Mọi phiên bản không ghi ai được xem, gồm cả bản cũ."""
        rows = self._rows("SELECT * FROM documents WHERE visible_to = '[]' ORDER BY doc_id, seq")
        return [_version(row) for row in rows]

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

    def save_original(self, doc_id: str, version: str, content: bytes) -> None:
        """Giữ file Word gốc để dựng bản sửa. File mới có cùng chữ nhưng có thể khác hình hoặc định dạng."""
        with self._transaction() as db:
            db.execute("INSERT OR REPLACE INTO originals VALUES (?, ?, ?)", (doc_id, version, content))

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

    def unobserved_alerts(self) -> list[Alert]:
        """Cảnh báo chưa thuộc vụ việc nào, vì có từ trước khi kho có vụ việc."""
        rows = self._rows(
            "SELECT * FROM alerts a WHERE NOT EXISTS"
            " (SELECT 1 FROM observations o WHERE o.alert_id = a.alert_id) ORDER BY rowid"
        )
        return [_alert(row) for row in rows]

    def set_due(self, alert_id: str, due_on: date, reopen: bool = False) -> None:
        """Đổi hạn xử lý. `reopen` đưa ngoại lệ không còn giá trị về chờ duyệt, lịch sử giữ nguyên."""
        with self._transaction() as db:
            db.execute(
                "UPDATE alerts SET payload = json_set(payload, '$.due_on', ?),"
                " status = CASE WHEN ? AND status = 'exception' THEN 'pending' ELSE status END"
                " WHERE alert_id = ?",
                (due_on.isoformat(), reopen, alert_id),
            )

    def resolve_alert(self, seen: Alert, decision_count: int, relied_on: Iterable[DocVersion] = ()) -> bool:
        """Đóng cảnh báo nếu nó vẫn đúng như lúc bắt đầu đối chiếu.

        Trả về False khi có người ghi quyết định trong lúc đó, quyết định ấy được giữ nguyên. `relied_on` là
        các bản đọc thiếu mà việc đóng dựa vào xác nhận của người đọc, để rút xác nhận thì mở lại được.
        """
        with self._transaction() as db:
            updated = db.execute(
                "UPDATE alerts SET status = ? WHERE alert_id = ? AND status = ?"
                " AND (SELECT COUNT(*) FROM decisions d WHERE d.alert_id = alerts.alert_id) = ?",
                (AlertStatus.RESOLVED.value, seen.alert_id, seen.status.value, decision_count),
            )
            if updated.rowcount == 1:
                db.execute("DELETE FROM reading_closures WHERE alert_id = ?", (seen.alert_id,))
                db.executemany(
                    "INSERT INTO reading_closures VALUES (?, ?, ?, ?)",
                    [(seen.alert_id, doc.doc_id, doc.version, seen.status.value) for doc in relied_on],
                )
            return updated.rowcount == 1

    def carry_exception(self, from_id: str, to_id: str) -> None:
        """Chép ngoại lệ và lịch sử của nó sang cảnh báo chưa ai quyết định.

        Hai mã trùng nhau khi chính cảnh báo đó được mở lại, rồi được đối chiếu vào ngày ngoại lệ còn hạn.
        """
        with self._transaction() as db:
            updated = db.execute(
                "UPDATE alerts SET status = ? WHERE alert_id = ? AND status = ?",
                (AlertStatus.EXCEPTION.value, to_id, AlertStatus.PENDING.value),
            )
            if updated.rowcount and from_id != to_id:
                db.execute(
                    "INSERT INTO decisions (alert_id, decision, decided_by, note, decided_at, scope, basis,"
                    " expires_on) SELECT ?, decision, decided_by, note, decided_at, scope, basis, expires_on"
                    " FROM decisions WHERE alert_id = ? ORDER BY id",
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

    def record_decision(
        self,
        alert_id: str,
        decision: AlertStatus,
        decided_by: str,
        note: str = "",
        scope: str = "",
        basis: str = "",
        expires_on: date | None = None,
    ) -> None:
        """Ghi quyết định vào lịch sử và chuyển trạng thái cảnh báo trong cùng một giao dịch."""
        if not decided_by.strip():
            raise StoreError("Thiếu người quyết định")
        with self._transaction() as db:
            self._check_transition(alert_id, decision)
            db.execute("UPDATE alerts SET status = ? WHERE alert_id = ?", (decision.value, alert_id))
            db.execute(
                "INSERT INTO decisions (alert_id, decision, decided_by, note, decided_at, scope, basis,"
                " expires_on) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    *(alert_id, decision.value, decided_by, note, _now(), scope, basis),
                    expires_on.isoformat() if expires_on else None,
                ),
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
                scope=row["scope"] or "",
                basis=row["basis"] or "",
                expires_on=date.fromisoformat(row["expires_on"]) if row["expires_on"] else None,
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
        run_key: str | None = None,  # nối lượt chạy với các lần quan sát nó đã ghi
    ) -> None:
        with self._transaction() as db:
            run = db.execute(
                "INSERT INTO runs (kind, judge, duration_ms, cost_usd, status, error, recorded_at, run_key)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (kind, judge, duration_ms, cost_usd, status, error, _now(), run_key),
            )
            if trace := trace_id():
                db.execute("INSERT INTO run_traces VALUES (?, ?)", (run.lastrowid, trace))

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

    def replace_chat_run(self, run_id: str, payload: str) -> None:
        with self._transaction() as db:
            db.execute(
                "UPDATE chat_runs SET payload = ? WHERE json_extract(payload, '$.run_id') = ?",
                (payload, run_id),
            )

    def open_sync_task(
        self, target: str, doc_id: str, as_of: date, exposed: Iterable[ExposedQuestion]
    ) -> None:
        """Mở việc đồng bộ, hoặc thêm câu hỏi vào việc đang mở của cùng chatbot và tài liệu."""
        exposed = list(exposed)
        questions = {question.id for question in exposed}
        with self._transaction() as db:
            rows = self._rows(
                "SELECT * FROM chat_sync_tasks WHERE target = ? AND doc_id = ? AND closed_at IS NULL",
                target,
                doc_id,
            )
            if not rows:
                opened = db.execute(
                    "INSERT INTO chat_sync_tasks (target, doc_id, as_of, questions, opened_at)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (target, doc_id, as_of.isoformat(), json.dumps(sorted(questions)), _now()),
                )
                sync_questions.add(db, opened.lastrowid, exposed)
                return
            known = _sync_task(rows[0], ())
            sync_questions.add(db, known.id, exposed)
            db.execute(
                "UPDATE chat_sync_tasks SET as_of = ?, questions = ? WHERE id = ?",
                (
                    max(known.as_of, as_of).isoformat(),
                    json.dumps(sorted({*known.questions, *questions})),
                    known.id,
                ),
            )

    def close_sync_task(self, task_id: int, closed_by: str) -> None:
        with self._transaction() as db:
            db.execute(
                "UPDATE chat_sync_tasks SET closed_at = ?, closed_by = ? WHERE id = ? AND closed_at IS NULL",
                (_now(), closed_by, task_id),
            )

    def waive_sync_question(self, key: int, waived_by: str, note: str) -> None:
        with self._transaction() as db:
            db.execute(
                "UPDATE chat_sync_questions SET waived_by = ?, waived_note = ?, waived_at = ?"
                " WHERE id = ? AND waived_at IS NULL",
                (waived_by, note, _now(), key),
            )

    def sync_tasks(self) -> list[SyncTask]:
        """Việc đang mở trước, rồi tới việc đã đóng, mới nhất trước."""
        rows = self._rows("SELECT * FROM chat_sync_tasks ORDER BY closed_at IS NOT NULL, id DESC")
        required = self._rows("SELECT * FROM chat_sync_questions ORDER BY question_id, id")
        return [_sync_task(row, required) for row in rows]

    def llm_reply(self, key: str) -> str | None:
        rows = self._rows("SELECT reply FROM llm_replies WHERE key = ?", key)
        return rows[0]["reply"] if rows else None

    def save_llm_reply(self, key: str, reply: str) -> None:
        with self._transaction() as db:
            db.execute(
                "INSERT OR REPLACE INTO llm_replies (key, reply, saved_at) VALUES (?, ?, ?)",
                (key, reply, _now()),
            )

    # Phòng ban. Tài liệu không có dòng riêng thuộc phòng ban mặc định, nên kho cũ không cần chuyển đổi.

    def set_default_department(self, name: str | None) -> None:
        """Bật việc chia phòng ban với phòng ban mặc định `name`, hoặc tắt khi là None."""
        with self._transaction() as db:
            db.execute("DELETE FROM department_default")
            if name is None:
                db.execute("DELETE FROM document_departments")
                db.execute("DELETE FROM department_shares")
            else:
                db.execute("INSERT INTO department_default VALUES (1, ?)", (name,))
            self.default_department = name

    def department_of(self, doc_id: str) -> str:
        """Phòng ban giữ tài liệu. Chuỗi rỗng khi kho không chia phòng ban."""
        if self.default_department is None:
            return ""
        rows = self._rows("SELECT department FROM document_departments WHERE doc_id = ?", doc_id)
        return rows[0]["department"] if rows else self.default_department

    def shared_with(self, doc_id: str) -> list[str]:
        rows = self._rows(
            "SELECT department FROM department_shares WHERE doc_id = ? ORDER BY department", doc_id
        )
        return [row["department"] for row in rows]

    def audience(self, doc_id: str) -> frozenset[str]:
        """Phòng ban giữ tài liệu và các phòng ban được chia sẻ."""
        if self.default_department is None:
            return frozenset({""})
        return frozenset({self.department_of(doc_id), *self.shared_with(doc_id)})

    def place_new_document(self, doc_id: str, department: str) -> None:
        """Đặt phòng ban cho tài liệu sắp thêm, gọi trước `add_document` để không ai kịp đọc nhầm."""
        with self._transaction() as db:
            if self.current_version(doc_id) is None:
                db.execute("INSERT OR REPLACE INTO document_departments VALUES (?, ?)", (doc_id, department))
                db.execute("DELETE FROM department_shares WHERE doc_id = ?", (doc_id,))

    def set_department(
        self, doc_id: str, department: str, shared_with: frozenset[str], changed_by: str
    ) -> None:
        """Đổi phòng ban giữ tài liệu và các phòng ban được chia sẻ. Áp dụng cho mọi phiên bản."""
        if not changed_by.strip():
            raise StoreError("Thiếu người đổi phòng ban của tài liệu")
        shared = sorted(shared_with - {department})
        with self._transaction() as db:
            if (department, shared) == (self.department_of(doc_id), self.shared_with(doc_id)):
                return
            db.execute("INSERT OR REPLACE INTO document_departments VALUES (?, ?)", (doc_id, department))
            db.execute("DELETE FROM department_shares WHERE doc_id = ?", (doc_id,))
            db.executemany("INSERT INTO department_shares VALUES (?, ?)", [(doc_id, name) for name in shared])
            db.execute(
                "INSERT INTO department_changes (doc_id, department, shared_with, changed_by, changed_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (doc_id, department, json.dumps(shared, ensure_ascii=False), changed_by, _now()),
            )

    def department_changes(self, doc_id: str) -> list[DepartmentChange]:
        """Lịch sử chuyển và chia sẻ, cũ nhất trước."""
        rows = self._rows("SELECT * FROM department_changes WHERE doc_id = ? ORDER BY id", doc_id)
        return [
            DepartmentChange(
                row["department"],
                tuple(json.loads(row["shared_with"])),
                row["changed_by"],
                datetime.fromisoformat(row["changed_at"]),
            )
            for row in rows
        ]

    def departments_in_use(self) -> set[str]:
        """Phòng ban đang giữ hoặc được chia sẻ ít nhất một tài liệu, không kể phòng ban mặc định."""
        rows = self._rows(
            "SELECT department FROM document_departments WHERE doc_id IN (SELECT doc_id FROM documents)"
            " UNION SELECT department FROM department_shares WHERE doc_id IN (SELECT doc_id FROM documents)"
        )
        return {row["department"] for row in rows} - {self.default_department}

    # Bản nháp đưa ra ngoài kho

    def start_draft(self, draft: Draft) -> int:
        """Ghi ý định trước khi ghi file, để máy dừng giữa chừng thì vẫn biết file nào là của hệ thống."""
        with self._transaction() as db:
            added = db.execute(
                "INSERT INTO drafts (alert_id, doc_id, version, channel, file_name, sha256, fingerprint,"
                " acknowledged, published_by, published_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    draft.alert_id,
                    draft.doc_id,
                    draft.version,
                    draft.channel,
                    draft.file_name,
                    draft.sha256,
                    draft.fingerprint,
                    draft.acknowledged,
                    draft.published_by,
                    draft.published_at.isoformat(),
                ),
            )
            return int(added.lastrowid or 0)

    def finish_draft(self, draft_id: int, is_written: bool) -> None:
        """Chốt là file đã ghi xong, hoặc bỏ dòng ý định khi file chưa từng được ghi."""
        change = "UPDATE drafts SET is_written = 1" if is_written else "DELETE FROM drafts"
        with self._transaction() as db:
            db.execute(f"{change} WHERE id = ? AND is_written = 0", (draft_id,))

    def undo_draft(self, draft_id: int, undone_by: str) -> None:
        with self._transaction() as db:
            db.execute(
                "UPDATE drafts SET undone_by = ?, undone_at = ? WHERE id = ? AND undone_at IS NULL",
                (undone_by, _now(), draft_id),
            )

    def drafts(self, alert_id: str) -> list[Draft]:
        """Bản nháp của một cảnh báo, cũ nhất trước, gồm cả bản đã hoàn tác."""
        rows = self._rows("SELECT * FROM drafts WHERE alert_id = ? ORDER BY id", alert_id)
        return [
            Draft(
                **{
                    **dict(row),
                    "acknowledged": bool(row["acknowledged"]),
                    "is_written": bool(row["is_written"]),
                    "published_at": datetime.fromisoformat(row["published_at"]),
                    "undone_at": datetime.fromisoformat(row["undone_at"]) if row["undone_at"] else None,
                }
            )
            for row in rows
        ]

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


def _sync_task(row: sqlite3.Row, required: Iterable[sqlite3.Row]) -> SyncTask:
    return SyncTask(
        id=row["id"],
        target=row["target"],
        doc_id=row["doc_id"],
        as_of=date.fromisoformat(row["as_of"]),
        questions=tuple(json.loads(row["questions"])),
        opened_at=datetime.fromisoformat(row["opened_at"]),
        closed_at=datetime.fromisoformat(row["closed_at"]) if row["closed_at"] else None,
        closed_by=row["closed_by"],
        required=tuple(_required_question(item) for item in required if item["task_id"] == row["id"]),
    )


def _required_question(row: sqlite3.Row) -> RequiredQuestion:
    waived_at = row["waived_at"]
    waiver = (
        Waiver(row["waived_by"], row["waived_note"], datetime.fromisoformat(waived_at)) if waived_at else None
    )
    return RequiredQuestion(row["id"], row["question_id"], row["fingerprint"], row["source"], waiver)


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
        # Cảnh báo lưu trước khi có trường này không cho biết đã đọc thêm tài liệu nào.
        read_docs=tuple((doc_id, version) for doc_id, version in data.get("read_docs", ())),
        recipients=tuple(Recipient(r["unit"], tuple(r["doc_ids"])) for r in data.get("recipients", ())),
    )
