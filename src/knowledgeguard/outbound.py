"""Cổng duy nhất để nội dung tài liệu rời máy. Mặc định chặn, kể cả khi môi trường có khóa LLM.

Cổng kiểm tra hai điều: nhà cung cấp có nằm trong chính sách không, và từng tài liệu trong yêu cầu có được
gửi đi không. Yêu cầu không khai báo tài liệu nào nằm trong nó thì bị chặn.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from knowledgeguard.llm_judge import LLMClient, LLMReply, LLMRequest

CHATBOT = "chatbot"  # chatbot đích của doanh nghiệp, nhận câu hỏi kiểm thử
EMAIL = "email"  # máy chủ thư của doanh nghiệp, chỉ nhận mã vụ việc, hạn và liên kết
PROVIDERS = ("anthropic", "bedrock", "openai", CHATBOT, EMAIL)
OUTBOUND_ENV = "KG_OUTBOUND"
PROVIDERS_ENV = "KG_OUTBOUND_PROVIDERS"
CHAT_URL_ENV = "KG_CHAT_TARGET_URL"
CHAT_HOSTS_ENV = "KG_CHAT_TARGET_HOSTS"
CHAT_KEY_ENV = "KG_CHAT_TARGET_KEY"  # chỉ đọc lúc khởi động, không nằm trong Settings
SMTP_HOST_ENV = "KG_SMTP_HOST"
SMTP_PORT_ENV = "KG_SMTP_PORT"
SMTP_SECURITY_ENV = "KG_SMTP_SECURITY"
SMTP_USER_ENV = "KG_SMTP_USER"
SMTP_PASSWORD_ENV = "KG_SMTP_PASSWORD"  # chỉ đọc lúc khởi động, không nằm trong Settings
EMAIL_FROM_ENV = "KG_EMAIL_FROM"
EMAIL_DOMAINS_ENV = "KG_EMAIL_DOMAINS"
EMAIL_ENV = (
    SMTP_HOST_ENV,
    SMTP_PORT_ENV,
    SMTP_SECURITY_ENV,
    SMTP_USER_ENV,
    EMAIL_FROM_ENV,
    EMAIL_DOMAINS_ENV,
)
_SMTP_PORTS = {"starttls": 587, "tls": 465}  # không có lựa chọn nào gửi thư mà không mã hóa
_ADDRESS = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*@[A-Za-z0-9.-]+")
_DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}")
_THIS_MACHINE = ("localhost", "127.0.0.1", "::1")

DocRef = tuple[str, str]  # mã tài liệu và phiên bản


class OutboundBlocked(Exception):
    """Chính sách không cho gửi nội dung này. Phần bị chặn là chưa kiểm tra, không phải không có lỗi."""


class OutboundConfigError(Exception):
    """Biến môi trường về việc gửi ra ngoài có giá trị không hợp lệ."""


@dataclass(frozen=True)
class OutboundPolicy:
    providers: frozenset[str] = frozenset()  # rỗng nghĩa là không gửi đi đâu

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> OutboundPolicy:
        switch = env.get(OUTBOUND_ENV) or "off"
        if switch not in ("on", "off"):
            raise OutboundConfigError(f"{OUTBOUND_ENV} phải là on hoặc off, đang là '{switch}'")
        if switch == "off":
            return cls()
        named = frozenset(name.strip() for name in env.get(PROVIDERS_ENV, "").split(",") if name.strip())
        if not named or not named <= set(PROVIDERS):
            raise OutboundConfigError(
                f"{OUTBOUND_ENV}=on cần {PROVIDERS_ENV} ghi nhà cung cấp được phép, cách nhau bằng dấu phẩy."
                f" Chọn trong {', '.join(PROVIDERS)}, đang là '{env.get(PROVIDERS_ENV, '')}'"
            )
        return cls(named)

    @property
    def is_on(self) -> bool:
        return bool(self.providers)

    @property
    def allows_llm(self) -> bool:
        return bool(self.providers - {CHATBOT, EMAIL})

    def require(self, provider: str) -> None:
        if not self.is_on:
            raise OutboundBlocked(
                f"Việc gửi nội dung ra ngoài đang tắt. Đặt {OUTBOUND_ENV}=on và {PROVIDERS_ENV}={provider}"
                " nếu công ty cho phép gửi tài liệu tới nhà cung cấp này."
            )
        if provider not in self.providers:
            raise OutboundBlocked(
                f"Chính sách không cho gửi tới {provider}, chỉ cho {', '.join(sorted(self.providers))}."
                f" Đổi KG_LLM hoặc {PROVIDERS_ENV}."
            )


@dataclass(frozen=True)
class ChatEndpoint:
    """Địa chỉ chatbot đích. Không tạo được khi máy chủ nằm ngoài danh sách cho phép."""

    url: str
    allowed_hosts: frozenset[str]

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> ChatEndpoint | None:
        if not (url := env.get(CHAT_URL_ENV, "").strip()):
            return None
        hosts = (host.strip().lower() for host in env.get(CHAT_HOSTS_ENV, "").split(","))
        return cls(url, frozenset(host for host in hosts if host))

    def __post_init__(self) -> None:
        try:
            parts = urlsplit(self.url)
            host, _ = parts.hostname or "", parts.port  # cổng sai thì báo ngay ở đây
        except ValueError as error:
            raise OutboundConfigError(f"{CHAT_URL_ENV} không phải là một địa chỉ hợp lệ") from error
        has_extras = "@" in parts.netloc or parts.query or parts.fragment or re.search(r"[\s\\]", self.url)
        if not host or has_extras:
            raise OutboundConfigError(
                f"{CHAT_URL_ENV} chỉ ghi máy chủ và đường dẫn, không kèm tài khoản hay tham số."
                f" Đặt khóa ở {CHAT_KEY_ENV}"
            )
        if parts.scheme != "https" and not (parts.scheme == "http" and host in _THIS_MACHINE):
            raise OutboundConfigError(f"{CHAT_URL_ENV} phải dùng https, trừ khi chatbot chạy trên máy này")
        if self.host not in self.allowed_hosts:
            raise OutboundConfigError(
                f"{CHAT_URL_ENV} trỏ tới {self.host}, máy chủ này chưa nằm trong {CHAT_HOSTS_ENV}."
                " Thêm vào nếu công ty cho phép gửi câu hỏi kiểm thử tới đó"
            )

    @property
    def host(self) -> str:
        """Tên máy chủ, kèm cổng khi cổng khác mặc định. Danh sách cho phép ghi theo đúng dạng này."""
        parts = urlsplit(self.url)
        host = f"[{parts.hostname}]" if ":" in (parts.hostname or "") else parts.hostname
        is_default = parts.port in (None, 443 if parts.scheme == "https" else 80)
        return f"{host}" if is_default else f"{host}:{parts.port}"

    @property
    def name(self) -> str:
        """Tên hiển thị, cũng là cách nhận ra cùng một chatbot giữa hai lượt chạy."""
        return self.host + urlsplit(self.url).path.rstrip("/")


@dataclass(frozen=True)
class SmtpEndpoint:
    """Máy chủ thư và các tên miền được nhận thông báo. Kết nối luôn phải mã hóa."""

    host: str
    port: int
    security: str
    user: str
    sender: str
    domains: frozenset[str]

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> SmtpEndpoint | None:
        if not (host := env.get(SMTP_HOST_ENV, "").strip()):
            return None
        security = env.get(SMTP_SECURITY_ENV) or "starttls"
        if security not in _SMTP_PORTS:
            raise OutboundConfigError(
                f"{SMTP_SECURITY_ENV} phải là {' hoặc '.join(_SMTP_PORTS)}, đang là '{security}'. Thư luôn"
                " phải được mã hóa khi gửi"
            )
        port = env.get(SMTP_PORT_ENV) or str(_SMTP_PORTS[security])
        if not port.isascii() or not port.isdigit() or not 0 < int(port) < 65536:
            raise OutboundConfigError(f"{SMTP_PORT_ENV} phải là số cổng, đang là '{port}'")
        domains = (name.strip().lower() for name in env.get(EMAIL_DOMAINS_ENV, "").split(","))
        user, sender = env.get(SMTP_USER_ENV, "").strip(), env.get(EMAIL_FROM_ENV, "").strip()
        return cls(host, int(port), security, user, sender, frozenset(name for name in domains if name))

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[A-Za-z0-9.-]+|[0-9a-fA-F:]+", self.host):
            raise OutboundConfigError(f"{SMTP_HOST_ENV} chỉ ghi tên máy chủ, đang là '{self.host}'")
        if not _ADDRESS.fullmatch(self.sender):
            raise OutboundConfigError(f"{EMAIL_FROM_ENV} phải là một địa chỉ email, đang là '{self.sender}'")
        if not self.domains or not all(map(_DOMAIN.fullmatch, self.domains)):
            raise OutboundConfigError(
                f"{EMAIL_DOMAINS_ENV} phải ghi các tên miền được nhận thư, cách nhau bằng dấu phẩy, ví dụ"
                f" congty.vn. Đang là '{', '.join(sorted(self.domains))}'"
            )

    def allows(self, address: str) -> bool:
        """So đúng cả tên miền, nên tên miền con phải được ghi riêng."""
        return address.rpartition("@")[2].lower() in self.domains


class OutboundGate:
    """Bọc một LLMClient. `refusal` trả về lý do không được gửi một phiên bản tài liệu, hoặc None.

    `refusal` được hỏi lại ở mỗi yêu cầu, nên đổi quyền giữa một lượt quét có hiệu lực ngay.
    """

    def __init__(self, inner: LLMClient, refusal: Callable[[str, str], str | None]) -> None:
        self._inner = inner
        self._refusal = refusal
        self.model = inner.model
        self.service: str | None = getattr(inner, "service", None)  # LLM giả trong test không có tên này
        self.max_tokens = inner.max_tokens

    def refusal(self, sources: Iterable[DocRef]) -> str | None:
        reasons = [reason for ref in sorted(set(sources)) if (reason := self._refusal(*ref))]
        return "; ".join(dict.fromkeys(reasons)) or None

    def complete(self, request: LLMRequest) -> LLMReply:
        if request.sources is None:
            raise OutboundBlocked("yêu cầu không ghi nội dung lấy từ tài liệu nào")
        if reason := self.refusal(request.sources):
            raise OutboundBlocked(reason)
        return self._inner.complete(request)


def refusal(client: LLMClient, sources: Iterable[DocRef]) -> str | None:
    """Lý do cổng không cho gửi `sources`. Hỏi trước khi đọc câu trả lời đã lưu và giữ ngân sách."""
    return client.refusal(sources) if isinstance(client, OutboundGate) else None
