"""Đăng nhập và quản lý tài khoản qua HTTP. Chỉ được gắn vào ứng dụng khi `KG_AUTH=password`."""

from dataclasses import asdict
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
    password: Password


class AccountChange(BaseModel):
    display_name: str | None = None
    role: Role | None = None
    unit: str | None = None
    active: bool | None = None
    password: Password | None = None


def current_account(request: Request) -> Account:
    """Tài khoản mà `install` đã đọc từ phiên."""
    return request.state.account


def _hr(account: Annotated[Account, Depends(current_account)]) -> Account:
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
        secure=_is_https(request),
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
        body.username, body.display_name, body.role, password, unit=body.unit, temporary=True
    )
    return asdict(account)


@router.patch("/accounts/{username}")
def change_account(username: str, body: AccountChange, hr: HrDep, accounts: AccountsDep) -> dict[str, Any]:
    if body.password is not None and username.strip().lower() == hr.username:
        raise ApiError(
            400, "invalid_account", "Mở trang Đổi mật khẩu để đổi mật khẩu của bạn. Trang đó hỏi mật khẩu cũ."
        )
    account = accounts.update(
        username,
        display_name=body.display_name,
        role=body.role,
        unit=body.unit,
        active=body.active,
        password=None if body.password is None else body.password.get_secret_value(),
        temporary=True,
    )
    return asdict(account)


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

    Next.js đổi Host thành địa chỉ của FastAPI và ghi Host gốc vào X-Forwarded-Host, đè lên giá trị mà bên
    gọi tự gửi. Khi gọi thẳng FastAPI thì không có header này.
    """
    origin = request.headers.get("origin")
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host", "")).lower()
    return origin is not None and origin.lower() not in (f"http://{host}", f"https://{host}")


def install(app: FastAPI, accounts: Accounts) -> None:
    """Gắn các đường dẫn đăng nhập và chặn mọi yêu cầu chưa có phiên trước khi đọc nội dung gửi lên."""
    app.state.accounts = accounts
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
