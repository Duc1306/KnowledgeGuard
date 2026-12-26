"""Đăng nhập và quản lý tài khoản qua HTTP. Chỉ được gắn vào ứng dụng khi `KG_AUTH=password`."""

from dataclasses import asdict
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field, SecretStr
from starlette.concurrency import run_in_threadpool

from knowledgeguard.accounts import SESSION_SECONDS, Account, AccountError, Accounts, ErrorCode
from knowledgeguard.errors import ApiError
from knowledgeguard.ingest import Role

COOKIE = "kg_session"
STATUS: dict[ErrorCode, int] = {
    "unauthenticated": 401,
    "too_many_attempts": 429,
    "wrong_password": 400,
    "invalid_account": 400,
    "account_exists": 409,
    "last_hr": 409,
    "last_admin": 409,
    "not_found": 404,
    "busy": 503,
}
# Mọi đường dẫn khác, kể cả đường dẫn được thêm sau này, đều cần phiên đăng nhập.
OPEN_ROUTES = frozenset({("GET", "/api/health"), ("POST", "/api/session")})
# Người đang dùng mật khẩu do HR đặt chỉ xem được mình là ai, đổi mật khẩu và đăng xuất.
FIRST_LOGIN_ROUTES = frozenset(
    {("GET", "/api/session"), ("DELETE", "/api/session"), ("POST", "/api/session/password")}
)

Password = Annotated[SecretStr, Field(max_length=1000)]


class LoginRequest(BaseModel):
    username: str = Field(max_length=200)
    password: Password


class PasswordRequest(BaseModel):
    current_password: Password
    new_password: Password


class NewAccount(BaseModel):
    username: str = Field(max_length=200)
    display_name: str
    role: Role
    unit: str = ""
    department: str = ""
    is_admin: bool = False
    email: str = ""
    password: Password


class AccountChange(BaseModel):
    display_name: str | None = None
    role: Role | None = None
    unit: str | None = None
    department: str | None = None
    is_admin: bool | None = None
    email: str | None = None
    active: bool | None = None
    password: Password | None = None


def current_account(request: Request) -> Account:
    """Tài khoản mà `install` đã đọc từ phiên."""
    return request.state.account


def _hr(request: Request, account: Annotated[Account, Depends(current_account)]) -> Account:
    """Người quản lý tài khoản: HR, hoặc quản trị hệ thống khi kho chia phòng ban."""
    if _accounts(request).departments:
        if not account.is_admin:
            raise ApiError(
                403, "forbidden", "Chỉ quản trị hệ thống được quản lý tài khoản. Liên hệ quản trị."
            )
        return account
    if account.role is not Role.HR:
        raise ApiError(403, "forbidden", "Chỉ HR được quản lý tài khoản. Liên hệ HR nếu bạn cần thay đổi.")
    return account


def _accounts(request: Request) -> Accounts:
    return request.app.state.accounts


AccountsDep = Annotated[Accounts, Depends(_accounts)]
AccountDep = Annotated[Account, Depends(current_account)]
HrDep = Annotated[Account, Depends(_hr)]
router = APIRouter(prefix="/api")


@router.post("/session")
def log_in(body: LoginRequest, request: Request, accounts: AccountsDep) -> JSONResponse:
    token, account = accounts.login(body.username, body.password.get_secret_value())
    if previous := request.cookies.get(COOKIE):
        accounts.logout(previous)
    response = JSONResponse(asdict(account))
    response.set_cookie(
        COOKIE,
        token,
        max_age=SESSION_SECONDS,
        path="/",
        secure=request.app.state.public_origin is not None or _is_https(request),
        httponly=True,
        samesite="strict",
    )
    return response


@router.get("/session")
def who_am_i(account: AccountDep) -> dict[str, Any]:
    return asdict(account)


@router.delete("/session")
def log_out(request: Request, accounts: AccountsDep) -> Response:
    accounts.logout(request.cookies[COOKIE])
    return _signed_out()


@router.post("/session/password")
def change_password(body: PasswordRequest, account: AccountDep, accounts: AccountsDep) -> Response:
    accounts.change_password(
        account.username, body.current_password.get_secret_value(), body.new_password.get_secret_value()
    )
    return _signed_out()


@router.get("/accounts")
def list_accounts(_: HrDep, accounts: AccountsDep) -> list[dict[str, Any]]:
    return [asdict(account) for account in accounts.all()]


@router.post("/accounts")
def add_account(body: NewAccount, _: HrDep, accounts: AccountsDep) -> dict[str, Any]:
    password = body.password.get_secret_value()
    account = accounts.add(
        body.username,
        body.display_name,
        body.role,
        password,
        unit=body.unit,
        temporary=True,
        department=body.department,
        is_admin=body.is_admin,
        email=body.email,
    )
    return asdict(account)


@router.patch("/accounts/{username}")
def change_account(
    username: str, body: AccountChange, request: Request, hr: HrDep, accounts: AccountsDep
) -> dict[str, Any]:
    if body.password is not None and username.strip().lower() == hr.username:
        raise ApiError(
            400, "invalid_account", "Mở trang Đổi mật khẩu để đổi mật khẩu của bạn. Trang đó hỏi mật khẩu cũ."
        )
    is_self = username.strip().lower() == hr.username
    if (
        accounts.departments
        and is_self
        and any(
            new is not None and new != getattr(hr, field)
            for field, new in body.model_dump(include={"role", "unit", "department", "is_admin"}).items()
        )
    ):
        raise ApiError(
            400,
            "invalid_account",
            "Bạn không tự đổi được vai trò, đơn vị, phòng ban hay quyền quản trị của mình. Nhờ một quản trị"
            " khác đổi.",
        )
    account = accounts.update(
        username,
        display_name=body.display_name,
        role=body.role,
        unit=body.unit,
        active=body.active,
        password=None if body.password is None else body.password.get_secret_value(),
        temporary=True,
        department=body.department,
        is_admin=body.is_admin,
        email=body.email,
    )
    request.app.state.notifier.recheck()
    return asdict(account)


@router.get("/accounts/{username}/sessions")
def list_sessions(username: str, _: HrDep, accounts: AccountsDep) -> list[dict[str, datetime]]:
    return [
        {name: datetime.fromtimestamp(at, UTC) for name, at in asdict(session).items()}
        for session in accounts.sessions(username)
    ]


@router.delete("/accounts/{username}/sessions")
def end_sessions(username: str, _: HrDep, accounts: AccountsDep) -> Response:
    accounts.end_sessions(username)
    return Response(status_code=204)


def _signed_out() -> Response:
    response = Response(status_code=204)
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict")
    return response


def _is_https(request: Request) -> bool:
    """Next.js chuyển tiếp bằng http và ghi giao thức của trình duyệt vào X-Forwarded-Proto."""
    forwarded = request.headers.get("x-forwarded-proto", "").split(",")[0].strip()
    return (forwarded or request.url.scheme) == "https"


def _is_from_another_site(request: Request) -> bool:
    """So Origin với địa chỉ người dùng đang mở.

    Ở chế độ server, địa chỉ đó là KG_PUBLIC_URL. Các header X-Forwarded-* không được dùng tới, vì ai gọi
    thẳng tới cổng của Next.js hoặc FastAPI cũng tự ghi được.

    Next.js đổi Host thành địa chỉ của FastAPI và ghi Host gốc vào X-Forwarded-Host, đè lên giá trị mà bên
    gọi tự gửi. Khi gọi thẳng FastAPI thì không có header này.
    """
    origin = request.headers.get("origin")
    if public_origin := request.app.state.public_origin:
        return origin is not None and origin.lower() != public_origin
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host", "")).lower()
    return origin is not None and origin.lower() not in (f"http://{host}", f"https://{host}")


def install(app: FastAPI, accounts: Accounts, public_origin: str | None = None) -> None:
    """Gắn các đường dẫn đăng nhập và chặn mọi yêu cầu chưa có phiên trước khi đọc nội dung gửi lên.

    `public_origin` là địa chỉ https duy nhất được dùng ở chế độ server. Khi đó cookie luôn có `Secure`.
    """
    app.state.accounts = accounts
    app.state.public_origin = public_origin
    app.include_router(router)

    @app.exception_handler(AccountError)
    async def on_account_error(_: Request, error: AccountError) -> JSONResponse:
        return ApiError(STATUS[error.code], error.code, error.message).response()

    @app.middleware("http")
    async def require_session(request: Request, call_next: Any) -> Response:
        if request.method != "GET" and _is_from_another_site(request):
            message = "Yêu cầu đến từ một trang khác nên bị từ chối. Mở lại KnowledgeGuard rồi thử lại."
            return ApiError(403, "wrong_origin", message).response()
        # `request.url` được ghép từ header Host do bên gọi gửi, nên lấy đường dẫn từ chính yêu cầu.
        route = request.method, request.scope["path"]
        if route in OPEN_ROUTES:
            return await call_next(request)
        token = request.cookies.get(COOKIE)
        account = await run_in_threadpool(accounts.session, token) if token else None
        if account is None:
            message = "Bạn chưa đăng nhập hoặc phiên đã hết hạn. Đăng nhập lại để tiếp tục."
            return ApiError(401, "unauthenticated", message).response()
        if account.must_change_password and route not in FIRST_LOGIN_ROUTES:
            message = "Mật khẩu của bạn do HR đặt. Đổi sang mật khẩu riêng để tiếp tục."
            return ApiError(403, "password_change_required", message).response()
        request.state.account = account
        return await call_next(request)
