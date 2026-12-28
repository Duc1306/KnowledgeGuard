"""API FastAPI cho giao diện, theo `docs/delivery-plan/api.md`.

Chạy: uvicorn knowledgeguard.api:app
"""

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import tempfile
import threading
from collections import Counter
from collections.abc import AsyncIterator, Iterable, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import asdict, replace
from datetime import UTC, date
from functools import cache
from itertools import count
from math import inf
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote as url_quote
from urllib.parse import unquote

import numpy as np
from fastapi import APIRouter, Depends, FastAPI, File, Form, Header, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field, StringConstraints, ValidationError
from starlette.exceptions import HTTPException

from knowledgeguard import (
    accounts_api,
    chat_sync,
    chatbot,
    departments,
    deployment,
    observability,
    pipeline,
    report,
)
from knowledgeguard.access import DECIDERS, EDITORS, Viewer
from knowledgeguard.accounts import Account, Accounts
from knowledgeguard.audit import AuditResult, audit
from knowledgeguard.case_store import CaseLink, LinkState
from knowledgeguard.cases import (
    UPCOMING,
    CaseBook,
    CaseState,
    evidence_mark,
    is_same_evidence,
    newer_versions,
)
from knowledgeguard.chat_target import ChatTarget, HttpTarget, Question, TargetKind
from knowledgeguard.coverage import Unread, coverage_of, unproven, unread
from knowledgeguard.docx_fix import tracked_fix
from knowledgeguard.drafts import Channel, channel_from
from knowledgeguard.errors import ApiError
from knowledgeguard.errors import forbidden as _forbidden
from knowledgeguard.follow_up import follow_up
from knowledgeguard.gaps import describe, outdated
from knowledgeguard.index_cache import IndexCache
from knowledgeguard.ingest import (
    NEEDS_META,
    IngestError,
    Role,
    is_outdated,
    meta_text,
    parse_dir,
    parse_file,
    reads_differently,
)
from knowledgeguard.jobs import Job, Jobs
from knowledgeguard.judge_config import RULES_VERSION, JudgeConfig
from knowledgeguard.llm_judge import (
    Budget,
    JudgeError,
    LLMClient,
    LLMJudge,
    MissingAPIKeyError,
    client_from_env,
    prompt_hash,
)
from knowledgeguard.models import (
    TOP_K,
    Alert,
    AlertStatus,
    Chunk,
    DocVersion,
    Judge,
    Label,
    Observation,
    ParsedDoc,
)
from knowledgeguard.ocr import OcrEngine, OcrError, find_tesseract
from knowledgeguard.outbound import CHAT_KEY_ENV, CHATBOT, OutboundBlocked, OutboundGate
from knowledgeguard.outbound_control import Clock, MeteredBudget, OutboundSwitch, SpendLog, utc_now
from knowledgeguard.outbox import Outbox
from knowledgeguard.pipeline import Lineage, PairOutcome
from knowledgeguard.retrieve import FastEmbedder, RetrievalError, Retriever
from knowledgeguard.rules_judge import RulesJudge
from knowledgeguard.settings import Settings, SettingsError
from knowledgeguard.store import Decision, Store, StoreError, SyncTask
from knowledgeguard.sync_questions import RequiredQuestion
from knowledgeguard.tasks import Board, Desk

OUTBOUND_STOPPED = "HR đã dừng việc gửi nội dung ra ngoài"
HIDDEN_REASON = "Nội dung bị ẩn vì vai trò này không được xem đủ các nguồn."
ELSEWHERE_UNREAD = "Tài liệu của phòng ban khác còn phần chưa đọc được, nên chưa đối chiếu hết."
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MULTIPART_OVERHEAD = 10_000


DECISION_STATUS = {
    "approve": AlertStatus.APPROVED,
    "exception": AlertStatus.EXCEPTION,
    "verify": AlertStatus.VERIFYING,
}
DECISION_NAME = {status: name for name, status in DECISION_STATUS.items()}


def _viewer(
    request: Request, x_kg_user: Annotated[str, Header()] = "", x_kg_role: Annotated[str, Header()] = ""
) -> Viewer:
    service = _service(request)
    if service.settings.auth == "password":
        return service.account_viewer(accounts_api.current_account(request))
    if x_kg_role not in set(Role):
        raise _forbidden(f"Thiếu header X-KG-Role hợp lệ. Dùng một trong {', '.join(Role)}.")
    user = unquote(x_kg_user).strip()
    # Vai xem thử mang tên chính đơn vị phụ trách.
    return Viewer(user, Role(x_kg_role), user, service.store, service.holds_unclassified)


ViewerDep = Annotated[Viewer, Depends(_viewer)]


# Chặn ngày quá xa, vì hạn xử lý được tính bằng cách cộng thêm ngày làm việc.
AsOf = Annotated[date, Field(ge=date(1900, 1, 1), le=date(2999, 12, 31))]


class DocumentMeta(BaseModel):
    """Thông tin người dùng nhập khi file không tự ghi được, như Word và PDF."""

    doc_id: str = Field(min_length=1, max_length=80)
    version: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=1, max_length=300)
    owner: str = Field(min_length=1, max_length=200)
    effective_from: AsOf
    effective_to: AsOf | None = None
    supersedes: str = Field(default="", max_length=80)
    visible_to: list[Role] = Field(min_length=1)

    def as_text(self) -> str:
        return meta_text(
            {
                "id": self.doc_id,
                "version": self.version,
                "title": self.title,
                "owner": self.owner,
                "status": "published",
                "effective_from": self.effective_from.isoformat(),
                "effective_to": self.effective_to.isoformat() if self.effective_to else "",
                "supersedes": self.supersedes,
                "visible_to": ", ".join(dict.fromkeys(self.visible_to)),
            }
        )


class ScanRequest(BaseModel):
    doc_id: str
    as_of: AsOf


class AuditRequest(BaseModel):
    as_of: AsOf


class AuthorityRequest(BaseModel):
    confirmed: bool


class AccessRequest(BaseModel):
    visible_to: list[Role] = Field(min_length=1)
    local_only: bool | None = None  # None là không chọn, khi đó theo người được xem


class DepartmentRequest(BaseModel):
    department: str
    shared_with: list[str]


class ReadingConfirmationRequest(BaseModel):
    confirmed: bool = True  # False để rút lại xác nhận trước đó
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class EvaluateRequest(BaseModel):
    as_of: AsOf


class DecisionRequest(BaseModel):
    decision: Literal["approve", "exception", "verify"]
    note: str = Field(default="", max_length=2000)
    evidence: str | None = Field(default=None, max_length=64)  # `Alert.evidence` mà người duyệt đang xem
    # Chỉ dùng khi đánh dấu ngoại lệ.
    scope: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    basis: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    expires_on: AsOf | None = None  # ngày cuối cùng ngoại lệ còn giá trị


class LinkRequest(BaseModel):
    other_id: str = Field(max_length=80)
    same: bool  # True để gộp, False để giữ riêng hoặc tách ra


class ChatRequest(BaseModel):
    as_of: AsOf
    stage: chatbot.Stage
    target: TargetKind = "sample"


class AskRequest(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class ReviewRequest(BaseModel):
    correct: bool
    note: str = Field(default="", max_length=2000)


class WaiverRequest(BaseModel):
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    close_task: bool = False  # đồng ý đóng việc khi đây là câu cuối cùng


class CachedEmbedder:
    """Nhớ vector theo văn bản, để lập lại chỉ mục cho ngày khác không phải tính lại."""

    def __init__(self, inner: FastEmbedder) -> None:
        self._inner = inner
        self.model_name = inner.model_name
        self._vectors: dict[str, np.ndarray] = {}

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        missing = [text for text in dict.fromkeys(texts) if text not in self._vectors]
        if missing:
            self._vectors.update(zip(missing, self._inner.embed(missing), strict=True))
        return np.array([self._vectors[text] for text in texts])


class Service:
    """Kho, cấu hình và cách trình bày dữ liệu theo quyền của người xem."""

    def __init__(
        self,
        settings: Settings,
        store: Store,
        client: LLMClient | None,
        embedder: CachedEmbedder | None,
        accounts: Accounts | None,
        clock: Clock = utc_now,
    ) -> None:
        self.settings = settings
        self.store = store
        self.client = client
        self.embedder = embedder
        self.indexes = IndexCache()  # chỉ mục của cả kho. Tìm trong phạm vi hẹp hơn cần một IndexCache riêng
        self.chat_key = ""  # khóa của chatbot đích
        self.ocr: OcrEngine | None = None
        self.draft_channel: Channel | None = None  # nơi nhận bản nháp đã duyệt
        self.accounts = accounts  # None khi chạy bản demo, nơi người dùng tự chọn vai
        self._id_key = secrets.token_bytes(16)
        self.writing = threading.Lock()  # mỗi lúc chỉ một lượt tải lên, quét hoặc nạp lại kho
        self.clock = clock
        self.jobs = Jobs(store, clock)
        self.spending = SpendLog(store, settings.max_usd_per_day, clock)
        self.switch = OutboundSwitch(store, clock)
        self.outbox = Outbox(store, clock)
        self.desk = Desk(self)

    @property
    def today(self) -> date:
        return self.settings.today or date.today()

    @property
    def holds_unclassified(self) -> bool:
        """Kho thật giữ tài liệu chưa ghi ai được xem trong vùng chờ. Kho demo thì mọi vai đều xem được."""
        return self.settings.auth == "password"

    def budget(self) -> Budget:
        limits = self.settings
        return MeteredBudget(limits.max_calls, limits.max_usd, limits.max_seconds, self.spending)

    def job_budget(self, job: Job) -> MeteredBudget:
        """Như `budget`, nhớ phần đã dùng trước khi khởi động lại.

        Không giới hạn thời gian, vì tác vụ nền không bắt ai phải chờ.
        """
        limits, spent = self.settings, self.spending.of_job(job.job_id, job.budget_from)
        return MeteredBudget(limits.max_calls, limits.max_usd, inf, self.spending, job.job_id, spent)

    def job_viewer(self, job: Job) -> Viewer:
        """Quyền hiện tại của người yêu cầu, đọc lại mỗi lần gọi."""
        who = job.requester
        if self.accounts is None:
            return Viewer(who.name, who.role, who.name, self.store, self.holds_unclassified)
        if who.account is None:  # do hệ thống tự xếp, chỉ có quyền ở phòng ban giữ tài liệu của tác vụ
            home = self.store.department_of(job.doc_id or "")
            return Viewer(
                who.name, who.role, "", self.store, self.holds_unclassified, self.advice, department=home
            )
        account = next((found for found in self.accounts.all() if found.username == who.account), None)
        if account is None or not account.active:
            raise _forbidden(f"Tài khoản {who.account} đã bị khóa nên tác vụ của họ dừng lại.")
        return replace(self.account_viewer(account), user=who.name)

    def directory(self) -> list[Account] | None:
        """Mọi tài khoản, None ở bản demo. Đọc qua kết nối của kho để dùng được khi đang giữ giao dịch."""
        return self.accounts.all(self.store.rows) if self.accounts else None

    def account_viewer(self, account: Account) -> Viewer:
        """Quyền của một tài khoản. Tên hiển thị có thể trùng, nên lịch sử ghi thêm tên đăng nhập."""
        return Viewer(
            f"{account.display_name} ({account.username})",
            account.role,
            account.unit,
            self.store,
            self.holds_unclassified,
            self.advice,
            account.department,
            account.is_admin,
            account.username,
        )

    @property
    def advice(self) -> str:
        """Người đã đăng nhập xin thêm quyền ở đâu."""
        who = "HR" if self.store.default_department is None else "người phân xử của phòng ban bạn"
        return f"Liên hệ {who} nếu bạn cần quyền này."

    def judge(self, budget: Budget) -> Judge:
        if self.settings.judge == "llm" and self.client is not None:
            return LLMJudge(self.client, budget, self.store)
        return RulesJudge()

    def judge_config(self) -> JudgeConfig:
        """Cấu hình đang tạo ra kết luận, để tác vụ nền biết khi nào nó đã đổi."""
        judge = self.judge(self.budget())
        is_llm = isinstance(judge, LLMJudge)
        return JudgeConfig(
            judge=judge.name,
            provider=self.client.service if is_llm and self.client else None,
            model=judge.model if is_llm else None,
            prompt=prompt_hash(judge.name),
            rules=RULES_VERSION,
            embeddings=self.embedder.model_name if self.embedder else None,
            page_size=TOP_K,
            max_candidates=pipeline.MAX_CANDIDATES,
        )

    def retriever(self, as_of: date) -> Retriever:
        return pipeline.build_retriever(self.store, as_of, self.embedder, self.indexes)

    def document_of(self, chunk: Chunk) -> DocVersion:
        return self.version(chunk.doc_id, chunk.version)

    def version(self, doc_id: str, version: str) -> DocVersion:
        doc = self.store.get_version(doc_id, version)
        if doc is None:
            raise ApiError(
                404, "not_found", f"Không có {doc_id} {version}. Mở kho tài liệu để chọn bản khác."
            )
        return doc

    def version_for(self, doc_id: str, version: str, viewer: Viewer) -> DocVersion:
        """Như `version`, nhưng không cho người ngoài phòng ban dò xem tài liệu có những phiên bản nào."""
        current = self.store.current_version(doc_id)
        if current is not None and not viewer.reaches(doc_id):
            viewer.require_read(current)
        return self.version(doc_id, version)

    def current(self, doc_id: str) -> DocVersion:
        doc = self.store.current_version(doc_id)
        if doc is None:
            raise ApiError(404, "not_found", f"Không có tài liệu {doc_id}. Tải tài liệu lên trước.")
        return doc

    def alert(self, alert_id: str) -> Alert:
        alert = self.store.get_alert(alert_id)
        if alert is None:
            raise _no_alert(alert_id)
        return alert

    def alert_for(self, alert_id: str, viewer: Viewer) -> Alert:
        """Cảnh báo giữa hai tài liệu của phòng ban khác được trả lời như cảnh báo không tồn tại."""
        alert = self.alert(alert_id)
        if not viewer.may_see(alert):
            raise _no_alert(alert_id)
        return alert

    def decidable_alert(self, alert_id: str, viewer: Viewer) -> Alert:
        alert = self.readable_alert(alert_id, viewer)
        viewer.require_decide(alert)
        return alert

    def cases(self) -> CaseBook:
        """Mọi vụ việc, sau khi đã tính tới ngày hôm nay. Gọi trước khi đọc hoặc quyết định cảnh báo."""
        book = pipeline.refresh_cases(self.store, self.today)
        self.desk.escalate(book)
        return book

    def withdrawn_side(self, alert: Alert) -> DocVersion | None:
        """Bên có bản đáng lẽ đang áp dụng đã bị xóa khỏi kho nguồn, nên chưa biết giờ theo bản nào."""
        on = max(self.today, alert.as_of)
        sides = (pipeline.lost_version(self.store, c.doc_id, on) for c in (alert.source, alert.target))
        return next((doc for doc in sides if doc), None)

    def require_not_withdrawn(self, alert: Alert) -> None:
        if doc := self.withdrawn_side(alert):
            raise ApiError(
                409,
                "blocked",
                f"{doc.doc_id} đã bị thu hồi khỏi kho nguồn, nên chưa đồng ý sửa hay đưa bản nháp ra được."
                f" Hỏi {doc.owner} về bản đang dùng.",
            )

    def require_current(self, alert: Alert, mark: str | None, viewer: Viewer) -> None:
        """Chặn quyết định dựa trên bằng chứng đã đổi. Gọi trong cùng giao dịch với việc ghi quyết định."""
        for newer in newer_versions(self.store, alert, self.today, self.store.versions_in_force):
            old, doc = newer.old, newer.doc
            advice = (
                f"Kiểm tra lại cảnh báo của {doc.doc_id}"
                if newer.side == "target"
                else f"Quét kho theo {doc.doc_id}"
            )
            raise ApiError(
                409,
                "evidence_changed",
                f"{doc.doc_id} {_version_name(doc, viewer)} đang áp dụng thay cho {old.doc_id} {old.version}"
                " mà cảnh báo này"
                f" trích, nên quyết định chưa được ghi. {advice}, rồi quyết định trên kết quả mới.",
            )
        if not is_same_evidence(self.store, alert, mark):
            raise ApiError(
                409,
                "evidence_changed",
                "Bằng chứng của cảnh báo này đã đổi sau khi bạn mở, nên quyết định chưa được ghi. Tải lại"
                " cảnh báo, đọc phần mới rồi quyết định.",
            )

    def readable_alert(self, alert_id: str, viewer: Viewer) -> Alert:
        alert = self.alert_for(alert_id, viewer)
        viewer.require_read(*self.alert_evidence(Lineage(self.store), alert))
        return alert

    def outbound_refusal(self, doc_id: str, version: str) -> str | None:
        """Lý do không được gửi tài liệu này cho LLM. Đọc từ kho mỗi lần, nên đổi quyền có hiệu lực ngay."""
        if self.switch.is_stopped:
            return OUTBOUND_STOPPED
        doc = self.store.get_version(doc_id, version)
        if doc is None:
            return f"kho không có {doc_id} {version}"
        if self.store.is_withdrawn(doc):
            return f"{doc_id} {version} đã bị thu hồi khỏi kho nguồn nên không được gửi ra ngoài"
        if self.holds_unclassified and not doc.visible_to:
            return f"{doc_id} {version} đang chờ phân loại ai được xem nên không được gửi ra ngoài"
        if self.store.is_local_only(doc_id):
            return f"{doc_id} không gửi ra ngoài, vì bị giới hạn người xem hoặc đã được đánh dấu"
        return None

    def question_refusal(self, question: Question) -> str | None:
        """Lý do không được gửi một câu hỏi kiểm thử. Câu hỏi được coi như nội dung của nguồn mong đợi."""
        if self.switch.is_stopped:  # hỏi trước, vì câu không có nguồn mong đợi vẫn là nội dung gửi đi
            return OUTBOUND_STOPPED
        doc = self.store.current_version(question.source[0]) if question.source else None
        return self.outbound_refusal(doc.doc_id, doc.version) if doc else None

    def http_target_problem(self) -> str | None:
        """Lý do chưa hỏi được chatbot đích đã khai báo."""
        try:
            self.settings.outbound.require(CHATBOT)
        except OutboundBlocked:
            return (
                "Chính sách chưa cho gửi câu hỏi tới chatbot đích. Đặt KG_OUTBOUND=on và thêm chatbot vào"
                " KG_OUTBOUND_PROVIDERS nếu công ty cho phép."
            )
        return None

    def sample_chatbot(self) -> chatbot.SampleTarget:
        reason = chatbot.NO_KEY if self.settings.outbound.allows_llm else chatbot.OUTBOUND_OFF
        search = "hybrid" if self.embedder else "keyword"
        return chatbot.SampleTarget(
            self.store, self.retriever, chatbot.Chatbot(self.client, self.budget(), reason), search
        )

    def chat_target(self, kind: TargetKind) -> ChatTarget:
        if kind == "sample":
            return self.sample_chatbot()
        if self.settings.chat_endpoint is None:
            raise ApiError(
                409, "chat_target_off", "Chưa khai báo chatbot đích. Làm theo docs/KET-NOI-CHATBOT.md."
            )
        if problem := self.http_target_problem():
            raise ApiError(409, "outbound_blocked", problem)
        return HttpTarget(self.settings.chat_endpoint, self.chat_key, self.question_refusal, self.budget())

    def evidence(self, lineage: Lineage, source: Chunk, target: Chunk) -> list[DocVersion]:
        """Các tài liệu mà phần giải thích của một cặp có thể nhắc lại, gồm cả điều khoản cũ."""
        superseded = lineage.superseded(source)
        return [self.document_of(chunk) for chunk in (source, target, superseded) if chunk]

    def alert_evidence(self, lineage: Lineage, alert: Alert | Observation) -> list[DocVersion]:
        """Như `evidence`, thêm tài liệu đã đọc thêm và bản chính sách đã bỏ điều khoản nguồn.

        Lý do cảnh báo có thể nhắc lại nội dung của chúng.
        """
        dropped_by = lineage.dropped_by(alert.source, alert.as_of)
        read = [self.version(*ref) for ref in alert.read_docs]
        own = self.evidence(lineage, alert.source, alert.target)
        return [*own, *read, *([dropped_by] if dropped_by else [])]

    def document_view(self, doc: DocVersion, viewer: Viewer) -> dict[str, Any]:
        readable = viewer.can_read(doc)
        return {
            "doc_id": doc.doc_id,
            "version": doc.version,
            "title": doc.title if readable else doc.doc_id,
            "owner": doc.owner,
            "status": doc.status,
            "effective_from": doc.effective_from,
            "effective_to": doc.effective_to,
            "supersedes": doc.supersedes,
            "confirmed": self.store.is_authoritative(doc.doc_id, doc.version),
            "can_confirm": readable and viewer.may_confirm(doc),
            "can_update": readable and viewer.may_update(doc.doc_id),
            "withdrawn": self.store.is_withdrawn(doc),
            "awaiting_classification": viewer.awaits_classification(doc),
            "local_only": self.store.is_local_only(doc.doc_id),
            "access_changes": [
                asdict(change) for change in self.store.access_changes(doc.doc_id, doc.version)
            ]
            if readable
            else [],
            "authority_changes": [
                asdict(change) for change in self.store.authority_changes(doc.doc_id, doc.version)
            ]
            if readable
            else [],
            "reading": self.reading_view(doc) if readable else None,
            "can_confirm_reading": readable and self.may_confirm_reading(doc, viewer),
            "versions": [version.version for version in self.store.versions(doc.doc_id)],
            "visible_to": _shown_readers(doc, viewer) if readable else None,
            "readable": readable,
            "department": self.department_view(doc, viewer) if readable else None,
        }

    def department_view(self, doc: DocVersion, viewer: Viewer) -> dict[str, Any] | None:
        """Phòng ban giữ tài liệu và nơi được chia sẻ. None khi kho không chia phòng ban."""
        if self.store.default_department is None:
            return None
        return {
            "name": self.store.department_of(doc.doc_id),
            "shared_with": self.store.shared_with(doc.doc_id),
            "can_share": viewer.may_change_access(doc),
            "can_move": viewer.may_move(doc),
            "changes": [asdict(change) for change in self.store.department_changes(doc.doc_id)],
        }

    def documents_for(self, viewer: Viewer) -> list[DocVersion]:
        """Bản hiện tại của mọi tài liệu, trừ tài liệu của phòng ban khác chưa được chia sẻ."""
        return [doc for doc in self.store.list_documents() if viewer.reaches(doc.doc_id)]

    def may_confirm_reading(self, doc: DocVersion, viewer: Viewer) -> bool:
        """Được xác nhận khi còn phần thiếu, hoặc rút lại khi đã xác nhận."""
        coverage = coverage_of(self.store, doc)
        is_open = coverage.needs_review or coverage.is_confirmed
        return is_open and viewer.may_update(doc.doc_id)

    def reading_view(self, doc: DocVersion) -> dict[str, Any]:
        coverage = coverage_of(self.store, doc)
        reading = coverage.reading
        return {
            "status": coverage.status,
            "needs_review": coverage.needs_review,
            "parser": reading.parser if reading else None,
            "outdated": reading is not None and is_outdated(reading.parser),
            "pages": reading.pages if reading else None,
            "blocks": reading.blocks if reading else None,
            "gaps": [asdict(gap) for gap in reading.gaps] if reading else [],
            "confirmed": coverage.is_confirmed,
            "history": [asdict(change) for change in coverage.history],
        }

    def unread_views(self, items: Iterable[Unread], viewer: Viewer) -> list[dict[str, Any]]:
        hidden = "Có phần chưa đọc được. Chi tiết bị ẩn vì bạn không được xem tài liệu này."
        return [
            {
                "document": self.document_view(item.doc, viewer),
                "reason": item.reason if viewer.can_read(item.doc) else hidden,
            }
            for item in items
            if viewer.reaches(item.doc.doc_id)
        ]

    def alert_unread(self, alert: Alert) -> tuple[Unread, ...]:
        """Phần chưa đọc được của hai bản trong cảnh báo và của bản mới hơn đang chờ để đóng cảnh báo."""
        compared = [self.document_of(chunk) for chunk in (alert.source, alert.target)]
        newer = [doc for doc in (self.current(old.doc_id) for old in compared) if doc not in compared]
        if alert.status not in pipeline.OPEN_STATUSES:
            newer = []
        waiting = [item for doc in newer for item in unproven(self.store, doc)]
        repeated = {item.doc.doc_id for item in waiting}  # bản mới còn thiếu thì không nhắc lại bản cũ
        return (*(item for item in unread(self.store, compared) if item.doc.doc_id not in repeated), *waiting)

    def passage_view(self, chunk: Chunk, viewer: Viewer, hidden: bool = False) -> dict[str, Any]:
        """Đoạn bị ẩn chỉ giữ mã tài liệu, người phụ trách và một mã thay thế không đoán được."""
        doc = self.document_of(chunk)
        view = {
            "chunk_id": chunk.chunk_id,
            "doc_id": chunk.doc_id,
            "version": chunk.version,
            "title": doc.title,
            "owner": doc.owner,
            "locator": chunk.locator,
            "heading": chunk.heading,
            "quote": chunk.quote,
            "status": doc.status,
            "effective_from": doc.effective_from,
            "effective_to": doc.effective_to,
        }
        if not hidden and viewer.can_read(doc):
            return view
        shown = {"chunk_id": self._opaque_id(chunk), "doc_id": doc.doc_id, "owner": doc.owner}
        return dict.fromkeys(view) | shown

    def _opaque_id(self, chunk: Chunk) -> str:
        """Ổn định trong một lần chạy máy chủ. Có khóa bí mật để không dò ngược được vị trí."""
        digest = hmac.new(self._id_key, chunk.chunk_id.encode(), hashlib.sha256).hexdigest()
        return f"hidden-{digest[:16]}"

    def alert_views(self, alerts: Iterable[Alert], viewer: Viewer) -> list[dict[str, Any]]:
        lineage, case_ids = Lineage(self.store), self.store.case_ids_of_alerts()
        board = self.desk.board(lineage)
        return [
            self._alert_view(alert, viewer, lineage, case_ids, board)
            for alert in alerts
            if viewer.may_see(alert)
        ]

    def alert_view(self, alert: Alert, viewer: Viewer) -> dict[str, Any]:
        [view] = self.alert_views([alert], viewer)
        return view

    def _alert_view(
        self, alert: Alert, viewer: Viewer, lineage: Lineage, case_ids: dict[str, str], board: Board
    ) -> dict[str, Any]:
        hidden = not all(map(viewer.can_read, board.evidence(alert)))
        superseded = lineage.superseded(alert.source)
        overdue = alert.due_on < self.today and alert.status in pipeline.OPEN_STATUSES
        verdict = alert.verdict
        can_decide = not hidden and viewer.may_decide(alert)
        task = board.task(alert, case_ids.get(alert.alert_id))
        return {
            "alert_id": alert.alert_id,
            "case_id": case_ids.get(alert.alert_id),
            "evidence": None if hidden else evidence_mark(alert),
            "outdated": [
                {
                    "side": newer.side,
                    "doc_id": newer.doc.doc_id,
                    "version": _version_name(newer.doc, viewer),
                }
                for newer in newer_versions(self.store, alert, self.today, lineage.in_force)
            ],
            "label": verdict.label,
            "as_of": alert.as_of,
            "status": alert.status,
            "assignee": board.shown_name(task, alert, hidden),
            "task": board.view(task, alert, viewer, hidden),
            "due_on": alert.due_on,
            "overdue": overdue,
            "judge": alert.judge,
            "hidden": hidden,
            "reason": None if hidden else verdict.reason,
            "question": None if hidden else verdict.question,
            "ask": None if hidden else verdict.ask,
            "proposed_text": None if hidden else verdict.proposed_text,
            "problems": [] if hidden else list(alert.problems),
            "can_decide": can_decide,
            "can_approve": alert.can_approve and can_decide and self.withdrawn_side(alert) is None,
            "source": self.passage_view(alert.source, viewer, hidden),
            "source_official": lineage.is_official(self.document_of(alert.source)),
            "target": self.passage_view(alert.target, viewer, hidden),
            "superseded": self.passage_view(superseded, viewer, hidden) if superseded else None,
            "unread": [] if hidden else self.unread_views(self.alert_unread(alert), viewer),
            "decisions": [
                _decision_view(decision, hidden) for decision in self.store.decisions(alert.alert_id)
            ],
        }

    def case_views(self, book: CaseBook, states: Iterable[CaseState], viewer: Viewer) -> list[dict[str, Any]]:
        lineage, case_ids = Lineage(self.store), self.store.case_ids_of_alerts()
        links, board = self.store.case_links(), self.desk.board(lineage)
        views = [self._case_view(book, state, links, viewer, lineage, case_ids, board) for state in states]

        def order(view: dict[str, Any]) -> tuple[date, date, str]:
            name = view["alert"]["alert_id"] if view["alert"] else view["case_id"]
            return view["due_on"] or date.max, view["applies_from"] or date.max, name

        return sorted(views, key=order)

    def _case_view(
        self,
        book: CaseBook,
        state: CaseState,
        links: list[CaseLink],
        viewer: Viewer,
        lineage: Lineage,
        case_ids: dict[str, str],
        board: Board,
    ) -> dict[str, Any]:
        """Một dòng của hàng chờ. Bằng chứng lấy từ cảnh báo đại diện, hoặc từ lần quan sát gần nhất."""
        shown = self.shown_in(state)
        alert = shown if isinstance(shown, Alert) else None
        view = self._alert_view(alert, viewer, lineage, case_ids, board) if alert else None
        hidden = view["hidden"] if view else self._is_hidden(shown, viewer, lineage)
        facts, starts = state.case.facts, None if alert else state.last.applies_from
        continued = book.get(state.case.continued_in) if state.case.continued_in else None
        task = view["task"] if view else board.view(board.task(shown, None), shown, viewer, hidden)
        is_source_known = viewer.reaches(shown.source.doc_id)  # ngày hiệu lực không thuộc phần được chia sẻ
        return {
            "case_id": state.case_id,
            "status": state.status,
            "label": shown.verdict.label,
            "as_of": shown.as_of,
            "applies_from": starts,
            "needs_check": starts is not None and starts <= self.today,
            "assignee": view["assignee"] if view else self.document_of(shown.target).owner,
            "task": task,
            "due_on": view["due_on"] if view else None,
            "overdue": view["overdue"] if view else False,
            "hidden": hidden,
            "reason": None if hidden else shown.verdict.reason,
            "policy": facts.policy,
            "scope": None if hidden else facts.scope,
            "period_from": facts.period_from if is_source_known else None,
            "period_to": facts.period_to if is_source_known else None,
            "source": self.passage_view(shown.source, viewer, hidden),
            "target": self.passage_view(shown.target, viewer, hidden),
            "alert": view,
            "observations": sum(seen.count for seen in state.sightings),
            "first_as_of": min(seen.first_as_of for seen in state.sightings),
            "last_as_of": max(seen.last_as_of for seen in state.sightings),
            "links": self._link_views(book, state, links, viewer, lineage),
            "continued_in": continued.case_id if continued else None,
        }

    def cases_for(self, book: CaseBook, viewer: Viewer) -> list[CaseState]:
        """Mọi vụ việc, trừ vụ việc giữa hai tài liệu của phòng ban khác."""
        if self.store.default_department is None:
            return list(book.states.values())
        return [state for state in book.states.values() if viewer.may_see(self.shown_in(state))]

    def shown_in(self, state: CaseState) -> Alert | Observation:
        """Bằng chứng đại diện cho vụ việc. Việc sắp tới chưa có cảnh báo nên lấy lần quan sát gần nhất."""
        if state.current and state.status != UPCOMING:
            return state.current
        return self.store.observation(state.last.last_id)

    def _is_hidden(self, seen: Alert | Observation, viewer: Viewer, lineage: Lineage) -> bool:
        return not all(map(viewer.can_read, self.alert_evidence(lineage, seen)))

    def _link_views(
        self, book: CaseBook, state: CaseState, links: list[CaseLink], viewer: Viewer, lineage: Lineage
    ) -> list[dict[str, Any]]:
        """Vụ việc có thể là cùng vấn đề và vụ việc đã được gộp, nhìn từ `state`."""
        merged = {case.case_id: case.merged_into for case in state.merged}
        views = []
        for link in links:
            sides = book.get(link.case_id), book.get(link.other_id)
            if state not in sides or None in sides:
                continue
            if link.state is LinkState.LINKED:
                is_shown, other_id = merged.get(link.case_id) == link.other_id, link.case_id
            else:
                is_shown = link.state is LinkState.SUGGESTED and sides[0] is not sides[1]
                is_shown = is_shown and link.case_id not in merged and all(side.is_live for side in sides)
                other_id = link.other_id if sides[0] is state else link.case_id
            if not is_shown:
                continue
            other = book.get(other_id)
            last = max(
                (seen.last_id for seen in other.sightings if seen.case_id == other_id),
                default=other.last.last_id,
            )
            seen = self.store.observation(last)
            if not viewer.may_see(seen):
                continue
            hidden = self._is_hidden(seen, viewer, lineage)
            views.append(
                {
                    "case_id": link.case_id,
                    "other_id": link.other_id,
                    "state": link.state,
                    "decided_by": link.decided_by,
                    "passage": self.passage_view(seen.target, viewer, hidden),
                    "alert_id": other.current.alert_id if other.current else None,
                    "due_on": other.due_on,
                    "can_decide": not hidden and all(self._may_link(side, viewer, lineage) for side in sides),
                }
            )
        return views

    def _may_link(self, state: CaseState, viewer: Viewer, lineage: Lineage) -> bool:
        shown = self.shown_in(state)
        return (
            viewer.role in DECIDERS
            and viewer.may_decide(shown)
            and not self._is_hidden(shown, viewer, lineage)
        )

    def case_history(self, state: CaseState, viewer: Viewer) -> dict[str, Any]:
        """Mọi lần quan sát và quyết định, cũ nhất trước. Mỗi dòng được che theo tài liệu của chính nó."""
        lineage = Lineage(self.store)
        observations = [
            self._observation_view(seen, run_id, viewer, lineage)
            for seen, run_id in self.store.observations(state.case_ids)
            if viewer.may_see(seen)
        ]
        decisions: dict[tuple[Any, ...], dict[str, Any]] = {}
        for alert in state.alerts.values():
            if not viewer.may_see(alert):
                continue
            hidden = self._is_hidden(alert, viewer, lineage)
            for decision in self.store.decisions(alert.alert_id):
                # Ngoại lệ được chép sang phiên bản giữ nguyên chữ. Đó vẫn là một quyết định.
                key = decision.decided_at, decision.decided_by, decision.decision
                if key not in decisions or decisions[key]["hidden"]:
                    decisions[key] = {
                        **_decision_view(decision, hidden),
                        "alert_id": alert.alert_id,
                        "hidden": hidden,
                        "target": self.passage_view(alert.target, viewer, hidden),
                    }
        return {
            "observations": observations,
            "decisions": sorted(decisions.values(), key=lambda item: item["decided_at"]),
        }

    def _observation_view(
        self, seen: Observation, run_id: int | None, viewer: Viewer, lineage: Lineage
    ) -> dict[str, Any]:
        hidden = self._is_hidden(seen, viewer, lineage)
        return {
            "observed_at": seen.observed_at.astimezone(UTC) if seen.observed_at else None,
            "as_of": seen.as_of,
            "applies_from": seen.applies_from,
            "run_id": run_id,
            "alert_id": seen.alert_id,
            "label": seen.verdict.label,
            "reason": None if hidden else seen.verdict.reason,
            "problems": [] if hidden else list(seen.problems),
            "judge": seen.judge,
            "model": seen.model,
            "prompt_hash": seen.prompt_hash,
            "hidden": hidden,
            "source": self.passage_view(seen.source, viewer, hidden),
            "target": self.passage_view(seen.target, viewer, hidden),
        }

    def finding_views(
        self, findings: Iterable[pipeline.Finding], viewer: Viewer, lineage: Lineage
    ) -> list[dict[str, Any]]:
        views = []
        for item in findings:
            if not (viewer.reaches(item.source.doc_id) or viewer.reaches(item.target.doc_id)):
                continue
            evidence = [*self.evidence(lineage, item.source, item.target), *item.cited]
            hidden = not all(map(viewer.can_read, evidence))
            views.append(
                {
                    "source": self.passage_view(item.source, viewer, hidden),
                    "target": self.passage_view(item.target, viewer, hidden),
                    "reason": HIDDEN_REASON if hidden else item.reason,
                    "applies_from": None if hidden else item.applies_from,
                }
            )
        return views

    def pair_counts(
        self, pairs: tuple[pipeline.CheckedPair, ...] | None, viewer: Viewer
    ) -> dict[str, int | dict[str, int] | None]:
        """Số cặp đã đối chiếu và số cặp còn thiếu theo lý do.

        Chỉ đếm cặp mà phòng ban của người xem với tới cả hai tài liệu, để con số không đổi theo tài liệu họ
        không được biết.
        """
        if pairs is None:
            return {"compared_pairs": None, "missing_pairs": None}
        reaches = cache(viewer.reaches)
        counted = Counter(
            pair.outcome for pair in pairs if reaches(pair.source.doc_id) and reaches(pair.target.doc_id)
        )
        reasons = [outcome for outcome in PairOutcome if outcome is not PairOutcome.COMPARED]
        return {
            "compared_pairs": counted[PairOutcome.COMPARED],
            "missing_pairs": {reason: counted[reason] for reason in reasons},
        }

    def unchecked_views(
        self, items: Iterable[pipeline.Unchecked], unread_docs: Iterable[Unread], viewer: Viewer
    ) -> list[dict[str, Any]]:
        """Đoạn chưa được kiểm tra, và tài liệu của phòng ban khác còn phần chưa đọc được.

        Loại sau chỉ có mã và người phụ trách, để người xem không tưởng rằng đã đối chiếu hết.
        """
        views = []
        for item in items:
            chunks = [chunk for chunk in (item.passage, item.clause) if chunk]
            if not any(viewer.reaches(chunk.doc_id) for chunk in chunks):
                continue
            hidden = not all(viewer.can_read(self.document_of(chunk)) for chunk in chunks)
            views.append(
                {
                    "passage": self.passage_view(item.passage, viewer, hidden),
                    "reason": HIDDEN_REASON if hidden else item.reason,
                }
            )
        elsewhere = [item.doc for item in unread_docs if not viewer.reaches(item.doc.doc_id)]
        for doc in dict.fromkeys(elsewhere):
            whole = Chunk(doc.doc_id, doc.version, "", "", "")
            views.append(
                {"passage": self.passage_view(whole, viewer, hidden=True), "reason": ELSEWHERE_UNREAD}
            )
        return views

    def chat_view(self, run: chatbot.ChatRun, viewer: Viewer) -> dict[str, Any]:
        return {
            "run_id": run.run_id,
            "stage": run.stage,
            "as_of": run.as_of,
            "model": run.model,
            "created_at": run.created_at,
            "target": run.target,
            "target_name": run.target_name,
            "prompt_version": run.prompt_version,
            "retrieval": run.retrieval,
            "index_version": run.index_version,
            "run_number": run.run_number,
            "library": [
                {"doc_id": doc_id, "version": version}
                for doc_id, version in run.library
                if viewer.reaches(doc_id)
            ],
            # Bỏ cả câu hỏi về tài liệu của phòng ban khác, vì chính câu hỏi có thể nhắc lại nội dung.
            "answers": [
                self._answer_view(answer, viewer)
                for answer in run.answers
                if viewer.reaches((chatbot.expected_place(answer) or ("",))[0])
            ],
        }

    def ask(self, question: str, viewer: Viewer) -> dict[str, Any]:
        """Hỏi chatbot mẫu một câu, chỉ trên tài liệu người hỏi được xem. Không lưu câu hỏi và câu trả lời."""
        try:
            on = chatbot.asked_date(question, self.today)
        except chatbot.ChatbotError as error:
            raise ApiError(400, "invalid_request", f"{error}. Sửa ngày trong câu hỏi rồi hỏi lại.") from error
        target = replace(self.sample_chatbot(), may_read=viewer.can_read)
        reply = target.ask(Question("", question, "", None), on)
        cited = chatbot.chunk_ids(self.store, reply.cited)
        read = map(self.store.get_chunk, chatbot.chunk_ids(self.store, reply.retrieved or ()))
        # Cảnh báo cho một ngày sau `on` không nói gì về ngày được hỏi.
        doubted = {
            alert.target.chunk_id
            for alert in self.store.list_alerts()
            if alert.status in pipeline.OPEN_STATUSES and alert.as_of <= on and viewer.may_see(alert)
        }
        return {
            "question": question,
            "as_of": on,
            "answer": reply.answer,
            "error": reply.error,
            "retrieved": [self.passage_view(chunk, viewer) for chunk in read if chunk],
            "cited": cited,
            "doubted": [chunk_id for chunk_id in cited if chunk_id in doubted],
            "withheld": [
                {"passage": self.passage_view(chunk, viewer), "reason": reason}
                for chunk_id, reason in reply.withheld
                if (chunk := self.store.get_chunk(chunk_id))
            ],
        }

    def is_answer_hidden(self, answer: chatbot.ChatAnswer, viewer: Viewer) -> bool:
        """Câu trả lời có thể nhắc lại mọi thứ chatbot đã đọc, nên phải xem được tất cả."""
        chunks = [chunk for chunk in map(self.store.get_chunk, answer.retrieved) if chunk]
        read = [self.document_of(chunk) for chunk in chunks]
        read += [self.version(*ref) for ref in answer.origins or ()]
        return not all(map(viewer.can_read, read)) or (answer.origins is None and not viewer.reads_everything)

    def _answer_view(self, answer: chatbot.ChatAnswer, viewer: Viewer) -> dict[str, Any]:
        chunks = [chunk for chunk in map(self.store.get_chunk, answer.retrieved) if chunk]
        hidden = self.is_answer_hidden(answer, viewer)
        concealed = hidden and answer.answer is not None
        retrieved = {chunk.chunk_id: self.passage_view(chunk, viewer) for chunk in chunks}
        expected_id = (chatbot.expected_place(answer) or ("",))[0]
        is_expected_shown = all(map(viewer.can_read, self.store.versions(expected_id)))
        is_open = not concealed and is_expected_shown
        return {
            "id": answer.id,
            "question": answer.question,
            "expected": answer.expected if is_expected_shown else HIDDEN_REASON,
            "expected_source": answer.expected_source if is_expected_shown else expected_id,
            "retrieved": list(retrieved.values()),
            "answer": None if concealed else answer.answer,
            "cited": [retrieved[chunk_id]["chunk_id"] for chunk_id in answer.cited if chunk_id in retrieved],
            "source_correct": answer.source_correct,
            "error": answer.error,
            "hidden": concealed,
            "withheld": [
                {
                    "passage": self.passage_view(chunk, viewer),
                    "reason": reason if viewer.reaches(chunk.doc_id) else HIDDEN_REASON,
                }
                for chunk_id, reason in answer.withheld
                if (chunk := self.store.get_chunk(chunk_id))
            ],
            "outcome": chatbot.outcome_of(answer),
            "reason": answer.reason if is_open else "",
            "sources": [] if concealed else [asdict(ref) for ref in answer.sources],
            "reviews": [
                {**asdict(review), "note": review.note if is_open else ""} for review in answer.reviews
            ],
            "can_review": is_open
            and answer.answer is not None
            and chatbot.is_reviewable(answer)
            and viewer.may_review_answer(expected_id or None),
        }

    def sync_task_views(self, viewer: Viewer) -> list[dict[str, Any]]:
        tasks = [task for task in self.store.sync_tasks() if viewer.reaches(task.doc_id)]
        runs = chatbot.list_runs(self.store) if tasks else []
        texts = {chat_sync.fingerprint_of(answer): answer.question for run in runs for answer in run.answers}
        return [
            self._sync_task_view(task, chat_sync.latest_run(runs, task.target), texts, viewer)
            for task in tasks
        ]

    def _sync_task_view(
        self, task: SyncTask, latest: chatbot.ChatRun | None, texts: Mapping[str, str], viewer: Viewer
    ) -> dict[str, Any]:
        def text(question: RequiredQuestion) -> str | None:
            # Như ở lượt chạy: chính câu hỏi có thể nhắc lại nội dung tài liệu.
            return texts.get(question.fingerprint or "") if viewer.reaches(question.source or "") else None

        shown = [question for question in task.required if viewer.sees_question(question.source)]
        left = chat_sync.required(task) if task.closed_at is None else []
        gaps = {question.key: chat_sync.gap_of(self.store, task, question, latest) for question in left}
        hidden_ids = {question.id for question in task.required} - {question.id for question in shown}
        return {
            "id": task.id,
            "target": task.target,
            "doc_id": task.doc_id,
            "as_of": task.as_of,
            "questions": [question_id for question_id in task.questions if question_id not in hidden_ids],
            "opened_at": task.opened_at,
            "closed_at": task.closed_at,
            "closed_by": task.closed_by,
            "missing": [
                {
                    "key": question.key,
                    "id": question.id,
                    "question": text(question),
                    "reason": gap,
                    "can_waive": gap in chat_sync.WAIVABLE
                    and viewer.may_waive_question(task.doc_id, question.source),
                    "closes_task": chat_sync.closes_task(task, question),
                }
                for question in shown
                if (gap := gaps.get(question.key))
            ],
            "missing_elsewhere": sum(
                gaps[question.key] is not None for question in left if question not in shown
            ),
            "waivers": [
                {
                    "id": question.id,
                    "question": text(question),
                    "waived_by": question.waiver.waived_by,
                    "waived_at": question.waiver.waived_at,
                    "note": question.waiver.note
                    if all(map(viewer.can_read, self.store.versions(question.source or task.doc_id)))
                    else "",
                }
                for question in shown
                if question.waiver
            ],
            "closed_unconfirmed": task.closed_at is not None
            and bool(task.required)
            and not chat_sync.required(task),
        }


def _version_name(doc: DocVersion, viewer: Viewer) -> str:
    """Số phiên bản, trừ khi tài liệu thuộc phòng ban khác chưa chia sẻ."""
    return doc.version if viewer.reaches(doc.doc_id) else "bản mới"


def _no_alert(alert_id: str) -> ApiError:
    return ApiError(404, "not_found", f"Không có cảnh báo {alert_id}. Quay lại danh sách cảnh báo.")


def _shown_readers(doc: DocVersion, viewer: Viewer) -> list[str]:
    """Rỗng khi còn chờ phân loại, để không ai tưởng rằng mọi vai đều được xem."""
    return [] if viewer.awaits_classification(doc) else sorted(doc.visible_to or set(Role))


def _decision_view(decision: Decision, hidden: bool) -> dict[str, Any]:
    return {
        "decision": DECISION_NAME[decision.decision],
        "decided_by": decision.decided_by,
        "decided_at": decision.decided_at.astimezone(UTC),
        "note": "" if hidden else decision.note,
        "scope": "" if hidden else decision.scope,
        "basis": "" if hidden else decision.basis,
        "expires_on": decision.expires_on,
    }


def _service(request: Request) -> Service:
    return request.app.state.service


ServiceDep = Annotated[Service, Depends(_service)]
router = APIRouter(prefix="/api")


@router.get("/health")
def health(service: ServiceDep) -> dict[str, Any]:
    return {
        "status": "ok",
        "auth": service.settings.auth,
        "needs_first_account": service.accounts is not None and service.accounts.is_empty(),
        "judge": service.settings.judge,
        "retrieval": "hybrid" if service.embedder else "keyword",
        "llm_configured": service.client is not None,
        "outbound": service.settings.outbound.allows_llm,
        "today": service.today,
        "draft_folder": service.draft_channel is not None,
    }


@router.get("/documents")
def list_documents(service: ServiceDep, viewer: ViewerDep) -> list[dict[str, Any]]:
    return [service.document_view(doc, viewer) for doc in service.documents_for(viewer)]


@router.get("/documents/unclassified")
def list_unclassified(service: ServiceDep, viewer: ViewerDep) -> list[dict[str, Any]]:
    """Mọi phiên bản chưa ghi ai được xem mà người gọi phụ trách, gồm cả dữ liệu có từ trước."""
    viewer.require_role(DECIDERS, "phân loại tài liệu")
    waiting = [doc for doc in service.store.unclassified() if viewer.may_update(doc.doc_id)]
    return [service.document_view(doc, viewer) for doc in waiting]


@router.get("/documents/{doc_id:path}/versions/{version:path}")
def get_document(doc_id: str, version: str, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    doc = service.version_for(doc_id, version, viewer)
    viewer.require_read(doc)
    chunks = service.store.chunks(doc_id, version)
    return {
        "document": service.document_view(doc, viewer),
        "chunks": [service.passage_view(chunk, viewer) for chunk in chunks],
    }


@router.put("/documents/{doc_id:path}/versions/{version:path}/authority")
def set_authority(
    doc_id: str, version: str, body: AuthorityRequest, service: ServiceDep, viewer: ViewerDep
) -> dict[str, Any]:
    """Xác nhận hoặc bỏ xác nhận nguồn chuẩn. Cảnh báo đã có chỉ đổi ở lượt đối chiếu sau."""
    with service.writing:
        doc = service.version_for(doc_id, version, viewer)
        viewer.require_read(doc)
        viewer.require_confirm(doc)
        service.store.set_authority(doc_id, version, body.confirmed, viewer.user)
    return service.document_view(doc, viewer)


@router.put("/documents/{doc_id:path}/versions/{version:path}/access")
def set_access(
    doc_id: str, version: str, body: AccessRequest, service: ServiceDep, viewer: ViewerDep
) -> dict[str, Any]:
    """Phân loại ai được xem và tài liệu có được gửi ra ngoài không. Có hiệu lực ngay ở mọi nơi."""
    with service.writing:
        viewer.require_change_access(service.version_for(doc_id, version, viewer))
        if Role.HR not in body.visible_to:
            who = "HR" if service.store.default_department is None else "Người phân xử"
            message = f"{who} phải luôn xem được tài liệu. Chọn thêm {who} rồi lưu lại."
            raise ApiError(400, "invalid_access", message)
        readers = frozenset(role.value for role in body.visible_to)
        service.store.set_access(doc_id, version, readers, body.local_only, viewer.user)
        return service.document_view(service.version(doc_id, version), viewer)


@router.get("/departments")
def list_departments(service: ServiceDep, viewer: ViewerDep) -> list[str]:
    """Tên các phòng ban, phòng ban mặc định đứng đầu. Rỗng khi kho không chia phòng ban."""
    return list(service.settings.departments)


@router.put("/documents/{doc_id:path}/department")
def set_department(doc_id: str, body: DepartmentRequest, service: ServiceDep, viewer: ViewerDep) -> Response:
    """Chuyển tài liệu sang phòng ban khác, hoặc chọn các phòng ban được đọc nó."""
    names = service.settings.departments
    if not names:
        raise ApiError(404, "not_found", "Kho này chưa chia phòng ban. Bật bằng KG_DEPARTMENTS.")
    with service.writing:
        viewer.require_change_department(service.current(doc_id), body.department)
        if unknown := {body.department, *body.shared_with} - set(names):
            raise ApiError(
                400, "invalid_department", f"Không có phòng ban {', '.join(sorted(unknown))}. Chọn lại."
            )
        service.store.set_department(doc_id, body.department, frozenset(body.shared_with), viewer.user)
    return Response(status_code=204)  # người chuyển đi có thể không còn được xem tài liệu


@router.post("/documents/{doc_id:path}/versions/{version:path}/reading-confirmations")
def confirm_reading(
    doc_id: str, version: str, body: ReadingConfirmationRequest, service: ServiceDep, viewer: ViewerDep
) -> dict[str, Any]:
    """Xác nhận đã tự đọc phần còn thiếu của file gốc, hoặc rút lại xác nhận.

    Xác nhận không đóng cảnh báo ngay, việc đó thuộc lượt quét lại. Rút lại thì mở lại các cảnh báo đã đóng
    nhờ xác nhận.
    """
    viewer.require_role(DECIDERS, "xác nhận đã đọc phần thiếu")
    if not viewer.user:
        raise _forbidden("Thiếu tên người xác nhận. Gửi header X-KG-User.")
    with service.writing:
        doc = service.version_for(doc_id, version, viewer)
        viewer.require_read(doc)
        if not viewer.may_update(doc_id):
            owner = service.current(doc_id).owner
            raise _forbidden(
                f"{doc_id} do {owner} phụ trách. Nhờ họ hoặc {viewer.arbiter} xác nhận đã đọc phần thiếu."
            )
        coverage = coverage_of(service.store, doc)
        if body.confirmed and not coverage.needs_review:
            raise ApiError(409, "blocked", f"{doc_id} {version} không còn phần thiếu nào cần xác nhận.")
        if not body.confirmed and not coverage.is_confirmed:
            raise ApiError(409, "blocked", f"{doc_id} {version} không có xác nhận nào để rút lại.")
        service.store.confirm_reading(doc_id, version, body.confirmed, viewer.user, body.note)
    return service.document_view(doc, viewer)


@router.post("/documents")
@observability.observed("kg.api.upload")
def upload_document(
    service: ServiceDep,
    viewer: ViewerDep,
    file: Annotated[UploadFile, File()],
    authoritative: Annotated[bool, Form()] = False,
    meta: Annotated[str, Form(max_length=5000)] = "",
) -> dict[str, Any]:
    viewer.require_role(EDITORS, "tải tài liệu lên")
    parsed = _read_upload(file, meta, service.settings.max_upload_bytes, service.ocr)
    with service.writing:
        original = None
        if Path(file.filename or "").suffix.lower() == ".docx":
            file.file.seek(0)
            original = file.file.read()
        kind, doc = _add_document(service, viewer, parsed, authoritative, original)
    return {
        "document": service.document_view(doc, viewer),
        "kind": kind,
        "changed_clauses": [] if kind == "unchanged" else _changed_locators(service.store, doc, viewer),
        "warnings": describe(parsed.reading.gaps) if parsed.reading else [],
    }


def _add_document(
    service: Service, viewer: Viewer, parsed: ParsedDoc, authoritative: bool, original: bytes | None
) -> tuple[str, DocVersion]:
    """Lưu tài liệu và file Word gốc. Trả về `new`, `new_version` hoặc `unchanged`, kèm bản đã lưu."""
    doc, store = parsed.version, service.store
    before = store.current_version(doc.doc_id)
    replaced = store.current_version(doc.supersedes) if doc.supersedes else None
    viewer.require_read(*[known for known in (before, replaced) if known])
    if authoritative:
        viewer.require_confirm(doc)
    stored = store.get_version(doc.doc_id, doc.version)
    is_same = stored is not None and store.raw_text(doc.doc_id, doc.version) == parsed.raw_text
    replaces_original = original is not None and original != store.original(doc.doc_id, doc.version)
    if not is_same or replaces_original:
        viewer.require_add(doc)
    if doc.supersedes and doc.doc_id in store.predecessors(doc.supersedes):
        raise _invalid(
            f"{doc.supersedes} đã được khai báo là thay thế {doc.doc_id}, nên {doc.doc_id} không thể thay thế"
            f" ngược lại. Sửa trường 'supersedes' rồi tải lại."
        )
    if stored is not None and is_same:
        doc = replace(doc, visible_to=stored.visible_to)  # quyền xem có thể đã đổi sau lần tải trước
    elif not doc.visible_to:
        doc = replace(doc, visible_to=viewer.inherited_readers(doc))
    newly_replaces = doc.supersedes and doc.supersedes not in {
        v.supersedes for v in store.versions(doc.doc_id)
    }
    try:
        with store.transaction():  # tắt máy giữa chừng thì không còn lại tài liệu thiếu dấu hạn chế
            if before is None and store.default_department is not None:
                store.place_new_document(doc.doc_id, viewer.department)
            store.add_document(
                replace(parsed, version=doc), may_replace_reading=viewer.may_replace_reading(doc)
            )
            if newly_replaces:
                store.copy_local_only(doc.supersedes, doc.doc_id)
            if original is not None and replaces_original:
                store.save_original(doc.doc_id, doc.version, original)
            if authoritative:
                store.set_authority(doc.doc_id, doc.version, True, viewer.user)
    except StoreError as error:
        if (reread := _reread_conflict(store, replace(parsed, version=doc))) is not None:
            raise reread from error
        message = f"{error}. Tăng số phiên bản trong file rồi tải lại."
        raise ApiError(409, "version_conflict", message) from error
    return "unchanged" if stored else "new_version" if before else "new", doc


def _reread_conflict(store: Store, parsed: ParsedDoc) -> ApiError | None:
    """Tải lại cùng phiên bản mà bộ đọc mới đọc ra chữ khác bộ đọc cũ.

    Không thay chữ đã lưu, vì cảnh báo và quyết định cũ trích từ đó. Bản cũ được đánh dấu là có phần chưa chắc
    đọc đúng, nên không dùng để đóng cảnh báo được cho tới khi có bản đọc lại hoặc người phụ trách xác nhận.
    """
    doc = parsed.version
    stored, old = store.get_version(doc.doc_id, doc.version), store.reading(doc.doc_id, doc.version)
    if stored is None or parsed.reading is None or not reads_differently(old, parsed.reading):
        return None
    if replace(doc, visible_to=stored.visible_to) != stored:
        return None  # thông tin tài liệu cũng khác, nên đây là một bản khác
    if old is not None:
        store.add_gap(doc.doc_id, doc.version, outdated(old.parser, parsed.reading.parser))
    unused = next_version(doc.version, {known.version for known in store.versions(doc.doc_id)})
    return ApiError(
        409,
        "version_conflict",
        f"{doc.doc_id} phiên bản {doc.version} trong kho do bộ đọc cũ đọc, bộ đọc hiện nay đọc ra nội dung"
        " khác. Bản cũ được giữ nguyên vì các cảnh báo đã trích từ đó, và được đánh dấu là chưa chắc đọc"
        f' đúng. Để dùng nội dung mới, đặt số phiên bản mới, ví dụ "{unused}", rồi tải lại.',
    )


def _changed_locators(store: Store, doc: DocVersion, viewer: Viewer) -> list[str]:
    """Vị trí đã đổi so với bản trước. Vị trí bị bỏ chỉ được nêu khi người xem đọc được bản đó."""
    changed = [rule for rule in Lineage(store).transitions(doc) if rule.changed]
    kept = [rule.new.locator for rule in changed if rule.new]
    removed = [
        f"{rule.old.locator} (đã bỏ)"
        for rule in changed
        if rule.old and rule.old_doc and not rule.new and viewer.can_read(rule.old_doc)
    ]
    return list(dict.fromkeys([*kept, *removed]))


def _read_upload(file: UploadFile, meta: str, limit: int, ocr: OcrEngine | None) -> ParsedDoc:
    suffix = Path(file.filename or "").suffix.lower()
    if suffix == ".doc":
        raise _invalid("Chưa đọc được file .doc đời cũ. Mở bằng Word, lưu thành .docx rồi tải lại.")
    if suffix != ".md" and suffix not in NEEDS_META:
        raise _invalid("Chỉ nhận file Word (.docx), PDF (.pdf) và Markdown (.md). Đổi định dạng rồi tải lại.")
    if suffix == ".md" and meta:
        raise _invalid(
            "File .md lấy thông tin từ đầu trang của chính nó. Bỏ phần thông tin nhập tay rồi tải lại."
        )
    header = _read_meta(meta) if suffix in NEEDS_META else None
    content = file.file.read(limit + 1)
    if len(content) > limit:
        raise _too_large(limit)
    with tempfile.TemporaryDirectory(prefix="kg-upload-") as folder:
        path = Path(folder) / f"upload{suffix}"
        path.write_bytes(content)
        if header is not None:
            path.with_suffix(".meta").write_text(header, encoding="utf-8")
        try:
            return parse_file(path, ocr)
        except IngestError as error:
            problem = str(error).removeprefix(f"{error.path}: ")
            raise _invalid(f"Không đọc được file: {problem}. Sửa file rồi tải lại.") from error


def _read_meta(meta: str) -> str:
    if not meta:
        raise _invalid("File Word và PDF cần kèm thông tin tài liệu. Điền mã, phiên bản, tên, ngày hiệu lực.")
    try:
        return DocumentMeta.model_validate_json(meta).as_text()
    except ValidationError as error:
        fields = ", ".join(
            dict.fromkeys(_META_NAMES[str(item["loc"][0])] for item in error.errors() if item["loc"])
        )
        raise _invalid(f"Thông tin tài liệu còn thiếu hoặc sai: {fields or 'sai định dạng'}.") from error


_META_NAMES = {
    "doc_id": "mã tài liệu",
    "version": "phiên bản",
    "title": "tên tài liệu",
    "owner": "người phụ trách",
    "effective_from": "ngày hiệu lực",
    "effective_to": "ngày hết hiệu lực",
    "supersedes": "tài liệu bị thay thế",
    "visible_to": "vai được xem",
}


def _invalid(message: str) -> ApiError:
    return ApiError(400, "invalid_document", message)


def _too_large(limit: int) -> ApiError:
    return _invalid(
        f"File vượt giới hạn {limit / 1_000_000:g} MB. Bỏ bớt ảnh hoặc chia nhỏ tài liệu rồi tải lại."
    )


@router.post("/scans")
@observability.observed("kg.api.scan")
def scan(body: ScanRequest, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    viewer.require_run("chạy lượt quét")
    with service.writing:
        viewer.require_read(service.current(body.doc_id))
        budget = service.budget()
        result = pipeline.scan(
            service.store,
            service.retriever(body.as_of),
            service.judge(budget),
            body.doc_id,
            body.as_of,
            budget,
        )
        return scan_view(service, result, viewer)


def scan_view(service: Service, result: pipeline.ScanResult, viewer: Viewer) -> dict[str, Any]:
    lineage = Lineage(service.store)
    return {
        "doc_id": result.doc_id,
        "as_of": result.as_of,
        "judge": result.judge,
        "duration_ms": result.duration_ms,
        "cost_usd": result.cost_usd,
        **service.pair_counts(result.pairs, viewer),
        "alerts": service.alert_views(result.alerts, viewer),
        "compatible": service.finding_views(result.compatible, viewer, lineage),
        "upcoming": service.finding_views(result.upcoming, viewer, lineage),
        "unchecked": service.unchecked_views(result.unchecked, result.unread, viewer),
        "unread": service.unread_views(result.unread, viewer),
    }


@router.post("/audits")
@observability.observed("kg.api.audit_library")
def audit_library(body: AuditRequest, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    viewer.require_run("rà soát toàn kho")
    with service.writing:
        budget = service.budget()
        result = audit(
            service.store, service.retriever(body.as_of), service.judge(budget), body.as_of, budget
        )
        return audit_view(service, result, viewer)


def audit_view(service: Service, result: AuditResult, viewer: Viewer) -> dict[str, Any]:
    return {
        "as_of": result.as_of,
        "judge": result.judge,
        "duration_ms": result.duration_ms,
        "cost_usd": result.cost_usd,
        "documents": result.documents,
        "clauses": result.clauses,
        "pairs": result.pairs,
        "related_pairs": result.related_pairs,
        "out_of_budget": result.out_of_budget,
        "alerts": service.alert_views(result.alerts, viewer),
        "compatible": service.finding_views(result.compatible, viewer, Lineage(service.store)),
        "unchecked": service.unchecked_views(result.unchecked, result.unread, viewer),
        "unread": service.unread_views(result.unread, viewer),
        "skipped": [
            {"document": service.document_view(item.doc, viewer), "reason": item.reason}
            for item in result.skipped
            if viewer.reaches(item.doc.doc_id)
        ],
    }


@router.post("/rescans")
@observability.observed("kg.api.rescan")
def rescan(body: ScanRequest, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    viewer.require_run("chạy lượt quét")
    with service.writing:
        viewer.require_read(service.current(body.doc_id))
        viewer.require_rescan(body.doc_id)
        budget = service.budget()
        result = pipeline.rescan(service.store, service.judge(budget), body.doc_id, body.as_of, budget)
        return rescan_view(service, result, viewer)


def rescan_view(service: Service, result: pipeline.RescanResult, viewer: Viewer) -> dict[str, Any]:
    return {
        "resolved": service.alert_views(result.resolved, viewer),
        "remaining": service.alert_views(result.remaining, viewer),
        "unchecked": service.unchecked_views(result.unchecked, result.unread, viewer),
        "held": service.alert_views(result.held, viewer),
        "unread": service.unread_views(result.unread, viewer),
    }


@router.get("/alerts")
def list_alerts(
    service: ServiceDep, viewer: ViewerDep, status: AlertStatus | None = None, label: Label | None = None
) -> list[dict[str, Any]]:
    service.cases()
    alerts = [a for a in service.store.list_alerts(status) if label is None or a.verdict.label is label]
    return service.alert_views(sorted(alerts, key=lambda a: (a.due_on, a.alert_id)), viewer)


@router.get("/cases")
def list_cases(
    service: ServiceDep,
    viewer: ViewerDep,
    status: AlertStatus | Literal["upcoming"] | None = None,
    label: Label | None = None,
    mine: bool = False,
) -> list[dict[str, Any]]:
    """Mỗi vấn đề một dòng, dù được thấy ở nhiều lượt quét hoặc nhiều phiên bản."""
    book = service.cases()
    states = [state for state in service.cases_for(book, viewer) if status is None or state.status == status]
    views = service.case_views(book, states, viewer)
    return [view for view in views if label in (None, view["label"]) and (view["task"]["mine"] or not mine)]


def open_case(service: Service, case_id: str, viewer: Viewer) -> tuple[CaseBook, CaseState]:
    book = service.cases()
    return book, _case(service, book, case_id, viewer)


def _case(service: Service, book: CaseBook, case_id: str, viewer: Viewer) -> CaseState:
    state = book.get(case_id)
    if state is None or not viewer.may_see(service.shown_in(state)):
        raise ApiError(404, "not_found", f"Không có vụ việc {case_id}. Quay lại hàng chờ.")
    return state


@router.get("/cases/{case_id}")
def get_case(case_id: str, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    book, state = open_case(service, case_id, viewer)
    [view] = service.case_views(book, [state], viewer)
    return view | {"history": service.case_history(state, viewer)}


@router.post("/cases/{case_id}/links")
def link_cases(case_id: str, body: LinkRequest, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    """Trả lời gợi ý: hai vụ việc là một vấn đề, hoặc là hai việc riêng. Đổi ý thì gửi lại."""
    viewer.require_role(DECIDERS, "gộp hoặc tách vụ việc")
    if not viewer.user:
        raise _forbidden("Thiếu tên người quyết định. Gửi header X-KG-User.")
    with service.store.transaction():
        book, lineage = service.cases(), Lineage(service.store)
        links = {(link.case_id, link.other_id): link for link in service.store.case_links()}
        link = links.get((case_id, body.other_id))
        if link is None:
            raise ApiError(404, "not_found", "Không có gợi ý nào giữa hai vụ việc này. Tải lại hàng chờ.")
        for state in [_case(service, book, known, viewer) for known in (case_id, body.other_id)]:
            shown = service.shown_in(state)
            viewer.require_read(*service.alert_evidence(lineage, shown))
            viewer.require_decide(shown)
        merged_into = {case.case_id: case.merged_into for case in service.store.cases()}[case_id]
        if merged_into not in (None, body.other_id):
            message = f"Vụ việc này đã được gộp vào {merged_into}. Tách ra trước rồi gộp lại."
            raise ApiError(409, "blocked", message)
        service.store.decide_link(link, body.same, viewer.user)
        book = CaseBook(service.store, lineage)
        state = _case(service, book, case_id, viewer)
        if due_on := state.due_on:  # gộp vào việc có trước thì giữ hạn sớm hơn
            for alert in state.open_alerts:
                service.store.set_due(alert.alert_id, due_on)
        book.reload_alerts(state)
        [view] = service.case_views(book, [state], viewer)
    return view


def _overview(
    service: Service, viewer: Viewer, documents: int
) -> tuple[report.Overview, list[Any], list[Any]]:
    """Số liệu theo vụ việc, cảnh báo đại diện của từng vụ việc và các thay đổi sắp có hiệu lực."""
    book = service.cases()
    states = service.cases_for(book, viewer)
    views = service.case_views(book, states, viewer)
    followed = follow_up(service.store, viewer, states, service.desk.board().events, service.today)
    alerts = [view["alert"] for view in views if view["alert"]]
    upcoming = [view for view in views if view["status"] == UPCOMING]
    overview = report.summarize(alerts, documents, service.today, len(upcoming), followed)
    return overview, alerts, upcoming


@router.get("/overview")
def get_overview(service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    overview, alerts, _ = _overview(service, viewer, len(service.documents_for(viewer)))
    expiring = [
        {
            "case_id": alert["case_id"],
            "alert_id": alert["alert_id"],
            "target": alert["target"],
            "expires_on": alert["decisions"][-1]["expires_on"],
            "decided_by": alert["decisions"][-1]["decided_by"],
        }
        for alert in report.expiring(alerts, service.today)
    ]
    return overview.as_json() | {"expiring": expiring}


@router.get("/report")
def download_report(service: ServiceDep, viewer: ViewerDep) -> Response:
    """Báo cáo Word. Cảnh báo mà người xem không đủ quyền chỉ có mã tài liệu."""
    viewer.require_report()
    documents = [service.document_view(doc, viewer) for doc in service.documents_for(viewer)]
    overview, alerts, upcoming = _overview(service, viewer, len(documents))
    return Response(
        report.build_docx(alerts, overview, viewer.user, documents, upcoming),
        media_type=WORD,
        headers={"Content-Disposition": f'attachment; filename="bao-cao-{service.today}.docx"'},
    )


@router.get("/alerts/{alert_id}")
def get_alert(alert_id: str, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    service.cases()
    return service.alert_view(service.alert_for(alert_id, viewer), viewer)


@router.post("/alerts/{alert_id}/evaluate")
@observability.observed("kg.api.evaluate")
def evaluate_alert(
    alert_id: str, body: EvaluateRequest, service: ServiceDep, viewer: ViewerDep
) -> dict[str, Any]:
    alert = service.readable_alert(alert_id, viewer)
    if service.settings.judge == "llm":  # mỗi lần đổi ngày là một lần gọi có tính phí
        viewer.require_run("đối chiếu vào ngày khác khi máy chủ dùng LLM")
    result = pipeline.evaluate(service.store, service.judge(service.budget()), alert, body.as_of)
    lineage = Lineage(service.store)
    viewer.require_read(*result.cited, *service.evidence(lineage, result.source, result.target))
    for item in result.upcoming:
        viewer.require_read(*service.evidence(lineage, item.source, item.target))
    return {
        "as_of": body.as_of,
        "label": result.verdict.label,
        "reason": result.verdict.reason,
        "source": service.passage_view(result.source, viewer),
        "upcoming": " ".join(item.reason for item in result.upcoming) or None,
    }


@router.post("/alerts/{alert_id}/decisions")
def decide(alert_id: str, body: DecisionRequest, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    viewer.require_role(DECIDERS, "quyết định cảnh báo")
    if not viewer.user:
        raise _forbidden("Thiếu tên người quyết định. Gửi header X-KG-User.")
    service.cases()
    service.decidable_alert(alert_id, viewer)
    status, terms = DECISION_STATUS[body.decision], (body.scope, body.basis, body.expires_on)
    if any(terms) and status is not AlertStatus.EXCEPTION:
        raise ApiError(
            400, "invalid_decision", "Phạm vi, căn cứ và ngày hết hạn chỉ dùng khi đánh dấu ngoại lệ."
        )
    if body.expires_on and body.expires_on < service.today:
        raise ApiError(
            400, "invalid_decision", "Ngày hết hạn của ngoại lệ đã qua. Chọn hôm nay hoặc ngày sau."
        )
    with service.store.transaction():  # không ai đổi được bằng chứng giữa lúc kiểm tra và lúc ghi
        alert = service.alert(alert_id)
        if alert.status is AlertStatus.RESOLVED:
            raise ApiError(409, "blocked", "Cảnh báo này đã xử lý xong nên không nhận thêm quyết định.")
        given = (status, viewer.user, body.note, *terms)
        if alert.status is not status or not _is_repeat(service.store.decisions(alert_id), given):
            if status is AlertStatus.APPROVED:
                service.require_not_withdrawn(alert)
            service.require_current(alert, body.evidence, viewer)
            try:
                service.store.record_decision(alert_id, status, viewer.user, body.note, *terms)
            except StoreError as error:
                raise ApiError(409, "blocked", f"{error}. Quét lại tài liệu trước khi duyệt.") from error
    return service.alert_view(service.alert(alert_id), viewer)


def _is_repeat(history: list[Decision], given: tuple[Any, ...]) -> bool:
    if not history:
        return False
    last = history[-1]
    return (last.decision, last.decided_by, last.note, last.scope, last.basis, last.expires_on) == given


@router.get("/alerts/{alert_id}/fix")
def download_fix(alert_id: str, service: ServiceDep, viewer: ViewerDep) -> Response:
    viewer.require_role(DECIDERS, "tải bản sửa")
    alert, content, suffix = approved_fix(service, alert_id, viewer)
    name = url_quote(f"{alert.target.doc_id}{suffix}", safe="")
    return Response(
        content,
        media_type=WORD if suffix == ".docx" else "text/markdown",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"},
    )


def approved_fix(service: Service, alert_id: str, viewer: Viewer) -> tuple[Alert, bytes | str, str]:
    """Cảnh báo, nội dung và đuôi file của bản nháp mà người này được lấy."""
    alert = service.decidable_alert(alert_id, viewer)
    viewer.require_read(service.current(alert.target.doc_id))
    if not alert.can_approve:
        problems = "; ".join(alert.problems)
        raise ApiError(409, "blocked", f"Cảnh báo bị khóa nên không có bản sửa. {problems}")
    if alert.verdict.proposed_text is None:
        raise ApiError(404, "not_found", "Cảnh báo này không có nội dung đề xuất. Sửa trực tiếp file gốc.")
    return alert, *fix_draft(service.store, alert.source, alert.target, alert.verdict.proposed_text)


def fix_draft(store: Store, source: Chunk, target: Chunk, proposed: str) -> tuple[bytes | str, str]:
    """Bản nháp dựng từ phiên bản mới nhất, kèm đuôi file.

    Tài liệu tải lên bằng Word thì nhận lại chính file đó, chỗ sửa nằm trong Track Changes. Nếu không thì
    nhận file Markdown đã tăng số phiên bản để tải lên lại được ngay.
    """
    current = store.current_version(target.doc_id)
    standard = store.get_version(source.doc_id, source.version)
    if current is None or standard is None:
        raise ApiError(404, "not_found", "Không còn tài liệu gốc của cảnh báo này trong kho.")
    if gone := next((doc for doc in (current, standard) if store.is_withdrawn(doc)), None):
        raise ApiError(
            409,
            "blocked",
            f"{gone.doc_id} {gone.version} đã bị thu hồi khỏi kho nguồn nên không có bản sửa."
            f" Hỏi {gone.owner} về bản đang dùng.",
        )
    kept = store.get_chunk(f"{current.doc_id}@{current.version}#{target.locator}")
    if kept is None or kept.quote != target.quote:
        raise ApiError(
            409, "version_conflict", "Đoạn này đã đổi ở phiên bản mới hơn. Quét lại tài liệu trước."
        )
    original = store.original(current.doc_id, current.version)
    if original and (word := tracked_fix(original, kept.heading, kept.quote, proposed)):
        return word, ".docx"
    used = {version.version for version in store.versions(target.doc_id)}
    raw = apply_fix(store.raw_text(current.doc_id, current.version), kept, proposed)
    starts = max(current.effective_from, standard.effective_from)
    raw = re.sub(r"(?m)^version:.*$", f"version: {next_version(current.version, used)}", raw, count=1)
    raw = re.sub(r"(?m)^effective_from:.*$", f"effective_from: {starts}", raw, count=1)
    # Kho giữ quyền xem đang áp dụng. Dòng cũ trong file có thể mở lại cho vai đã bị thu hồi quyền.
    header, end, body = raw.partition("\n---\n")
    return re.sub(r"\nvisible_to:[^\n]*", "", header) + end + body, ".md"


def next_version(version: str, used: set[str]) -> str:
    """Tăng số cuối cùng của phiên bản, bỏ qua các số đã dùng."""
    match = re.search(r"\d+(?=\D*$)", version)
    if match is None:
        return next(name for n in count(2) if (name := f"{version}-{n}") not in used)
    head, tail = version[: match.start()], version[match.end() :]
    return next(name for n in count(int(match.group()) + 1) if (name := f"{head}{n}{tail}") not in used)


def apply_fix(raw: str, target: Chunk, proposed: str) -> str:
    """Thay nguyên văn `target` trong đúng mục của nó. Các phần khác giữ nguyên."""
    lines = raw.split("\n")
    headings = [i for i, line in enumerate(lines) if line.startswith("## ")]
    start = next(i for i in headings if lines[i][3:].strip() == target.heading)
    end = next((i for i in headings if i > start), len(lines))
    body = "\n".join(lines[start + 1 : end])
    return "\n".join([*lines[: start + 1], body.replace(target.quote, proposed, 1), *lines[end:]])


@router.post("/chat/runs")
@observability.observed("kg.api.chat")
def run_chat(body: ChatRequest, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    viewer.require_run("chạy bộ câu hỏi chatbot")
    with service.writing:
        run = chatbot.run_questions(
            service.store,
            service.chat_target(body.target),
            chatbot.load_questions(service.settings.questions),
            body.as_of,
            body.stage,
        )
        chat_sync.open_tasks(service.store, run)
    return service.chat_view(run, viewer)


@router.post("/chat/ask")
@observability.observed("kg.api.ask")
def ask_chat(body: AskRequest, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    return service.ask(body.question, viewer)


@router.get("/chat/runs")
def list_chat_runs(service: ServiceDep, viewer: ViewerDep) -> list[dict[str, Any]]:
    return [service.chat_view(run, viewer) for run in chatbot.list_runs(service.store)]


@router.post("/chat/runs/{run_id}/answers/{answer_id}/reviews")
def review_chat_answer(
    run_id: str, answer_id: str, body: ReviewRequest, service: ServiceDep, viewer: ViewerDep
) -> dict[str, Any]:
    """Người duyệt chốt nội dung câu trả lời. Câu sai nguồn không chốt được, dù câu chữ có vẻ đúng."""
    with service.writing:
        run = next((run for run in chatbot.list_runs(service.store) if run.run_id == run_id), None)
        answer = next((answer for answer in run.answers if answer.id == answer_id), None) if run else None
        if run is None or answer is None:
            raise ApiError(404, "not_found", "Không có câu trả lời này. Tải lại trang Kiểm tra chatbot.")
        expected_id = (chatbot.expected_place(answer) or (None,))[0]
        viewer.require_review_answer(expected_id)
        if service.is_answer_hidden(answer, viewer):
            raise _forbidden("Câu trả lời bị ẩn vì vai trò này không được xem đủ các nguồn. Nhờ HR xác nhận.")
        viewer.require_read(*service.store.versions(expected_id or ""))
        if not chatbot.is_reviewable(answer):
            raise ApiError(
                409, "blocked", "Câu này chưa đúng nguồn hoặc chưa có câu trả lời nên chưa chốt được."
            )
        run = chatbot.review_answer(service.store, run, answer_id, body.correct, viewer.user, body.note)
        chat_sync.close_tasks(service.store, run, viewer.user)
    return service.chat_view(run, viewer)


@router.get("/chat/targets")
def list_chat_targets(service: ServiceDep, viewer: ViewerDep) -> list[dict[str, Any]]:
    """Các chatbot kiểm tra được. Chatbot đích chỉ có khi người quản trị đã khai báo địa chỉ."""
    found = [{"kind": "sample", "name": chatbot.SAMPLE_NAME, "problem": None}]
    if endpoint := service.settings.chat_endpoint:
        found.append({"kind": "http", "name": endpoint.name, "problem": service.http_target_problem()})
    return found


@router.get("/chat/sync-tasks")
def list_sync_tasks(service: ServiceDep, viewer: ViewerDep) -> list[dict[str, Any]]:
    """Việc cập nhật chỉ mục của chatbot đích, tách khỏi cảnh báo tài liệu, kèm các câu còn thiếu."""
    return service.sync_task_views(viewer)


@router.post("/chat/sync-tasks/{task_id}/questions/{key}/waiver")
def waive_sync_question(
    task_id: int, key: int, body: WaiverRequest, service: ServiceDep, viewer: ViewerDep
) -> dict[str, Any]:
    """Người phụ trách bỏ một câu đã bị xóa hoặc thay khỏi bộ câu hỏi. Đây không phải là xác nhận đúng."""
    with service.writing:
        task = next((task for task in service.store.sync_tasks() if task.id == task_id), None)
        question = next((item for item in task.required if item.key == key), None) if task else None
        if (
            task is None
            or question is None
            or not (viewer.reaches(task.doc_id) and viewer.sees_question(question.source))
        ):
            raise ApiError(404, "not_found", "Không có câu hỏi này. Tải lại trang Kiểm tra chatbot.")
        viewer.require_waive_question(task.doc_id, question.source)
        if task.closed_at or question.waiver:
            raise ApiError(409, "blocked", "Câu này đã được giải quyết. Tải lại trang để xem kết quả.")
        latest = chat_sync.latest_run(chatbot.list_runs(service.store), task.target)
        if chat_sync.gap_of(service.store, task, question, latest) not in chat_sync.WAIVABLE:
            raise ApiError(
                409,
                "blocked",
                f"Câu {question.id} vẫn còn trong lượt chạy mới nhất nên chưa bỏ được. Xác nhận câu trả lời,"
                " hoặc xóa câu này khỏi bộ câu hỏi rồi chạy lại.",
            )
        if chat_sync.closes_task(task, question) and not body.close_task:
            raise ApiError(
                409,
                "acknowledgement_required",
                f"{question.id} là câu cuối cùng của việc này. Bỏ nó sẽ đóng việc dù chưa có câu nào được xác"
                " nhận đúng. Xác nhận lại nếu vẫn muốn đóng.",
            )
        chat_sync.waive(service.store, latest, task, question, viewer.user, body.note)
    return next(view for view in service.sync_task_views(viewer) if view["id"] == task_id)


@router.post("/demo/reset")
def reset_demo(service: ServiceDep, viewer: ViewerDep) -> dict[str, int]:
    viewer.require_role(EDITORS, "nạp lại kho demo")
    if service.settings.auth == "password":
        raise _forbidden("Không nạp lại được kho demo khi đang dùng đăng nhập. Tải tài liệu lên thay thế.")
    docs = parse_dir(service.settings.demo_dir)
    with service.writing:
        try:
            service.store.reset_demo(docs)
        except StoreError as error:
            raise _forbidden(f"{error}. Đặt KG_DB sang một file mới để chạy demo.") from error
    return {"documents": len(docs)}


def _failure(status: int, code: str, message: str) -> JSONResponse:
    return ApiError(status, code, message).response()


def _add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def on_api_error(_: Request, error: ApiError) -> JSONResponse:
        return _failure(error.status, error.code, error.message)

    @app.exception_handler(pipeline.ScanError)
    async def on_scan_error(_: Request, error: pipeline.ScanError) -> JSONResponse:
        return _failure(400, "invalid_document", f"{error}. Kiểm tra lại tài liệu và ngày đối chiếu.")

    @app.exception_handler(OutboundBlocked)
    async def on_outbound_blocked(_: Request, error: OutboundBlocked) -> JSONResponse:
        return _failure(409, "outbound_blocked", f"Chưa kiểm tra được, vì {error}.")

    @app.exception_handler(RetrievalError)
    async def on_retrieval_error(_: Request, error: RetrievalError) -> JSONResponse:
        return _failure(503, "retrieval_unavailable", f"{error}. Đặt KG_EMBEDDINGS=off để tìm theo từ khóa.")

    @app.exception_handler(RequestValidationError)
    async def on_invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
        fields = ", ".join(dict.fromkeys(str(item["loc"][-1]) for item in error.errors()))
        return _failure(422, "invalid_request", f"Yêu cầu có trường thiếu hoặc sai định dạng: {fields}.")

    @app.exception_handler(HTTPException)
    async def on_http_error(_: Request, error: HTTPException) -> JSONResponse:
        code = "not_found" if error.status_code == 404 else "invalid_request"
        return _failure(error.status_code, code, "API không nhận yêu cầu này. Kiểm tra đường dẫn và dữ liệu.")

    @app.exception_handler(Exception)
    async def on_unexpected(_: Request, __: Exception) -> JSONResponse:
        return _failure(500, "internal", "API gặp lỗi chưa xử lý. Xem nhật ký của FastAPI để biết chi tiết.")


def _limit_request_size(app: FastAPI, limit: int) -> None:
    @app.middleware("http")
    async def check_length(request: Request, call_next: Any) -> Response:
        length = request.headers.get("content-length", "")
        if not length and "transfer-encoding" in request.headers:
            return _failure(
                411, "length_required", "Yêu cầu không ghi độ dài nên bị từ chối. Gửi lại cả file."
            )
        if length.isdigit() and int(length) > limit + MULTIPART_OVERHEAD:
            error = _too_large(limit)
            return _failure(error.status, error.code, error.message)
        return await call_next(request)


def _llm_client(settings: Settings) -> LLMClient | None:
    try:
        return client_from_env(settings.outbound)
    except MissingAPIKeyError as error:
        if settings.judge == "llm":
            raise SettingsError(f"KG_JUDGE=llm cần khóa API. {error}") from error
        return None
    except JudgeError as error:
        raise SettingsError(str(error)) from error


def _chat_key(env: Mapping[str, str]) -> str:
    key = env.get(CHAT_KEY_ENV, "").strip()
    if not key.isascii() or not key.isprintable():
        raise SettingsError(
            f"{CHAT_KEY_ENV} có ký tự không dùng được trong khóa. Chép lại khóa rồi khởi động."
        )
    return key


def _load_ocr(settings: Settings) -> OcrEngine | None:
    if not settings.ocr:
        return None
    try:
        return find_tesseract()
    except OcrError as error:
        raise SettingsError(
            f"KG_OCR=on nhưng {error}. Cài Tesseract kèm gói tiếng Việt, hoặc đặt KG_OCR=off."
        ) from error


def _load_embedder(settings: Settings) -> CachedEmbedder | None:
    """Nạp mô hình ngay lúc khởi động để báo lỗi sớm, không tự chuyển sang tìm theo từ khóa."""
    if not settings.embeddings:
        return None
    embedder = FastEmbedder()
    try:
        embedder.embed(["kiểm tra"])
    except RetrievalError as error:
        raise SettingsError(f"KG_EMBEDDINGS=on nhưng {error}. Đặt KG_EMBEDDINGS=off nếu cần.") from error
    return CachedEmbedder(embedder)


def create_app(settings: Settings, client: LLMClient | None = None, clock: Clock = utc_now) -> FastAPI:
    """Tạo ứng dụng. `client` để test truyền LLM giả, bình thường lấy theo biến môi trường.

    Khi việc gửi ra ngoài đang tắt thì không tạo client nào, dù môi trường có khóa.
    """
    # Các module này dùng lại phần ở trên, nên nạp sau.
    from knowledgeguard import drafts_api, jobs_api, sources_api, tasks_api

    if settings.mode == "server" and (found := _server_problems(settings, client)):
        raise deployment.refusal(found)
    sources_api.check(settings)
    tasks_api.mailer_from(settings)  # báo cấu hình thư sai trước khi mở kho
    if settings.langfuse:
        observability.start(os.environ)
    llm = (client or _llm_client(settings)) if settings.outbound.allows_llm else None
    draft_channel = channel_from(settings)
    embedder = _load_embedder(settings)
    ocr = _load_ocr(settings)
    try:
        store = Store(settings.db)
        accounts = Accounts(settings.db, settings.idle_seconds, settings.departments)
    except sqlite3.OperationalError as error:
        raise SettingsError(f"Không mở được kho KG_DB={settings.db}: {error}") from error
    if settings.auth == "demo":
        # Quên đặt KG_AUTH thì không được mở kho thật cho bất kỳ ai tự chọn vai.
        is_real = not accounts.is_empty()
        accounts.close()
        accounts = None
        if is_real:
            store.close()
            raise SettingsError(
                f"Kho {settings.db} đã có tài khoản đăng nhập nên không mở được ở chế độ demo."
                " Đặt KG_AUTH=password, hoặc đặt KG_DB sang một file khác để chạy thử."
            )
    try:
        departments.prepare(store, accounts, settings.departments)
    except SettingsError:
        store.close()
        if accounts:
            accounts.close()
        raise

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        app.state.background.start()
        app.state.notifier.start()
        if app.state.folder:
            app.state.folder.start()
        yield
        if app.state.folder:
            app.state.folder.stop()
        app.state.notifier.stop()
        app.state.background.stop()
        observability.stop()
        store.close()
        if accounts:
            accounts.close()

    app = FastAPI(title="KnowledgeGuard", lifespan=lifespan)
    CaseBook(store, Lineage(store))  # kho cũ được tạo vụ việc ngay khi mở
    service = Service(settings, store, None, embedder, accounts, clock)
    service.ocr = ocr
    service.client = OutboundGate(llm, service.outbound_refusal) if llm else None
    service.chat_key = _chat_key(os.environ)
    service.draft_channel = draft_channel
    app.state.service = service
    app.include_router(router)
    jobs_api.install(app, service)
    sources_api.install(app, service)
    tasks_api.install(app, service)
    app.include_router(drafts_api.router)
    _add_error_handlers(app)
    _limit_request_size(app, settings.max_upload_bytes)
    if accounts:
        is_server = settings.mode == "server"
        accounts_api.install(
            app, accounts, deployment.public_origin(settings.public_url) if is_server else None
        )
    else:
        deployment.keep_demo_on_this_machine(app)
    return app


def _server_problems(settings: Settings, client: LLMClient | None) -> dict[str, str]:
    found = deployment.problems(settings)
    if client is None and settings.outbound.allows_llm:
        try:
            _llm_client(settings)
        except SettingsError as error:
            found["KG_LLM"] = f"chưa dùng được: {error}"
    return found


def app_from_env() -> FastAPI:
    """Dùng với `uvicorn knowledgeguard.api:app_from_env --factory`."""
    try:
        settings = Settings.from_env()
    except SettingsError:
        if os.environ.get("KG_MODE") != "server":
            raise
        settings, broken = deployment.salvage(os.environ)
        raise deployment.refusal(_server_problems(settings, None) | broken) from None
    return create_app(settings)


def __getattr__(name: str) -> FastAPI:
    """Chỉ tạo `app` khi uvicorn cần, để import module không mở kho dữ liệu."""
    if name == "app":
        return app_from_env()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
