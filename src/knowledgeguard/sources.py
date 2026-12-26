"""Giao diện của một kho tài liệu bên ngoài, và bản đọc một thư mục trên máy.

Nguồn chỉ được đọc. Muốn nối SharePoint hoặc Google Drive thì viết thêm một lớp có đủ các hàm của `Source`,
phần đồng bộ trong `source_sync.py` giữ nguyên.
"""

import os
import stat
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from knowledgeguard.ingest import NEEDS_META

SUFFIXES = frozenset({".md", *NEEDS_META})
_TEMPORARY = (".tmp", ".part", ".partial", ".crdownload")


class SourceUnavailable(Exception):
    """Không đọc được danh sách của cả nguồn. Không được hiểu là các tệp đã bị xóa."""


class SourceBusy(Exception):
    """Chưa đọc được một tệp, ví dụ nó đang được ghi. Thử lại sau."""


class SourceRefused(Exception):
    """Tệp không được đọc, và thử lại cũng vậy cho tới khi có người sửa."""


@dataclass(frozen=True)
class SourceFile:
    external_id: str  # giữ nguyên khi đổi tên hoặc chuyển thư mục
    path: str  # đường dẫn trong nguồn, dùng dấu "/"
    revision: str  # đổi mỗi khi nội dung hoặc thông tin đi kèm đổi
    modified_at: datetime  # giờ sửa tệp, không phải ngày hiệu lực


@dataclass(frozen=True)
class Listing:
    files: tuple[SourceFile, ...]
    rejected: tuple[tuple[str, str], ...] = ()  # đường dẫn và lý do không đọc


@dataclass(frozen=True)
class Content:
    data: bytes
    meta: str | None  # thông tin đầu trang do nguồn cung cấp cho Word và PDF


class Source(Protocol):
    source_id: str
    # False khi nguồn có thể cấp lại mã của tệp đã xóa cho một tệp khác.
    ids_are_unique: bool

    def list_files(self) -> Listing:
        """Mọi tệp đang có. Ném SourceUnavailable khi không chắc danh sách đã đủ."""
        ...

    def read(self, path: str, revision: str) -> Content:
        """Đọc đúng `revision` của tệp. Ném SourceBusy khi tệp đã đổi hoặc chưa đọc được, SourceRefused khi
        tệp quá lớn hoặc nằm ngoài phần được phép.
        """
        ...


class FolderSource:
    """Một thư mục trên máy, gồm cả thư mục do Google Drive hoặc OneDrive đồng bộ về.

    Không đi theo liên kết tượng trưng và junction, vì chúng có thể trỏ ra ngoài thư mục đã được cho phép.
    """

    def __init__(self, root: Path, max_bytes: int) -> None:
        self._root = root
        self._max_bytes = max_bytes
        self.source_id = f"folder:{root}"
        self.ids_are_unique = hasattr(os.stat_result, "st_birthtime_ns")

    def list_files(self) -> Listing:
        files: list[SourceFile] = []
        rejected: list[tuple[str, str]] = []
        waiting = [self._root]
        try:
            if _is_link(self._root):
                raise SourceUnavailable(f"{self._root} là một liên kết. Ghi đường dẫn thật của thư mục.")
            while waiting:
                for entry in sorted(waiting.pop().iterdir()):
                    if entry.name.startswith((".", "~$")) or entry.name.lower().endswith(_TEMPORARY):
                        continue
                    name = entry.relative_to(self._root).as_posix()
                    if (shown := name.encode("utf-8", "replace").decode()) != name:
                        rejected.append((shown, "Tên tệp có ký tự hỏng. Đổi tên rồi chờ lần xem sau."))
                        continue
                    if _is_link(entry):
                        rejected.append(
                            (name, "Đây là liên kết nên không được đọc. Đặt tệp thật vào thư mục.")
                        )
                    elif entry.is_dir():
                        waiting.append(entry)
                    elif entry.suffix.lower() in SUFFIXES and (found := self._describe(entry, name)):
                        files.append(found)
        except OSError as error:
            raise SourceUnavailable(
                f"Không đọc được thư mục ({type(error).__name__}). Kiểm tra ổ đĩa, chương trình đồng bộ và"
                " quyền đọc."
            ) from error
        return Listing(tuple(files), tuple(rejected))

    def _describe(self, path: Path, name: str) -> SourceFile | None:
        try:
            info = path.stat(follow_symlinks=False)
            revision = self._revision(path)
        except FileNotFoundError:  # vừa bị xóa trong lúc đang liệt kê
            return None
        born = getattr(info, "st_birthtime_ns", "")
        return SourceFile(
            # Vài ổ đĩa ảo không cấp số cho tệp. Khi đó chỉ nhận ra tệp qua đường dẫn và nội dung.
            f"{info.st_dev}-{info.st_ino}-{born}" if info.st_ino else f"path:{name}",
            name,
            revision,
            datetime.fromtimestamp(info.st_mtime, UTC),
        )

    def read(self, path: str, revision: str) -> Content:
        file = self._inside(path)
        try:
            if self._revision(file) != revision:
                raise SourceBusy("Tệp vừa đổi sau lần xem trước.")
            if file.stat().st_size > self._max_bytes:
                raise SourceRefused(
                    f"Tệp vượt giới hạn {self._max_bytes / 1_000_000:g} MB. Bỏ bớt ảnh hoặc chia nhỏ."
                )
            data = file.read_bytes()
            meta_file = file.with_suffix(".meta")
            has_meta = file.suffix.lower() in NEEDS_META and meta_file.is_file() and not _is_link(meta_file)
            meta = meta_file.read_text(encoding="utf-8-sig") if has_meta else None
            if self._revision(file) != revision:
                raise SourceBusy("Tệp đang được ghi.")
        except (OSError, UnicodeDecodeError) as error:
            raise SourceBusy(f"Chưa đọc được tệp ({type(error).__name__}).") from error
        return Content(data, meta)

    def _inside(self, path: str) -> Path:
        """Đường dẫn thật của tệp, sau khi chắc chắn nó nằm trong thư mục và không qua liên kết nào."""
        file = self._root / path
        steps = [file, *file.parents]
        try:
            inner = steps[: steps.index(self._root)]
            is_outside = ".." in Path(path).parts or any(map(_is_link, inner))
            is_outside = is_outside or not file.resolve().is_relative_to(self._root.resolve())
        except FileNotFoundError as error:
            raise SourceBusy("Tệp không còn ở vị trí cũ.") from error
        except (ValueError, OSError):
            is_outside = True
        if is_outside:
            raise SourceRefused("Đường dẫn trỏ ra ngoài thư mục được phép nên bị từ chối.")
        return file

    @staticmethod
    def _revision(path: Path) -> str:
        parts = [path]
        if path.suffix.lower() in NEEDS_META:
            parts.append(path.with_suffix(".meta"))
        found = []
        for part in parts:
            try:
                info = part.stat(follow_symlinks=False)
            except FileNotFoundError:
                if part is path:
                    raise
                continue
            found.append(f"{info.st_mtime_ns}-{info.st_size}")
        return "+".join(found)


def _is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction() or not _is_plain(path)


def _is_plain(path: Path) -> bool:
    """False với ống, thiết bị và loại tệp đặc biệt khác."""
    mode = path.stat(follow_symlinks=False).st_mode
    return stat.S_ISREG(mode) or stat.S_ISDIR(mode)
