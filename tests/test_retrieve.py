from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pytest

from knowledgeguard.models import Chunk
from knowledgeguard.retrieve import FastEmbedder, RetrievalError, Retriever, tokenize, topic_of


def chunk(doc_id: str, quote: str, heading: str = "Mục 1", locator: str = "Mục 1") -> Chunk:
    return Chunk(doc_id=doc_id, version="v1", locator=locator, heading=heading, quote=quote)


class FakeEmbedder:
    """Vector đếm ba chủ đề, đủ để điều khiển thứ hạng ngữ nghĩa trong kiểm thử."""

    topics = ("xa", "phép", "ăn")

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        rows = np.array([[1e-3 + t.lower().split().count(w) for w in self.topics] for t in texts])
        return rows / np.linalg.norm(rows, axis=1, keepdims=True)


CHUNKS = [
    chunk("A", "Nhân viên được làm tại nhà 3 ngày mỗi tuần."),
    chunk("B", "Phép chưa dùng được chuyển sang năm sau."),
    chunk("C", "Phụ cấp ăn là 300.000 đồng mỗi ngày."),
]


def docs(retriever: Retriever, query: str, **kwargs: object) -> list[str]:
    return [c.chunk.doc_id for c in retriever.search(query, **kwargs)]


@pytest.mark.parametrize("query", ["làm việc từ xa", "remote"])
def test_synonyms_connect_different_wordings(query: str) -> None:
    assert docs(Retriever(CHUNKS, None), query)[0] == "A"


def test_without_synonyms_an_unrelated_wording_finds_nothing() -> None:
    assert docs(Retriever(CHUNKS, None, synonyms=False), "remote") == []


def test_diacritics_are_significant() -> None:
    assert docs(Retriever(CHUNKS, None), "phep chua dung") == []


def test_decomposed_unicode_matches_composed_text() -> None:
    assert tokenize("phe\u0301p") == tokenize("phép")


def test_heading_text_is_searchable() -> None:
    chunks = [*CHUNKS, chunk("D", "Xem phụ lục.", heading="Mục 9. Đặt vé máy bay")]
    assert docs(Retriever(chunks, None), "đặt vé")[0] == "D"


def test_excluded_documents_never_returned() -> None:
    result = docs(Retriever(CHUNKS, FakeEmbedder()), "làm tại nhà", exclude_docs=frozenset({"A"}))
    assert result and "A" not in result


def test_limit_and_descending_scores() -> None:
    result = Retriever(CHUNKS, FakeEmbedder()).search("được chuyển", k=2)
    assert len(result) == 2
    assert result[0].score >= result[1].score


def test_vector_branch_finds_what_keywords_miss() -> None:
    assert docs(Retriever(CHUNKS, FakeEmbedder()), "xa")[0] == "A"


def test_hybrid_ranks_a_hit_in_both_branches_first() -> None:
    assert docs(Retriever(CHUNKS, FakeEmbedder()), "phụ cấp ăn")[0] == "C"


def test_ties_do_not_depend_on_input_order() -> None:
    same = [chunk(doc_id, "Cùng một câu.") for doc_id in ("Z", "M", "A")]
    assert docs(Retriever(same, FakeEmbedder()), "câu") == ["A", "M", "Z"]
    assert docs(Retriever(same[::-1], FakeEmbedder()), "câu") == ["A", "M", "Z"]


def test_empty_index() -> None:
    assert Retriever([], FakeEmbedder()).search("phép") == []


def test_model_load_failure_raises_instead_of_falling_back(tmp_path: Path) -> None:
    embedder = FastEmbedder("không-có/mô-hình-này", cache_dir=tmp_path)
    with pytest.raises(RetrievalError, match="Không tải được"):
        Retriever(CHUNKS, embedder)


@pytest.mark.parametrize(
    ("query", "topic"),
    [
        ("Nhân viên khối nhà máy tại Hải Phòng được nghỉ giữa ca 45 phút.", "được nghỉ giữa ca 45 phút."),
        ("Mỗi nhân viên thử việc được cấp một thẻ gửi xe.", "được cấp một thẻ gửi xe."),
        ("Nhân viên chi nhánh Cần Thơ", "Nhân viên chi nhánh Cần Thơ"),
    ],
)
def test_topic_of_removes_scope_but_keeps_short_queries(query: str, topic: str) -> None:
    assert topic_of(query) == topic


def test_note_without_scope_is_not_crowded_out_by_same_audience_passages() -> None:
    crowd = [
        Chunk(f"A{i}", "v1", "Mục 1", "Mục 1", f"Nhân viên chính thức khối văn phòng Hà Nội {rule}.")
        for i, rule in enumerate(["đeo thẻ", "gửi xe ở hầm", "ký biên bản", "khám sức khỏe", "dự họp quý"])
    ]
    note = Chunk("GHI-CHU", "v1", "Trang 2", "Trang 2", "Được làm tại nhà 2 ngày mỗi tuần.")
    query = "Nhân viên chính thức khối văn phòng Hà Nội được làm việc từ xa tối đa 1 ngày/tuần."
    assert Retriever([*crowd, note], None).search(query, k=1)[0].chunk == note
