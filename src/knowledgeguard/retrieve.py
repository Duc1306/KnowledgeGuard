"""Truy xuất đoạn liên quan: BM25 kết hợp embedding, hợp nhất bằng RRF có trọng số."""

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Sequence
from functools import cached_property
from itertools import chain
from pathlib import Path
from sys import intern
from typing import Any, Protocol

import numpy as np
from onnxruntime.capi import onnxruntime_pybind11_state as ort_errors

from knowledgeguard.models import TOP_K, Candidate, Chunk
from knowledgeguard.observability import observed

DEFAULT_MODEL = "sentence-transformers/paraphrase-multilingual-mpnet-base-v2"
CACHE_DIR = Path(__file__).resolve().parents[2] / ".cache" / "fastembed"

BM25_K1 = 1.5
BM25_B = 0.75
RRF_K = 60

# Mỗi nhóm là các cách nói cùng một khái niệm trong tài liệu nhân sự nói chung.
SYNONYM_GROUPS: tuple[tuple[str, ...], ...] = (
    ("làm việc từ xa", "làm từ xa", "làm tại nhà", "làm việc tại nhà", "remote", "work from home", "wfh"),
    ("nghỉ phép", "phép năm", "ngày phép"),
    ("phụ cấp ăn", "tiền ăn", "phụ cấp bữa ăn"),
    ("công tác phí", "chi phí công tác"),
)

# Từ chỉ đối tượng và địa điểm. So phạm vi là việc của bước đối chiếu, không phải của truy xuất.
_LATIN = (c for c in map(chr, range(0x41, 0x1EFA)) if "LATIN" in unicodedata.name(c, ""))
_UPPER = "".join(c for c in _LATIN if c.isupper())
_PLACE = rf"[{_UPPER}]\w*(?:\s+[{_UPPER}]\w*)*"
_SCOPE = re.compile(
    r"\b(?:[Mm]ỗi\s+|[Cc]ác\s+)?(?:[Nn]hân viên|[Nn]gười lao động|[Cc]án bộ)"
    r"(?:\s+(?:chính thức|thử việc|thời vụ|bán thời gian|hợp đồng))?"
    r"|\b[Kk]hối\s+(?:văn phòng|nhà máy|sản xuất|kinh doanh|kỹ thuật)"
    rf"|\b(?:(?:[Tt]ại|[Ởở])\s+)?(?:(?:[Cc]hi nhánh|[Vv]ăn phòng)\s+){_PLACE}"
    rf"|\b(?:[Tt]ại|[Ởở])\s+{_PLACE}"
    r"|\b(?:Hà Nội|Đà Nẵng|Hải Phòng|Cần Thơ|TP\.?\s?HCM|Thành phố Hồ Chí Minh)\b"
)
MIN_TOPIC_WORDS = 3

_LOAD_ERRORS = (
    OSError,
    ValueError,
    RuntimeError,
    ort_errors.Fail,
    ort_errors.InvalidGraph,
    ort_errors.InvalidProtobuf,
    ort_errors.NoSuchFile,
)


class RetrievalError(Exception):
    """Không thể truy xuất, ví dụ mô hình embedding không tải được."""


class Embedder(Protocol):
    def embed(self, texts: Sequence[str]) -> np.ndarray:
        """Trả về ma trận mỗi hàng một vector đã chuẩn hóa L2."""
        ...


class FastEmbedder:
    """Mô hình đa ngôn ngữ chạy tại máy qua fastembed, chỉ tải khi dùng lần đầu."""

    def __init__(self, model_name: str = DEFAULT_MODEL, cache_dir: Path = CACHE_DIR) -> None:
        self.model_name = model_name
        self.cache_dir = cache_dir

    @cached_property
    def _model(self) -> Any:
        try:
            from fastembed import TextEmbedding

            return TextEmbedding(self.model_name, cache_dir=str(self.cache_dir))
        except (ImportError, *_LOAD_ERRORS) as error:
            raise RetrievalError(f"Không tải được mô hình embedding {self.model_name}: {error}") from error

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        model = self._model
        try:
            vectors = np.array(list(model.embed(list(texts))), dtype=np.float32)
        except _LOAD_ERRORS as error:
            raise RetrievalError(f"Mô hình {self.model_name} không tạo được embedding: {error}") from error
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        return vectors / np.where(norms == 0, 1.0, norms)


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", unicodedata.normalize("NFC", text).lower())


def _canonical(words: list[str]) -> list[str]:
    """Đưa các cách nói đồng nghĩa về cụm đứng đầu nhóm, để hai cách nói khớp trọn cả cụm."""
    text = f" {' '.join(words)} "
    for canonical, *others in SYNONYM_GROUPS:
        for phrase in sorted(others, key=len, reverse=True):
            text = text.replace(f" {phrase} ", f" {canonical} ")
    return text.split()


def words_of(text: str, synonyms: bool = True) -> list[str]:
    """Từ đơn giữ nguyên dấu, sau khi gộp từ đồng nghĩa."""
    return _canonical(_words(text)) if synonyms else _words(text)


def tokenize(text: str, synonyms: bool = True) -> list[str]:
    """Từ đơn và cặp từ liền nhau."""
    words = words_of(text, synonyms)
    return words + [f"{a}_{b}" for a, b in zip(words, words[1:], strict=False)]


def topic_of(query: str) -> str:
    """Bỏ từ chỉ đối tượng và địa điểm. Giữ nguyên câu nếu phần còn lại quá ngắn."""
    topic = " ".join(_SCOPE.sub(" ", unicodedata.normalize("NFC", query)).split())
    return topic if len(_words(topic)) >= MIN_TOPIC_WORDS else query


class _BM25:
    def __init__(self, documents: Sequence[Counter[str]]) -> None:
        self._frequencies = documents
        lengths = [counts.total() for counts in documents]
        average = sum(lengths) / len(lengths) if lengths else 0.0
        self._norms = [BM25_K1 * (1 - BM25_B + BM25_B * n / average) if average else 0.0 for n in lengths]
        containing = Counter(chain.from_iterable(documents))
        total = len(documents)
        self._idf = {t: math.log(1 + (total - n + 0.5) / (n + 0.5)) for t, n in containing.items()}

    def scores(self, query: list[str]) -> list[float]:
        terms = [term for term in dict.fromkeys(query) if term in self._idf]
        return [
            sum(self._idf[t] * tf[t] * (BM25_K1 + 1) / (tf[t] + norm) for t in terms if tf[t])
            for tf, norm in zip(self._frequencies, self._norms, strict=True)
        ]


class Retriever:
    """Tìm các đoạn có khả năng nói về cùng một quy định với truy vấn.

    `embedder=None` nghĩa là người gọi chủ động chỉ tìm theo từ khóa. `previous` là bộ tìm lập trước đó: đoạn
    nào đã có trong đó thì không phải tách từ lại, còn kết quả tìm không đổi.
    """

    def __init__(
        self,
        chunks: Sequence[Chunk],
        embedder: Embedder | None,
        *,
        synonyms: bool = True,
        keyword_weight: float = 0.5,
        vector_weight: float = 0.5,
        previous: "Retriever | None" = None,
    ) -> None:
        self._chunks = tuple(sorted(chunks, key=lambda c: c.chunk_id))
        self._embedder = embedder
        self._synonyms = synonyms
        self._keyword_weight = keyword_weight
        self._vector_weight = vector_weight
        texts = [f"{c.heading}\n{c.quote}" for c in self._chunks]
        known = previous._counts if previous and previous._synonyms == synonyms else {}
        self._counts = {
            chunk: known.get(chunk) or Counter(map(intern, tokenize(text, synonyms)))
            for chunk, text in zip(self._chunks, texts, strict=True)
        }
        self._bm25 = _BM25([self._counts[chunk] for chunk in self._chunks])
        self._vectors = embedder.embed(texts) if embedder is not None and texts else None

    @observed("kg.search", lambda found: {"candidates": len(found)})
    def search(
        self, query: str, k: int = TOP_K, exclude_docs: frozenset[str] = frozenset()
    ) -> list[Candidate]:
        query = topic_of(query)
        allowed = [i for i, chunk in enumerate(self._chunks) if chunk.doc_id not in exclude_docs]
        scores: dict[int, float] = {}
        keyword = self._bm25.scores(tokenize(query, self._synonyms))
        self._fuse(scores, [i for i in allowed if keyword[i] > 0], keyword, self._keyword_weight)
        if self._embedder is not None and self._vectors is not None:
            cosine = self._vectors @ self._embedder.embed([query])[0]
            self._fuse(scores, allowed, cosine.tolist(), self._vector_weight)
        best = sorted(scores, key=lambda i: (-scores[i], i))[: max(k, 0)]
        return [Candidate(self._chunks[i], scores[i]) for i in best]

    @staticmethod
    def _fuse(scores: dict[int, float], pool: list[int], raw: Sequence[float], weight: float) -> None:
        if weight <= 0:
            return
        for rank, i in enumerate(sorted(pool, key=lambda i: (-raw[i], i)), start=1):
            scores[i] = scores.get(i, 0.0) + weight / (RRF_K + rank)
