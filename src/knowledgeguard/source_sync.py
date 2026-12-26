"""Nhận ra tệp mới, sửa, đổi tên và bị xóa trong một nguồn chỉ đọc, rồi đưa vào kho đúng một lần.

Mỗi thay đổi thành một sự kiện có khóa chống trùng, ghi cùng giao dịch với mốc đồng bộ của tệp. Xóa và khôi
phục có hiệu lực ngay trong giao dịch đó. Nội dung mới được đọc sau, và được thử lại khi tệp đang ghi dở.
"""

import hashlib
import json
import logging
import sqlite3
import tempfile
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path

from knowledgeguard.ingest import NEEDS_META, IngestError, parse_file
from knowledgeguard.models import DocVersion, ParsedDoc
from knowledgeguard.outbound_control import Clock, utc_now
from knowledgeguard.sources import (
    Content,
    Listing,
    Source,
    SourceBusy,
    SourceFile,
    SourceRefused,
    SourceUnavailable,
)
from knowledgeguard.store import Store, StoreError

_log = logging.getLogger(__name__)

SETTLE = timedelta(seconds=5)  # tệp vừa sửa trong khoảng này có thể còn đang được ghi
RECONCILE_EVERY = timedelta(hours=6)
MAX_READS = 5
READ_AGAIN = timedelta(seconds=15)  # gấp đôi sau mỗi lần
BATCH = 20  # số tệp đọc trước khi xem lại danh sách, để tệp bị xóa không phải chờ lâu


class FileState(StrEnum):
    WAITING = "waiting"  # đã thấy thay đổi, chưa đọc xong
    IMPORTED = "imported"
    NEEDS_INFO = "needs_info"  # chờ người điền thông tin tài liệu
    NEEDS_APPROVAL = "needs_approval"  # tệp khai báo thay thế tài liệu khác
    NEEDS_FIX = "needs_fix"  # phải sửa chính tệp đó
    REMOVED = "removed"


class EventKind(StrEnum):
    CONTENT = "content"
    RENAMED = "renamed"
    REMOVED = "removed"
    RESTORED = "restored"


@dataclass(frozen=True)
class TrackedFile:
    """Điều đã biết về một tệp. `file_key` là mã riêng của kho này, giữ nguyên khi tệp đổi tên."""

    file_key: str
    external_id: str
    path: str
    revision: str
    modified_at: datetime
    checksum: str | None  # của nội dung đọc gần nhất
    imported_checksum: str | None  # của nội dung đã vào kho
    synced_at: datetime | None
    changes: int  # mốc đồng bộ: số thay đổi đã ghi thành sự kiện
    state: FileState
    problem: str | None
    doc_id: str | None
    version: str | None

    @property
    def needs_meta(self) -> bool:
        return Path(self.path).suffix.lower() in NEEDS_META


@dataclass(frozen=True)
class SourceStatus:
    synced_at: datetime | None  # lần cuối đọc được danh sách tệp
    checked_at: datetime | None  # lần cuối đối soát nội dung mọi tệp
    lost_since: datetime | None
    problem: str | None
    rejected: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class _Event:
    seq: int
    event_key: str
    file_key: str
    revision: str
    attempts: int


class NotImportable(Exception):
    """Tệp đọc được nhưng chưa nhập được. `state` cho biết ai cần làm gì."""

    def __init__(self, state: FileState, problem: str) -> None:
        super().__init__(problem)
        self.state = state
        self.problem = problem


class SourceSync:
    """Đồng bộ một nguồn vào kho. `poll` và `handle` chỉ được gọi từ một luồng."""

    def __init__(
        self,
        store: Store,
        source: Source,
        writing: threading.Lock,
        on_import: Callable[[DocVersion, str], object],
        clock: Clock = utc_now,
    ) -> None:
        """`on_import` nhận phiên bản vừa vào kho và khóa của sự kiện đã đưa nó vào."""
        self._store = store
        self._source = source
        self._writing = writing
        self._on_import = on_import
        self._clock = clock

    # Phát hiện thay đổi

    def poll(self, check_content: bool = False) -> bool:
        """So danh sách tệp với lần trước và ghi sự kiện. False khi không đọc được nguồn.

        `check_content` đọc lại nội dung mọi tệp, để bắt thay đổi mà giờ sửa và cỡ tệp không cho thấy.
        """
        status = self.status()
        now = self._clock()
        is_first = status.checked_at is None  # mọi tệp sẽ được đọc ở `handle`, không cần đọc thêm ở đây
        check_content = check_content or (not is_first and now - status.checked_at >= RECONCILE_EVERY)
        try:
            listing = self._source.list_files()
        except SourceUnavailable as error:
            with self._store.transaction() as db:
                db.execute(
                    "INSERT INTO source_status (source_id, lost_since, problem) VALUES (?, ?, ?)"
                    " ON CONFLICT (source_id) DO UPDATE SET problem = excluded.problem,"
                    " lost_since = COALESCE(lost_since, excluded.lost_since)",
                    (self._source.source_id, _iso(now), str(error)),
                )
            return False
        checksums = self._checksums(listing) if check_content else {}
        with self._store.transaction() as db:
            self._record_changes(listing, checksums)
            db.execute(
                "INSERT INTO source_status (source_id, synced_at, checked_at, rejected) VALUES (?, ?, ?, ?)"
                " ON CONFLICT (source_id) DO UPDATE SET synced_at = excluded.synced_at,"
                " checked_at = COALESCE(excluded.checked_at, checked_at), rejected = excluded.rejected,"
                " lost_since = NULL, problem = NULL",
                (
                    self._source.source_id,
                    _iso(now),
                    _iso(now) if check_content or is_first else None,
                    json.dumps(listing.rejected, ensure_ascii=False),
                ),
            )
        return True

    def _checksums(self, listing: Listing) -> dict[str, str]:
        found = {}
        for file in listing.files:
            try:
                found[file.path] = checksum_of(self._source.read(file.path, file.revision))
            except (SourceBusy, SourceRefused):
                continue
        return found

    def _record_changes(self, listing: Listing, checksums: dict[str, str]) -> None:
        known = {file.file_key: file for file in self.files()}
        present = self._match(listing, known)
        for file in listing.files:
            old = present.get(file.path)
            if self._is_settling(file, old):
                continue
            if old is None:
                self._add(file)
                continue
            was_missed = file.path in checksums and old.checksum != checksums[file.path]
            if old.state is FileState.REMOVED:
                old = self._advance(old, EventKind.RESTORED, file)  # còn bị chặn cho tới khi đọc xong
            if file.path != old.path:
                old = self._advance(old, EventKind.RENAMED, file)
            if file.revision != old.revision or was_missed:
                self._advance(old, EventKind.CONTENT, file)
            elif file.external_id != old.external_id:
                self._update(old, external_id=file.external_id)
        seen = {file.file_key for file in present.values()}
        for key, old in known.items():
            if key not in seen and old.state is not FileState.REMOVED:
                self._withdraw(self._advance(old, EventKind.REMOVED, None))

    def _is_settling(self, file: SourceFile, old: TrackedFile | None) -> bool:
        is_new = old is None or old.revision != file.revision
        return is_new and timedelta(0) <= self._clock() - file.modified_at < SETTLE

    def _match(self, listing: Listing, known: dict[str, TrackedFile]) -> dict[str, TrackedFile]:
        """Nối mỗi tệp trong danh sách, theo đường dẫn, với tệp đã biết.

        Thử lần lượt mã của nguồn, đường dẫn cũ, rồi nội dung. Word và các chương trình đồng bộ thường thay
        tệp bằng một tệp mới cùng tên. Chuyển thư mục giữa hai ổ đĩa thì vừa đổi mã vừa đổi đường dẫn.
        """
        free = dict(known)
        found: dict[str, TrackedFile] = {}

        def take(file: SourceFile, old: TrackedFile | None) -> None:
            if old is not None:
                found[file.path] = free.pop(old.file_key)

        ids = [file.external_id for file in listing.files]
        by_id = {old.external_id: old for old in _removed_first(known)}
        for file in listing.files:
            old = by_id.get(file.external_id)
            if old is None or old.file_key not in free or ids.count(file.external_id) > 1:
                continue
            is_sure = self._source.ids_are_unique or old.path == file.path or old.revision == file.revision
            take(file, old if is_sure else None)
        for file in listing.files:
            if file.path not in found:
                same_path = [old for old in _removed_first(free) if old.path == file.path]
                take(file, same_path[-1] if same_path else None)
        for file in listing.files:
            if file.path in found or not any(old.checksum for old in free.values()):
                continue
            try:
                content = checksum_of(self._source.read(file.path, file.revision))
            except (SourceBusy, SourceRefused):
                continue
            same_content = [old for old in free.values() if old.checksum == content]
            take(file, same_content[-1] if same_content else None)
        return found

    def _add(self, file: SourceFile) -> None:
        key = uuid.uuid4().hex
        with self._store.transaction() as db:
            db.execute(
                "INSERT INTO source_files (file_key, source_id, external_id, path, revision, modified_at,"
                " state) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    key,
                    self._source.source_id,
                    file.external_id,
                    file.path,
                    file.revision,
                    _iso(file.modified_at),
                    FileState.WAITING.value,
                ),
            )
            self._advance(self.file(key), EventKind.CONTENT, file)

    def _advance(self, old: TrackedFile, kind: EventKind, file: SourceFile | None) -> TrackedFile:
        """Ghi sự kiện rồi dời mốc của tệp. Hai việc nằm trong một giao dịch."""
        revision = file.revision if file else old.revision
        # Số thứ tự thay đổi nằm trong khóa, vì một tệp có thể bị xóa rồi trở lại với đúng phiên bản cũ.
        key = f"{self._source.source_id}|{old.file_key}|{revision}|{kind}|{old.changes + 1}"
        is_content = kind is EventKind.CONTENT
        now = _iso(self._clock())
        with self._store.transaction() as db:
            db.execute(
                "INSERT OR IGNORE INTO source_events (event_key, file_key, kind, revision, detail, status,"
                " seen_at, handled_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    key,
                    old.file_key,
                    kind.value,
                    revision,
                    f"{old.path} thành {file.path}" if file and kind is EventKind.RENAMED else None,
                    "pending" if is_content else "done",
                    now,
                    None if is_content else now,
                ),
            )
            changed: dict[str, object] = {"changes": old.changes + 1}
            if file:
                changed |= {"external_id": file.external_id, "path": file.path}
            if kind is EventKind.REMOVED:
                changed["state"] = FileState.REMOVED.value
            elif kind is EventKind.RESTORED:
                changed |= {"state": FileState.WAITING.value, "revision": ""}  # luôn đọc lại nội dung
            elif is_content and file:
                changed |= {
                    "revision": revision,
                    "modified_at": _iso(file.modified_at),
                    "state": FileState.WAITING.value,
                    "problem": None,
                }
            self._update(old, **changed)
        return self.file(old.file_key)

    def _withdraw(self, file: TrackedFile) -> None:
        """Chặn các phiên bản chỉ còn ở tệp này."""
        for doc_id, version in self._only_in(file):
            self._store.set_withdrawn(doc_id, version, True, f"Tệp {file.path} không còn trong kho nguồn")

    def _only_in(self, file: TrackedFile) -> list[tuple[str, str]]:
        """Mã và phiên bản mà tệp này từng chứa và không tệp nào khác đang có trong nguồn từng chứa."""
        rows = self._store.rows(
            "SELECT doc_id, version FROM source_versions v WHERE file_key = ?1 AND NOT EXISTS"
            " (SELECT 1 FROM source_versions o JOIN source_files f USING (file_key)"
            " WHERE o.doc_id = v.doc_id AND o.version = v.version AND f.state <> 'removed'"
            " AND f.file_key <> ?1)",
            file.file_key,
        )
        return [(row["doc_id"], row["version"]) for row in rows]

    def _reopen(self, file: TrackedFile, doc_id: str, version: str) -> None:
        """Mở bản tệp đang chứa cùng các bản cũ hơn tệp từng chứa, và chặn các bản mới hơn.

        Bản cũ hơn được mở vì bản đang chứa có thể chưa tới ngày hiệu lực. Bản mới hơn không còn trong tệp:
        có người đã đưa bản cũ về, dù lần xem thư mục có kịp thấy tệp bị xóa hay không.
        """
        carried = self._store.rows(
            "SELECT d.version, d.seq > held.seq AS is_newer FROM source_versions v"
            " JOIN documents d USING (doc_id, version)"
            " JOIN documents held ON held.doc_id = d.doc_id AND held.version = ?3"
            " WHERE v.file_key = ?1 AND v.doc_id = ?2",
            file.file_key,
            doc_id,
            version,
        )
        only_here = set(self._only_in(file))
        for row in carried:
            if not row["is_newer"]:
                reason = f"Tệp {file.path} trong kho nguồn chứa bản này hoặc bản sau nó"
                self._store.set_withdrawn(doc_id, row["version"], False, reason)
            elif (doc_id, row["version"]) in only_here:
                reason = f"Tệp {file.path} đã trở về phiên bản {version}"
                self._store.set_withdrawn(doc_id, row["version"], True, reason)

    # Đọc nội dung mới

    def handle(self) -> int:
        """Xử lý tối đa `BATCH` sự kiện nội dung đến lượt. Trả về số sự kiện đã xong."""
        now = _iso(self._clock())
        rows = self._store.rows(
            "SELECT * FROM source_events WHERE status = 'pending'"
            " AND (next_try_at IS NULL OR next_try_at <= ?) ORDER BY seq LIMIT ?",
            now,
            BATCH,
        )
        return sum(
            self._handle(
                _Event(row["seq"], row["event_key"], row["file_key"], row["revision"], row["attempts"])
            )
            for row in rows
        )

    def _handle(self, event: _Event) -> bool:
        file = self._find(event.file_key)
        latest = self._store.rows(
            "SELECT MAX(seq) AS seq FROM source_events WHERE file_key = ? AND kind = 'content'",
            event.file_key,
        )[0]["seq"]
        if file is None or file.state is FileState.REMOVED or latest != event.seq:
            return self._close(event, "superseded")
        checksum = None
        try:
            content = self.read(file)
            checksum = checksum_of(content)
            if checksum == file.imported_checksum:
                with self._store.transaction():
                    self._update(file, checksum=checksum, state=FileState.IMPORTED.value, problem=None)
                    if file.doc_id and file.version:
                        self._reopen(file, file.doc_id, file.version)
                    return self._close(event, "unchanged")
            parsed = self.parse(file, content, content.meta)
            if not self._writing.acquire(timeout=1.0):
                return False  # có lượt quét đồng bộ đang giữ kho, sự kiện ở lại hàng chờ
            try:
                with self._store.transaction():
                    doc, outcome = self.add(parsed, self.original(file, content))
                    self.link(file, doc, checksum)
                    self._close(event, outcome)
                    if outcome != "unchanged":
                        self._on_import(doc, event.event_key)
            finally:
                self._writing.release()
        except (SourceBusy, IngestError) as error:
            # Tệp ghi dở cũng cho lỗi sai định dạng, nên lỗi định dạng cũng được thử lại vài lần.
            problem = _problem(error)
            if event.attempts + 1 < MAX_READS:
                return self._read_later(event, file, problem)
            return self._refuse(event, file, NotImportable(FileState.NEEDS_FIX, problem), checksum)
        except SourceRefused as error:
            return self._refuse(event, file, NotImportable(FileState.NEEDS_FIX, str(error)), None)
        except NotImportable as error:
            return self._refuse(event, file, error, checksum)
        except Exception as error:  # noqa: BLE001 - một tệp lạ không được chặn các tệp đứng sau
            _log.exception("Chưa nhập được một tệp từ thư mục nguồn.")
            problem = f"Chưa nhập được tệp vì lỗi lạ ({type(error).__name__}). Xem nhật ký của máy chủ."
            if event.attempts + 1 < MAX_READS:
                return self._read_later(event, file, problem)
            return self._refuse(event, file, NotImportable(FileState.NEEDS_FIX, problem), checksum)
        return True

    @staticmethod
    def original(file: TrackedFile, content: Content) -> bytes | None:
        """File Word được giữ nguyên bản để dựng bản nháp có Track Changes."""
        return content.data if file.path.lower().endswith(".docx") else None

    def parse(self, file: TrackedFile, content: Content, meta: str | None) -> ParsedDoc:
        """Đọc từ bản chép trong thư mục tạm, để nội dung được băm và nội dung được đọc là một."""
        if file.needs_meta and meta is None:
            raise NotImportable(
                FileState.NEEDS_INFO,
                "File Word và PDF không tự ghi mã, phiên bản và ngày hiệu lực. Điền thông tin rồi nhập.",
            )
        with tempfile.TemporaryDirectory(prefix="kg-source-") as folder:
            path = Path(folder) / f"file{Path(file.path).suffix.lower()}"
            path.write_bytes(content.data)
            if meta is not None:
                path.with_suffix(".meta").write_text(meta, encoding="utf-8")
            return parse_file(path)

    def add(
        self, parsed: ParsedDoc, original: bytes | None, is_approved: bool = False
    ) -> tuple[DocVersion, str]:
        """Đưa vào kho theo người phụ trách và quyền xem đang lưu. Tệp không tự cho mình thêm quyền nào.

        `is_approved` là khi người phụ trách tài liệu bị thay thế đã đồng ý.
        """
        store, doc = self._store, parsed.version
        before = store.current_version(doc.doc_id)
        known = store.versions(doc.doc_id)
        newly_replaces = doc.supersedes and doc.supersedes not in {version.supersedes for version in known}
        if doc.supersedes and doc.doc_id in store.predecessors(doc.supersedes):
            raise NotImportable(
                FileState.NEEDS_FIX,
                f"{doc.supersedes} đã được khai báo là thay thế {doc.doc_id}. Sửa trường 'supersedes'"
                " của tệp.",
            )
        if newly_replaces and not is_approved:
            raise NotImportable(
                FileState.NEEDS_APPROVAL,
                f"Tệp khai báo thay thế {doc.supersedes}. HR cần đồng ý trước khi nhập.",
            )
        same = store.get_version(doc.doc_id, doc.version)
        if same is not None:
            if store.raw_text(doc.doc_id, doc.version) != parsed.raw_text:
                raise NotImportable(
                    FileState.NEEDS_FIX,
                    f"Nội dung đã đổi nhưng tệp vẫn ghi {doc.doc_id} phiên bản {doc.version}. Tăng số"
                    " phiên bản trong tệp.",
                )
            return same, "unchanged"
        if before is None:
            doc = replace(doc, visible_to=frozenset())  # chờ phân loại, dù tệp tự ghi ai được xem
            if store.default_department is not None:
                store.place_new_document(doc.doc_id, store.default_department)
        else:
            doc = replace(doc, owner=before.owner, visible_to=_narrowest(before, doc))
        try:
            store.add_document(replace(parsed, version=doc))
        except StoreError as error:
            raise NotImportable(FileState.NEEDS_FIX, f"{error}. Sửa tệp.") from error
        if newly_replaces and doc.supersedes:
            store.copy_local_only(doc.supersedes, doc.doc_id)
        if original is not None:
            store.save_original(doc.doc_id, doc.version, original)
        return doc, "new_version" if before else "new"

    def link(self, file: TrackedFile, doc: DocVersion, checksum: str) -> None:
        """Nối tệp với phiên bản nó đang chứa. Tệp chuyển sang mã tài liệu khác thì mã cũ bị chặn."""
        with self._store.transaction() as db:
            for row in self._store.rows(
                "SELECT DISTINCT doc_id FROM source_versions WHERE file_key = ? AND doc_id <> ?",
                file.file_key,
                doc.doc_id,
            ):
                self._drop_document(file, row["doc_id"])
            db.execute(
                "INSERT OR IGNORE INTO source_versions VALUES (?, ?, ?)",
                (file.file_key, doc.doc_id, doc.version),
            )
            self._reopen(file, doc.doc_id, doc.version)
            self._update(
                file,
                checksum=checksum,
                imported_checksum=checksum,
                state=FileState.IMPORTED.value,
                problem=None,
                doc_id=doc.doc_id,
                version=doc.version,
                synced_at=_iso(self._clock()),
            )

    def _drop_document(self, file: TrackedFile, doc_id: str) -> None:
        with self._store.transaction() as db:
            reason = f"Tệp {file.path} đã đổi sang mã tài liệu khác"
            for old_id, version in self._only_in(file):
                if old_id == doc_id:
                    self._store.set_withdrawn(doc_id, version, True, reason)
            db.execute(
                "DELETE FROM source_versions WHERE file_key = ? AND doc_id = ?", (file.file_key, doc_id)
            )

    def _refuse(self, event: _Event, file: TrackedFile, error: NotImportable, checksum: str | None) -> bool:
        with self._store.transaction():
            now = _iso(self._clock())
            self._update(
                file, state=error.state.value, problem=error.problem, checksum=checksum, synced_at=now
            )
            return self._close(event, error.state.value)

    def _read_later(self, event: _Event, file: TrackedFile, problem: str) -> bool:
        at = self._clock() + READ_AGAIN * 2**event.attempts
        with self._store.transaction() as db:
            db.execute(
                "UPDATE source_events SET attempts = attempts + 1, next_try_at = ? WHERE seq = ?",
                (_iso(at), event.seq),
            )
            self._update(file, problem=f"{problem} Đang chờ để đọc lại.")
        return False

    def _close(self, event: _Event, outcome: str) -> bool:
        with self._store.transaction() as db:
            db.execute(
                "UPDATE source_events SET status = 'done', outcome = ?, handled_at = ? WHERE seq = ?",
                (outcome, _iso(self._clock()), event.seq),
            )
        return True

    # Trạng thái

    def status(self) -> SourceStatus:
        rows = self._store.rows("SELECT * FROM source_status WHERE source_id = ?", self._source.source_id)
        if not rows:
            return SourceStatus(None, None, None, None, ())
        row = rows[0]
        return SourceStatus(
            _at(row["synced_at"]),
            _at(row["checked_at"]),
            _at(row["lost_since"]),
            row["problem"],
            tuple((path, reason) for path, reason in json.loads(row["rejected"])),
        )

    def files(self) -> list[TrackedFile]:
        rows = self._store.rows(
            "SELECT * FROM source_files WHERE source_id = ? ORDER BY path, rowid", self._source.source_id
        )
        return [_file(row) for row in rows]

    def _find(self, file_key: str) -> TrackedFile | None:
        rows = self._store.rows(
            "SELECT * FROM source_files WHERE file_key = ? AND source_id = ?",
            file_key,
            self._source.source_id,
        )
        return _file(rows[0]) if rows else None

    def file(self, file_key: str) -> TrackedFile:
        found = self._find(file_key)
        if found is None:
            raise StoreError(f"Không có tệp {file_key} trong danh sách đồng bộ")
        return found

    def read(self, file: TrackedFile) -> Content:
        return self._source.read(file.path, file.revision)

    def next_event_at(self) -> datetime | None:
        rows = self._store.rows(
            "SELECT MIN(COALESCE(next_try_at, seen_at)) AS at FROM source_events WHERE status = 'pending'"
        )
        return _at(rows[0]["at"])

    def _update(self, file: TrackedFile, **values: object) -> None:
        names = ", ".join(f"{name} = ?" for name in values)
        with self._store.transaction() as db:
            db.execute(
                f"UPDATE source_files SET {names} WHERE file_key = ?", (*values.values(), file.file_key)
            )


def checksum_of(content: Content) -> str:
    return hashlib.sha256(content.data + b"\0" + (content.meta or "").encode()).hexdigest()


def _narrowest(before: DocVersion, doc: DocVersion) -> frozenset[str]:
    """Quyền xem đang lưu, bỏ bớt vai mà tệp không liệt kê. Không còn vai chung thì chờ phân loại."""
    return before.visible_to & doc.visible_to if doc.visible_to else before.visible_to


def _problem(error: SourceBusy | IngestError) -> str:
    if isinstance(error, IngestError):
        return f"Không đọc được nội dung: {str(error).removeprefix(f'{error.path}: ')}."
    return str(error)


def _removed_first(files: dict[str, TrackedFile]) -> list[TrackedFile]:
    """Tệp đang có đứng sau, để nó được chọn khi trùng mã hoặc đường dẫn với một tệp đã xóa."""
    return sorted(files.values(), key=lambda file: file.state is not FileState.REMOVED)


def _iso(at: datetime) -> str:
    return at.astimezone(UTC).isoformat()


def _at(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _file(row: sqlite3.Row) -> TrackedFile:
    modified_at = datetime.fromisoformat(row["modified_at"])
    return TrackedFile(
        row["file_key"],
        row["external_id"],
        row["path"],
        row["revision"],
        modified_at,
        row["checksum"],
        row["imported_checksum"],
        _at(row["synced_at"]),
        row["changes"],
        FileState(row["state"]),
        row["problem"],
        row["doc_id"],
        row["version"],
    )
