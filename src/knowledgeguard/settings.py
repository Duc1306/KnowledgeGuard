"""Cấu hình máy chủ, chỉ đọc từ biến môi trường."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
JUDGES = ("rules", "llm")
AUTH_MODES = ("demo", "password")


class SettingsError(Exception):
    """Biến môi trường có giá trị không hợp lệ."""


@dataclass(frozen=True)
class Settings:
    db: str = str(ROOT / "knowledgeguard.db")
    judge: str = "rules"
    auth: str = "demo"  # demo: ai cũng tự chọn vai. password: phải đăng nhập
    embeddings: bool = False
    today: date | None = None  # None nghĩa là dùng ngày thật
    max_calls: int = 60
    max_usd: float = 1.0
    max_seconds: float = 300.0
    max_upload_bytes: int = 8_000_000  # proxy của Next.js chỉ chuyển tối đa 10 MB
    demo_dir: Path = ROOT / "data" / "docs" / "dev"
    questions: Path = ROOT / "eval" / "chatbot_questions.jsonl"

    def __post_init__(self) -> None:
        if self.auth not in AUTH_MODES:
            raise SettingsError(f"KG_AUTH phải là một trong {', '.join(AUTH_MODES)}, đang là '{self.auth}'")

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "Settings":
        return cls(
            db=env.get("KG_DB") or cls.db,
            judge=_choice(env, "KG_JUDGE", JUDGES, cls.judge),
            # Giá trị trống cũng bị từ chối, để không mở nhầm bản ai cũng tự chọn được vai.
            auth=env.get("KG_AUTH", cls.auth),
            embeddings=_choice(env, "KG_EMBEDDINGS", ("on", "off"), "off") == "on",
            today=_today(env),
            max_calls=int(_positive(env, "KG_MAX_CALLS", cls.max_calls)),
            max_usd=_positive(env, "KG_MAX_USD", cls.max_usd),
            max_seconds=_positive(env, "KG_MAX_SECONDS", cls.max_seconds),
        )


def _choice(env: Mapping[str, str], name: str, allowed: tuple[str, ...], default: str) -> str:
    value = env.get(name) or default
    if value not in allowed:
        raise SettingsError(f"{name} phải là một trong {', '.join(allowed)}, đang là '{value}'")
    return value


def _today(env: Mapping[str, str]) -> date | None:
    value = env.get("KG_TODAY")
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise SettingsError(f"KG_TODAY phải có dạng YYYY-MM-DD, đang là '{value}'") from error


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
