"""Chuyển việc, thông báo, lịch làm việc và tình trạng gửi email qua HTTP, cùng luồng nền của chúng."""

import os
import time
from dataclasses import asdict
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel, Field, StringConstraints

from knowledgeguard import deployment, work_calendar
from knowledgeguard.api import AsOf, Service, ServiceDep, ViewerDep, open_case
from knowledgeguard.errors import ApiError
from knowledgeguard.job_runner import Worker
from knowledgeguard.mailer import Mailer, MailLine, SmtpMailer
from knowledgeguard.models import Alert
from knowledgeguard.outbound import EMAIL, OUTBOUND_ENV, PROVIDERS_ENV, SMTP_HOST_ENV, SMTP_PASSWORD_ENV
from knowledgeguard.outbox import Courier, Message
from knowledgeguard.settings import Settings, SettingsError
from knowledgeguard.tasks import Board, name_of
from knowledgeguard.work_calendar import DayKind

STOP_SECONDS = 5.0
CHECK_EVERY = 600.0  # giây, giữa hai lần xét ngày mới và việc không còn ai nhận
NO_EMAIL = "Máy chủ chưa khai báo máy chủ thư."

Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class TransferRequest(BaseModel):
    to: str = Field(min_length=1, max_length=200)  # tên đăng nhập
    reason: Reason
    revision: int  # `Task.revision` mà người chuyển đang xem


class ReadRequest(BaseModel):
    ids: list[int] = Field(max_length=200)


class CalendarRequest(BaseModel):
    days: list[AsOf] = Field(min_length=1, max_length=400)
    kind: DayKind | None  # None là bỏ khai báo
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""


class Notifier:
    """Luồng nền: xét ngoại lệ hết hạn, việc quá hạn và việc không còn ai nhận, rồi gửi email đang chờ."""

    def __init__(self, service: Service, mailer: Mailer | None) -> None:
        self._service = service
        self._checked_on: date | None = None
        self._next_check = 0.0
        self.worker = Worker("kg-notices", self.step)
        self.courier: Courier | None = None
        self.use(mailer)

    def use(self, mailer: Mailer | None) -> None:
        service, outbox = self._service, self._service.outbox
        outbox.sends_email = mailer is not None
        outbox.on_email = self.worker.wake
        if mailer is None:
            self.courier = None
            outbox.drop_waiting("Việc gửi email đã tắt.")
        else:
            self.courier = Courier(outbox, mailer, self._check, lambda: service.switch.is_stopped)

    def start(self) -> None:
        self.worker.start()

    def stop(self) -> None:
        self.worker.stop(STOP_SECONDS)

    def recheck(self) -> None:
        """Xét lại ai đang giữ việc ngay, vì tài khoản vừa đổi."""
        self._next_check = 0.0
        self.worker.wake()

    def step(self) -> float:
        service, now = self._service, time.monotonic()
        if self._checked_on != service.today or now >= self._next_check:
            self._checked_on, self._next_check = service.today, now + CHECK_EVERY
            service.desk.watch(service.cases())
        rest = self.courier.step() if self.courier else None
        return CHECK_EVERY if rest is None else min(rest, CHECK_EVERY)

    def _check(self, message: Message) -> tuple[str, MailLine] | str:
        """Xét lại người nhận ngay trước khi gửi, theo tài khoản, quyền và vụ việc của lúc này."""
        service = self._service
        board = service.desk.board()
        account = board.account(message.username)
        if account is None or not account.active:
            return "Tài khoản đã bị khóa."
        if not account.email:
            return "Tài khoản không còn địa chỉ email."
        smtp = service.settings.smtp
        if smtp is None or not smtp.allows(account.email):
            return "Tên miền của địa chỉ nhận không nằm trong KG_EMAIL_DOMAINS."
        alert = _current(board, message, service, account.username)
        if alert is None:
            return "Việc đã xong, đã chuyển cho người khác, hoặc người nhận không còn quyền."
        return account.email, MailLine(message.case_id, message.kind, alert.due_on)


def _current(board: Board, message: Message, service: Service, username: str) -> Alert | None:
    """Cảnh báo còn mở mà người này vẫn đang giữ."""
    account, alert = board.account(username), board.open_alert(board.root(message.case_id))
    if account is None or alert is None:
        return None
    task = board.task(alert, board.root(message.case_id))
    return alert if board.is_mine(task, alert, service.account_viewer(account)) else None


def mailer_from(settings: Settings) -> Mailer | None:
    """Kênh email. None khi chưa khai báo máy chủ thư hoặc chính sách chưa cho gửi."""
    if settings.smtp is None:
        return None
    if settings.mode != "server":
        raise SettingsError(
            f"{SMTP_HOST_ENV} chỉ dùng khi KG_MODE=server, vì liên kết trong thư cần địa chỉ KG_PUBLIC_URL."
            " Bỏ biến này khi chạy trên máy của bạn."
        )
    if email_problem(settings):
        return None
    password = os.environ.get(SMTP_PASSWORD_ENV, "")
    if settings.smtp.user and not password:
        raise SettingsError(f"Có KG_SMTP_USER nhưng thiếu {SMTP_PASSWORD_ENV}. Đặt mật khẩu hộp thư.")
    return SmtpMailer(settings.smtp, password, deployment.public_origin(settings.public_url))


def email_problem(settings: Settings) -> str | None:
    if settings.smtp is None:
        return NO_EMAIL
    if EMAIL not in settings.outbound.providers:
        return (
            f"Chính sách chưa cho gửi email. Đặt {OUTBOUND_ENV}=on và thêm {EMAIL} vào {PROVIDERS_ENV} nếu"
            " công ty cho phép."
        )
    return None


def install(app: FastAPI, service: Service) -> None:
    app.include_router(router)
    app.state.notifier = Notifier(service, mailer_from(service.settings))


router = APIRouter(prefix="/api")


# Chuyển việc


@router.get("/cases/{case_id}/assignees")
def list_assignees(case_id: str, service: ServiceDep, viewer: ViewerDep) -> list[dict[str, str]]:
    """Tài khoản nhận được việc này: có quyền quyết định và đọc được mọi tài liệu làm bằng chứng."""
    _, state = open_case(service, case_id, viewer)
    alert, board = state.current, service.desk.board()
    if alert is None:
        return []
    viewer.require_transfer(alert, board.evidence(alert))
    found = board.candidates(alert, board.task(alert, state.case_id))
    return [{"username": account.username, "name": name_of(account)} for account in found]


@router.post("/cases/{case_id}/transfers")
def transfer_case(
    case_id: str, body: TransferRequest, service: ServiceDep, viewer: ViewerDep
) -> dict[str, Any]:
    """Giao việc cho một người. Hạn giữ nguyên, để chuyển việc không thành cách lùi hạn."""
    with service.store.transaction():
        book, state = open_case(service, case_id, viewer)
        if state.current is None:
            raise ApiError(409, "blocked", "Việc này chưa tới ngày xử lý nên chưa chuyển được.")
        service.desk.transfer(
            service.desk.board(), state.case_id, state.current, body.to, body.reason, body.revision, viewer
        )
        [view] = service.case_views(book, [state], viewer)
    return view


# Thông báo trong ứng dụng


@router.get("/notifications")
def list_notifications(service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    """Thông báo của người đang đăng nhập. Bản demo không có tài khoản nên luôn trống."""
    if not viewer.account:
        return {"unread": 0, "items": []}
    board = service.desk.board()
    items = []
    for message in service.outbox.of_person(viewer.account):
        alert = _current(board, message, service, viewer.account)
        items.append(
            {
                "id": message.id,
                "kind": message.kind,
                "case_id": message.case_id,
                "created_at": message.created_at,
                "read": message.read_at is not None,
                "current": alert is not None,
                "due_on": alert.due_on if alert else None,
            }
        )
    return {"unread": sum(item["current"] and not item["read"] for item in items), "items": items}


@router.post("/notifications/read")
def read_notifications(body: ReadRequest, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    if viewer.account:
        service.outbox.mark_read(viewer.account, body.ids)
    return list_notifications(service, viewer)


# Tình trạng gửi email


@router.get("/outbox")
def get_outbox(service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    """Email đang chờ, đã gửi, lỗi và đã bỏ. Chỉ có mã vụ việc và tên đăng nhập."""
    viewer.require_outbox()
    return {
        "problem": email_problem(service.settings),
        "stopped": service.switch.is_stopped,
        "counts": service.outbox.email_counts(),
        "problems": [
            {
                name: value
                for name, value in asdict(message).items()
                if name
                in {"id", "username", "status", "problem", "attempts", "created_at", "kind", "case_id"}
            }
            for message in service.outbox.email_problems()
        ],
    }


@router.post("/outbox/{message_id}/retry")
def retry_email(message_id: int, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    viewer.require_outbox()
    if not service.outbox.retry(message_id):
        raise ApiError(409, "blocked", "Chỉ gửi lại được email đang bị lỗi. Tải lại trang.")
    return get_outbox(service, viewer)


# Lịch làm việc


@router.get("/calendar")
def get_calendar(service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    return {
        "days": [asdict(item) for item in work_calendar.marked_days(service.store)],
        "can_change": viewer.administers,
        "changes": [asdict(change) for change in work_calendar.changes(service.store)],
    }


@router.put("/calendar")
def set_calendar(body: CalendarRequest, service: ServiceDep, viewer: ViewerDep) -> dict[str, Any]:
    """Khai báo ngày nghỉ hoặc ngày làm bù. Hạn đã giao giữ nguyên, chỉ hạn đặt sau này theo lịch mới."""
    viewer.require_calendar()
    work_calendar.mark(service.store, body.days, body.kind, body.note, viewer.user)
    return get_calendar(service, viewer)
