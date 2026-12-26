"""Lỗi trả về cho người gọi API, theo mục Lỗi của `docs/delivery-plan/api.md`."""

from fastapi.responses import JSONResponse


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message

    def response(self) -> JSONResponse:
        return JSONResponse({"error": {"code": self.code, "message": self.message}}, status_code=self.status)


def forbidden(message: str) -> ApiError:
    return ApiError(403, "forbidden", message)
