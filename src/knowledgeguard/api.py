"""API FastAPI cho giao diện, theo `docs/delivery-plan/api.md`.

Chạy: uvicorn knowledgeguard.api:app
"""

import hashlib
import hmac
import re
import secrets
import sqlite3
import tempfile
import threading
from collections.abc import AsyncIterator, Iterable, Sequence
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, date
from itertools import count
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote as url_quote
from urllib.parse import unquote

import numpy as np
from fastapi import APIRouter, Depends, FastAPI, File, Form, Header, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field, ValidationError
from starlette.exceptions import HTTPException

from knowledgeguard import accounts_api, chatbot, pipeline, report
from knowledgeguard.accounts import Accounts, same_unit
from knowledgeguard.audit import audit
from knowledgeguard.docx_fix import tracked_fix
from knowledgeguard.errors import ApiError
from knowledgeguard.ingest import NEEDS_META, IngestError, Role, meta_text, parse_dir, parse_file
from knowledgeguard.llm_judge import (
    Budget,
    JudgeError,
    LLMClient,
    LLMJudge,
    MissingAPIKeyError,
    client_from_env,
)
from knowledgeguard.models import Alert, AlertStatus, Chunk, DocVersion, Judge, Label, ParsedDoc
from knowledgeguard.pipeline import Lineage
from knowledgeguard.retrieve import Embedder, FastEmbedder, RetrievalError, Retriever
from knowledgeguard.rules_judge import RulesJudge
from knowledgeguard.settings import Settings, SettingsError
from knowledgeguard.store import Decision, Store, StoreError

HIDDEN_REASON = "Nội dung bị ẩn vì vai trò này không được xem đủ các nguồn."
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MULTIPART_OVERHEAD = 10_000


DECIDERS = frozenset({Role.HR, Role.DOC_OWNER})
EDITORS = DECIDERS | {Role.AI_TEAM}
DECISION_STATUS = {
    "approve": AlertStatus.APPROVED,
    "exception": AlertStatus.EXCEPTION,
    "verify": AlertStatus.VERIFYING,
}
DECISION_NAME = {status: name for name, status in DECISION_STATUS.items()}


def _forbidden(message: str) -> ApiError:
    return ApiError(403, "forbidden", message)


@dataclass(frozen=True)
class Viewer:
    user: str
    role: Role
    unit: str  # đơn vị phụ trách, so với người phụ trách ghi trong tài liệu
    advice: str = "Chọn vai trò HR hoặc chủ tài liệu."

    def can_read(self, doc: DocVersion) -> bool:
        return not doc.visible_to or self.role.value in doc.visible_to

    def require_read(self, *docs: DocVersion) -> None:
        for doc in docs:
            if not self.can_read(doc):
                raise _forbidden(
                    f"Vai trò này không được xem {doc.doc_id}. Liên hệ {doc.owner} để xin quyền."
                )

    def in_charge(self, *owners: str) -> bool:
        """HR phụ trách mọi tài liệu. Chủ tài liệu chỉ phụ trách tài liệu ghi tên đơn vị của họ."""
        if self.role is Role.DOC_OWNER and self.unit:
            return any(same_unit(self.unit, owner) for owner in owners)
        return self.role is Role.HR

    def require_role(self, allowed: frozenset[Role], action: str) -> None:
        if self.role not in allowed:
            raise _forbidden(f"Vai trò này không được {action}. {self.advice}")


def _viewer(
    request: Request, x_kg_user: Annotated[str, Header()] = "", x_kg_role: Annotated[str, Header()] = ""
) -> Viewer:
    if _service(request).settings.auth == "password":
        account = accounts_api.current_account(request)
        # Tên hiển thị có thể trùng, nên lịch sử quyết định ghi thêm tên đăng nhập.
        name = f"{account.display_name} ({account.username})"
        return Viewer(name, account.role, account.unit, "Liên hệ HR nếu bạn cần quyền này.")
    if x_kg_role not in set(Role):
        raise _forbidden(f"Thiếu header X-KG-Role hợp lệ. Dùng một trong {', '.join(Role)}.")
    user = unquote(x_kg_user).strip()
    return Viewer(user, Role(x_kg_role), user)  # vai xem thử mang tên chính đơn vị phụ trách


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


class EvaluateRequest(BaseModel):
    as_of: AsOf


class DecisionRequest(BaseModel):
    decision: Literal["approve", "exception", "verify"]
    note: str = Field(default="", max_length=2000)


class ChatRequest(BaseModel):
    as_of: AsOf
    stage: chatbot.Stage


class CachedEmbedder:
    """Nhớ vector theo văn bản, để lập lại chỉ mục cho ngày khác không phải tính lại."""

    def __init__(self, inner: Embedder) -> None:
        self._inner = inner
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
        embedder: Embedder | None,
        accounts: Accounts | None,
    ) -> None:
        self.settings = settings
        self.store = store
        self.client = client
        self.embedder = embedder
        self.accounts = accounts  # None khi chạy bản demo, nơi người dùng tự chọn vai
        self._id_key = secrets.token_bytes(16)
        self.writing = threading.Lock()  # mỗi lúc chỉ một lượt tải lên, quét hoặc nạp lại kho

    @property
    def today(self) -> date:
        return self.settings.today or date.today()

    def budget(self) -> Budget:
        return Budget(self.settings.max_calls, self.settings.max_usd, self.settings.max_seconds)

    def judge(self, budget: Budget) -> Judge:
        if self.settings.judge == "llm" and self.client is not None:
            return LLMJudge(self.client, budget, self.store)
        return RulesJudge()

    def retriever(self, as_of: date) -> Retriever:
        return pipeline.build_retriever(self.store, as_of, self.embedder)

    def document_of(self, chunk: Chunk) -> DocVersion:
        return self.version(chunk.doc_id, chunk.version)

    def version(self, doc_id: str, version: str) -> DocVersion:
        doc = self.store.get_version(doc_id, version)
        if doc is None:
            raise ApiError(
                404, "not_found", f"Không có {doc_id} {version}. Mở kho tài liệu để chọn bản khác."
            )
        return doc

    def current(self, doc_id: str) -> DocVersion:
        doc = self.store.current_version(doc_id)
        if doc is None:
            raise ApiError(404, "not_found", f"Không có tài liệu {doc_id}. Tải tài liệu lên trước.")
        return doc

    def alert(self, alert_id: str) -> Alert:
        alert = self.store.get_alert(alert_id)
        if alert is None:
            raise ApiError(404, "not_found", f"Không có cảnh báo {alert_id}. Quay lại danh sách cảnh báo.")
        return alert

    def alert_owners(self, alert: Alert) -> list[str]:
        """Người đang phụ trách hai tài liệu. Bên nguồn xử lý khi cảnh báo quá hạn hoặc cần phân xử."""
        return list(dict.fromkeys(self.current(c.doc_id).owner for c in (alert.source, alert.target)))

    def decidable_alert(self, alert_id: str, viewer: Viewer) -> Alert:
        alert = self.readable_alert(alert_id, viewer)
        owners = self.alert_owners(alert)
        if not viewer.in_charge(*owners):
            raise _forbidden(f"Cảnh báo này do {' và '.join(owners)} phụ trách. Nhờ họ hoặc HR quyết định.")
        return alert

    def source_owners(self, doc: DocVersion) -> list[str]:
        """Người phụ trách tài liệu và tài liệu mà nó thay thế. Xác nhận nguồn chuẩn ảnh hưởng tới cả hai."""
        known = [self.store.current_version(doc_id) for doc_id in (doc.doc_id, doc.supersedes) if doc_id]
        return list(dict.fromkeys(version.owner for version in (doc, *known) if version))

    def may_confirm(self, doc: DocVersion, viewer: Viewer) -> bool:
        return all(viewer.in_charge(owner) for owner in self.source_owners(doc))

    def require_confirm(self, doc: DocVersion, viewer: Viewer) -> None:
        viewer.require_role(DECIDERS, "xác nhận nguồn chuẩn")
        if not viewer.user:
            raise _forbidden("Thiếu tên người xác nhận. Gửi header X-KG-User.")
        if not self.may_confirm(doc, viewer):
            owners = " và ".join(self.source_owners(doc))
            raise _forbidden(f"{doc.doc_id} do {owners} phụ trách. Nhờ họ hoặc HR xác nhận nguồn chuẩn.")

    def readable_alert(self, alert_id: str, viewer: Viewer) -> Alert:
        alert = self.alert(alert_id)
        viewer.require_read(*self.alert_evidence(Lineage(self.store), alert))
        return alert

    def evidence(self, lineage: Lineage, source: Chunk, target: Chunk) -> list[DocVersion]:
        """Các tài liệu mà phần giải thích của một cặp có thể nhắc lại, gồm cả điều khoản cũ."""
        superseded = lineage.superseded(source)
        return [self.document_of(chunk) for chunk in (source, target, superseded) if chunk]

    def alert_evidence(self, lineage: Lineage, alert: Alert) -> list[DocVersion]:
        """Như `evidence`, thêm bản chính sách đã bỏ điều khoản nguồn vì lý do cảnh báo có nêu bản đó."""
        dropped_by = lineage.dropped_by(alert.source, alert.as_of)
        return [*self.evidence(lineage, alert.source, alert.target), *([dropped_by] if dropped_by else [])]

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
            "can_confirm": readable and self.may_confirm(doc, viewer),
            "authority_changes": [
                asdict(change) for change in self.store.authority_changes(doc.doc_id, doc.version)
            ]
            if readable
            else [],
            "versions": [version.version for version in self.store.versions(doc.doc_id)],
            "visible_to": sorted(doc.visible_to or set(Role)) if readable else None,
            "readable": readable,
        }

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
        lineage = Lineage(self.store)
        return [self._alert_view(alert, viewer, lineage) for alert in alerts]

    def alert_view(self, alert: Alert, viewer: Viewer) -> dict[str, Any]:
        return self._alert_view(alert, viewer, Lineage(self.store))

    def _alert_view(self, alert: Alert, viewer: Viewer, lineage: Lineage) -> dict[str, Any]:
        hidden = not all(map(viewer.can_read, self.alert_evidence(lineage, alert)))
        superseded = lineage.superseded(alert.source)
        overdue = alert.due_on < self.today and alert.status in pipeline.OPEN_STATUSES
        verdict = alert.verdict
        can_decide = not hidden and viewer.in_charge(*self.alert_owners(alert))
        return {
            "alert_id": alert.alert_id,
            "label": verdict.label,
            "as_of": alert.as_of,
            "status": alert.status,
            "assignee": self.document_of(alert.source).owner if overdue else alert.assignee,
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
            "can_approve": alert.can_approve and can_decide,
            "source": self.passage_view(alert.source, viewer, hidden),
            "source_official": lineage.is_official(self.document_of(alert.source)),
            "target": self.passage_view(alert.target, viewer, hidden),
            "superseded": self.passage_view(superseded, viewer, hidden) if superseded else None,
            "decisions": [
                _decision_view(decision, hidden) for decision in self.store.decisions(alert.alert_id)
            ],
        }

    def finding_views(
        self, findings: Iterable[pipeline.Finding], viewer: Viewer, lineage: Lineage
    ) -> list[dict[str, Any]]:
        views = []
        for item in findings:
            evidence = [*self.evidence(lineage, item.source, item.target), *item.cited]
            hidden = not all(map(viewer.can_read, evidence))
            views.append(
                {
                    "source": self.passage_view(item.source, viewer, hidden),
                    "target": self.passage_view(item.target, viewer, hidden),
                    "reason": HIDDEN_REASON if hidden else item.reason,
                }
            )
        return views

    def unchecked_view(self, item: pipeline.Unchecked, viewer: Viewer) -> dict[str, Any]:
        chunks = [chunk for chunk in (item.passage, item.clause) if chunk]
        hidden = not all(viewer.can_read(self.document_of(chunk)) for chunk in chunks)
        return {
            "passage": self.passage_view(item.passage, viewer, hidden),
            "reason": HIDDEN_REASON if hidden else item.reason,
        }

    def chat_view(self, run: chatbot.ChatRun, viewer: Viewer) -> dict[str, Any]:
        return {
            "run_id": run.run_id,
            "stage": run.stage,
            "as_of": run.as_of,
            "model": run.model,
            "created_at": run.created_at,
            "answers": [self._answer_view(answer, viewer) for answer in run.answers],
        }

    def _answer_view(self, answer: chatbot.ChatAnswer, viewer: Viewer) -> dict[str, Any]:
        chunks = [chunk for chunk in map(self.store.get_chunk, answer.retrieved) if chunk]
        hidden = not all(viewer.can_read(self.document_of(chunk)) for chunk in chunks)
        concealed = hidden and answer.answer is not None
        retrieved = {chunk.chunk_id: self.passage_view(chunk, viewer) for chunk in chunks}
        expected_id = (answer.expected_source or "").rpartition(", ")[0]
        is_expected_shown = all(map(viewer.can_read, self.store.versions(expected_id)))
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
        }


def _decision_view(decision: Decision, hidden: bool) -> dict[str, Any]:
    return {
        "decision": DECISION_NAME[decision.decision],
        "decided_by": decision.decided_by,
        "decided_at": decision.decided_at.astimezone(UTC),
        "note": "" if hidden else decision.note,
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
        "today": service.today,
    }


@router.get("/documents")
def list_documents(service: ServiceDep, viewer: ViewerDep) -> list[dict[str, Any]]:
    return [service.document_view(doc, viewer) for doc in service.store.list_documents()]


@router.get("/documents/{doc_id:path}/versions/{version:path}")
def get_document(doc_id: str, version: str, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    doc = service.version(doc_id, version)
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
        doc = service.version(doc_id, version)
        viewer.require_read(doc)
        service.require_confirm(doc, viewer)
        service.store.set_authority(doc_id, version, body.confirmed, viewer.user)
    return service.document_view(doc, viewer)


@router.post("/documents")
def upload_document(
    service: ServiceDep,
    viewer: ViewerDep,
    file: Annotated[UploadFile, File()],
    authoritative: Annotated[bool, Form()] = False,
    meta: Annotated[str, Form(max_length=5000)] = "",
) -> dict[str, Any]:
    viewer.require_role(EDITORS, "tải tài liệu lên")
    parsed = _read_upload(file, meta, service.settings.max_upload_bytes)
    with service.writing:
        kind = _add_document(service, viewer, parsed, authoritative)
        if Path(file.filename or "").suffix.lower() == ".docx":
            file.file.seek(0)
            doc, may_replace = parsed.version, viewer.role in DECIDERS
            service.store.save_original(doc.doc_id, doc.version, file.file.read(), may_replace)
    return {
        "document": service.document_view(parsed.version, viewer),
        "kind": kind,
        "changed_clauses": [] if kind == "unchanged" else _changed_locators(service.store, parsed, viewer),
        "warnings": list(parsed.warnings),
    }


def _add_document(service: Service, viewer: Viewer, parsed: ParsedDoc, authoritative: bool) -> str:
    """Lưu tài liệu và trả về `new`, `new_version` hoặc `unchanged`."""
    doc, store = parsed.version, service.store
    before = store.current_version(doc.doc_id)
    replaced = store.current_version(doc.supersedes) if doc.supersedes else None
    viewer.require_read(*[known for known in (before, replaced) if known])
    if authoritative:
        service.require_confirm(doc, viewer)
    if before and not same_unit(before.owner, doc.owner) and not viewer.in_charge(before.owner):
        raise _forbidden(
            f"{doc.doc_id} do {before.owner} phụ trách. Chỉ họ hoặc HR được đổi người phụ trách."
            f" Ghi lại {before.owner} ở ô người phụ trách rồi tải lại."
        )
    is_known = store.get_version(doc.doc_id, doc.version) is not None
    if doc.supersedes and doc.doc_id in store.predecessors(doc.supersedes):
        raise _invalid(
            f"{doc.supersedes} đã được khai báo là thay thế {doc.doc_id}, nên {doc.doc_id} không thể thay thế"
            f" ngược lại. Sửa trường 'supersedes' rồi tải lại."
        )
    earlier = [*store.versions(doc.doc_id), *(store.versions(doc.supersedes) if doc.supersedes else [])]
    restricted = [version for version in earlier if version.visible_to and version.visible_to != set(Role)]
    if restricted and not doc.visible_to and not is_known:
        raise _invalid(_missing_readers(restricted[-1]))
    try:
        store.add_document(parsed)
    except StoreError as error:
        message = f"{error}. Tăng số phiên bản trong file rồi tải lại."
        raise ApiError(409, "version_conflict", message) from error
    if authoritative:
        store.set_authority(doc.doc_id, doc.version, True, viewer.user)
    return "unchanged" if is_known else "new_version" if before else "new"


def _missing_readers(before: DocVersion) -> str:
    readers = ", ".join(sorted(before.visible_to))
    return (
        f"Bản {before.version} của {before.doc_id} chỉ dành cho vai {readers}, nhưng file mới không ghi ai"
        f" được xem. Thêm dòng 'visible_to: {readers}' để giữ hạn chế, hoặc liệt kê đủ các vai được xem."
    )


def _changed_locators(store: Store, parsed: ParsedDoc, viewer: Viewer) -> list[str]:
    """Vị trí đã đổi so với bản trước. Vị trí bị bỏ chỉ được nêu khi người xem đọc được bản đó."""
    changed = [rule for rule in Lineage(store).transitions(parsed.version) if rule.changed]
    kept = [rule.new.locator for rule in changed if rule.new]
    removed = [
        f"{rule.old.locator} (đã bỏ)"
        for rule in changed
        if rule.old and rule.old_doc and not rule.new and viewer.can_read(rule.old_doc)
    ]
    return list(dict.fromkeys([*kept, *removed]))


def _read_upload(file: UploadFile, meta: str, limit: int) -> ParsedDoc:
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
            return parse_file(path)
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
def scan(body: ScanRequest, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    viewer.require_role(EDITORS, "chạy lượt quét")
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
        lineage = Lineage(service.store)
        return {
            "doc_id": result.doc_id,
            "as_of": result.as_of,
            "judge": result.judge,
            "duration_ms": result.duration_ms,
            "cost_usd": result.cost_usd,
            "alerts": service.alert_views(result.alerts, viewer),
            "compatible": service.finding_views(result.compatible, viewer, lineage),
            "upcoming": service.finding_views(result.upcoming, viewer, lineage),
            "unchecked": [service.unchecked_view(item, viewer) for item in result.unchecked],
        }


@router.post("/audits")
def audit_library(body: AuditRequest, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    viewer.require_role(EDITORS, "rà soát toàn kho")
    with service.writing:
        budget = service.budget()
        result = audit(
            service.store, service.retriever(body.as_of), service.judge(budget), body.as_of, budget
        )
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
            "unchecked": [service.unchecked_view(item, viewer) for item in result.unchecked],
            "skipped": [
                {"document": service.document_view(item.doc, viewer), "reason": item.reason}
                for item in result.skipped
            ],
        }


@router.post("/rescans")
def rescan(body: ScanRequest, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    viewer.require_role(EDITORS, "chạy lượt quét")
    with service.writing:
        viewer.require_read(service.current(body.doc_id))
        budget = service.budget()
        result = pipeline.rescan(service.store, service.judge(budget), body.doc_id, body.as_of, budget)
        return {
            "resolved": service.alert_views(result.resolved, viewer),
            "remaining": service.alert_views(result.remaining, viewer),
        }


@router.get("/alerts")
def list_alerts(
    service: ServiceDep, viewer: ViewerDep, status: AlertStatus | None = None, label: Label | None = None
) -> list[dict[str, Any]]:
    alerts = [a for a in service.store.list_alerts(status) if label is None or a.verdict.label is label]
    return service.alert_views(sorted(alerts, key=lambda a: (a.due_on, a.alert_id)), viewer)


@router.get("/overview")
def get_overview(service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    alerts = service.alert_views(service.store.list_alerts(), viewer)
    return report.summarize(alerts, len(service.store.list_documents()), service.today).as_json()


@router.get("/report")
def download_report(service: ServiceDep, viewer: ViewerDep) -> Response:
    """Báo cáo Word. Cảnh báo mà người xem không đủ quyền chỉ có mã tài liệu."""
    viewer.require_role(EDITORS, "tải báo cáo")
    alerts = service.alert_views(service.store.list_alerts(), viewer)
    overview = report.summarize(alerts, len(service.store.list_documents()), service.today)
    return Response(
        report.build_docx(alerts, overview, viewer.user),
        media_type=WORD,
        headers={"Content-Disposition": f'attachment; filename="bao-cao-{service.today}.docx"'},
    )


@router.get("/alerts/{alert_id}")
def get_alert(alert_id: str, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    return service.alert_view(service.alert(alert_id), viewer)


@router.post("/alerts/{alert_id}/evaluate")
def evaluate_alert(
    alert_id: str, body: EvaluateRequest, service: ServiceDep, viewer: ViewerDep
) -> dict[str, Any]:
    alert = service.readable_alert(alert_id, viewer)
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
    alert = service.decidable_alert(alert_id, viewer)
    status = DECISION_STATUS[body.decision]
    if alert.status is AlertStatus.RESOLVED:
        raise ApiError(409, "blocked", "Cảnh báo này đã xử lý xong nên không nhận thêm quyết định.")
    if not _is_repeat(service.store.decisions(alert_id), status, viewer.user, body.note):
        try:
            service.store.record_decision(alert_id, status, viewer.user, body.note)
        except StoreError as error:
            raise ApiError(409, "blocked", f"{error}. Quét lại tài liệu trước khi duyệt.") from error
    return service.alert_view(service.alert(alert_id), viewer)


def _is_repeat(history: list[Decision], status: AlertStatus, user: str, note: str) -> bool:
    if not history:
        return False
    last = history[-1]
    return (last.decision, last.decided_by, last.note) == (status, user, note)


@router.get("/alerts/{alert_id}/fix")
def download_fix(alert_id: str, service: ServiceDep, viewer: ViewerDep) -> Response:
    viewer.require_role(DECIDERS, "tải bản sửa")
    alert = service.decidable_alert(alert_id, viewer)
    viewer.require_read(service.current(alert.target.doc_id))
    if not alert.can_approve:
        problems = "; ".join(alert.problems)
        raise ApiError(409, "blocked", f"Cảnh báo bị khóa nên không có bản sửa. {problems}")
    if alert.verdict.proposed_text is None:
        raise ApiError(404, "not_found", "Cảnh báo này không có nội dung đề xuất. Sửa trực tiếp file gốc.")
    content, suffix = fix_draft(service.store, alert.source, alert.target, alert.verdict.proposed_text)
    name = url_quote(f"{alert.target.doc_id}{suffix}", safe="")
    return Response(
        content,
        media_type=WORD if suffix == ".docx" else "text/markdown",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"},
    )


def fix_draft(store: Store, source: Chunk, target: Chunk, proposed: str) -> tuple[bytes | str, str]:
    """Bản nháp dựng từ phiên bản mới nhất, kèm đuôi file.

    Tài liệu tải lên bằng Word thì nhận lại chính file đó, chỗ sửa nằm trong Track Changes. Nếu không thì
    nhận file Markdown đã tăng số phiên bản để tải lên lại được ngay.
    """
    current = store.current_version(target.doc_id)
    standard = store.get_version(source.doc_id, source.version)
    if current is None or standard is None:
        raise ApiError(404, "not_found", "Không còn tài liệu gốc của cảnh báo này trong kho.")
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
    return re.sub(r"(?m)^effective_from:.*$", f"effective_from: {starts}", raw, count=1), ".md"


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
def run_chat(body: ChatRequest, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    viewer.require_role(EDITORS, "chạy bộ câu hỏi chatbot")
    with service.writing:
        run = chatbot.run_questions(
            service.store,
            service.retriever,
            chatbot.Chatbot(service.client, service.budget()),
            chatbot.load_questions(service.settings.questions),
            body.as_of,
            body.stage,
        )
    return service.chat_view(run, viewer)


@router.get("/chat/runs")
def list_chat_runs(service: ServiceDep, viewer: ViewerDep) -> list[dict[str, Any]]:
    return [service.chat_view(run, viewer) for run in chatbot.list_runs(service.store)]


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
        return client_from_env()
    except MissingAPIKeyError as error:
        if settings.judge == "llm":
            raise SettingsError(f"KG_JUDGE=llm cần khóa API. {error}") from error
        return None
    except JudgeError as error:
        raise SettingsError(str(error)) from error


def _load_embedder(settings: Settings) -> Embedder | None:
    """Nạp mô hình ngay lúc khởi động để báo lỗi sớm, không tự chuyển sang tìm theo từ khóa."""
    if not settings.embeddings:
        return None
    embedder = FastEmbedder()
    try:
        embedder.embed(["kiểm tra"])
    except RetrievalError as error:
        raise SettingsError(f"KG_EMBEDDINGS=on nhưng {error}. Đặt KG_EMBEDDINGS=off nếu cần.") from error
    return CachedEmbedder(embedder)


def create_app(settings: Settings, client: LLMClient | None = None) -> FastAPI:
    """Tạo ứng dụng. `client` để test truyền LLM giả, bình thường lấy theo biến môi trường."""
    llm = client or _llm_client(settings)
    embedder = _load_embedder(settings)
    try:
        store = Store(settings.db)
        accounts = Accounts(settings.db)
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

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        store.close()
        if accounts:
            accounts.close()

    app = FastAPI(title="KnowledgeGuard", lifespan=lifespan)
    app.state.service = Service(settings, store, llm, embedder, accounts)
    app.include_router(router)
    _add_error_handlers(app)
    _limit_request_size(app, settings.max_upload_bytes)
    if accounts:
        accounts_api.install(app, accounts)
    return app


def app_from_env() -> FastAPI:
    """Dùng với `uvicorn knowledgeguard.api:app_from_env --factory`."""
    return create_app(Settings.from_env())


def __getattr__(name: str) -> FastAPI:
    """Chỉ tạo `app` khi uvicorn cần, để import module không mở kho dữ liệu."""
    if name == "app":
        return app_from_env()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
