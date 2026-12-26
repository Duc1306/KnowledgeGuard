"""Đưa bản nháp đã được duyệt ra nơi người dùng lấy được, và gỡ lại đúng file đã đưa.

Đây không phải là công bố. Kho và cảnh báo không đổi cho tới khi bản sửa được tải lên và quét lại. Chỉ
`drafts_api.py` gọi module này, sau khi một người đã xem trước và xác nhận. Bộ đối chiếu, LLM và tác vụ nền
không có đường nào tới đây.
"""

import hashlib
import os
import re
import secrets
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from itertools import count
from pathlib import Path
from typing import Protocol

from knowledgeguard.settings import Settings, SettingsError

MAX_NAME_BYTES = 120  # Windows thường chỉ nhận đường dẫn dưới 260 ký tự, tính cả thư mục
_FORBIDDEN = re.compile(r'[<>:"/\\|?*]')
_RESERVED = re.compile(r"(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9¹²³])", re.IGNORECASE)


class FileState(StrEnum):
    """File đã ghi so với lúc ghi."""

    INTACT = "intact"
    CHANGED = "changed"
    MISSING = "missing"
    UNAVAILABLE = "unavailable"  # không mở được nơi chứa, nên không biết file ra sao


class DraftError(Exception):
    """Chưa ghi hoặc chưa gỡ được. Không có gì bị đổi. Câu chữ dùng được cho người dùng."""


class NameTaken(DraftError):
    """Vừa có file khác mang đúng tên đã xem trước."""


class Channel(Protocol):
    """Một nơi nhận bản nháp. Kênh mới, ví dụ SharePoint, chỉ cần làm đủ các việc này."""

    @property
    def name(self) -> str:
        """Ghi cùng mỗi bản nháp, để đổi cấu hình thì không gỡ nhầm file ở nơi khác."""
        ...

    def destination(self, file_name: str) -> str:
        """Địa chỉ để người dùng tìm thấy file."""
        ...

    def free_name(self, stem: str, suffix: str) -> str:
        """Tên chưa ai dùng, giữ nguyên `stem` khi có thể."""
        ...

    def write(self, file_name: str, content: bytes) -> None:
        """Ghi trọn file hoặc không ghi gì. Ném `NameTaken` thay vì ghi đè."""
        ...

    def state(self, file_name: str, sha256: str) -> FileState: ...

    def remove(self, file_name: str, sha256: str) -> None:
        """Gỡ file chỉ khi nội dung còn đúng `sha256`."""
        ...


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def safe_stem(text: str) -> str:
    """Đổi `text` thành tên file dùng được trên Windows, macOS và Linux, không thoát khỏi thư mục."""
    name = unicodedata.normalize("NFC", text)
    name = "".join("-" if unicodedata.category(char)[0] == "C" else char for char in name)
    name = " ".join(_FORBIDDEN.sub("-", name).split())
    while len(name.encode()) > MAX_NAME_BYTES:
        name = name[:-1]
    name = name.strip(" .")
    if not name or _RESERVED.fullmatch(name.split(".")[0].strip()):
        name = f"_{name}"
    return name


@dataclass(frozen=True)
class FolderChannel:
    """Một thư mục trên máy chủ. Có thể là thư mục mà Google Drive hoặc OneDrive đang đồng bộ."""

    root: Path

    @property
    def name(self) -> str:
        return f"thư mục {self.root}"

    def destination(self, file_name: str) -> str:
        return str(self._path(file_name))

    def free_name(self, stem: str, suffix: str) -> str:
        self._require_root()
        names = (f"{safe_stem(stem)}{f' ({n})' if n > 1 else ''}{suffix}" for n in count(1))
        return next(name for name in names if not os.path.lexists(self._path(name)))

    def write(self, file_name: str, content: bytes) -> None:
        self._require_root()
        target, part = self._path(file_name), self._part()
        try:
            with part.open("xb") as file:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
            _move(part, target)
        except FileExistsError as error:
            raise NameTaken(f"Thư mục vừa có file khác tên {file_name}. Xem trước lại.") from error
        except OSError as error:
            raise DraftError(f"Không ghi được vào {self.root}: {error.strerror or error}.") from error
        finally:
            part.unlink(missing_ok=True)

    def state(self, file_name: str, sha256: str) -> FileState:
        path = self._path(file_name)
        try:
            if not self.root.is_dir():
                return FileState.UNAVAILABLE
            if not os.path.lexists(path):
                return FileState.MISSING
            is_same = path.is_file() and not path.is_symlink() and digest(path.read_bytes()) == sha256
        except OSError:
            return FileState.UNAVAILABLE
        return FileState.INTACT if is_same else FileState.CHANGED

    def remove(self, file_name: str, sha256: str) -> None:
        self._require_root()
        path, part = self._path(file_name), self._part()
        self._require_intact(file_name, sha256)
        try:
            # Chuyển sang tên riêng rồi mới xem lại, để không xóa nhầm bản người khác vừa lưu đè.
            _move(path, part)
        except OSError as error:
            raise DraftError(
                f"Chưa gỡ được {file_name}: {error.strerror or error}. Đóng file nếu đang mở rồi thử lại."
            ) from error
        try:
            if digest(part.read_bytes()) == sha256:
                part.unlink()
                return
            _move(part, path)
        except OSError as error:
            raise DraftError(
                f"Chưa gỡ được {file_name}: {error.strerror or error}. File đang nằm ở {part}, hãy đổi lại"
                " tên."
            ) from error
        raise DraftError(_changed(file_name))

    def _require_intact(self, file_name: str, sha256: str) -> None:
        match self.state(file_name, sha256):
            case FileState.CHANGED:
                raise DraftError(_changed(file_name))
            case FileState.MISSING:
                raise DraftError(
                    f"Không còn {file_name} trong {self.root}. Có thể ai đó đã xóa, đổi tên hoặc chuyển đi."
                    " Hệ thống không gỡ được gì."
                )
            case FileState.UNAVAILABLE:
                raise DraftError(f"Không đọc được {file_name} trong {self.root}. Thử lại sau.")

    def _require_root(self) -> None:
        if not self.root.is_dir():
            raise DraftError(
                f"Không mở được thư mục {self.root}. Kiểm tra ổ đĩa hoặc phần mềm đồng bộ rồi thử lại."
            )

    def _path(self, file_name: str) -> Path:
        stem, dot, suffix = file_name.rpartition(".")
        if not dot or not suffix.isalnum() or safe_stem(stem) != stem:
            raise ValueError(f"Tên file không an toàn: {file_name!r}")
        return self.root / file_name

    def _part(self) -> Path:
        return self.root / f".kg-{secrets.token_hex(8)}.tmp"


def _changed(file_name: str) -> str:
    return (
        f"{file_name} đã bị sửa sau khi hệ thống ghi, nên không bị xóa. Hỏi người đang dùng file này, rồi tự"
        " xóa nếu không cần nữa."
    )


def _move(source: Path, target: Path) -> None:
    """Đổi tên trong cùng thư mục, báo FileExistsError thay vì ghi đè."""
    if os.name == "nt":
        source.rename(target)
    else:  # rename của POSIX ghi đè im lặng, còn link thì không
        os.link(source, target)
        source.unlink()


def channel_from(settings: Settings) -> Channel | None:
    """Kênh theo cấu hình, None khi chưa bật. Báo lỗi ngay lúc khởi động nếu thư mục không dùng được."""
    if settings.draft_dir is None:
        return None
    if settings.auth != "password":
        raise SettingsError(
            "KG_DRAFT_DIR cần đăng nhập, để lịch sử ghi đúng ai đã đưa bản nháp ra. Đặt KG_AUTH=password."
        )
    # Bộ đọc thư mục nguồn sẽ nhận nhầm bản nháp thành phiên bản mới.
    read_from = [path for path in (settings.demo_dir, settings.source_dir) if path]
    return FolderChannel(checked_folder(settings.draft_dir, read_from))


def checked_folder(folder: Path, read_from: Iterable[Path]) -> Path:
    if not folder.is_absolute() or not folder.is_dir():
        raise SettingsError(f"KG_DRAFT_DIR phải là đường dẫn đầy đủ tới thư mục đã có, đang là '{folder}'")
    root = folder.resolve()
    for source in read_from:
        other = source.resolve()
        if root == other or root in other.parents or other in root.parents:
            raise SettingsError(
                f"KG_DRAFT_DIR ({root}) trùng hoặc lồng với thư mục nguồn {other}. Chọn một thư mục riêng, vì"
                " bản nháp không được nằm lẫn với tài liệu gốc."
            )
    return root
