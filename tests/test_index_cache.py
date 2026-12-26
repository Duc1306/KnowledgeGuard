"""Dùng lại chỉ mục phải cho đúng kết quả của chỉ mục lập mới, sau mọi thay đổi của kho."""

import gc
import sqlite3
import threading
import time
import weakref
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from knowledgeguard.api import create_app
from knowledgeguard.index_cache import MAX_INDEXES, IndexCache
from knowledgeguard.ingest import parse_dir, parse_file
from knowledgeguard.models import Candidate, ParsedDoc
from knowledgeguard.pipeline import build_retriever
from knowledgeguard.retrieve import Retriever
from knowledgeguard.settings import Settings
from knowledgeguard.store import Store

DATA = Path(__file__).parents[1] / "data"
DAYS = (date(2024, 1, 1), date(2026, 12, 23), date(2027, 1, 4), date(2027, 3, 1))
TODAY = date(2027, 1, 4)


class CountingEmbedder:
    """Vector theo số lần gặp vài từ. Đếm số lần được gọi với cả kho."""

    def __init__(self) -> None:
        self.builds = 0

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        if len(texts) > 1:
            self.builds += 1
            time.sleep(0.05)  # đủ để các luồng khác chen vào nếu không có khóa
        words = ("xa", "phép", "ăn", "công", "ngày")
        rows = np.array([[0.1 + text.lower().split().count(word) for word in words] for text in texts])
        return rows / np.linalg.norm(rows, axis=1, keepdims=True)


def dev(folder: str) -> list[ParsedDoc]:
    return parse_dir(DATA / folder / "dev")


@pytest.fixture
def path(tmp_path: Path) -> str:
    return str(tmp_path / "kho.db")


@pytest.fixture
def store(path: str) -> Store:
    store = Store(path)
    store.reset_demo(dev("docs"))
    return store


def next_version(doc: ParsedDoc, version: str, starts: date) -> ParsedDoc:
    """Bản sau chỉ đổi điều khoản cuối."""
    *kept, last = (replace(chunk, version=version) for chunk in doc.chunks)
    chunks = (*kept, replace(last, quote=f"{last.quote} Quản lý duyệt ngày làm việc từ xa."))
    return replace(doc, version=replace(doc.version, version=version, effective_from=starts), chunks=chunks)


def results(retriever: Retriever) -> list[list[Candidate]]:
    """Thứ tự và điểm của mọi đoạn, với mỗi điều khoản dev làm truy vấn."""
    queries = {chunk.quote for doc in (*dev("docs"), *dev("updates")) for chunk in doc.chunks}
    return [retriever.search(query, 1000, frozenset({"HR-01"})) for query in sorted(queries)]


@pytest.mark.parametrize("embedder", [None, CountingEmbedder()])
def test_reused_index_gives_the_same_order_and_scores_after_every_change(
    store: Store, embedder: CountingEmbedder | None
) -> None:
    cache = IndexCache()
    handbook = next(doc for doc in dev("docs") if doc.version.doc_id == "HB-04")
    changes = (
        lambda: None,
        lambda: [store.add_document(doc) for doc in dev("updates")],
        lambda: store.add_document(next_version(handbook, "v9", date(2027, 2, 1))),
        lambda: store.set_authority("HR-02", "v2", True, "HR"),
        lambda: store.reset_demo(dev("docs")),
    )
    seen = []
    for change in changes:
        change()
        for day in (*DAYS, *DAYS):
            fresh = results(build_retriever(store, day, embedder))
            assert results(build_retriever(store, day, embedder, cache)) == fresh
            seen.append(fresh)
    assert sum(earlier != later for earlier, later in zip(seen, seen[1:], strict=False)) >= 4


def test_index_is_built_once_for_dates_with_the_same_versions(store: Store) -> None:
    cache, embedder = IndexCache(), CountingEmbedder()
    first = build_retriever(store, date(2027, 1, 4), embedder, cache)
    assert build_retriever(store, date(2027, 1, 5), embedder, cache) is first
    store.set_authority("HR-01", "v1", True, "HR")  # nguồn chuẩn không ảnh hưởng tới kết quả tìm
    assert build_retriever(store, date(2027, 1, 4), embedder, cache) is first
    assert embedder.builds == 1


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE documents SET visible_to = '[\"hr\"]' WHERE doc_id = 'FAQ-HN'",
        "UPDATE documents SET effective_to = '2027-01-01' WHERE doc_id = 'FAQ-HN'",
        "UPDATE chunks SET quote = 'Nội dung khác.' WHERE doc_id = 'FAQ-HN'",
        "DELETE FROM chunks WHERE doc_id = 'FAQ-HN'",
    ],
)
def test_change_written_by_another_process_drops_the_old_index(store: Store, path: str, change: str) -> None:
    cache = IndexCache()
    old = build_retriever(store, TODAY, None, cache)
    other = sqlite3.connect(path)
    with other:
        assert other.execute(change).rowcount
    other.close()
    latest = build_retriever(store, TODAY, None, cache)
    assert latest is not old
    assert results(latest) == results(build_retriever(store, TODAY, None))


def test_document_added_by_another_process_is_found(store: Store, path: str) -> None:
    cache = IndexCache()
    build_retriever(store, TODAY, None, cache)
    other = Store(path)
    other.add_document(parse_file(DATA / "updates" / "dev" / "HR-02.md"))
    other.close()
    found = build_retriever(store, TODAY, None, cache).search("làm việc từ xa tối đa 1 ngày/tuần", 1000)
    assert "HR-02" in {candidate.chunk.doc_id for candidate in found}


def test_narrower_scope_never_gets_the_index_of_the_whole_library(store: Store) -> None:
    cache = IndexCache()
    documents = store.list_documents()
    allowed = [doc for doc in documents if doc.doc_id != "FAQ-HN"]

    def chunks(docs: list) -> list:
        return [chunk for doc in docs for chunk in store.chunks(doc.doc_id, doc.version)]

    cache.retriever(documents, chunks(documents), None)
    narrow = cache.retriever(allowed, chunks(allowed), None)
    assert results(narrow) == results(Retriever(chunks(allowed), None))
    assert all(hit.chunk.doc_id != "FAQ-HN" for hits in results(narrow) for hit in hits)


def test_old_indexes_are_released(store: Store) -> None:
    cache = IndexCache()
    oldest = weakref.ref(build_retriever(store, TODAY, None, cache))
    for number in range(MAX_INDEXES):
        assert oldest() is not None
        with store._transaction() as db:
            db.execute("UPDATE documents SET title = ? WHERE doc_id = 'FAQ-HN'", (f"Tên {number}",))
        build_retriever(store, TODAY, None, cache)
    gc.collect()
    assert oldest() is None


def test_threads_asking_together_share_one_build(store: Store) -> None:
    cache, embedder, start = IndexCache(), CountingEmbedder(), threading.Barrier(8)

    def ask(_: int) -> Retriever:
        start.wait()
        return build_retriever(store, TODAY, embedder, cache)

    with ThreadPoolExecutor(8) as pool:
        found = list(pool.map(ask, range(8)))
    assert embedder.builds == 1
    assert all(retriever is found[0] for retriever in found)


def test_api_reuses_the_index_and_sees_new_uploads(tmp_path: Path) -> None:
    app = create_app(Settings(db=str(tmp_path / "api.db"), today=TODAY))
    with TestClient(app, headers={"X-KG-User": "HR", "X-KG-Role": "hr"}) as client:
        assert client.post("/api/demo/reset").status_code == 200
        before = app.state.service.retriever(TODAY)
        assert app.state.service.retriever(TODAY) is before
        file = DATA / "updates" / "dev" / "HR-02.md"
        upload = client.post(
            "/api/documents", files={"file": (file.name, file.read_bytes(), "text/markdown")}
        )
        assert upload.status_code == 200
        found = app.state.service.retriever(TODAY).search("làm việc từ xa tối đa 1 ngày/tuần", 1000)
        assert "HR-02" in {candidate.chunk.doc_id for candidate in found}
