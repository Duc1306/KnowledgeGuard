"""Xem trước, đưa ra và hoàn tác bản nháp qua HTTP. Mọi bước đều do một người có quyền quyết định bấm."""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from knowledgeguard.access import DECIDERS, Viewer
from knowledgeguard.api import Service, ServiceDep, ViewerDep, approved_fix
from knowledgeguard.cases import evidence_mark
from knowledgeguard.drafts import Channel, DraftError, FileState, NameTaken, digest
from knowledgeguard.errors import ApiError
from knowledgeguard.ingest import Role
from knowledgeguard.models import Alert, AlertStatus, DocVersion
from knowledgeguard.pipeline import Lineage
from knowledgeguard.store import Draft

router = APIRouter(prefix="/api")

_META_LINE = re.compile(r"(?m)^(\w+):[ \t]*(.*?)[ \t]*$")


class PublishRequest(BaseModel):
    fingerprint: str = Field(max_length=64)  # lấy từ lần xem trước
    acknowledge_restricted: bool = False


@dataclass(frozen=True)
class Preview:
    alert: Alert
    base: DocVersion
    content: bytes
    suffix: str
    file_name: str
    meta_changes: tuple[tuple[str, str, str], ...]
    restricted: tuple[DocVersion, ...]
    fingerprint: str


def _channel(service: Service) -> Channel:
    if service.draft_channel is None:
        raise ApiError(
            404, "not_found", "Máy chủ chưa khai báo thư mục nhận bản nháp. Tải bản nháp về máy thay thế."
        )
    return service.draft_channel


def _require_person(viewer: Viewer) -> None:
    viewer.require_role(DECIDERS, "đưa bản nháp ra thư mục")
    if not viewer.user:
        raise ApiError(403, "forbidden", "Thiếu tên người đưa bản nháp ra. Đăng nhập lại.")


def _known_drafts(service: Service, channel: Channel, alert_id: str) -> list[tuple[Draft, FileState]]:
    """Bản nháp kèm tình trạng file. Bỏ dòng ý định mà file chưa từng được ghi."""
    found = [(draft, _state(channel, draft)) for draft in service.store.drafts(alert_id)]
    return [(draft, state) for draft, state in found if draft.is_written or state is FileState.INTACT]


def _state(channel: Channel, draft: Draft) -> FileState:
    if draft.channel != channel.name:
        return FileState.UNAVAILABLE
    return channel.state(draft.file_name, draft.sha256)


def _preview(service: Service, channel: Channel, alert_id: str, viewer: Viewer) -> Preview:
    alert, draft, suffix = approved_fix(service, alert_id, viewer)
    if alert.status is not AlertStatus.APPROVED:
        raise ApiError(
            409, "blocked", "Chưa ai đồng ý sửa cảnh báo này. Chọn Đồng ý sửa rồi mới đưa bản nháp ra."
        )
    service.require_not_withdrawn(alert)
    service.require_current(alert, evidence_mark(alert), viewer)
    store, base = service.store, service.current(alert.target.doc_id)
    raw = store.raw_text(base.doc_id, base.version)
    evidence = dict.fromkeys([base, *service.alert_evidence(Lineage(store), alert)])
    restricted = tuple(doc for doc in evidence if not _is_open(service, doc))
    name = channel.free_name(f"{alert.target.doc_id} ban-nhap {alert.alert_id}", suffix)
    # Dấu của mọi thứ người dùng dựa vào khi xem trước. File Word có giờ sửa bên trong nên không băm chính nó.
    facts = [
        alert.alert_id,
        alert.status,
        alert.target.chunk_id,
        alert.target.quote,
        alert.verdict.proposed_text,
        [str(decision.decided_at) for decision in store.decisions(alert_id)],
        [[version.version, sorted(version.visible_to)] for version in store.versions(alert.target.doc_id)],
        [[version.version, sorted(version.visible_to)] for version in store.versions(alert.source.doc_id)],
        [f"{doc.doc_id}@{doc.version}" for doc in restricted],
        digest(raw.encode()),
        digest(store.original(base.doc_id, base.version) or b""),
        channel.destination(name),
        len(_known_drafts(service, channel, alert_id)),
    ]
    return Preview(
        alert,
        base,
        draft.encode() if isinstance(draft, str) else draft,
        suffix,
        name,
        _meta_changes(raw, draft) if isinstance(draft, str) else (),
        restricted,
        hashlib.sha256(json.dumps(facts, ensure_ascii=False).encode()).hexdigest(),
    )


def _is_open(service: Service, doc: DocVersion) -> bool:
    """Ai trong công ty cũng được đọc, và chưa ai đánh dấu là chỉ giữ trong máy."""
    store = service.store
    for_all = doc.visible_to == set(Role) and not store.is_local_only(doc.doc_id)
    return for_all and set(service.settings.departments) <= store.audience(doc.doc_id)


def _meta_changes(before: str, after: str) -> tuple[tuple[str, str, str], ...]:
    """Dòng thông tin đầu file khác với bản trong kho."""
    old, new = (dict(_META_LINE.findall(text.partition("\n---\n")[0])) for text in (before, after))
    names = dict.fromkeys([*old, *new])
    return tuple(
        (name, old.get(name, ""), new.get(name, "")) for name in names if old.get(name) != new.get(name)
    )


def _may_acknowledge(preview: Preview, viewer: Viewer) -> bool:
    return all(map(viewer.may_change_access, preview.restricted))


def _draft_view(draft: Draft, state: FileState, channel: Channel, can_undo: bool) -> dict[str, Any]:
    is_undone = draft.undone_at is not None
    is_here = draft.channel == channel.name
    place = channel.destination(draft.file_name) if is_here else f"{draft.file_name}, {draft.channel}"
    return {
        "id": draft.id,
        "file_name": draft.file_name,
        "destination": place if can_undo else None,
        "base_version": draft.version,
        "sha256": draft.sha256,
        "published_by": draft.published_by,
        "published_at": draft.published_at,
        "undone_by": draft.undone_by,
        "undone_at": draft.undone_at,
        "file": None if is_undone else state,
        "can_undo": can_undo and not is_undone,
    }


@router.get("/alerts/{alert_id}/drafts")
def list_drafts(alert_id: str, service: ServiceDep, viewer: ViewerDep) -> list[dict[str, Any]]:
    """Bản nháp đã đưa ra, cũ nhất trước. Rỗng khi máy chủ chưa khai báo thư mục."""
    alert = service.readable_alert(alert_id, viewer)
    if service.draft_channel is None:
        return []
    channel, can_undo = service.draft_channel, viewer.role in DECIDERS and viewer.may_decide(alert)
    return [
        _draft_view(draft, state, channel, can_undo)
        for draft, state in _known_drafts(service, channel, alert_id)
    ]


@router.get("/alerts/{alert_id}/draft-preview")
def preview_draft(alert_id: str, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    """Cho xem khác biệt và nơi sẽ ghi. Không ghi gì."""
    _require_person(viewer)
    channel = _channel(service)
    try:
        preview = _preview(service, channel, alert_id, viewer)
    except DraftError as error:
        raise ApiError(503, "draft_folder_unavailable", str(error)) from error
    target = preview.alert.target
    return {
        "fingerprint": preview.fingerprint,
        "file_name": preview.file_name,
        "destination": channel.destination(preview.file_name),
        "is_word": preview.suffix == ".docx",
        "doc_id": preview.base.doc_id,
        "base_version": preview.base.version,
        "locator": target.locator,
        "before": target.quote,
        "after": preview.alert.verdict.proposed_text,
        "meta_changes": [
            {"field": field, "before": before, "after": after}
            for field, before, after in preview.meta_changes
        ],
        "restricted": [
            {"doc_id": doc_id, "owner": owner}
            for doc_id, owner in dict.fromkeys((doc.doc_id, doc.owner) for doc in preview.restricted)
        ],
        "can_acknowledge": _may_acknowledge(preview, viewer),
    }


@router.post("/alerts/{alert_id}/drafts")
def publish_draft(
    alert_id: str, body: PublishRequest, service: ServiceDep, viewer: ViewerDep
) -> dict[str, Any]:
    """Ghi đúng bản nháp vừa xem trước. Gửi lại cùng yêu cầu thì nhận lại file đã ghi, không ghi thêm."""
    _require_person(viewer)
    channel = _channel(service)
    with service.writing:
        service.decidable_alert(alert_id, viewer)
        _settle(service, channel, alert_id)
        known = _known_drafts(service, channel, alert_id)
        for draft, state in known:
            if draft.fingerprint == body.fingerprint and draft.undone_at is None:
                return _draft_view(draft, state, channel, can_undo=True)
        try:
            preview = _preview(service, channel, alert_id, viewer)
            if preview.fingerprint != body.fingerprint:
                raise _outdated()
            for draft, state in known:
                if draft.undone_at is None and state is FileState.INTACT:
                    raise ApiError(
                        409,
                        "draft_exists",
                        f"Cảnh báo này đã có bản nháp {draft.file_name}. Hoàn tác bản đó trước khi đưa bản"
                        " mới ra.",
                    )
            _require_acknowledged(preview, viewer, body.acknowledge_restricted)
            _write(service, channel, preview, viewer.user)
        except NameTaken as error:
            raise _outdated() from error
        except DraftError as error:
            raise ApiError(503, "draft_folder_unavailable", str(error)) from error
        draft, state = _known_drafts(service, channel, alert_id)[-1]
    return _draft_view(draft, state, channel, can_undo=True)


def _outdated() -> ApiError:
    return ApiError(
        409,
        "preview_outdated",
        "Tài liệu, cảnh báo hoặc thư mục đã đổi sau khi bạn xem trước, nên chưa ghi gì. Xem trước lại.",
    )


def _require_acknowledged(preview: Preview, viewer: Viewer, acknowledged: bool) -> None:
    if not preview.restricted:
        return
    if not _may_acknowledge(preview, viewer):
        others = [doc for doc in preview.restricted if not viewer.may_change_access(doc)]
        names = ", ".join(dict.fromkeys(f"{doc.doc_id} ({doc.owner})" for doc in others))
        raise ApiError(
            403,
            "forbidden",
            f"Bản nháp dựa trên tài liệu không mở cho mọi người mà bạn không phụ trách: {names}. Tải bản nháp"
            " về máy thay thế.",
        )
    if not acknowledged:
        names = ", ".join(dict.fromkeys(doc.doc_id for doc in preview.restricted))
        raise ApiError(
            409,
            "acknowledgement_required",
            f"{names} không mở cho mọi người, mà ai mở được thư mục cũng đọc được bản nháp. Xác nhận bạn"
            " đồng ý rồi mới ghi.",
        )


def _write(service: Service, channel: Channel, preview: Preview, user: str) -> None:
    store = service.store
    draft_id = store.start_draft(
        Draft(
            id=0,
            alert_id=preview.alert.alert_id,
            doc_id=preview.base.doc_id,
            version=preview.base.version,
            channel=channel.name,
            file_name=preview.file_name,
            sha256=digest(preview.content),
            fingerprint=preview.fingerprint,
            acknowledged=bool(preview.restricted),
            is_written=False,
            published_by=user,
            published_at=datetime.now(UTC),
            undone_by=None,
            undone_at=None,
        )
    )
    try:
        channel.write(preview.file_name, preview.content)
    except DraftError:
        store.finish_draft(draft_id, is_written=False)
        raise
    store.finish_draft(draft_id, is_written=True)


def _settle(service: Service, channel: Channel, alert_id: str) -> None:
    """Chốt các lần ghi dở do máy dừng giữa chừng, theo file thật sự có trong thư mục."""
    for draft in service.store.drafts(alert_id):
        if not draft.is_written:
            state = _state(channel, draft)
            if state is not FileState.UNAVAILABLE:
                service.store.finish_draft(draft.id, is_written=state is FileState.INTACT)


@router.post("/alerts/{alert_id}/drafts/{draft_id}/undo")
def undo_draft(alert_id: str, draft_id: int, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    """Gỡ đúng file đã ghi. File đã bị người khác sửa thì giữ nguyên và báo lại."""
    _require_person(viewer)
    channel = _channel(service)
    with service.writing:
        service.decidable_alert(alert_id, viewer)
        _settle(service, channel, alert_id)
        draft = next((draft for draft in service.store.drafts(alert_id) if draft.id == draft_id), None)
        if draft is None:
            raise ApiError(404, "not_found", "Cảnh báo này không có bản nháp đó. Tải lại trang.")
        if draft.channel != channel.name:
            raise ApiError(
                409,
                "draft_not_removed",
                f"Bản nháp này nằm ở {draft.channel}, không phải nơi máy chủ đang dùng. Tự xóa file ở đó.",
            )
        if draft.undone_at is None:
            try:
                channel.remove(draft.file_name, draft.sha256)
            except DraftError as error:
                raise ApiError(409, "draft_not_removed", str(error)) from error
            service.store.undo_draft(draft.id, viewer.user)
        draft = next(draft for draft in service.store.drafts(alert_id) if draft.id == draft_id)
    return _draft_view(draft, FileState.MISSING, channel, can_undo=True)
