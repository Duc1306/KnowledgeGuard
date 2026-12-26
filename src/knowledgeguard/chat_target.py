"""Chatbot đích: nơi nhận câu hỏi kiểm thử và trả về câu trả lời kèm nguồn được dẫn.

`HttpTarget` hỏi chatbot thật của doanh nghiệp theo hợp đồng JSON trong `docs/KET-NOI-CHATBOT.md`.
Chatbot mẫu dùng kho của KnowledgeGuard nằm trong `chatbot.py`.
"""

import asyncio
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Literal, Protocol

import httpx2
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints, ValidationError

from knowledgeguard import observability
from knowledgeguard.llm_judge import Budget, BudgetExceeded
from knowledgeguard.outbound import ChatEndpoint
from knowledgeguard.privacy import mask, restore

TargetKind = Literal["sample", "http"]
CONTRACT = "1"
ASK_SECONDS = 30.0  # tính cả kết nối, chờ và nhận hết câu trả lời
MAX_REPLY_BYTES = 200_000


class TargetError(Exception):
    """Không lấy được câu trả lời hợp lệ. Thông báo không chép lại nội dung chatbot đích gửi về."""


@dataclass(frozen=True)
class Question:
    id: str
    question: str
    expected: str
    source: tuple[str, str] | None  # (mã tài liệu, vị trí)


@dataclass(frozen=True)
class SourceRef:
    doc_id: str
    version: str
    locator: str | None = None  # None khi chatbot chỉ biết tới mức tài liệu
    quote: str | None = None  # nguyên văn trong chỉ mục của chatbot, chỉ dùng để so, không lưu


@dataclass(frozen=True)
class TargetSetup:
    """Thiết lập của chatbot lúc trả lời, để biết hai lượt chạy có so được với nhau không."""

    model: str | None = None
    prompt_version: str | None = None
    retrieval: str | None = None
    index_version: str | None = None


@dataclass(frozen=True)
class TargetReply:
    """`answer` là None khi có `error`. `is_blocked` nghĩa là câu hỏi chưa được gửi đi."""

    answer: str | None = None
    cited: tuple[SourceRef, ...] = ()
    retrieved: tuple[SourceRef, ...] | None = None  # None khi chatbot không cho biết đã đọc những gì
    setup: TargetSetup = TargetSetup()
    error: str | None = None
    is_blocked: bool = False
    withheld: tuple[tuple[str, str], ...] = ()  # chunk_id và lý do, chỉ chatbot mẫu biết


class ChatTarget(Protocol):
    @property
    def kind(self) -> TargetKind: ...

    @property
    def name(self) -> str: ...

    def ask(self, question: Question, on: date) -> TargetReply:
        """Hỏi một câu, không kèm đáp án mong đợi. Lỗi nằm trong `error`, không ném ra ngoài."""
        ...


def _clean(value: object) -> object:
    """Bỏ ký tự điều khiển và ký tự đảo chiều chữ, rồi đưa dấu tiếng Việt về một dạng để so được."""
    if not isinstance(value, str):
        return value
    kept = (char for char in value if char in "\n\t" or unicodedata.category(char)[0] != "C")
    return unicodedata.normalize("NFC", "".join(kept)).strip()


def _text(limit: int) -> object:
    return Annotated[str, BeforeValidator(_clean), StringConstraints(min_length=1, max_length=limit)]


class _Source(BaseModel):
    model_config = ConfigDict(strict=True)

    doc_id: _text(80)
    version: _text(40)
    locator: _text(200) | None = None
    quote: _text(20_000) | None = None

    def as_ref(self) -> SourceRef:
        return SourceRef(self.doc_id, self.version, self.locator, self.quote)


class _Reply(BaseModel):
    model_config = ConfigDict(strict=True)  # trường lạ được bỏ qua

    answer: _text(8_000)
    sources: Annotated[list[_Source], Field(max_length=50)]
    retrieved: Annotated[list[_Source], Field(max_length=200)] | None = None
    model: _text(200) | None = None
    prompt_version: _text(200) | None = None
    retrieval: _text(200) | None = None
    index_version: _text(200) | None = None


@dataclass(frozen=True)
class HttpTarget:
    endpoint: ChatEndpoint
    key: str  # rỗng khi chatbot không cần khóa
    refusal: Callable[[Question], str | None]  # lý do chính sách không cho gửi câu hỏi này
    budget: Budget

    @property
    def kind(self) -> TargetKind:
        return "http"

    @property
    def name(self) -> str:
        return self.endpoint.name

    def ask(self, question: Question, on: date) -> TargetReply:
        if reason := self.refusal(question):
            return TargetReply(error=f"Chưa hỏi câu này, vì {reason}.", is_blocked=True)
        try:
            self.budget.reserve(0)
        except BudgetExceeded:
            return TargetReply(
                error="Chưa hỏi câu này, vì lượt chạy đã chạm giới hạn KG_MAX_CALLS hoặc KG_MAX_SECONDS.",
                is_blocked=True,
            )
        text, hidden = mask(question.question)
        body = {"contract": CONTRACT, "question": text, "as_of": on.isoformat()}
        with observability.span("kg.chat_target") as step:
            try:
                reply = _read(asyncio.run(self._post(body, min(ASK_SECONDS, self.budget.remaining_seconds))))
            except TargetError as error:
                step.fail(error)
                return TargetReply(error=str(error))
        return TargetReply(
            answer=restore(reply.answer, hidden),
            cited=tuple(source.as_ref() for source in reply.sources),
            retrieved=None if reply.retrieved is None else tuple(s.as_ref() for s in reply.retrieved),
            setup=TargetSetup(reply.model, reply.prompt_version, reply.retrieval, reply.index_version),
        )

    async def _post(self, body: dict[str, str], seconds: float) -> bytes:
        headers = {"Accept": "application/json", "Accept-Encoding": "identity"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        try:
            async with (
                asyncio.timeout(seconds),
                # Không đọc proxy hay .netrc của máy, để câu hỏi và khóa chỉ tới đúng địa chỉ đã cho phép.
                httpx2.AsyncClient(trust_env=False, follow_redirects=False, timeout=seconds) as client,
                client.stream("POST", self.endpoint.url, json=body, headers=headers) as response,
            ):
                _require_plain_ok(response)
                content = bytearray()
                async for part in response.aiter_raw():
                    content += part
                    if len(content) > MAX_REPLY_BYTES:
                        raise TargetError(
                            f"Chatbot đích trả về quá {MAX_REPLY_BYTES // 1000} KB nên bị ngắt."
                        )
                return bytes(content)
        except (TimeoutError, httpx2.TimeoutException) as error:
            raise TargetError(f"Chatbot đích không trả lời xong trong {seconds:.0f} giây.") from error
        except (httpx2.HTTPError, httpx2.InvalidURL) as error:
            raise TargetError(
                "Không kết nối được chatbot đích. Kiểm tra địa chỉ, chứng chỉ và mạng nội bộ."
            ) from error


def _require_plain_ok(response: httpx2.Response) -> None:
    status = response.status_code
    if 300 <= status < 400:
        raise TargetError(
            f"Chatbot đích chuyển hướng (mã {status}). KnowledgeGuard không đi theo. Khai báo địa chỉ cuối."
        )
    if status in (401, 403):
        raise TargetError(f"Chatbot đích từ chối (mã {status}). Kiểm tra KG_CHAT_TARGET_KEY.")
    if status != 200:
        raise TargetError(f"Chatbot đích báo lỗi (mã {status}). Xem nhật ký của chatbot.")
    if response.headers.get("content-encoding", "identity") != "identity":
        raise TargetError("Chatbot đích trả nội dung nén. Tắt nén cho đường dẫn này.")


def _read(content: bytes) -> _Reply:
    try:
        return _Reply.model_validate_json(content)
    except ValidationError as error:
        found = (".".join(map(str, item["loc"])) for item in error.errors(include_input=False))
        fields = ", ".join(list(dict.fromkeys(name for name in found if name))[:5])
        raise TargetError(
            f"Chatbot đích trả sai hợp đồng ở {fields or 'phần JSON'}. Xem docs/KET-NOI-CHATBOT.md."
        ) from None
