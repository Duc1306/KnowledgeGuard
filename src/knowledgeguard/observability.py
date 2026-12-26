"""Ghi các bước của một thao tác API sang Langfuse để biết bước nào chậm, lỗi hoặc tốn tiền.

Chỉ các trường trong `FIELDS` rời khỏi máy. Module không nhận prompt, câu trả lời, trích đoạn, tên người,
tên file hay mã tài liệu, và SDK không bao giờ nhìn thấy ngoại lệ. Khi tắt, mọi hàm ở đây không làm gì.
"""

import logging
import math
import re
import threading
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from typing import Any
from urllib.parse import urlsplit

from knowledgeguard.models import Label
from knowledgeguard.settings import SettingsError

KEYS = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL")
STOP_SECONDS = 5.0  # thời gian tối đa chờ gửi nốt khi tắt máy chủ
MAX_COUNT = 10_000_000  # số lớn hơn không thể là số đếm, có thể là số điện thoại hoặc số tài khoản

_log = logging.getLogger(__name__)

_ROOTS = frozenset(
    f"kg.api.{name}" for name in ("scan", "audit_library", "rescan", "upload", "evaluate", "chat", "job")
)
STEPS = _ROOTS | {
    "kg.parse",
    "kg.diff",
    "kg.index",
    "kg.search",
    "kg.investigate",
    "kg.context",
    "kg.judge_completion",
    "kg.chat_completion",
    "kg.chat_target",
    "kg.verify",
    "kg.scan",
    "kg.audit",
    "kg.rescan",
}


def _count(value: object) -> bool:
    return type(value) is int and 0 <= value <= MAX_COUNT


def _amount(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value <= MAX_COUNT


def _flag(value: object) -> bool:
    return type(value) is bool


def _model(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"(claude|gpt)-[a-z0-9.-]{1,40}", value) is not None


def _one_of(*names: str) -> Callable[[object], bool]:
    return lambda value: isinstance(value, str) and value in names


# Danh sách đầy đủ những gì được ghi, kèm cách kiểm tra giá trị. Không thêm trường chứa chữ tự do vào đây.
FIELDS: dict[str, Callable[[object], bool]] = {
    **dict.fromkeys(
        (
            "alerts",
            "cache_hits",
            "candidates",
            "changed",
            "chunks",
            "clauses",
            "compatible",
            "context_rounds",
            "documents",
            "failures",
            "input_tokens",
            "output_tokens",
            "pairs",
            "problems",
            "remaining",
            "resolved",
            "unchecked",
            "upcoming",
            "warnings",
        ),
        _count,
    ),
    "cost_usd": _amount,
    "embeddings": _flag,
    "judge_failed": _flag,
    "out_of_budget": _flag,
    "judge": _one_of("rules", "llm", "baseline"),
    "label": _one_of(*Label),
    "model": _model,
    "status": _one_of("ok", "partial", "error"),
    "stop_reason": _one_of(
        "end_turn", "refusal", "max_tokens", "incomplete", "failed", "cancelled", "unknown"
    ),
}

_METADATA = "langfuse.observation.metadata."
_ERROR_FIELDS = ("error_type", "cause_type")  # do `Step.fail` tự điền từ tên lớp
_ATTRIBUTES = frozenset(
    {
        "langfuse.environment",
        "langfuse.internal.is_app_root",
        "langfuse.observation.cost_details",
        "langfuse.observation.level",
        "langfuse.observation.model.name",
        "langfuse.observation.type",
        "langfuse.observation.usage_details",
        "langfuse.release",
        *(_METADATA + name for name in (*FIELDS, *_ERROR_FIELDS)),
    }
)

_client: Any = None  # langfuse.Langfuse khi đang bật
_provider: Any = None


def start(env: Mapping[str, str], exporter: Any = None) -> None:
    """Bật việc ghi trace. Ném SettingsError khi thiếu gói hoặc thiếu khóa.

    `exporter` để test thu span trong bộ nhớ, bình thường span được gửi tới LANGFUSE_BASE_URL.
    """
    global _client, _provider
    public_key, secret_key, base_url = (env.get(name, "").strip() for name in KEYS)
    if missing := [name for name in KEYS if not env.get(name, "").strip()]:
        raise SettingsError(
            f"KG_LANGFUSE=on nhưng chưa có {', '.join(missing)}. Điền biến này, hoặc đặt KG_LANGFUSE=off."
        )
    if public_key.startswith("sk-"):
        raise SettingsError("LANGFUSE_PUBLIC_KEY đang chứa Secret Key. Đổi chỗ hai khóa rồi khởi động lại.")
    _require_server_address(base_url)
    if env.get("OTEL_SDK_DISABLED", "").strip().lower() == "true" or (
        env.get("LANGFUSE_TRACING_ENABLED", "").strip().lower() == "false"
    ):
        raise SettingsError(
            "KG_LANGFUSE=on nhưng OTEL_SDK_DISABLED hoặc LANGFUSE_TRACING_ENABLED đang tắt việc ghi trace."
            " Bỏ biến đó, hoặc đặt KG_LANGFUSE=off."
        )
    try:
        from langfuse import Langfuse
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.sampling import ALWAYS_ON
    except ImportError as error:
        raise SettingsError(
            "KG_LANGFUSE=on nhưng chưa cài gói langfuse."
            ' Chạy `.venv\\Scripts\\python -m pip install -e ".[tracing]"`, hoặc đặt KG_LANGFUSE=off.'
        ) from error
    # Provider riêng, không đăng ký dùng chung, nên span của thư viện khác không lẫn vào đây. Ghi rõ
    # resource và release để SDK không tự lấy thông tin từ biến môi trường của máy.
    provider = TracerProvider(
        sampler=ALWAYS_ON, resource=Resource({"service.name": "knowledgeguard"}), shutdown_on_exit=False
    )
    _client = Langfuse(
        public_key=public_key,
        secret_key=secret_key,
        base_url=base_url,
        environment="default",
        release="knowledgeguard",
        tracer_provider=provider,
        should_export_span=_is_clean,
        span_exporter=exporter,
    )
    _provider = provider


def _require_server_address(url: str) -> None:
    try:
        parts = urlsplit(url)
        is_server = parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:
        is_server = False
    if not is_server or "/project/" in f"{parts.path}/":
        raise SettingsError(
            "LANGFUSE_BASE_URL phải là địa chỉ máy chủ, ví dụ https://cloud.langfuse.com,"
            " không phải đường dẫn trang quản lý project."
        )


def stop() -> None:
    """Gửi nốt phần còn lại rồi tắt. Không chờ quá `STOP_SECONDS`, kể cả khi mất mạng."""
    global _client, _provider
    client, provider, _client, _provider = _client, _provider, None, None
    if client is None:
        return

    def finish() -> None:
        _quietly(lambda: client.shutdown())
        _quietly(lambda: provider.shutdown())

    thread = threading.Thread(target=finish, name="kg-langfuse-stop", daemon=True)
    thread.start()
    thread.join(STOP_SECONDS)
    if thread.is_alive():
        _log.warning("Langfuse chưa nhận hết trace sau %g giây nên bỏ phần còn lại.", STOP_SECONDS)


def _is_clean(span: Any) -> bool:
    """Lớp chặn cuối trước khi gửi: span có bất cứ thứ gì ngoài danh sách thì không được rời máy."""
    return (
        span.name in STEPS
        and not span.events
        and not span.links
        and not span.status.description
        and _ATTRIBUTES.issuperset(span.attributes or {})
    )


def _quietly(action: Callable[[], Any]) -> Any:
    """Gọi SDK. Langfuse hỏng thì chỉ mất trace, kết quả nghiệp vụ không đổi."""
    try:
        return action()
    except Exception as error:  # noqa: BLE001 - SDK có thể ném bất kỳ lỗi nào
        _log.warning("Không ghi được trace Langfuse (%s).", type(error).__name__)
        return None


def _allowed(fields: Mapping[str, object]) -> dict[str, Any]:
    """Chỉ giữ trường có trong `FIELDS` và có giá trị đúng kiểu. Nhật ký không chép lại giá trị bị bỏ.

    None nghĩa là không biết, nên bỏ qua.
    """
    kept = {}
    for name, value in fields.items():
        if value is None:
            continue
        if name in FIELDS and FIELDS[name](value):
            kept[name] = str(value) if isinstance(value, str) else value
        else:
            _log.error("Trường %s không được phép ghi vào trace nên bị bỏ.", name if name in FIELDS else "lạ")
    return kept


class Step:
    """Một bước đang chạy. Bản không có observation bỏ qua mọi lệnh gọi."""

    def __init__(self, observation: Any = None, is_generation: bool = False) -> None:
        self._observation = observation
        self._is_generation = is_generation
        self._counts: dict[str, int] = {}

    def note(self, **fields: object) -> None:
        if self._observation is not None and (kept := _allowed(fields)):
            _quietly(lambda: self._observation.update(**self._arguments(kept)))

    def count(self, name: str) -> None:
        self._counts[name] = self._counts.get(name, 0) + 1
        self.note(**{name: self._counts[name]})

    def fail(self, error: BaseException) -> None:
        """Ghi tên lớp của lỗi và của nguyên nhân. Không ghi thông báo lỗi vì nó có thể chép lại tài liệu."""
        if self._observation is None:
            return
        found = {"error_type": type(error).__name__}
        if error.__cause__ is not None:
            found["cause_type"] = type(error.__cause__).__name__
        _quietly(lambda: self._observation.update(level="ERROR", metadata=found))

    def _arguments(self, kept: dict[str, Any]) -> dict[str, Any]:
        """Token, chi phí và model của lượt gọi LLM nằm ở ô riêng để Langfuse cộng được."""
        if not self._is_generation:
            return {"metadata": kept}
        usage = {side: kept.pop(f"{side}_tokens") for side in ("input", "output") if f"{side}_tokens" in kept}
        found: dict[str, Any] = {"usage_details": usage} if usage else {}
        if "cost_usd" in kept:
            found["cost_details"] = {"total": kept.pop("cost_usd")}
        if "model" in kept:
            found["model"] = kept.pop("model")
        return found | ({"metadata": kept} if kept else {})


_OFF = Step()
_current: ContextVar[Step] = ContextVar("kg_step", default=_OFF)


@contextmanager
def span(name: str, **fields: object) -> Iterator[Step]:
    """Ghi một bước. Chỉ `kg.api.*` mở trace mới, bước khác chạy ngoài một thao tác API thì không ghi."""
    with _observe(name, "span", fields) as step:
        yield step


@contextmanager
def generation(name: str, **fields: object) -> Iterator[Step]:
    """Như `span`, dành cho một lượt gọi LLM."""
    with _observe(name, "generation", fields) as step:
        yield step


@contextmanager
def _observe(name: str, kind: str, fields: Mapping[str, object]) -> Iterator[Step]:
    client = _client
    if client is None or (name not in _ROOTS and _current.get() is _OFF):
        yield _OFF
        return
    opened = _quietly(lambda: _open(client, name, kind))
    if opened is None:
        yield _OFF
        return
    manager, observation = opened
    step = Step(observation, kind == "generation")
    step.note(**fields)
    token = _current.set(step)
    reveal = _quietly(_hide_trace) if kind == "generation" else None
    try:
        yield step
    except BaseException as error:
        step.fail(error)
        raise
    finally:
        _current.reset(token)
        if reveal is not None:
            _quietly(reveal)
        # Luôn báo là kết thúc bình thường. SDK mà thấy ngoại lệ thì tự ghi cả thông báo và stack trace.
        _quietly(lambda: manager.__exit__(None, None, None))


def _hide_trace() -> Callable[[], None]:
    """Bỏ mã trace khỏi ngữ cảnh trong lúc gọi LLM. SDK của Anthropic tự gửi mã đang có tới nhà cung cấp."""
    from opentelemetry import context

    token = context.attach(context.Context())
    return lambda: context.detach(token)


def _open(client: Any, name: str, kind: str) -> tuple[Any, Any]:
    if name not in STEPS:
        raise ValueError("bước không có trong STEPS")
    manager = client.start_as_current_observation(name=name, as_type=kind)
    return manager, manager.__enter__()


def observed(
    name: str, result: Callable[[Any], Mapping[str, object]] | None = None
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Ghi mỗi lần gọi hàm thành một bước. `result` chọn trường cần ghi từ kết quả, không nhận tham số hàm."""

    def decorate(function: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(function)
        def run(*args: Any, **kwargs: Any) -> Any:
            if _client is None:
                return function(*args, **kwargs)
            with span(name) as step:
                value = function(*args, **kwargs)
                if step is not _OFF and result is not None:
                    step.note(**(_quietly(lambda: result(value)) or {}))
                return value

        return run

    return decorate


def fields_of(*names: str) -> Callable[[Any], dict[str, object]]:
    """Lấy các thuộc tính này từ kết quả. Danh sách chỉ được ghi số phần tử."""

    def read(result: Any) -> dict[str, object]:
        values = {name: getattr(result, name) for name in names}
        return {name: len(value) if hasattr(value, "__len__") else value for name, value in values.items()}

    return read


def note(**fields: object) -> None:
    """Thêm trường vào bước đang chạy."""
    _current.get().note(**fields)


def count(name: str) -> None:
    """Đếm thêm một lần ở bước đang chạy."""
    _current.get().count(name)


def fail(error: BaseException) -> None:
    """Đánh dấu bước đang chạy gặp lỗi khi nơi gọi tự xử lý ngoại lệ."""
    _current.get().fail(error)


def trace_id() -> str | None:
    """Mã trace của thao tác API đang chạy, để lưu cùng lượt chạy trong kho nội bộ."""
    client = _client
    if client is None or _current.get() is _OFF:
        return None
    return _quietly(lambda: client.get_current_trace_id())
