"""Kiểm tra bộ dữ liệu giả lập. Chạy: python scripts/check_dataset.py"""

import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = {"CONFLICT": 6, "STALE": 4, "COMPATIBLE": 10, "NEEDS_REVIEW": 5}


def read_doc(path: Path) -> dict:
    _, front, body = path.read_text(encoding="utf-8").split("---\n", 2)
    meta = {}
    for line in front.splitlines():
        key, _, value = line.partition(":")
        meta[key] = value.strip().strip('"')
    parts = re.split(r"^## (.+)$", body, flags=re.M)[1:]
    sections = {h.split(". ")[0]: t.strip() for h, t in zip(parts[::2], parts[1::2], strict=True)}
    return {"meta": meta, "sections": sections, "split": path.parent.name}


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def main() -> int:
    errors = []
    docs = {}
    for kind in ("docs", "updates"):
        for path in sorted((ROOT / "data" / kind).glob("*/*.md")):
            if path.stem in docs:
                errors.append(f"{path.stem}: trùng mã tài liệu")
            docs[path.stem] = read_doc(path)
    if len(docs) != 30:
        errors.append(f"có {len(docs)} tài liệu, cần 30")

    def check_ref(case: str, ref: dict, split: str) -> None:
        doc = docs.get(ref["doc"])
        if doc is None:
            errors.append(f"{case}: không có tài liệu {ref['doc']}")
        elif doc["split"] != split:
            errors.append(f"{case}: {ref['doc']} không thuộc tập {split}")
        elif doc["meta"]["version"] != ref["version"]:
            errors.append(f"{case}: sai phiên bản {ref['doc']}")
        elif doc["sections"].get(ref["locator"]) != ref["quote"]:
            errors.append(f"{case}: trích dẫn {ref['doc']} {ref['locator']} không khớp")

    labels = Counter()
    for split in ("dev", "holdout"):
        for case in read_jsonl(ROOT / "eval/answers" / f"{split}.jsonl"):
            labels[case["label"]] += 1
            for ref in [case["source"], case["target"], *case.get("context", [])]:
                check_ref(case["id"], ref, split)
            source = docs.get(case["source"]["doc"])
            if source and case["as_of"] < source["meta"]["effective_from"]:
                errors.append(f"{case['id']}: nguồn chuẩn chưa có hiệu lực")
            if case["label"] == "NEEDS_REVIEW" and not (case.get("question") and case.get("ask")):
                errors.append(f"{case['id']}: thiếu câu hỏi hoặc người xác nhận")
            if "fix" in case:
                fixed = read_doc(ROOT / "data/fixes" / split / f"{case['fix']}.md")
                target = case["target"]
                if fixed["sections"].get(target["locator"]) in (None, target["quote"]):
                    errors.append(f"{case['id']}: bản sửa chưa đổi {target['locator']}")
    if dict(labels) != EXPECTED:
        errors.append(f"số nhãn {dict(labels)}, cần {EXPECTED}")

    for case in read_jsonl(ROOT / "eval/answers/temporal.jsonl"):
        for ref in (case["source"], case["target"]):
            check_ref(case["id"], ref, "dev")
    for case in read_jsonl(ROOT / "eval/chatbot_questions.jsonl"):
        cite = case["citation"]
        if cite and cite["locator"] not in docs.get(cite["doc"], {"sections": {}})["sections"]:
            errors.append(f"{case['id']}: nguồn kỳ vọng không tồn tại")

    summary = f"OK: {len(docs)} tài liệu, {sum(labels.values())} cặp, {dict(labels)}"
    print("\n".join(errors) if errors else summary)
    return bool(errors)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
