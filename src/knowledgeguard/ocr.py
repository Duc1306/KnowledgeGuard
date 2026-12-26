"""Đọc trang ảnh bằng OCR chạy hoàn toàn trên máy. Mặc định tắt, bật bằng `KG_OCR=on`.

Không có bản nào gửi ảnh ra ngoài, và module này không tự cài hay tải gì. Chữ do OCR đọc có thể sai con số,
nên trang đó luôn mang dấu `gaps.OCR` và chặn việc đóng cảnh báo tới khi người phụ trách xác nhận.
"""

import shutil
import subprocess
from dataclasses import dataclass
from typing import Protocol

LANGUAGE = "vie"
MAX_SECONDS = 60


class OcrError(Exception):
    """OCR chưa dùng được, hoặc không đọc được ảnh này."""


class OcrEngine(Protocol):
    def read(self, png: bytes) -> str:
        """Chữ trong ảnh PNG. Raise `OcrError` khi không đọc được."""
        ...


@dataclass(frozen=True)
class TesseractOcr:
    command: str

    def read(self, png: bytes) -> str:
        return _run([self.command, "stdin", "stdout", "-l", LANGUAGE], png).strip()


def find_tesseract() -> TesseractOcr:
    """Tesseract có sẵn trên máy cùng gói tiếng Việt."""
    command = shutil.which("tesseract")
    if command is None:
        raise OcrError("máy chưa có lệnh tesseract")
    if LANGUAGE not in _run([command, "--list-langs"]).split():
        raise OcrError(f"tesseract trên máy chưa có gói tiếng Việt '{LANGUAGE}'")
    return TesseractOcr(command)


def _run(command: list[str], data: bytes = b"") -> str:
    try:
        done = subprocess.run(command, input=data, capture_output=True, timeout=MAX_SECONDS, check=True)
    except (OSError, subprocess.SubprocessError) as error:
        raise OcrError(f"tesseract không chạy được: {error}") from error
    return done.stdout.decode("utf-8", "replace")
