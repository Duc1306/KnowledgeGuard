"""Giữ lại các chỉ mục vừa dùng, để lượt sau không lập lại khi nội dung kho chưa đổi."""

import threading
from collections.abc import Sequence

from knowledgeguard.models import Chunk, DocVersion
from knowledgeguard.retrieve import Embedder, Retriever

MAX_INDEXES = 3  # thường gặp nhất: hôm nay, trước và sau ngày một chính sách đổi


class IndexCache:
    """Dùng chung được giữa nhiều luồng. Mỗi phạm vi quyền phải có một `IndexCache` riêng.

    Người gọi luôn đọc lại kho rồi đưa đúng tài liệu và đoạn vừa đọc vào đây. Chỉ mục cũ chỉ được dùng khi nó
    được lập từ nội dung y hệt, nên mọi thay đổi trong kho đều có tác dụng ngay, kể cả do tiến trình khác ghi.
    Nhiều ngày có cùng các phiên bản áp dụng thì dùng chung một chỉ mục.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._kept: list[tuple[tuple[object, ...], Retriever]] = []  # mới dùng nhất đứng đầu

    def retriever(
        self, documents: Sequence[DocVersion], chunks: Sequence[Chunk], embedder: Embedder | None
    ) -> Retriever:
        key = (embedder, tuple(documents), tuple(chunks))
        with self._lock:  # luồng đến sau chờ rồi dùng luôn chỉ mục vừa lập, thay vì lập thêm một bản
            found = next((entry for entry in self._kept if entry[0] == key), None)
            if found is None:
                previous = self._kept[0][1] if self._kept else None
                found = key, Retriever(chunks, embedder, previous=previous)
            self._kept = [found, *(entry for entry in self._kept if entry is not found)][:MAX_INDEXES]
            return found[1]
