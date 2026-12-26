"""Sao lưu, khôi phục, đối chiếu hai kho và dọn dữ liệu cũ.

Chạy: python -m knowledgeguard.maintenance backup | restore | compare | clean. Xem docs/VAN-HANH.md.
"""

import argparse
import hashlib
import json
import re
import sqlite3
import sys
import time
from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from knowledgeguard.settings import Settings, SettingsError
from knowledgeguard.store import Store

BACKUP_FOLDER = "sao-luu"
_STAMP = "%Y%m%d-%H%M%S"
_SHOWN_ROWS = 20
# Phiên đăng nhập bị bỏ khi khôi phục, nên không thuộc phần phải giống nhau.
_NOT_COMPARED = frozenset({"sessions"})
_TABLE_NAMES = {
    "documents": "Phiên bản tài liệu, gồm người được xem",
    "chunks": "Đoạn đã đọc từ tài liệu",
    "originals": "File Word gốc",
    "alerts": "Cảnh báo",
    "decisions": "Quyết định",
    "cases": "Vụ việc",
    "observations": "Các lần quan sát của vụ việc",
    "case_links": "Liên kết giữa các vụ việc",
    "authorities": "Nguồn chuẩn đang được xác nhận",
    "authority_changes": "Lịch sử xác nhận nguồn chuẩn",
    "accounts": "Tài khoản và quyền",
    "department_default": "Phòng ban mặc định",
    "document_departments": "Phòng ban giữ tài liệu",
    "department_shares": "Tài liệu chia sẻ giữa các phòng ban",
    "department_changes": "Lịch sử chuyển và chia sẻ tài liệu",
    "drafts": "Bản nháp đã đưa ra thư mục",
    "chat_runs": "Lịch sử chatbot",
    "chat_sync_tasks": "Việc đồng bộ chatbot",
    "chat_sync_questions": "Câu hỏi chatbot cần xác nhận lại",
    "llm_replies": "Câu trả lời LLM đã lưu",
    "runs": "Lượt chạy",
    "jobs": "Tác vụ nền",
    "job_steps": "Cặp đã xét của tác vụ chưa xong",
    "llm_spend": "Sổ chi phí LLM",
    "outbound_stops": "Lịch sử công tắc gửi ra ngoài",
    "withdrawals": "Phiên bản bị thu hồi khỏi kho nguồn",
    "withdrawal_changes": "Lịch sử thu hồi",
    "source_status": "Tình trạng thư mục nguồn",
    "source_files": "Tệp trong thư mục nguồn",
    "source_events": "Thay đổi trong thư mục nguồn",
    "source_versions": "Phiên bản mà mỗi tệp nguồn đã đưa vào",
    "alert_changes": "Các lần đổi trạng thái cảnh báo",
    "task_events": "Lịch sử giao việc",
    "outbox": "Thông báo",
    "work_calendar": "Ngày nghỉ và ngày làm bù",
    "work_calendar_changes": "Lịch sử khai báo ngày nghỉ",
}
# Bảng có khóa chính là số thứ tự thì gọi tên dòng theo cột người đọc nhận ra được.
_KEYS = {"documents": ["doc_id", "version"]}
# Chỉ các cột này được in giá trị. Cột khác có thể chứa nội dung tài liệu hoặc mật khẩu đã băm.
_SHOWN_COLUMNS = frozenset(
    {
        *("role", "unit", "active", "department", "is_admin", "status", "visible_to", "owner"),
        *("effective_from", "effective_to"),
    }
)

Rows = dict[tuple[object, ...], dict[str, object]]


class MaintenanceError(Exception):
    """Lý do chưa làm được, kèm cách xử lý."""


@dataclass(frozen=True)
class Snapshot:
    """Nội dung một kho, đủ để so với kho khác. Giá trị dài được thay bằng mã băm."""

    faults: list[str]  # lỗi do SQLite tự kiểm tra thấy
    tables: dict[str, Rows]
    columns: dict[str, frozenset[str]]

    def digest(self) -> str:
        """Mã băm của mọi bảng, trừ phiên đăng nhập. Hai kho cùng nội dung có cùng mã."""
        content = hashlib.sha256()
        for name in sorted(self.tables):
            for key, row in sorted(self.tables[name].items(), key=repr):
                content.update(repr((name, key, sorted(row.items()))).encode())
        return content.hexdigest()


@contextmanager
def _read_only(path: Path) -> Iterator[sqlite3.Connection]:
    if not path.is_file():
        raise MaintenanceError(f"Không có file {path}. Kiểm tra lại đường dẫn.")
    try:
        with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
            yield db
    except sqlite3.DatabaseError as error:
        raise MaintenanceError(
            f"Không đọc được {path}: {error}. Nếu đĩa còn chỗ trống thì file này đã hỏng, dùng một bản khác."
        ) from error


def snapshot(path: Path) -> Snapshot:
    with _read_only(path) as db:
        db.execute("BEGIN")  # mọi bảng được đọc tại cùng một thời điểm, kể cả khi máy chủ đang ghi
        faults = [str(row[0]) for row in db.execute("PRAGMA integrity_check") if row[0] != "ok"]
        faults += [
            f"{table}: dòng {row} trỏ tới {parent} không còn tồn tại"
            for table, row, parent, _ in db.execute("PRAGMA foreign_key_check")
        ]
        names = [
            name
            for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")
            if not name.startswith("sqlite_") and name not in _NOT_COMPARED
        ]
        tables, columns = {}, {}
        for name in names:
            info = list(db.execute(f'PRAGMA table_info("{name}")'))
            fields = [column[1] for column in info]
            key = _KEYS.get(name) or [column[1] for column in info if column[5]]
            if not key:
                fields, key = ["rowid", *fields], ["rowid"]
            columns[name] = frozenset(fields)
            tables[name] = {}
            listed = ", ".join(f'"{field}"' for field in fields)
            for values in db.execute(f'SELECT {listed} FROM "{name}"'):
                row = dict(zip(fields, map(_short, values), strict=True))
                tables[name][tuple(row[field] for field in key)] = row
        return Snapshot(faults, tables, columns)


def _short(value: object) -> object:
    if isinstance(value, bytes) or (isinstance(value, str) and len(value) > 200):
        content = value if isinstance(value, bytes) else value.encode()
        return f"sha256:{hashlib.sha256(content).hexdigest()}"
    return value


def differences(left: Snapshot, right: Snapshot) -> dict[str, list[str]]:
    """Các dòng khác nhau của từng bảng. Trống khi hai kho cùng nội dung."""
    found: dict[str, list[str]] = {}
    for name in sorted(left.tables.keys() | right.tables.keys()):
        if name not in left.tables or name not in right.tables:
            only, rows = ("A", left) if name in left.tables else ("B", right)
            found[name] = [f"chỉ kho {only} có bảng này, gồm {len(rows.tables[name])} dòng"]
            continue
        lines = []
        if extra := left.columns[name] ^ right.columns[name]:
            lines.append(f"chỉ một kho có cột {', '.join(sorted(extra))}")
        shared = left.columns[name] & right.columns[name]
        mine, theirs = left.tables[name], right.tables[name]
        for key in sorted(mine.keys() | theirs.keys(), key=repr):
            label = " ".join(map(str, key))
            if key not in theirs:
                lines.append(f"{label}: chỉ có ở kho A")
            elif key not in mine:
                lines.append(f"{label}: chỉ có ở kho B")
            elif changed := [c for c in sorted(shared) if mine[key][c] != theirs[key][c]]:
                lines.append(
                    f"{label}: {', '.join(_change(c, mine[key][c], theirs[key][c]) for c in changed)}"
                )
        if lines:
            found[name] = lines
    return found


def _change(column: str, before: object, after: object) -> str:
    return f"{column} {before} khác {after}" if column in _SHOWN_COLUMNS else f"khác {column}"


def compare(a: Path, b: Path) -> bool:
    """In phần khác nhau của hai kho. Trả về True khi cả hai lành lặn và cùng nội dung."""
    left, right = snapshot(a), snapshot(b)
    print(f"Kho A: {a}\nKho B: {b}")
    for name, kho in (("A", left), ("B", right)):
        for fault in kho.faults:
            print(f"Kho {name} có lỗi: {fault}")
    print("Kiểm tra của SQLite (integrity_check, foreign_key_check): " + _verdict(left, right))
    found = differences(left, right)
    for name in sorted(left.tables.keys() | right.tables.keys(), key=lambda name: _order(name)):
        counts = [str(len(kho.tables[name])) if name in kho.tables else "không có" for kho in (left, right)]
        result = "khác nhau" if name in found else "giống nhau"
        print(f"- {_TABLE_NAMES.get(name, name)}: A {counts[0]}, B {counts[1]}, {result}")
        lines = found.get(name, [])
        for line in lines[:_SHOWN_ROWS]:
            print(f"    {line}")
        if len(lines) > _SHOWN_ROWS:
            print(f"    và {len(lines) - _SHOWN_ROWS} dòng khác")
    print(f"Mã băm nội dung A: {left.digest()}\nMã băm nội dung B: {right.digest()}")
    print("Hai kho cùng nội dung." if not found else "Hai kho KHÁC NHAU, xem các dòng ở trên.")
    return not (found or left.faults or right.faults)


def _verdict(left: Snapshot, right: Snapshot) -> str:
    return "có lỗi" if left.faults or right.faults else "cả hai đều đạt"


def _order(name: str) -> tuple[int, str]:
    known = list(_TABLE_NAMES)
    return (known.index(name) if name in known else len(known), name)


def copy_store(source: Path, target: Path) -> None:
    """Chép kho sang file chưa tồn tại bằng API của SQLite, an toàn cả khi máy chủ đang ghi."""
    for path in (target, *(target.with_name(target.name + end) for end in ("-wal", "-shm", "-journal"))):
        if path.exists():
            raise MaintenanceError(f"Đã có file {path}. Chọn một tên file mới, lệnh này không ghi đè.")
    if not target.parent.is_dir():
        raise MaintenanceError(f"Không có thư mục {target.parent}. Tạo thư mục rồi chạy lại.")
    # Tên chính chỉ xuất hiện khi đã chép xong, để không ai mở nhầm một bản chép dở.
    part = target.with_name(target.name + ".dang-chep")
    part.unlink(missing_ok=True)
    try:
        with _read_only(source) as db, closing(sqlite3.connect(part)) as copy:
            db.backup(copy)
            if "sessions" in {name for (name,) in copy.execute("SELECT name FROM sqlite_master")}:
                with copy:
                    # Phiên trong bản sao có thể đã bị thu hồi sau đó. Mọi người đăng nhập lại.
                    copy.execute("PRAGMA secure_delete = ON")
                    copy.execute("DELETE FROM sessions")
        part.rename(target)
    finally:
        part.unlink(missing_ok=True)


def backup(db: Path, folder: Path, now: datetime) -> Path:
    folder.mkdir(exist_ok=True)
    copy = folder / f"{db.stem}-{now.strftime(_STAMP)}.db"
    copy_store(db, copy)
    kept = snapshot(copy)
    if kept.faults:
        copy.unlink()
        raise MaintenanceError(f"Kho {db} có lỗi nên chưa sao lưu được: {'; '.join(kept.faults[:3])}")
    print(f"Đã sao lưu vào {copy}\nMã băm nội dung: {kept.digest()}")
    return copy


def restore(source: Path, target: Path) -> bool:
    started = time.perf_counter()
    copy_store(source, target)
    print(f"Đã khôi phục sang {target} trong {time.perf_counter() - started:.2f} giây. Đang đối chiếu.\n")
    same = compare(source, target)
    if same:
        print(
            "\nMọi người phải đăng nhập lại. Quyền và tài khoản trở về lúc sao lưu: so với kho cũ bằng lệnh"
            " compare rồi khóa lại những tài khoản đã khóa sau lúc đó."
        )
    return same


@dataclass(frozen=True)
class Expired:
    """Dữ liệu quá hạn giữ. `rows` là khóa chính trong bảng, `files` là các bản sao lưu."""

    replies: list[str]
    chats: list[int]
    backups: list[Path]


def expired(settings: Settings, folder: Path, now: datetime) -> Expired:
    def limit(days: float | None) -> datetime | None:
        return None if days is None else now - timedelta(days=days)

    replies, chats, backups = [], [], []
    db_path = Path(settings.db)
    if not db_path.is_file():
        raise MaintenanceError(f"Không có file kho {db_path}. Đặt KG_DB tới kho đang dùng.")
    Store(db_path).close()  # kho cũ được thêm cột ghi thời điểm lưu, như khi mở ứng dụng
    with _read_only(db_path) as db:
        if before := limit(settings.keep_llm_replies_days):
            replies = [
                key
                for key, saved_at in db.execute("SELECT key, saved_at FROM llm_replies")
                if datetime.fromisoformat(saved_at) < before
            ]
        if before := limit(settings.keep_chat_days):
            chats = [
                row
                for row, payload in db.execute("SELECT id, payload FROM chat_runs")
                if datetime.fromisoformat(json.loads(payload)["created_at"]) < before
            ]
    if before := limit(settings.keep_backup_days):
        name = re.compile(re.escape(db_path.stem) + r"-(\d{8}-\d{6})\.db")
        dated = sorted(
            (datetime.strptime(match[1], _STAMP).astimezone(UTC), path)
            for path in folder.glob("*.db")
            if (match := name.fullmatch(path.name))
        )
        backups = [path for at, path in dated[:-1] if at < before]  # luôn giữ bản mới nhất
    return Expired(replies, chats, backups)


def clean(settings: Settings, folder: Path, now: datetime, delete: bool) -> Expired:
    """Xem trước hoặc xóa dữ liệu quá hạn. Không đụng tới tài liệu, cảnh báo, quyết định và tài khoản."""
    old = expired(settings, folder, now)
    verb = "Đã xóa" if delete else "Sẽ xóa"
    if delete:
        with closing(sqlite3.connect(settings.db)) as db, db:
            db.execute("PRAGMA secure_delete = ON")  # ghi đè nội dung cũ thay vì chỉ bỏ khỏi danh mục
            db.executemany("DELETE FROM llm_replies WHERE key = ?", [(key,) for key in old.replies])
            db.executemany("DELETE FROM chat_runs WHERE id = ?", [(row,) for row in old.chats])
        for path in old.backups:
            path.unlink()
    for what, name, days, items in (
        ("câu trả lời LLM đã lưu", "KG_KEEP_LLM_REPLIES_DAYS", settings.keep_llm_replies_days, old.replies),
        ("lượt hỏi chatbot", "KG_KEEP_CHAT_DAYS", settings.keep_chat_days, old.chats),
        ("bản sao lưu", "KG_KEEP_BACKUP_DAYS", settings.keep_backup_days, old.backups),
    ):
        if days is None:
            print(f"Giữ mọi {what}, vì chưa đặt {name}.")
        else:
            print(f"{verb} {len(items)} {what} cũ hơn {days:g} ngày.")
    for path in old.backups:
        print(f"    {path}")
    if not delete and (old.replies or old.chats or old.backups):
        print("Đây là bản xem trước, chưa xóa gì. Thêm --delete để xóa.")
    return old


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m knowledgeguard.maintenance", allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    saving = commands.add_parser("backup", help="sao lưu kho KG_DB", allow_abbrev=False)
    restoring = commands.add_parser("restore", help="khôi phục sang một file mới", allow_abbrev=False)
    restoring.add_argument("source", type=Path, help="bản sao lưu")
    restoring.add_argument("target", type=Path, help="file kho mới, chưa tồn tại")
    comparing = commands.add_parser("compare", help="đối chiếu nội dung hai kho", allow_abbrev=False)
    comparing.add_argument("a", type=Path)
    comparing.add_argument("b", type=Path)
    cleaning = commands.add_parser("clean", help="xem trước hoặc xóa dữ liệu quá hạn", allow_abbrev=False)
    choice = cleaning.add_mutually_exclusive_group()
    choice.add_argument("--dry-run", action="store_true", help="chỉ xem trước, đây là mặc định")
    choice.add_argument("--delete", action="store_true", help="xóa thật")
    for command in (saving, cleaning):
        command.add_argument(
            "--folder", type=Path, help=f"thư mục bản sao lưu, mặc định là {BACKUP_FOLDER} cạnh kho"
        )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "restore":
            return 0 if restore(args.source, args.target) else 1
        if args.command == "compare":
            return 0 if compare(args.a, args.b) else 1
        settings = Settings.from_env()
        db, now = Path(settings.db).resolve(), datetime.now(UTC)
        folder = args.folder or db.parent / BACKUP_FOLDER
        if args.command == "backup":
            backup(db, folder, now.astimezone())
        else:
            clean(settings, folder, now, args.delete)
    except (MaintenanceError, SettingsError, sqlite3.Error, OSError) as error:
        print(f"Chưa làm được: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
