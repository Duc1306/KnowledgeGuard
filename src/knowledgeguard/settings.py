"""Cấu hình máy chủ, chỉ đọc từ biến môi trường."""

import os
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from knowledgeguard.outbound import ChatEndpoint, OutboundConfigError, OutboundPolicy, SmtpEndpoint

ROOT = Path(__file__).resolve().parents[2]
JUDGES = ("rules", "llm")
AUTH_MODES = ("demo", "password")
MODES = ("local", "server")
SERVER_IDLE_MINUTES = 60.0


class SettingsError(Exception):
    """Biến môi trường có giá trị không hợp lệ."""


@dataclass(frozen=True)
class Settings:
    db: str = str(ROOT / "knowledgeguard.db")
    judge: str = "rules"
    auth: str = "demo"  # demo: ai cũng tự chọn vai. password: phải đăng nhập
    outbound: OutboundPolicy = field(default_factory=OutboundPolicy)  # mặc định không gửi gì ra ngoài
    chat_endpoint: ChatEndpoint | None = None  # chatbot thật của doanh nghiệp, None là chưa khai báo
    smtp: SmtpEndpoint | None = None  # máy chủ gửi thư thông báo, None là chỉ thông báo trong ứng dụng
    embeddings: bool = False
    ocr: bool = False  # đọc trang ảnh bằng Tesseract có sẵn trên máy, không gửi ảnh đi đâu
    langfuse: bool = False  # gửi trace kỹ thuật sang Langfuse
    today: date | None = None  # None nghĩa là dùng ngày thật
    max_calls: int = 60
    max_usd: float = 1.0
    max_seconds: float = 300.0
    max_usd_per_day: float = 5.0  # cho cả hệ thống, gồm quét, tác vụ nền và chatbot
    max_upload_bytes: int = 8_000_000  # proxy của Next.js chỉ chuyển tối đa 10 MB
    demo_dir: Path = ROOT / "data" / "docs" / "dev"
    questions: Path = ROOT / "eval" / "chatbot_questions.jsonl"
    source_dir: Path | None = None  # thư mục được theo dõi. None là không theo dõi thư mục nào
    source_poll_seconds: float = 60.0
    source_autoscan: bool = False  # tự xếp lượt quét khi thư mục có phiên bản mới
    mode: str = "local"  # server: chỉ khởi động khi cấu hình đủ an toàn, xem deployment.py
    public_url: str = ""  # địa chỉ https người dùng mở, bắt buộc ở chế độ server
    session_idle_minutes: float | None = None
    # Số ngày giữ lại khi chạy lệnh dọn trong maintenance.py. None nghĩa là giữ mãi.
    keep_llm_replies_days: float | None = None
    keep_chat_days: float | None = None
    keep_backup_days: float | None = None
    # Tên các phòng ban, phòng ban mặc định đứng đầu. Rỗng nghĩa là cả kho dùng chung như trước.
    departments: tuple[str, ...] = ()
    draft_dir: Path | None = None  # thư mục nhận bản nháp đã duyệt. None là không ghi ra đâu cả

    def __post_init__(self) -> None:
        if self.auth not in AUTH_MODES:
            raise SettingsError(f"KG_AUTH phải là một trong {', '.join(AUTH_MODES)}, đang là '{self.auth}'")
        if self.mode not in MODES:
            raise SettingsError(f"KG_MODE phải là một trong {', '.join(MODES)}, đang là '{self.mode}'")
        if self.public_url and self.mode != "server":
            raise SettingsError(
                "KG_PUBLIC_URL chỉ dùng ở chế độ server. Đặt KG_MODE=server để mở cho nhiều người,"
                " hoặc bỏ biến này khi chạy trên máy của bạn."
            )
        if self.judge == "llm" and not self.outbound.allows_llm:
            raise SettingsError(
                "KG_JUDGE=llm gửi nội dung tài liệu ra ngoài, nhưng KG_OUTBOUND chưa cho phép nhà cung cấp"
                " LLM nào. Đặt KG_OUTBOUND=on và KG_OUTBOUND_PROVIDERS nếu công ty cho phép, hoặc đặt"
                " KG_JUDGE=rules."
            )

    @property
    def idle_seconds(self) -> float | None:
        """Phiên không hoạt động lâu hơn mức này thì hết hạn. None nghĩa là chỉ tính hạn 12 giờ."""
        minutes = self.session_idle_minutes or (SERVER_IDLE_MINUTES if self.mode == "server" else None)
        return minutes * 60 if minutes else None

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "Settings":
        try:
            outbound = OutboundPolicy.from_env(env)
            chat_endpoint = ChatEndpoint.from_env(env)
            smtp = SmtpEndpoint.from_env(env)
        except OutboundConfigError as error:
            raise SettingsError(str(error)) from error
        return cls(
            db=env.get("KG_DB") or cls.db,
            judge=_choice(env, "KG_JUDGE", JUDGES, cls.judge),
            # Giá trị trống cũng bị từ chối, để không mở nhầm bản ai cũng tự chọn được vai.
            auth=env.get("KG_AUTH", cls.auth),
            outbound=outbound,
            chat_endpoint=chat_endpoint,
            smtp=smtp,
            embeddings=_choice(env, "KG_EMBEDDINGS", ("on", "off"), "off") == "on",
            ocr=_choice(env, "KG_OCR", ("on", "off"), "off") == "on",
            langfuse=_choice(env, "KG_LANGFUSE", ("on", "off"), "off") == "on",
            today=_today(env),
            max_calls=int(_positive(env, "KG_MAX_CALLS", cls.max_calls)),
            max_usd=_positive(env, "KG_MAX_USD", cls.max_usd),
            max_seconds=_positive(env, "KG_MAX_SECONDS", cls.max_seconds),
            max_usd_per_day=_positive(env, "KG_MAX_USD_PER_DAY", cls.max_usd_per_day),
            source_dir=_folder(env, "KG_SOURCE_DIR"),
            source_poll_seconds=_positive(env, "KG_SOURCE_POLL_SECONDS", cls.source_poll_seconds),
            source_autoscan=_choice(env, "KG_SOURCE_AUTOSCAN", ("on", "off"), "off") == "on",
            mode=env.get("KG_MODE", cls.mode),  # viết sai hoặc để trống cũng bị từ chối, như KG_AUTH
            public_url=env.get("KG_PUBLIC_URL", cls.public_url),
            session_idle_minutes=_optional(env, "KG_SESSION_IDLE_MINUTES"),
            keep_llm_replies_days=_optional(env, "KG_KEEP_LLM_REPLIES_DAYS"),
            keep_chat_days=_optional(env, "KG_KEEP_CHAT_DAYS"),
            keep_backup_days=_optional(env, "KG_KEEP_BACKUP_DAYS"),
            departments=_departments(env),
            draft_dir=Path(env["KG_DRAFT_DIR"]) if env.get("KG_DRAFT_DIR") else None,
        )


def _choice(env: Mapping[str, str], name: str, allowed: tuple[str, ...], default: str) -> str:
    value = env.get(name) or default
    if value not in allowed:
        raise SettingsError(f"{name} phải là một trong {', '.join(allowed)}, đang là '{value}'")
    return value


def _folder(env: Mapping[str, str], name: str) -> Path | None:
    value = env.get(name)
    if not value:
        return None
    path = Path(value)
    if not path.is_absolute() or ".." in path.parts:
        raise SettingsError(f"{name} phải là đường dẫn đầy đủ tới một thư mục, đang là '{value}'")
    return path


def _today(env: Mapping[str, str]) -> date | None:
    value = env.get("KG_TODAY")
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise SettingsError(f"KG_TODAY phải có dạng YYYY-MM-DD, đang là '{value}'") from error


def _departments(env: Mapping[str, str]) -> tuple[str, ...]:
    """Đọc KG_DEPARTMENTS, ví dụ `Nhân sự, Tài chính`. Tên được giữ nguyên chữ hoa và dấu."""
    value = unicodedata.normalize("NFC", env.get("KG_DEPARTMENTS", ""))
    if not value.strip():
        return ()
    names = tuple(" ".join(name.split()) for name in value.split(","))
    if not all(names) or any(len(name) > 100 or not name.isprintable() for name in names):
        raise SettingsError(
            "KG_DEPARTMENTS phải là các tên phòng ban cách nhau bằng dấu phẩy, mỗi tên tối đa 100 ký tự và"
            f" không để trống, đang là '{value}'"
        )
    if len({name.casefold() for name in names}) < len(names):
        raise SettingsError(f"KG_DEPARTMENTS có tên bị lặp lại, đang là '{value}'")
    return names


def _optional(env: Mapping[str, str], name: str) -> float | None:
    return _positive(env, name, 0.0) or None


def _positive(env: Mapping[str, str], name: str, default: float) -> float:
    value = env.get(name)
    if not value:
        return default
    try:
        number = float(value)
    except ValueError as error:
        raise SettingsError(f"{name} phải là số, đang là '{value}'") from error
    if not 0 < number < float("inf"):
        raise SettingsError(f"{name} phải lớn hơn 0, đang là '{value}'")
    return number
