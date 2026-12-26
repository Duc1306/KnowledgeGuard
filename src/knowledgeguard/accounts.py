"""Tài khoản, mật khẩu và phiên đăng nhập, lưu cùng file SQLite với kho tài liệu.

Tạo tài khoản đầu tiên: python -m knowledgeguard.accounts add <tên đăng nhập> --name "..." --role hr
"""

import argparse
import base64
import getpass
import hashlib
import hmac
import re
import secrets
import sqlite3
import sys
import threading
import time
import unicodedata
import warnings
from collections import OrderedDict
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from knowledgeguard.ingest import Role
from knowledgeguard.settings import Settings, SettingsError

MIN_PASSWORD = 10
MAX_PASSWORD = 200
SESSION_SECONDS = 12 * 60 * 60
_SEEN_SECONDS = 60  # không ghi vào kho ở mọi yêu cầu, chỉ khi đã qua ngần này giây
MAX_FAILURES = 5
FAILURE_SECONDS = 15 * 60
MAX_WAITING_LOGINS = 16  # ít hơn hẳn 40 luồng của máy chủ, để người đã đăng nhập luôn còn luồng dùng
_MAX_TRACKED_NAMES = 10_000
_MIN_DIFFERENT = 5
_EASY_RUNS = ("01234567890123456789", "abcdefghijklmnopqrstuvwxyz", "qwertyuiopasdfghjklzxcvbnm")
_USERNAME = re.compile(r"[a-z0-9][a-z0-9._@+-]{1,63}")
# Hẹp hơn chuẩn thư điện tử, để không có dấu phẩy, dấu nháy hay ký tự xuống dòng nào lọt vào tiêu đề thư.
_EMAIL = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}"
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    username TEXT PRIMARY KEY, display_name TEXT NOT NULL, role TEXT NOT NULL,
    password_hash TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
    must_change_password INTEGER NOT NULL DEFAULT 0,
    unit TEXT NOT NULL DEFAULT '',
    department TEXT NOT NULL DEFAULT '',
    is_admin INTEGER NOT NULL DEFAULT 0,
    email TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY, username TEXT NOT NULL REFERENCES accounts (username),
    expires_at INTEGER NOT NULL, last_seen INTEGER NOT NULL DEFAULT 0
);
"""

_ALIVE = "(expires_at > ? AND last_seen > ?)"

ErrorCode = Literal[
    "unauthenticated",
    "too_many_attempts",
    "wrong_password",
    "invalid_account",
    "account_exists",
    "last_hr",
    "last_admin",
    "not_found",
    "busy",
]


class AccountError(Exception):
    """Thao tác tài khoản bị từ chối. Câu chữ dùng được cho người dùng."""

    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Account:
    username: str  # luôn là chữ thường
    display_name: str
    role: Role
    active: bool
    must_change_password: bool  # mật khẩu do HR đặt chỉ dùng để vào lần đầu
    unit: str  # khớp với người phụ trách ghi trong tài liệu, trống khi vai này không cần
    department: str = ""  # trống khi kho không chia phòng ban
    is_admin: bool = False  # quản lý tài khoản. Khi không chia phòng ban thì mọi HR đều làm việc này
    email: str = ""  # nơi nhận thông báo, do HR nhập. Trống thì chỉ có thông báo trong ứng dụng


@dataclass(frozen=True)
class Session:
    """Một phiên còn hạn, theo giây Unix. Không giữ địa chỉ hay loại máy của người dùng."""

    started_at: int
    last_seen: int  # chính xác tới khoảng một phút
    expires_at: int


def _now() -> float:
    return time.time()


# Mỗi lần băm dùng 16 MB trong khoảng 0,2 giây. Giới hạn hai lần cùng lúc để nhiều yêu cầu đăng nhập dồn
# dập không chiếm hết bộ nhớ.
_SCRYPT = (2**14, 8, 5)
_hashing = threading.BoundedSemaphore(2)


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    # Bàn phím tiếng Việt có thể gửi cùng một chữ có dấu theo hai cách mã hóa khác nhau.
    text = unicodedata.normalize("NFKC", password).encode("utf-8", "surrogatepass")
    with _hashing:
        return hashlib.scrypt(text, salt=salt, n=n, r=r, p=p, maxmem=256 * n * r, dklen=32)


def _encode_hash(salt: bytes, digest: bytes) -> str:
    parts = [base64.b64encode(part).decode() for part in (salt, digest)]
    return "$".join(["scrypt", *map(str, _SCRYPT), *parts])


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return _encode_hash(salt, _scrypt(password, salt, *_SCRYPT))


def _matches(password: str, stored: str) -> bool:
    _, n, r, p, salt, digest = stored.split("$")
    actual = _scrypt(password, base64.b64decode(salt), int(n), int(r), int(p))
    return hmac.compare_digest(actual, base64.b64decode(digest))


# Tên không tồn tại vẫn được băm và so với giá trị ngẫu nhiên này, để thời gian trả lời không lộ tên nào
# có thật.
_NO_ACCOUNT = _encode_hash(secrets.token_bytes(16), secrets.token_bytes(32))


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _key(username: str) -> str:
    return username.strip().lower()


def _checked_username(username: str) -> str:
    name = _key(username)
    if not _USERNAME.fullmatch(name):
        raise AccountError(
            "invalid_account",
            "Tên đăng nhập cần 2 đến 64 ký tự, gồm chữ không dấu, số và các dấu . _ @ + -."
            " Ký tự đầu là chữ hoặc số.",
        )
    return name


def _checked_name(display_name: str) -> str:
    name = display_name.strip()
    if not 1 <= len(name) <= 100 or not name.isprintable():
        raise AccountError("invalid_account", "Tên hiển thị cần 1 đến 100 ký tự và nằm trên một dòng.")
    return name


def _checked_unit(unit: str) -> str:
    name = " ".join(unit.split())
    if len(name) > 200 or not name.isprintable():
        raise AccountError("invalid_account", "Đơn vị phụ trách cần tối đa 200 ký tự và nằm trên một dòng.")
    return name


def checked_email(email: str) -> str:
    address = email.strip()
    if address and (len(address) > 254 or not _EMAIL.fullmatch(address)):
        raise AccountError(
            "invalid_account", "Địa chỉ email không đúng dạng. Nhập một địa chỉ như lan@congty.vn."
        )
    return address


def _require_unit(account: Account) -> None:
    if account.role is Role.DOC_OWNER and not account.unit:
        raise AccountError(
            "invalid_account",
            "Chủ tài liệu cần có đơn vị phụ trách. Ghi đúng như người phụ trách của các tài liệu họ giữ.",
        )


def same_unit(left: str, right: str) -> bool:
    """So tên đơn vị, bỏ qua chữ hoa, khoảng trắng thừa và cách mã hóa dấu tiếng Việt."""
    first, second = (
        " ".join(unicodedata.normalize("NFC", name).split()).casefold() for name in (left, right)
    )
    return first == second


def _checked_password(password: str, username: str) -> str:
    text = unicodedata.normalize("NFKC", password).lower()
    if not MIN_PASSWORD <= len(text) <= MAX_PASSWORD:
        raise AccountError(
            "invalid_account", f"Mật khẩu cần từ {MIN_PASSWORD} đến {MAX_PASSWORD} ký tự. Chọn mật khẩu khác."
        )
    rest = text.replace(username, "")  # tên như "minh" là tiếng thông dụng, nên chỉ xét phần còn lại
    if len(set(rest)) < _MIN_DIFFERENT or any(rest in run for run in _EASY_RUNS):
        raise AccountError(
            "invalid_account",
            "Mật khẩu này quá dễ đoán. Đừng dùng tên đăng nhập, dãy phím liền nhau hoặc một ký tự lặp lại.",
        )
    return password


class _Throttle:
    """Đếm số lần nhập sai, trong bộ nhớ và có giới hạn số tên.

    Khóa gồm cả giá trị băm của mật khẩu, nên đặt lại mật khẩu ở bất cứ đâu cũng bắt đầu đếm lại.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._attempts: OrderedDict[str, list[float]] = OrderedDict()

    def start(self, name: str, stored: str) -> None:
        """Ghi một lần thử trước khi kiểm tra mật khẩu, để các yêu cầu song song không vượt giới hạn."""
        now, name = _now(), f"{name} {stored}"
        with self._lock:
            recent = [at for at in self._attempts.pop(name, []) if at > now - FAILURE_SECONDS]
            self._attempts[name] = recent
            if len(recent) >= MAX_FAILURES:
                minutes = max(1, round((recent[0] + FAILURE_SECONDS - now) / 60))
                message = f"Bạn đã nhập sai {MAX_FAILURES} lần. Đợi {minutes} phút rồi thử lại."
                raise AccountError("too_many_attempts", message)
            recent.append(now)
            while len(self._attempts) > _MAX_TRACKED_NAMES:
                self._attempts.popitem(last=False)

    def clear(self, name: str, stored: str) -> None:
        with self._lock:
            self._attempts.pop(f"{name} {stored}", None)


class Accounts:
    """Kho tài khoản dùng chung được giữa nhiều luồng."""

    def __init__(
        self, path: str | Path, idle_seconds: float | None = None, departments: tuple[str, ...] = ()
    ) -> None:
        self.departments = departments
        self._idle_seconds = SESSION_SECONDS if idle_seconds is None else idle_seconds
        self._lock = threading.RLock()
        self._throttle = _Throttle()
        self._login_slots = threading.BoundedSemaphore(MAX_WAITING_LOGINS)
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(_SCHEMA)
        # Kho tạo trước khi có cột này. Chủ tài liệu cũ chưa quyết định được cho tới khi HR điền đơn vị.
        if "unit" not in {row["name"] for row in self._rows("PRAGMA table_info(accounts)")}:
            with self._transaction() as db:
                db.execute("ALTER TABLE accounts ADD COLUMN unit TEXT NOT NULL DEFAULT ''")
        columns = {row["name"] for row in self._rows("PRAGMA table_info(accounts)")}
        if "department" not in columns or "is_admin" not in columns:
            with self._transaction() as db:
                if "department" not in columns:
                    db.execute("ALTER TABLE accounts ADD COLUMN department TEXT NOT NULL DEFAULT ''")
                if "is_admin" not in columns:
                    db.execute("ALTER TABLE accounts ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0")
                    db.execute("UPDATE accounts SET is_admin = (role = ?)", (Role.HR.value,))
        if "email" not in columns:
            with self._transaction() as db:
                db.execute("ALTER TABLE accounts ADD COLUMN email TEXT NOT NULL DEFAULT ''")
        if "last_seen" not in {row["name"] for row in self._rows("PRAGMA table_info(sessions)")}:
            with self._transaction() as db:
                db.execute("ALTER TABLE sessions ADD COLUMN last_seen INTEGER NOT NULL DEFAULT 0")
                # Phiên đang mở được tính từ lúc nâng cấp, không bị coi là đã bỏ lâu.
                db.execute("UPDATE sessions SET last_seen = ?", (int(_now()),))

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

    def _row(self, name: str) -> sqlite3.Row | None:
        rows = self._rows("SELECT * FROM accounts WHERE username = ?", name)
        return rows[0] if rows else None

    def check_departments(self) -> None:
        """Báo lỗi khi lệnh tạo tài khoản chạy với KG_DEPARTMENTS khác máy chủ của kho này."""
        if not self._rows("SELECT 1 FROM sqlite_master WHERE name = 'department_default'"):
            return
        chosen = [row["name"] for row in self._rows("SELECT name FROM department_default")]
        if chosen and list(self.departments[:1]) != chosen:
            raise AccountError(
                "invalid_account",
                f"Kho này chia phòng ban, mặc định là {chosen[0]}. Đặt KG_DEPARTMENTS giống máy chủ rồi chạy"
                " lại lệnh.",
            )

    def is_empty(self) -> bool:
        return not self._rows("SELECT 1 FROM accounts LIMIT 1")

    def all(self, rows: Callable[[str], list[sqlite3.Row]] | None = None) -> list[Account]:
        """`rows` đọc qua kết nối khác, cho nơi đang giữ giao dịch ghi trên cùng file kho."""
        return [
            self._account(row) for row in (rows or self._rows)("SELECT * FROM accounts ORDER BY username")
        ]

    def _account(self, row: sqlite3.Row) -> Account:
        """Tài khoản có từ trước khi chia phòng ban thuộc phòng ban mặc định."""
        return Account(
            row["username"],
            row["display_name"],
            Role(row["role"]),
            bool(row["active"]),
            bool(row["must_change_password"]),
            row["unit"],
            (row["department"] or self.departments[0]) if self.departments else "",
            bool(row["is_admin"]),
            row["email"],
        )

    def departments_in_use(self) -> set[str]:
        """Phòng ban được ghi rõ cho ít nhất một tài khoản, kể cả khi cấu hình không còn nêu tên."""
        return {row["department"] for row in self._rows("SELECT department FROM accounts")} - {""}

    def forget_departments(self) -> None:
        """Dùng khi tắt việc chia phòng ban, để lần bật sau bắt đầu lại từ đầu."""
        with self._transaction() as db:
            db.execute("UPDATE accounts SET department = ''")

    def _checked_department(self, department: str) -> str:
        if department in self.departments or not (department or self.departments):
            return department
        if not self.departments:
            message = "Kho này chưa chia phòng ban. Bỏ phòng ban, hoặc bật bằng KG_DEPARTMENTS."
        else:
            message = f"Chọn phòng ban của tài khoản: {', '.join(self.departments)}."
        raise AccountError("invalid_account", message)

    def add(
        self,
        username: str,
        display_name: str,
        role: Role,
        password: str,
        *,
        unit: str = "",
        temporary: bool = False,
        department: str = "",
        is_admin: bool = False,
        email: str = "",
    ) -> Account:
        """`temporary` là mật khẩu do người khác đặt, phải đổi ở lần đăng nhập đầu tiên.

        `department` và `is_admin` chỉ được chọn khi kho chia phòng ban.
        """
        account = Account(
            _checked_username(username),
            _checked_name(display_name),
            role,
            True,
            temporary,
            _checked_unit(unit),
            self._checked_department(department),
            is_admin if self.departments else role is Role.HR,
            checked_email(email),
        )
        _require_unit(account)
        if is_admin and not account.is_admin:
            message = "Khi kho chưa chia phòng ban, chỉ vai HR quản lý tài khoản. Chọn vai HR."
            raise AccountError("invalid_account", message)
        if self.departments and not is_admin and not any(known.is_admin for known in self.all()):
            raise AccountError(
                "invalid_account",
                "Kho chưa có quản trị tài khoản. Tạo tài khoản này với quyền quản trị (--admin).",
            )
        password_hash = _hash_password(_checked_password(password, account.username))
        try:
            with self._transaction() as db:
                db.execute(
                    "INSERT INTO accounts"
                    " (username, display_name, role, password_hash, must_change_password, unit, department,"
                    " is_admin, email) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        account.username,
                        account.display_name,
                        role.value,
                        password_hash,
                        temporary,
                        account.unit,
                        account.department,
                        account.is_admin,
                        account.email,
                    ),
                )
        except sqlite3.IntegrityError as error:
            message = f"Đã có tài khoản {account.username}. Chọn tên đăng nhập khác."
            raise AccountError("account_exists", message) from error
        return account

    def update(
        self,
        username: str,
        *,
        display_name: str | None = None,
        role: Role | None = None,
        unit: str | None = None,
        active: bool | None = None,
        password: str | None = None,
        temporary: bool = False,
        department: str | None = None,
        is_admin: bool | None = None,
        email: str | None = None,
    ) -> Account:
        """Đổi các trường khác None.

        Đổi vai trò, phòng ban hay quyền quản trị, khóa hoặc đặt lại mật khẩu thì kết thúc mọi phiên.
        """
        if not self.departments:  # HR luôn là người quản lý tài khoản
            is_admin = None if role is None else role is Role.HR
        name = _key(username)
        shown = None if display_name is None else _checked_name(display_name)
        password_hash = None if password is None else _hash_password(_checked_password(password, name))
        with self._transaction() as db:
            before = self._row(name)
            if before is None:
                raise AccountError("not_found", f"Không có tài khoản {name}. Tải lại danh sách tài khoản.")
            db.execute(
                "UPDATE accounts SET display_name = COALESCE(?, display_name), role = COALESCE(?, role),"
                " unit = COALESCE(?, unit), active = COALESCE(?, active),"
                " department = COALESCE(?, department), is_admin = COALESCE(?, is_admin),"
                " email = COALESCE(?, email),"
                " password_hash = COALESCE(?, password_hash),"
                " must_change_password = COALESCE(?, must_change_password) WHERE username = ?",
                (
                    shown,
                    role and role.value,
                    None if unit is None else _checked_unit(unit),
                    active,
                    None if department is None else self._checked_department(department),
                    is_admin,
                    None if email is None else checked_email(email),
                    password_hash,
                    temporary if password else None,
                    name,
                ),
            )
            after = self._account(self._row(name))
            if role is not None or unit is not None:
                _require_unit(after)
            self._require_active_hr(before)
            old = self._account(before)
            is_regraded = (after.role, after.department, after.is_admin) != (
                old.role,
                old.department,
                old.is_admin,
            )
            if password_hash or not after.active or is_regraded:
                db.execute("DELETE FROM sessions WHERE username = ?", (name,))
        return after

    def _require_active_hr(self, before: sqlite3.Row) -> None:
        """Hủy thay đổi vừa ghi nếu nó làm mất người cuối cùng còn quản lý được tài khoản."""
        if self.departments:
            was_admin = before["is_admin"] and before["active"]
            if was_admin and not self._rows("SELECT 1 FROM accounts WHERE is_admin = 1 AND active = 1"):
                raise AccountError(
                    "last_admin",
                    "Đây là quản trị cuối cùng còn dùng được. Cấp quyền quản trị cho một tài khoản khác trước"
                    " khi khóa hoặc rút quyền của tài khoản này.",
                )
            return
        was_hr = before["role"] == Role.HR and before["active"]
        if was_hr and not self._rows("SELECT 1 FROM accounts WHERE role = ? AND active = 1", Role.HR.value):
            raise AccountError(
                "last_hr",
                "Đây là tài khoản HR cuối cùng còn dùng được. Thêm một tài khoản HR khác trước khi khóa"
                " hoặc đổi vai trò tài khoản này.",
            )

    def login(self, username: str, password: str) -> tuple[str, Account]:
        """Trả về mã phiên mới. Tên sai, mật khẩu sai và tài khoản bị khóa cho cùng một lỗi."""
        if not self._login_slots.acquire(blocking=False):
            raise AccountError(
                "busy", "Đang có quá nhiều người đăng nhập cùng lúc. Đợi vài giây rồi thử lại."
            )
        try:
            return self._log_in(_key(username), password)
        finally:
            self._login_slots.release()

    def _log_in(self, name: str, password: str) -> tuple[str, Account]:
        row = self._row(name)
        stored = row["password_hash"] if row else _NO_ACCOUNT
        self._throttle.start(name, stored)
        token = secrets.token_urlsafe(32)
        if not _matches(password, stored) or not self._open_session(name, stored, token):
            raise AccountError(
                "unauthenticated",
                "Tên đăng nhập hoặc mật khẩu không đúng, hoặc tài khoản đã bị khóa."
                " Kiểm tra lại hoặc liên hệ HR.",
            )
        self._throttle.clear(name, stored)
        return token, self._account(row)

    def _open_session(self, name: str, checked_hash: str, token: str) -> bool:
        """Chỉ mở phiên khi tài khoản còn dùng được và mật khẩu chưa bị đổi trong lúc kiểm tra."""
        now = int(_now())
        with self._transaction() as db:
            db.execute(f"DELETE FROM sessions WHERE NOT {_ALIVE}", self._alive(now))
            added = db.execute(
                "INSERT INTO sessions (token_hash, username, expires_at, last_seen)"
                " SELECT ?, username, ?, ? FROM accounts"
                " WHERE username = ? AND active = 1 AND password_hash = ?",
                (_token_hash(token), now + SESSION_SECONDS, now, name, checked_hash),
            )
            return added.rowcount == 1

    def session(self, token: str) -> Account | None:
        """Tài khoản của phiên còn hạn. Mỗi lần gọi được tính là một lần hoạt động."""
        now, token_hash = int(_now()), _token_hash(token)
        rows = self._rows(
            "SELECT a.*, s.last_seen FROM sessions s JOIN accounts a USING (username)"
            f" WHERE s.token_hash = ? AND {_ALIVE} AND a.active = 1",
            token_hash,
            *self._alive(now),
        )
        if not rows:
            return None
        if now - rows[0]["last_seen"] >= min(_SEEN_SECONDS, self._idle_seconds / 2):
            with self._transaction() as db:
                db.execute("UPDATE sessions SET last_seen = ? WHERE token_hash = ?", (now, token_hash))
        return self._account(rows[0])

    def _alive(self, now: int) -> tuple[float, float]:
        """Tham số cho điều kiện `_ALIVE`."""
        return now, now - self._idle_seconds

    def sessions(self, username: str) -> list[Session]:
        """Các phiên còn hạn của một tài khoản, phiên vừa hoạt động đứng đầu."""
        rows = self._rows(
            f"SELECT * FROM sessions WHERE username = ? AND {_ALIVE}"
            " ORDER BY last_seen DESC, expires_at DESC",
            self._existing(username),
            *self._alive(int(_now())),
        )
        return [
            Session(row["expires_at"] - SESSION_SECONDS, row["last_seen"], row["expires_at"]) for row in rows
        ]

    def end_sessions(self, username: str) -> None:
        """Kết thúc mọi phiên. Người dùng vẫn đăng nhập lại được."""
        name = self._existing(username)
        with self._transaction() as db:
            db.execute("DELETE FROM sessions WHERE username = ?", (name,))

    def _existing(self, username: str) -> str:
        name = _key(username)
        if self._row(name) is None:
            raise AccountError("not_found", f"Không có tài khoản {name}. Tải lại danh sách tài khoản.")
        return name

    def logout(self, token: str) -> None:
        with self._transaction() as db:
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))

    def change_password(self, username: str, current: str, new: str) -> None:
        """Đổi mật khẩu của chính mình rồi kết thúc mọi phiên, kể cả phiên đang dùng."""
        _checked_password(new, username)
        row = self._row(username)
        stored = row["password_hash"] if row else _NO_ACCOUNT
        self._throttle.start(username, stored)
        if not _matches(current, stored):
            raise AccountError("wrong_password", "Mật khẩu hiện tại không đúng. Nhập lại mật khẩu đang dùng.")
        self._throttle.clear(username, stored)
        if _matches(new, stored):
            raise AccountError(
                "invalid_account", "Mật khẩu mới trùng mật khẩu đang dùng. Chọn mật khẩu khác."
            )
        password_hash = _hash_password(new)
        with self._transaction() as db:
            changed = db.execute(
                "UPDATE accounts SET password_hash = ?, must_change_password = 0"
                " WHERE username = ? AND password_hash = ?",
                (password_hash, username, stored),
            )
            if changed.rowcount != 1:
                raise AccountError(
                    "wrong_password", "Mật khẩu vừa được đổi ở nơi khác. Đăng nhập lại rồi thử lần nữa."
                )
            db.execute("DELETE FROM sessions WHERE username = ?", (username,))


def _read_password(from_stdin: bool) -> str:
    if from_stdin:
        try:
            return sys.stdin.buffer.read().decode("utf-8-sig").rstrip("\r\n")
        except UnicodeDecodeError as error:
            raise AccountError("invalid_account", "Mật khẩu gửi vào phải được mã hóa bằng UTF-8.") from error
    with warnings.catch_warnings():
        # Dừng lại thay vì hiện mật khẩu khi cửa sổ lệnh không tắt được chữ đang gõ.
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            password = getpass.getpass("Mật khẩu: ")
            repeated = getpass.getpass("Nhập lại mật khẩu: ")
        except getpass.GetPassWarning as error:
            message = "Cửa sổ lệnh này không ẩn được mật khẩu. Dùng cửa sổ khác hoặc --password-stdin."
            raise AccountError("invalid_account", message) from error
    if password != repeated:
        raise AccountError("invalid_account", "Hai lần nhập mật khẩu không giống nhau. Chạy lại lệnh.")
    return password


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m knowledgeguard.accounts", allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="thêm tài khoản", allow_abbrev=False)
    add.add_argument("--name", required=True, help="tên hiển thị")
    add.add_argument("--role", required=True, choices=[role.value for role in Role])
    add.add_argument("--unit", default="", help="đơn vị phụ trách, bắt buộc với vai doc_owner")
    add.add_argument("--department", default="", help="phòng ban, bắt buộc khi đặt KG_DEPARTMENTS")
    add.add_argument("--admin", action="store_true", help="được quản lý tài khoản, khi đặt KG_DEPARTMENTS")
    reset = commands.add_parser("reset-password", help="đặt lại mật khẩu", allow_abbrev=False)
    for command in (add, reset):
        command.add_argument("username", help="tên đăng nhập")
        command.add_argument("--password-stdin", action="store_true", help="đọc mật khẩu từ đầu vào chuẩn")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        settings = Settings.from_env()
        path = Path(settings.db).resolve()
        accounts = Accounts(path, departments=settings.departments)
        try:
            accounts.check_departments()
            password = _read_password(args.password_stdin)
            if args.command == "add":
                account = accounts.add(
                    args.username,
                    args.name,
                    Role(args.role),
                    password,
                    unit=args.unit,
                    department=args.department,
                    is_admin=args.admin,
                )
                done = f"Đã thêm tài khoản {account.username}"
            else:
                account = accounts.update(args.username, password=password)
                done = f"Đã đặt lại mật khẩu của {account.username}"
        finally:
            accounts.close()
    except (AccountError, SettingsError, sqlite3.OperationalError) as error:
        print(f"Chưa làm được: {error}", file=sys.stderr)
        return 1
    print(f"{done} trong kho {path}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
