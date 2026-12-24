"""Đo hit@5 của bước truy xuất trên tập dev. Chạy: python scripts/eval_retrieval.py"""

import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from check_dataset import read_jsonl

from knowledgeguard.ingest import parse_dir
from knowledgeguard.models import TOP_K, Chunk, DocVersion
from knowledgeguard.retrieve import FastEmbedder, Retriever

ROOT = Path(__file__).resolve().parent.parent
FOLDERS = (ROOT / "data/docs/dev", ROOT / "data/updates/dev")


@dataclass(frozen=True)
class Corpus:
    chunks: tuple[Chunk, ...]
    versions: dict[str, DocVersion]

    def not_in_force(self, on: date) -> frozenset[str]:
        return frozenset(d for d, v in self.versions.items() if not v.in_force(on))


@dataclass(frozen=True)
class Outcome:
    pair: dict
    rank: int | None
    expired: bool

    @property
    def hit(self) -> bool:
        return self.rank is not None and self.rank <= TOP_K


def load_corpus() -> Corpus:
    docs = [doc for folder in FOLDERS for doc in parse_dir(folder)]
    chunks = tuple(chunk for doc in docs for chunk in doc.chunks)
    return Corpus(chunks, {d.version.doc_id: d.version for d in docs})


def evaluate(retriever: Retriever, corpus: Corpus, pair: dict) -> Outcome:
    source, target = pair["source"], pair["target"]
    outside = corpus.not_in_force(date.fromisoformat(pair["as_of"]))
    exclude = outside - {target["doc"]} | {source["doc"]}  # giống luồng thật, trừ đích cần đo
    ranked = retriever.search(source["quote"], k=len(corpus.chunks), exclude_docs=exclude)
    wanted = f"{target['doc']}@{target['version']}#{target['locator']}"
    rank = next((i for i, c in enumerate(ranked, start=1) if c.chunk.chunk_id == wanted), None)
    return Outcome(pair, rank, target["doc"] in outside)


def fraction(outcomes: list[Outcome]) -> str:
    return f"{sum(o.hit for o in outcomes)}/{len(outcomes)}"


def describe(outcome: Outcome) -> str:
    pair, target = outcome.pair, outcome.pair["target"]
    rank = "không khớp từ nào" if outcome.rank is None else f"hạng {outcome.rank}"
    return f"{pair['id']} {pair['label']} {target['doc']} {target['locator']}: {rank}"


def report(name: str, outcomes: list[Outcome]) -> None:
    current = [o for o in outcomes if not o.expired]
    changed = [o for o in current if o.pair["label"] in ("CONFLICT", "STALE")]
    print(f"\n== {name} ==")
    print(f"hit@{TOP_K} CONFLICT+STALE: {fraction(changed)}")
    print(f"hit@{TOP_K} mọi cặp còn hiệu lực: {fraction(current)}")
    for outcome in current:
        if not outcome.hit:
            print(f"  trượt {describe(outcome)}")
    for outcome in outcomes:
        if outcome.expired:
            print(f"  đích đã hết hiệu lực (tính riêng) {describe(outcome)}")


def main() -> int:
    corpus = load_corpus()
    pairs = read_jsonl(ROOT / "eval/answers/dev.jsonl")
    queries = {p["source"]["quote"] for p in pairs}
    print(f"{len(corpus.chunks)} đoạn, {len(pairs)} cặp, {len(queries)} truy vấn khác nhau")
    embedder = FastEmbedder()
    for synonyms in (True, False):
        settings = {
            "chỉ từ khóa": Retriever(corpus.chunks, None, synonyms=synonyms),
            "chỉ embedding": Retriever(corpus.chunks, embedder, synonyms=synonyms, keyword_weight=0),
            "kết hợp": Retriever(corpus.chunks, embedder, synonyms=synonyms),
        }
        for name, retriever in settings.items():
            if name == "chỉ embedding" and not synonyms:
                continue  # danh sách đồng nghĩa không ảnh hưởng đến nhánh embedding
            label = name if name == "chỉ embedding" else f"{name}, {'có' if synonyms else 'không'} đồng nghĩa"
            report(label, [evaluate(retriever, corpus, pair) for pair in pairs])
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
