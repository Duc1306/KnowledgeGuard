"""Chatbot giả chạy trên 127.0.0.1 với chỉ mục riêng, để thử việc kết nối chatbot đích.

Chỉ mục chỉ đổi khi gọi `sync`, nên để nguyên là có một chatbot chưa đồng bộ.
"""

import json
import re
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from knowledgeguard.models import ParsedDoc

# Đoạn cần tìm cho từng câu hỏi, theo thứ tự ưu tiên. Lấy đoạn đầu tiên có trong chỉ mục.
TOPICS = (
    ("04/01/2027", (("HR-02", "Mục 2.1"), ("HR-01", "Mục 2"))),
    ("12/2026", (("HR-01", "Mục 2"),)),
    ("Đà Nẵng", (("FAQ-DN", "Câu 3"),)),
)


class Sandbox:
    def __init__(self) -> None:
        self.url = ""
        self.index: dict[str, ParsedDoc] = {}
        self.requests: list[dict] = []
        self.headers: list[dict[str, str]] = []
        # Đổi câu trả lời đúng hợp đồng trước khi gửi, ví dụ để trả lời sai dù nguồn đúng.
        self.change: Callable[[dict], dict] = lambda reply: reply
        # Thay hẳn phản hồi HTTP: mã, header, thân.
        self.raw: tuple[int, dict[str, str], bytes] | None = None
        self.seconds_per_byte = 0.0

    def sync(self, docs: Iterable[ParsedDoc]) -> None:
        for doc in docs:
            self.index[doc.version.doc_id] = doc

    def reply(self, question: str) -> dict:
        places = next((places for words, places in TOPICS if words in question), ())
        for doc_id, locator in places:
            if doc := self.index.get(doc_id):
                chunk = next(chunk for chunk in doc.chunks if chunk.locator == locator)
                source = {"doc_id": doc_id, "version": doc.version.version, "locator": locator}
                days = re.search(r"\d+ ngày", chunk.quote)
                return self._reply(days[0] if days else chunk.quote, [source | {"quote": chunk.quote}])
        return self._reply("Bạn làm ở văn phòng nào?", [])

    @staticmethod
    def _reply(answer: str, sources: list[dict]) -> dict:
        return {
            "answer": answer,
            "sources": sources,
            "retrieved": sources,
            "model": "sandbox-1",
            "prompt_version": "p1",
            "retrieval": "top_k=1",
        }


@contextmanager
def running() -> Iterator[Sandbox]:
    sandbox = Sandbox()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            sandbox.requests.append(body)
            sandbox.headers.append(dict(self.headers))
            content = json.dumps(sandbox.change(sandbox.reply(body["question"]))).encode()
            status, headers, content = sandbox.raw or (200, {"Content-Type": "application/json"}, content)
            try:
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                step = 1 if sandbox.seconds_per_byte else len(content) or 1
                for start in range(0, len(content), step):
                    self.wfile.write(content[start : start + step])
                    time.sleep(sandbox.seconds_per_byte)
            except OSError:  # bên hỏi đã ngắt kết nối
                self.close_connection = True

        do_GET = do_POST

        def log_message(self, *_: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    sandbox.url = f"http://127.0.0.1:{server.server_port}/hoi"
    try:
        yield sandbox
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
