"""Đo thời gian lập chỉ mục, tìm và quét trên kho tổng hợp. Chạy: python scripts/bench_retrieval.py

Kho gồm tài liệu dev thật của dự án và tài liệu tự sinh từ một bộ từ cố định, nên mọi lần chạy đo cùng một
kho. Lượt quét dùng bộ luật và tìm theo từ khóa, không gọi LLM hay mô hình embedding. Mỗi ô là trung vị,
trong ngoặc là lần nhanh nhất và chậm nhất.
"""

import argparse
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from datetime import date
from itertools import accumulate, count, islice
from pathlib import Path
from random import Random
from statistics import median

from knowledgeguard.index_cache import IndexCache
from knowledgeguard.ingest import parse_dir
from knowledgeguard.models import Candidate, Chunk, DocStatus, DocVersion, ParsedDoc
from knowledgeguard.pipeline import build_retriever, scan
from knowledgeguard.retrieve import Retriever, tokenize
from knowledgeguard.rules_judge import RulesJudge
from knowledgeguard.store import Store

ROOT = Path(__file__).resolve().parent.parent
AS_OF = date(2027, 1, 4)
POLICY = "HR-02"
CLAUSES_PER_DOCUMENT = 10
RARE_WORDS = 4000
FAMILIAR_SHARE = 0.4  # tỷ lệ từ lấy từ tài liệu dev, để truy vấn khớp một phần với phần lớn kho


def dev_documents() -> list[ParsedDoc]:
    return [doc for folder in ("docs", "updates") for doc in parse_dir(ROOT / "data" / folder / "dev")]


def filler_documents(dev: Iterable[ParsedDoc]) -> Iterator[ParsedDoc]:
    """Tài liệu có tần suất từ giảm dần như văn bản thật: ít từ gặp ở mọi nơi, nhiều từ hiếm gặp."""
    random = Random(0)
    common = Counter(
        word for doc in dev for chunk in doc.chunks for word in tokenize(chunk.quote) if "_" not in word
    )
    familiar, weights = list(common), list(accumulate(common.values()))
    rare = [f"hiếm{number}" for number in range(1, RARE_WORDS + 1)]
    rare_weights = list(accumulate(1 / rank for rank in range(1, RARE_WORDS + 1)))

    def sentence(length: int) -> str:
        known = random.choices(familiar, cum_weights=weights, k=round(length * FAMILIAR_SHARE))
        words = known + random.choices(rare, cum_weights=rare_weights, k=length - len(known))
        random.shuffle(words)
        return f"{' '.join(words).capitalize()}."

    for number in count():
        doc_id = f"TL-{number:05}"
        info = DocVersion(
            doc_id, "v1", f"Tài liệu {doc_id}", "Phòng Mẫu", DocStatus.PUBLISHED, date(2026, 1, 1)
        )
        chunks = tuple(
            Chunk(doc_id, "v1", f"Mục {i}", f"Mục {i}. {sentence(5)}", f"{sentence(25)} {sentence(20)}")
            for i in range(1, CLAUSES_PER_DOCUMENT + 1)
        )
        yield ParsedDoc(info, chunks, "\n".join(chunk.quote for chunk in chunks))


class TimedRetriever:
    """Cộng dồn thời gian tìm trong một lượt quét."""

    def __init__(self, inner: Retriever) -> None:
        self._inner = inner
        self.seconds = 0.0
        self.calls = 0

    def search(self, *args: object) -> list[Candidate]:
        started = time.perf_counter()
        found = self._inner.search(*args)
        self.seconds += time.perf_counter() - started
        self.calls += 1
        return found


def timed[T](action: Callable[[], T]) -> tuple[float, T]:
    started = time.perf_counter()
    result = action()
    return time.perf_counter() - started, result


def spread(seconds: list[float]) -> str:
    low, middle, high = (1000 * value for value in (min(seconds), median(seconds), max(seconds)))
    digits = 0 if middle >= 10 else 2
    return f"{middle:.{digits}f} ms ({low:.{digits}f}–{high:.{digits}f})"


def measure(size: int, repeat: int, folder: Path) -> dict[str, str]:
    dev = dev_documents()
    filler = filler_documents(dev)
    missing = size - sum(len(doc.chunks) for doc in dev)
    store = Store(folder / f"{size}.db")
    with store._transaction() as db:  # một giao dịch cho cả kho, vì ghi từng tài liệu mất vài phút
        for doc in [*dev, *islice(filler, missing // CLAUSES_PER_DOCUMENT)]:
            store._insert(db, doc)
    query = next(c.quote for c in store.chunks(POLICY, "v2") if c.locator == "Mục 2.1")
    times: dict[str, list[float]] = {}

    def record[T](name: str, action: Callable[[], T]) -> T:
        seconds, result = timed(action)
        times.setdefault(name, []).append(seconds)
        return result

    cache = IndexCache()
    build_retriever(store, AS_OF, None, cache)
    for _ in range(repeat):
        record("lập chỉ mục từ đầu", lambda: build_retriever(store, AS_OF, None))
        store.add_document(next(filler))
        record("lập lại sau khi thêm 1 tài liệu", lambda: build_retriever(store, AS_OF, None, cache))
        retriever = record("dùng lại khi kho không đổi", lambda: build_retriever(store, AS_OF, None, cache))
        for _ in range(3):
            record("một lần tìm, lấy hết", lambda found=retriever: found.search(query, sys.maxsize))
        timer = TimedRetriever(retriever)
        result = record(
            "quét, chưa kể chỉ mục", lambda found=timer: scan(store, found, RulesJudge(), POLICY, AS_OF)
        )
        times.setdefault("  trong đó tìm", []).append(timer.seconds)
    store.close()
    return {name: spread(values) for name, values in times.items()} | {
        "số lần tìm, số cặp đối chiếu": f"{timer.calls}, {len(result.assessments)}"
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", type=int, nargs="+", default=[1000, 10_000, 30_000], help="số đoạn")
    parser.add_argument("--repeat", type=int, default=3, help="số lần lặp ở mỗi cỡ kho")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        for size in args.sizes:
            spent, table = timed(lambda size=size: measure(size, args.repeat, Path(folder)))
            print(f"\n== {size} đoạn, lặp {args.repeat} lần, hết {spent:.0f} giây ==")
            for name, value in table.items():
                print(f"{name:<40}{value}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
