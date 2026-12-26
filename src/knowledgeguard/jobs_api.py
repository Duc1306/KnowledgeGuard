"""Tác vụ nền và công tắc gửi ra ngoài qua HTTP, cùng luồng nền chạy các tác vụ đó."""

from dataclasses import asdict, replace
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, Request, Response
from pydantic import BaseModel, Field, StringConstraints

from knowledgeguard import accounts_api, job_results
from knowledgeguard.access import Viewer
from knowledgeguard.api import AsOf, Service, ServiceDep, ViewerDep, audit_view, rescan_view, scan_view
from knowledgeguard.audit import AuditResult
from knowledgeguard.errors import ApiError, forbidden
from knowledgeguard.job_runner import Runner, Worker
from knowledgeguard.jobs import ACTIVE, RESUMABLE, Job, JobKind, NewJob, Requester
from knowledgeguard.pipeline import RescanResult

STOP_SECONDS = 10.0  # một lần gọi LLM dài hơn mức này thì bị bỏ, và được tính là chi phí chưa xác định


STOP_HIDDEN = "Lý do chỉ hiện cho người tạo tác vụ hoặc người đọc được tài liệu."


class JobRequest(BaseModel):
    kind: JobKind
    doc_id: Annotated[str, Field(min_length=1, max_length=80)] | None = None  # bỏ trống khi rà soát toàn kho
    as_of: AsOf


class StopRequest(BaseModel):
    stopped: bool
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


router = APIRouter(prefix="/api")


class Background:
    """Luồng nền của một ứng dụng. Chỉ có một luồng chạy tác vụ, nên các tác vụ lần lượt tới lượt."""

    def __init__(self, service: Service) -> None:
        self.service = service
        self.runner = Runner(service)
        self.worker = Worker("kg-jobs", self._step)

    def start(self) -> None:
        self.service.jobs.recover()
        self.worker.start()

    def stop(self) -> None:
        self.runner.stop()
        self.worker.stop(STOP_SECONDS)

    def _step(self) -> float | None:
        return 0.0 if self.runner.run_next() else self.service.jobs.seconds_to_next()


def install(app: FastAPI, service: Service) -> None:
    app.include_router(router)
    app.state.background = Background(service)


def _background(request: Request) -> Background:
    return request.app.state.background


BackgroundDep = Annotated[Background, Depends(_background)]


@router.post("/jobs", status_code=202)
def create_job(
    body: JobRequest,
    request: Request,
    response: Response,
    service: ServiceDep,
    viewer: ViewerDep,
    background: BackgroundDep,
) -> dict[str, Any]:
    """Xếp một lượt chạy nền rồi trả lời ngay. Gửi lại khi việc đó chưa xong thì nhận lại đúng tác vụ cũ."""
    viewer.require_run("chạy tác vụ này")
    if not viewer.user:
        raise forbidden("Thiếu tên người yêu cầu. Gửi header X-KG-User.")
    if (body.kind is JobKind.AUDIT) != (body.doc_id is None):
        message = "Quét và quét lại cần mã tài liệu. Rà soát toàn kho thì không ghi mã tài liệu."
        raise ApiError(422, "invalid_request", message)
    if body.doc_id is not None:
        viewer.require_read(service.current(body.doc_id))
    if body.kind is JobKind.RESCAN and body.doc_id:
        viewer.require_rescan(body.doc_id)
    is_signed_in = service.settings.auth == "password"
    account = accounts_api.current_account(request).username if is_signed_in else None
    job = service.jobs.add(
        NewJob(
            body.kind,
            body.doc_id,
            body.as_of,
            service.judge(service.budget()).name,
            Requester(viewer.user, viewer.role, account),
        ),
        service.spending.last_call(),
    )
    background.worker.wake()
    response.headers["Location"] = f"/api/jobs/{job.job_id}"
    return job_view(service, job, viewer)


@router.get("/jobs")
def list_jobs(service: ServiceDep, viewer: ViewerDep) -> list[dict[str, Any]]:
    viewer.require_jobs("xem tác vụ nền")
    return [job_view(service, job, viewer) for job in service.jobs.recent() if _is_seen(job, viewer)]


@router.get("/jobs/{job_id}")
def get_job(job_id: str, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    viewer.require_jobs("xem tác vụ nền")
    job = _existing(service, job_id, viewer)
    return job_view(service, job, viewer) | {"result": _result_view(service, job, viewer)}


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    job = _existing(service, job_id, viewer)
    viewer.require_cancel_job(job.doc_id, job.requester.name)
    if not service.jobs.cancel(job_id):
        raise ApiError(409, "blocked", "Tác vụ này đã dừng nên không cần hủy. Tải lại trang.")
    return job_view(service, _existing(service, job_id, viewer), viewer)


@router.post("/jobs/{job_id}/resume")
def resume_job(
    job_id: str, service: ServiceDep, viewer: ViewerDep, background: BackgroundDep
) -> dict[str, Any]:
    """Chạy tiếp phần còn lại với ngân sách mới. Các cặp đã xét không được hỏi lại."""
    job = _existing(service, job_id, viewer)
    viewer.require_resume_job(job.doc_id, job.requester.name, job.kind is JobKind.RESCAN)
    if not service.jobs.resume(job_id, service.spending.last_call()):
        message = "Chỉ chạy tiếp được tác vụ đang tạm dừng hoặc bị lỗi. Tải lại trang để xem trạng thái mới."
        raise ApiError(409, "blocked", message)
    background.worker.wake()
    return job_view(service, _existing(service, job_id, viewer), viewer)


@router.get("/outbound")
def get_outbound(service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    viewer.require_jobs("xem việc gửi ra ngoài")
    spent, is_stopped = service.spending.today(), service.switch.is_stopped
    return {
        "allowed": service.settings.outbound.is_on,
        "stopped": is_stopped,
        "can_change": viewer.may_set_outbound(not is_stopped),
        "history": [asdict(change) for change in service.switch.history()],
        "today": {
            "calls": spent.calls,
            "cost_usd": spent.usd,
            "uncertain_usd": spent.uncertain_usd,
            "max_usd": service.spending.max_usd_per_day,
        },
    }


@router.put("/outbound/stop")
def set_outbound_stop(body: StopRequest, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    """Dừng hoặc mở lại việc gửi nội dung ra ngoài. Có hiệu lực từ yêu cầu tiếp theo tới LLM."""
    viewer.require_set_outbound(body.stopped)
    if not viewer.user:
        raise forbidden("Thiếu tên người thay đổi. Gửi header X-KG-User.")
    service.switch.set(body.stopped, viewer.user, body.note)
    return get_outbound(service, viewer)


def _is_seen(job: Job, viewer: Viewer) -> bool:
    return viewer.may_see_job(job.doc_id, job.requester.name)


def _existing(service: Service, job_id: str, viewer: Viewer) -> Job:
    job = service.jobs.get(job_id)
    if job is None or not _is_seen(job, viewer):
        raise ApiError(404, "not_found", "Không có tác vụ này. Tải lại danh sách tác vụ.")
    return job


def job_view(service: Service, job: Job, viewer: Viewer) -> dict[str, Any]:
    spent = service.spending.of_job(job.job_id)
    requester, is_rescan = job.requester.name, job.kind is JobKind.RESCAN
    is_known = _is_known(job, viewer)
    # Lý do dừng có thể nêu mã tài liệu, và rà soát toàn kho đọc cả tài liệu của phòng ban khác.
    is_private = service.store.default_department is not None and job.doc_id is None
    tells_why = is_known and (not is_private or requester == viewer.user)
    return {
        "job_id": job.job_id,
        "kind": job.kind,
        "doc_id": job.doc_id if is_known else None,
        "as_of": job.as_of,
        "judge": job.judge,
        "status": job.status,
        "stop": {"code": job.stop_code, "reason": job.stop_reason if tells_why else STOP_HIDDEN}
        if job.stop_code
        else None,
        "requested_by": requester,
        "judged": job.judged,
        "failed": job.failed,
        "remaining": job.remaining,
        "cost_usd": spent.usd,
        "uncertain_usd": spent.uncertain_usd,
        "attempts": job.attempts,
        "next_try_at": job.next_try_at,
        "documents": len(job.inputs),
        "created_at": job.created_at,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
        "replaced_by": job.replaced_by,
        "has_result": job.result is not None and is_known,
        "can_cancel": job.status in ACTIVE and viewer.may_cancel_job(job.doc_id, requester),
        "can_resume": job.status in RESUMABLE and viewer.may_resume_job(job.doc_id, requester, is_rescan),
    }


def _is_known(job: Job, viewer: Viewer) -> bool:
    """Người xem được biết tác vụ này về tài liệu nào."""
    return job.doc_id is None or viewer.reaches(job.doc_id)


def _result_view(service: Service, job: Job, viewer: Viewer) -> dict[str, Any] | None:
    """Kết quả với quyền của người đang xem, không phải của người tạo tác vụ."""
    if job.result is None or not _is_known(job, viewer):
        return None
    result = job_results.load(job.kind, job.result, service.store)
    if isinstance(result, RescanResult):
        return rescan_view(service, result, viewer)
    # Tác vụ có thể chạy nhiều lần, nên lấy tổng thời gian và chi phí của mọi lần.
    result = replace(result, duration_ms=job.active_ms, cost_usd=service.spending.of_job(job.job_id).usd)
    if isinstance(result, AuditResult):
        return audit_view(service, result, viewer)
    return scan_view(service, result, viewer)
