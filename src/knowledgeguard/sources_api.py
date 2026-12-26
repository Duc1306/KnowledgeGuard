"""Thư mục được theo dõi, qua HTTP: tình trạng kết nối, tệp đang chờ người xử lý, và luồng nền đồng bộ."""

import time
from collections.abc import Callable
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, Request
from pydantic import BaseModel, Field

from knowledgeguard import api
from knowledgeguard.access import DECIDERS, Viewer
from knowledgeguard.api import DocumentMeta, Service, ServiceDep, ViewerDep
from knowledgeguard.errors import ApiError, forbidden
from knowledgeguard.ingest import IngestError, Role
from knowledgeguard.job_runner import Worker
from knowledgeguard.jobs import JobKind, NewJob, Requester
from knowledgeguard.models import DocVersion
from knowledgeguard.settings import Settings, SettingsError
from knowledgeguard.source_sync import FileState, NotImportable, SourceSync, TrackedFile, checksum_of
from knowledgeguard.sources import FolderSource, SourceBusy, SourceRefused
from knowledgeguard.store import StoreError

SYSTEM = "Đồng bộ thư mục"
STOP_SECONDS = 5.0
_IMPORTABLE = frozenset({FileState.NEEDS_INFO, FileState.NEEDS_APPROVAL})


class ImportRequest(BaseModel):
    checksum: str = Field(max_length=64)  # của nội dung mà người gửi đã xem
    meta: DocumentMeta | None = None  # bắt buộc với Word và PDF


class Folder:
    """Luồng nền xem thư mục theo chu kỳ và đưa thay đổi vào kho."""

    def __init__(self, service: Service, root: Path, wake_jobs: Callable[[], None]) -> None:
        self.root = root
        self._service = service
        self._wake_jobs = wake_jobs
        self._next_poll = 0.0
        self._is_check_wanted = False
        self.sync = SourceSync(
            service.store,
            FolderSource(root, service.settings.max_upload_bytes),
            service.writing,
            self._queue_scan,
            service.clock,
        )
        self.worker = Worker("kg-folder", self._step)

    @property
    def is_autoscan(self) -> bool:
        return self._service.settings.source_autoscan

    def start(self) -> None:
        self.worker.start()

    def stop(self) -> None:
        self.worker.stop(STOP_SECONDS)

    def check_now(self) -> None:
        """Xem thư mục ngay và đọc lại nội dung mọi tệp."""
        self._is_check_wanted = True
        self.worker.wake()

    def _step(self) -> float:
        now = time.monotonic()
        if self._is_check_wanted or now >= self._next_poll:
            check_content, self._is_check_wanted = self._is_check_wanted, False
            self.sync.poll(check_content)
            self._next_poll = now + self._service.settings.source_poll_seconds
        self.sync.handle()
        rest = self._next_poll - time.monotonic()
        if at := self.sync.next_event_at():
            rest = min(rest, (at - self._service.clock()) / timedelta(seconds=1))
        return max(rest, 0.0)

    def _queue_scan(self, doc: DocVersion, event_key: str) -> None:
        service = self._service
        if not self.is_autoscan:
            return
        judge = service.judge(service.budget()).name
        who = Requester(SYSTEM, Role.HR)
        service.jobs.add(
            NewJob(JobKind.SCAN, doc.doc_id, service.today, judge, who, event_key),
            service.spending.last_call(),
        )
        self._wake_jobs()


def check(settings: Settings) -> None:
    """Từ chối khởi động khi việc theo dõi thư mục sẽ làm lộ tài liệu hoặc ghi vào chính thư mục đó."""
    if settings.source_dir is None:
        return
    if settings.auth != "password":
        raise SettingsError(
            "KG_SOURCE_DIR cần KG_AUTH=password. Ở bản demo, tài liệu chưa phân loại mở cho mọi vai nên tệp"
            " trong thư mục sẽ lộ ngay khi được đọc."
        )
    if Path(settings.db).resolve().is_relative_to(settings.source_dir.resolve()):
        raise SettingsError(
            "KG_DB đang nằm trong KG_SOURCE_DIR. Đặt kho ở nơi khác, vì thư mục nguồn chỉ được đọc."
        )


def install(app: FastAPI, service: Service) -> None:
    app.include_router(router)
    root = service.settings.source_dir
    app.state.folder = Folder(service, root, app.state.background.worker.wake) if root else None


def _folder(request: Request) -> Folder:
    if request.app.state.folder is None:
        message = "Máy chủ không theo dõi thư mục nào. Đặt KG_SOURCE_DIR theo README rồi khởi động lại."
        raise ApiError(404, "not_found", message)
    return request.app.state.folder


FolderDep = Annotated[Folder, Depends(_folder)]
router = APIRouter(prefix="/api")


@router.get("/source")
def get_source(request: Request, viewer: ViewerDep) -> dict[str, Any]:
    viewer.require_source("xem thư mục được theo dõi")
    folder: Folder | None = request.app.state.folder
    if folder is None:
        return {"enabled": False, "status": None, "files": [], "can_sync": False, "autoscan": False}
    status = asdict(folder.sync.status())
    rejected = [{"path": path, "reason": reason} for path, reason in status.pop("rejected")]
    return {
        "enabled": True,
        "status": status | {"rejected": rejected if viewer.administers else []},
        "files": [
            _file_view(file, viewer) for file in folder.sync.files() if viewer.may_handle_file(file.doc_id)
        ],
        "can_sync": viewer.administers,
        "autoscan": folder.is_autoscan,
    }


@router.post("/source/sync", status_code=202)
def sync_now(request: Request, folder: FolderDep, viewer: ViewerDep) -> dict[str, Any]:
    viewer.require_sync()
    folder.check_now()
    return get_source(request, viewer)


@router.post("/source/files/{file_key}/import")
def import_file(
    file_key: str, body: ImportRequest, folder: FolderDep, service: ServiceDep, viewer: ViewerDep
) -> dict[str, Any]:
    """Nhập một tệp đang chờ, sau khi có người điền thông tin hoặc đồng ý cho nó thay thế tài liệu khác."""
    viewer.require_role(DECIDERS, "nhập tệp từ thư mục")
    with service.writing:
        file = next((known for known in folder.sync.files() if known.file_key == file_key), None)
        if file is None:
            raise ApiError(404, "not_found", "Không có tệp này trong danh sách. Tải lại trang.")
        if not viewer.may_handle_file(file.doc_id):
            who = "HR" if service.store.default_department is None else "người phân xử"
            raise forbidden(f"Bạn không phụ trách tài liệu của tệp này. Nhờ {who} nhập.")
        if file.state not in _IMPORTABLE:
            raise ApiError(409, "blocked", "Tệp này không còn chờ nhập. Tải lại trang.")
        doc = _import(folder, service, viewer, file, body)
    return service.document_view(doc, viewer)


def _import(
    folder: Folder, service: Service, viewer: Viewer, file: TrackedFile, body: ImportRequest
) -> DocVersion:
    sync = folder.sync
    if file.needs_meta and body.meta is None:
        raise ApiError(400, "invalid_document", "Điền thông tin tài liệu trước khi nhập file Word hoặc PDF.")
    if not file.needs_meta and body.meta is not None:
        raise ApiError(400, "invalid_document", "File .md lấy thông tin từ đầu trang của chính nó.")
    try:
        content = sync.read(file)
        checksum = checksum_of(content)
        if checksum != body.checksum:
            raise SourceBusy("Tệp đã đổi sau khi bạn mở trang.")
        parsed = sync.parse(file, content, body.meta.as_text() if body.meta else content.meta)
        original = sync.original(file, content)
        with service.store.transaction():
            if body.meta:
                _, doc = api._add_document(service, viewer, parsed, False, original)
            else:
                viewer.require_add(parsed.version)
                doc, _ = sync.add(parsed, original, is_approved=True)
            sync.link(file, doc, checksum)
    except SourceBusy as error:
        message = f"{error} Đợi lần đồng bộ sau rồi tải lại trang."
        raise ApiError(409, "version_conflict", message) from error
    except SourceRefused as error:
        raise ApiError(400, "invalid_document", str(error)) from error
    except NotImportable as error:
        raise ApiError(409, "version_conflict", error.problem) from error
    except (IngestError, StoreError) as error:
        problem = str(error).removeprefix(f"{getattr(error, 'path', '')}: ")
        raise ApiError(400, "invalid_document", f"Không đọc được file: {problem}. Sửa file.") from error
    return doc


def _file_view(file: TrackedFile, viewer: Viewer) -> dict[str, Any]:
    return {
        "file_key": file.file_key,
        "path": file.path,
        "state": file.state,
        "problem": file.problem,
        "modified_at": file.modified_at,
        "synced_at": file.synced_at,
        "doc_id": file.doc_id,
        "version": file.version,
        "checksum": file.checksum,
        "needs_meta": file.needs_meta,
        "can_import": file.state in _IMPORTABLE and viewer.may_handle_file(file.doc_id),
    }
