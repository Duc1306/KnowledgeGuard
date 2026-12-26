"""Điều kiện để mở KnowledgeGuard cho nhiều người qua mạng (`KG_MODE=server`), và giữ bản demo ở một máy."""

import ipaddress
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import Response

from knowledgeguard.drafts import channel_from
from knowledgeguard.errors import ApiError
from knowledgeguard.outbound import (
    CHAT_HOSTS_ENV,
    CHAT_URL_ENV,
    EMAIL_ENV,
    OUTBOUND_ENV,
    PROVIDERS_ENV,
    SMTP_HOST_ENV,
)
from knowledgeguard.settings import Settings, SettingsError

_OUTBOUND = ("KG_JUDGE", OUTBOUND_ENV, PROVIDERS_ENV)  # chỉ có nghĩa khi xét cùng nhau
_CHAT = (CHAT_URL_ENV, CHAT_HOSTS_ENV)
_ADD_HR = 'python -m knowledgeguard.accounts add lan --name "Nguyễn Thị Lan" --role hr'


def public_origin(url: str) -> str:
    """Địa chỉ ở đúng dạng trình duyệt ghi trong header Origin. Báo ValueError khi không dùng được."""
    parts = urlsplit(url.strip())
    if parts.scheme != "https" or not parts.hostname or "@" in parts.netloc:
        raise ValueError("địa chỉ phải bắt đầu bằng https:// và có tên máy chủ")
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        raise ValueError("chỉ ghi tên máy chủ, không kèm đường dẫn")
    port = "" if parts.port in (None, 443) else f":{parts.port}"
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname.encode("idna").decode()
    return f"https://{host}{port}"


def problems(settings: Settings) -> dict[str, str]:
    """Mọi lý do chưa được mở ở chế độ server, theo tên biến môi trường cần sửa."""
    found: dict[str, str] = {}
    if settings.auth != "password":
        found["KG_AUTH"] = f"đang là {settings.auth}, nên ai cũng tự chọn được vai HR. Đặt KG_AUTH=password."
    if settings.today is not None:
        found["KG_TODAY"] = (
            f"đang giả lập ngày {settings.today:%d/%m/%Y}, nên mọi kết luận theo ngày sẽ sai. Bỏ biến này."
        )
    try:
        public_origin(settings.public_url)
    except ValueError as error:
        found["KG_PUBLIC_URL"] = (
            f"{f'{settings.public_url!r} không dùng được: {error}' if settings.public_url else 'còn thiếu'}."
            " Đặt địa chỉ người dùng sẽ mở, ví dụ KG_PUBLIC_URL=https://kg.congty.vn."
        )
    if problem := _store_problem(Path(settings.db), settings.departments):
        found["KG_DB"] = problem
    if settings.auth == "password":
        try:
            channel_from(settings)
        except SettingsError as error:
            found["KG_DRAFT_DIR"] = str(error).removeprefix("KG_DRAFT_DIR ")
    return found


def _store_problem(path: Path, departments: tuple[str, ...] = ()) -> str | None:
    add_first = f'{_ADD_HR} --department "{departments[0]}" --admin' if departments else _ADD_HR
    if not path.is_file():
        return (
            f"không có file kho {path}. Nếu ghi nhầm đường dẫn thì sửa KG_DB."
            f" Nếu đây là kho mới thì tạo tài khoản HR đầu tiên bằng lệnh: {add_first}"
        )
    try:
        # Mở chỉ để đọc, vì lúc này chưa chắc đây là kho được phép dùng.
        with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
            tables = {name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            if "demo_marker" in tables and db.execute("SELECT 1 FROM demo_marker").fetchone():
                return f"{path} là kho demo chứa tài liệu giả lập. Đặt KG_DB sang một file kho khác."
            # Kho cũ chưa có cột is_admin. Khi nâng cấp, mọi HR ở đó thành quản trị.
            columns = {row[1] for row in db.execute("PRAGMA table_info(accounts)")}
            manages = "is_admin = 1" if departments and "is_admin" in columns else "role = 'hr'"
            has_manager = (
                "accounts" in tables
                and db.execute(f"SELECT 1 FROM accounts WHERE {manages} AND active = 1").fetchone()
            )
    except sqlite3.DatabaseError as error:
        return f"không đọc được kho {path}: {error}. Khôi phục từ bản sao lưu, xem docs/VAN-HANH.md."
    if not has_manager:
        who = "quản trị" if departments else "HR"
        return f"kho {path} chưa có tài khoản {who} nào đang dùng được. Tạo bằng lệnh: {add_first}"
    return None


def salvage(env: Mapping[str, str]) -> tuple[Settings, dict[str, str]]:
    """Đọc cấu hình server khi có biến sai: phần đọc được và lỗi của từng biến.

    Nhờ đó một biến sai không che các lỗi còn lại, và người cài sửa hết trong một lần.
    """
    good, broken = {"KG_MODE": "server"}, {}
    for main, names in ((OUTBOUND_ENV, _OUTBOUND), (CHAT_URL_ENV, _CHAT), (SMTP_HOST_ENV, EMAIL_ENV)):
        group = {name: env[name] for name in names if name in env}
        try:
            Settings.from_env({"KG_MODE": "server", **group})
        except SettingsError as error:
            broken[main] = str(error).removeprefix(f"{main} ")
        else:
            good |= group
    for name, value in env.items():
        if not name.startswith("KG_") or name in (*_OUTBOUND, *_CHAT, *EMAIL_ENV):
            continue
        try:
            Settings.from_env({"KG_MODE": "server", name: value})
        except SettingsError as error:
            broken[name] = str(error).removeprefix(f"{name} ")
        else:
            good[name] = value
    return Settings.from_env(good), broken


def refusal(found: Mapping[str, str]) -> SettingsError:
    lines = [f"{number}. {name} {problem}" for number, (name, problem) in enumerate(found.items(), 1)]
    return SettingsError(
        "\n".join([f"Chưa mở được ở chế độ server (KG_MODE=server). Có {len(lines)} việc cần sửa:", *lines])
    )


def keep_demo_on_this_machine(app: FastAPI) -> None:
    """Bản demo không có mật khẩu, nên chỉ trả lời trình duyệt mở trên chính máy đang chạy."""

    @app.middleware("http")
    async def refuse_other_machines(request: Request, call_next: Any) -> Response:
        # Next.js ghi địa chỉ người dùng đang mở vào X-Forwarded-Host, đè lên giá trị bên gọi tự gửi.
        opened = request.headers.get("x-forwarded-host")
        caller = request.client.host if request.client else ""
        if (opened and not _is_local(urlsplit(f"//{opened}").hostname or "")) or _is_other_machine(caller):
            message = (
                "Bản demo không có đăng nhập nên chỉ mở được bằng http://localhost trên máy đang chạy nó."
                " Để nhiều người cùng dùng, cài theo docs/VAN-HANH.md."
            )
            return ApiError(403, "demo_is_local", message).response()
        return await call_next(request)


def _is_local(host: str) -> bool:
    return host == "localhost" or (_address(host) is not None and not _is_other_machine(host))


def _is_other_machine(host: str) -> bool:
    address = _address(host)
    return address is not None and not address.is_loopback


def _address(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        address = ipaddress.ip_address(host)
    except ValueError:  # tên máy, hoặc bên gọi giả của bộ test
        return None
    return getattr(address, "ipv4_mapped", None) or address
