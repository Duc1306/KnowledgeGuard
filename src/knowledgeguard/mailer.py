"""Gửi thư thông báo qua máy chủ SMTP của doanh nghiệp.

Thư chỉ có mã vụ việc, loại việc, hạn và liên kết phải đăng nhập mới mở được. `MailLine` không có chỗ cho tên
tài liệu, trích dẫn hay tên người, nên nơi gọi không thể đưa chúng vào thư.
"""

import smtplib
import ssl
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from email.message import EmailMessage
from email.policy import SMTP
from typing import Protocol

from knowledgeguard.outbound import SmtpEndpoint

TIMEOUT = 20.0
_KINDS = {
    "opened": "Việc mới",
    "reopened": "Việc được mở lại",
    "transferred": "Việc được chuyển cho bạn",
    "escalated": "Việc quá hạn, chuyển tới bạn",
    "unattended": "Việc chưa có người nhận, cần giao lại",
}


@dataclass(frozen=True)
class MailLine:
    """Một việc trong thư."""

    case_id: str
    kind: str  # `tasks.EventKind`
    due_on: date


class MailError(Exception):
    """Chưa gửi được. Câu báo không chứa địa chỉ người nhận hay câu trả lời nguyên văn của máy chủ thư."""

    def __init__(self, message: str, is_final: bool = False) -> None:
        super().__init__(message)
        self.is_final = is_final  # thử lại cũng không được, ví dụ địa chỉ không tồn tại


class Mailer(Protocol):
    def send(self, address: str, key: str, lines: Sequence[MailLine]) -> None: ...


def compose(sender: str, address: str, key: str, lines: Sequence[MailLine], origin: str) -> EmailMessage:
    message = EmailMessage(policy=SMTP)  # policy này từ chối tiêu đề có ký tự xuống dòng
    message["From"] = sender
    message["To"] = address
    message["Message-ID"] = f"<kg-{key}@{sender.rpartition('@')[2]}>"
    message["Auto-Submitted"] = "auto-generated"
    only = lines[0]
    message["Subject"] = (
        f"KnowledgeGuard: {_KINDS[only.kind].lower()}, {only.case_id}"
        if len(lines) == 1
        else f"KnowledgeGuard: {len(lines)} việc cần xem"
    )
    shown = [
        f"{_KINDS[line.kind]}\n"
        f"Mã vụ việc: {line.case_id}\n"
        f"Hạn xử lý: {line.due_on:%d/%m/%Y}\n"
        f"Mở việc này: {origin}/?case={line.case_id}\n"
        for line in lines
    ]
    footer = "Liên kết cần đăng nhập. Nội dung tài liệu không được gửi qua thư."
    message.set_content("\n".join([*shown, footer, ""]))
    return message


class SmtpMailer:
    def __init__(self, endpoint: SmtpEndpoint, password: str, origin: str) -> None:
        self._endpoint = endpoint
        self._password = password
        self._origin = origin

    def send(self, address: str, key: str, lines: Sequence[MailLine]) -> None:
        end = self._endpoint
        try:
            message = compose(end.sender, address, key, lines, self._origin)
            with self._connect() as server:
                if end.user:
                    server.login(end.user, self._password)
                server.send_message(message, end.sender, [address])
        except smtplib.SMTPRecipientsRefused as error:
            code = next((code for code, _ in error.recipients.values()), 0)
            raise MailError(f"Máy chủ thư từ chối người nhận (mã {code}).", 500 <= code < 600) from error
        except smtplib.SMTPNotSupportedError as error:
            raise MailError(
                "Máy chủ thư không hỗ trợ TLS hoặc cách đăng nhập này nên thư không được gửi."
            ) from error
        except smtplib.SMTPResponseException as error:
            raise MailError(f"Máy chủ thư báo lỗi (mã {error.smtp_code}).") from error
        except ssl.SSLError as error:
            raise MailError(
                "Không xác minh được chứng chỉ TLS của máy chủ thư nên thư không được gửi."
            ) from error
        except (smtplib.SMTPException, OSError) as error:
            raise MailError(f"Không kết nối được máy chủ thư ({type(error).__name__}).") from error
        except ValueError as error:
            raise MailError(
                "Địa chỉ người nhận không hợp lệ. Sửa ở trang Tài khoản.", is_final=True
            ) from error

    def _connect(self) -> smtplib.SMTP:
        """Kết nối đã mã hóa và đã kiểm tra chứng chỉ. Không có đường nào gửi thư ở dạng thường."""
        end, context = self._endpoint, ssl.create_default_context()
        if end.security == "tls":
            return smtplib.SMTP_SSL(end.host, end.port, timeout=TIMEOUT, context=context)
        server = smtplib.SMTP(end.host, end.port, timeout=TIMEOUT)
        try:
            server.starttls(context=context)
        except BaseException:
            server.close()
            raise
        return server
