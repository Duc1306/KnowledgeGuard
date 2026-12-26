"""Máy chủ thư giả trên 127.0.0.1, chỉ giữ thư trong bộ nhớ. Test không bao giờ gửi thư thật."""

import socketserver
import ssl
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from email import message_from_bytes, policy
from email.message import EmailMessage
from pathlib import Path

CERTIFICATE = Path(__file__).parent / "fixtures/smtp-gia.pem"  # khóa tự ký, chỉ dùng cho test


@dataclass
class Received:
    recipients: list[str]
    message: EmailMessage
    raw: bytes
    is_encrypted: bool
    user: str | None


@dataclass
class SmtpSandbox:
    port: int = 0
    offers_tls: bool = True
    wrapped: bool = False  # mã hóa ngay từ đầu, như cổng 465
    replies: list[str] = field(default_factory=list)  # câu trả lời cho RCPT TO của các lần gửi tiếp theo
    inbox: list[Received] = field(default_factory=list)
    connections: int = 0


class _Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        box: SmtpSandbox = self.server.box  # type: ignore[attr-defined]
        box.connections += 1
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(CERTIFICATE)
        is_encrypted, user, recipients = False, None, []
        try:
            if box.wrapped:
                self._encrypt(context)
                is_encrypted = True
            self._say("220 may chu thu gia")
            while line := self.rfile.readline().decode().strip():
                command = line.split(" ")[0].upper()
                if command == "EHLO":
                    offers = ["AUTH PLAIN"] if is_encrypted else ["STARTTLS"] if box.offers_tls else []
                    lines = ["gia", *offers]
                    for text in lines[:-1]:
                        self._say(f"250-{text}")
                    self._say(f"250 {lines[-1]}")
                elif command == "STARTTLS":
                    self._say("220 bat dau")
                    self._encrypt(context)
                    is_encrypted = True
                elif command == "AUTH":
                    user = line.split(" ")[-1]
                    self._say("235 duoc")
                elif command == "RCPT":
                    recipients.append(line.partition("<")[2].rstrip(">"))
                    self._say(box.replies.pop(0) if box.replies else "250 duoc")
                elif command == "DATA":
                    self._say("354 gui di")
                    raw = b""
                    while (part := self.rfile.readline()) != b".\r\n":
                        raw += part
                    message = message_from_bytes(raw, policy=policy.default)
                    box.inbox.append(Received(recipients, message, raw, is_encrypted, user))
                    self._say("250 da nhan")
                elif command == "QUIT":
                    self._say("221 tam biet")
                    return
                else:
                    self._say("250 duoc")
        except (OSError, ssl.SSLError):
            return  # phía gửi ngắt vì không tin chứng chỉ

    def _say(self, text: str) -> None:
        self.wfile.write(f"{text}\r\n".encode())
        self.wfile.flush()

    def _encrypt(self, context: ssl.SSLContext) -> None:
        self.connection = context.wrap_socket(self.connection, server_side=True)
        self.rfile, self.wfile = self.connection.makefile("rb"), self.connection.makefile("wb")


@contextmanager
def smtp_sandbox(**options: object) -> Iterator[SmtpSandbox]:
    box = SmtpSandbox(**options)  # type: ignore[arg-type]
    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), _Handler) as server:
        server.daemon_threads = True
        server.box = box  # type: ignore[attr-defined]
        box.port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            yield box
        finally:
            server.shutdown()
            thread.join()
