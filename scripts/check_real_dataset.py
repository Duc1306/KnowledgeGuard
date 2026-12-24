"""Kiểm tra bộ dữ liệu thật.

python scripts/check_real_dataset.py              kiểm tra tại chỗ
python scripts/check_real_dataset.py --self-test  làm hỏng bản sao và xác nhận script báo lỗi
python scripts/check_real_dataset.py --online     đối chiếu từng dòng với nguồn trên mạng
"""

import html
import json
import re
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
LABELS = {"CONFLICT", "STALE", "COMPATIBLE", "NEEDS_REVIEW"}
OWN_EDIT = "sửa bởi chính tổ chức"
REPLACES = "quan hệ Thay thế trong vbpl"
INFERRED = "người soạn suy luận"
GITLAB = "https://gitlab.com/gitlab-com/content-sites/handbook/-/"
VBPL = "https://datasets-server.huggingface.co/filter?dataset=th1nhng0/vietnamese-legal-documents&"
RELATIONS = f"{VBPL}split=data&config=relationships&"
EVIDENCE = {
    OWN_EDIT: (f"{GITLAB}commit/", f"{GITLAB}merge_requests/", RELATIONS),
    REPLACES: (RELATIONS,),
    INFERRED: (GITLAB, VBPL),
}
DOC_KEYS = (
    "id",
    "version",
    "title",
    "owner",
    "status",
    "effective_from",
    "effective_from_basis",
    "source_url",
    "licence",
)
CASE_KEYS = ("id", "topic", "as_of", "source", "target", "label", "reason", "evidence", "label_basis")


def read_doc(path: Path) -> dict:
    _, front, body = path.read_text(encoding="utf-8").split("---\n", 2)
    meta = {}
    for line in front.splitlines():
        key, _, value = line.partition(":")
        meta[key] = value.strip().strip('"')
    parts = re.split(r"^## (.+)$", body, flags=re.M)[1:]
    sections = {h.split(". ")[0]: t.strip() for h, t in zip(parts[::2], parts[1::2], strict=True)}
    return {"meta": meta, "sections": sections, "body": body}


def is_date(value: str) -> bool:
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def doc_errors(name: str, folder: str, meta: dict) -> list[str]:
    errors = [f"{name}: thiếu {key}" for key in DOC_KEYS if not meta.get(key)]
    if errors:
        return errors
    if meta["id"] != name:
        errors.append(f"{name}: id khác tên tệp")
    if not is_date(meta["effective_from"]):
        errors.append(f"{name}: effective_from không phải ngày")
    end = meta.get("effective_to")
    if end and not (is_date(end) and end >= meta["effective_from"]):
        errors.append(f"{name}: effective_to sai")
    if folder == "gitlab":
        commit = meta.get("source_commit", "")
        pinned = re.fullmatch(r"[0-9a-f]{40}", commit) and commit.startswith(meta["version"])
        if not (pinned and meta["source_url"].startswith(f"{GITLAB}blob/{commit}/")):
            errors.append(f"{name}: nguồn không khớp source_commit")
    elif not meta["source_url"].startswith(VBPL) or not unquote(meta["source_url"]).endswith(
        f"'{meta.get('source_id')}'"
    ):
        errors.append(f"{name}: nguồn không khớp source_id")
    return errors


def ref_errors(case: str, ref: dict, docs: dict) -> list[str]:
    doc = docs.get(ref["doc"])
    if doc is None:
        return [f"{case}: không có tài liệu {ref['doc']}"]
    if doc["meta"].get("version") != ref["version"]:
        return [f"{case}: sai phiên bản {ref['doc']}"]
    if ref["locator"] not in doc["sections"]:
        return [f"{case}: {ref['doc']} không có vị trí {ref['locator']}"]
    if not ref["quote"].strip() or doc["sections"][ref["locator"]].count(ref["quote"]) != 1:
        return [f"{case}: trích dẫn {ref['doc']} {ref['locator']} không khớp"]
    return []


def case_errors(case: dict, docs: dict) -> list[str]:
    name = case.get("id", "?")
    errors = [f"{name}: thiếu {key}" for key in CASE_KEYS if not case.get(key)]
    if errors:
        return errors
    for ref in [case["source"], case["target"], *case.get("context", [])]:
        errors += ref_errors(name, ref, docs)
    if case["label"] not in LABELS:
        errors.append(f"{name}: nhãn lạ {case['label']}")
    if case["label"] == "NEEDS_REVIEW" and not (case.get("question") and case.get("ask")):
        errors.append(f"{name}: thiếu câu hỏi hoặc người xác nhận")
    if case["label_basis"] not in EVIDENCE:
        errors.append(f"{name}: label_basis lạ")
    elif not case["evidence"].startswith(EVIDENCE[case["label_basis"]]):
        errors.append(f"{name}: evidence không phù hợp với label_basis")
    if not is_date(case["as_of"]):
        return [*errors, f"{name}: as_of không phải ngày"]
    for side in ("source", "target"):
        meta = docs.get(case[side]["doc"], {"meta": {}})["meta"]
        if case["as_of"] < meta.get("effective_from", ""):
            errors.append(f"{name}: {side} chưa có hiệu lực")
        expired = meta.get("effective_to") and case["as_of"] > meta["effective_to"]
        if expired and (side == "source" or case["label"] != "COMPATIBLE"):
            errors.append(f"{name}: {side} đã hết hiệu lực")
    return errors


def check(root: Path) -> tuple[list[str], dict, list[dict]]:
    errors, docs = [], {}
    for path in sorted((root / "data/real").glob("*/*.md")):
        docs[path.stem] = read_doc(path)
        errors += doc_errors(path.stem, path.parent.name, docs[path.stem]["meta"])
    answers = (root / "eval/answers/real.jsonl").read_text(encoding="utf-8")
    cases = [json.loads(line) for line in answers.splitlines()]
    for case in cases:
        errors += case_errors(case, docs)
    repeated = [name for name, n in Counter(case.get("id") for case in cases).items() if n > 1]
    errors += [f"{name}: trùng mã cặp" for name in repeated]
    used = {
        ref["doc"]
        for case in cases
        for ref in [case.get("source"), case.get("target"), *case.get("context", [])]
        if ref
    }
    errors += [f"{name}: không cặp nào dùng" for name in sorted(set(docs) - used)]
    if not (root / "data/real/NOTICE.md").is_file():
        errors.append("thiếu data/real/NOTICE.md")
    if not cases:
        errors.append("không có cặp nào")
    return errors, docs, cases


def self_test() -> int:
    def edit_case(change):
        def apply(root: Path) -> None:
            path = root / "eval/answers/real.jsonl"
            lines = path.read_text(encoding="utf-8").splitlines()
            case = json.loads(lines[0])
            change(case)
            lines[0] = json.dumps(case, ensure_ascii=False)
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        return apply

    def edit_doc(old: str, new: str):
        def apply(root: Path) -> None:
            path = root / "data/real/gitlab/GL-EXP-202607.md"
            text = path.read_text(encoding="utf-8")
            if old not in text:
                raise ValueError(f"không thấy '{old}' để làm hỏng")
            path.write_text(text.replace(old, new), encoding="utf-8")

        return apply

    breaks = {
        "sửa trích dẫn": (
            edit_case(lambda c: c["source"].update(quote=c["source"]["quote"].replace("15", "16"))),
            "không khớp",
        ),
        "sửa nội dung tài liệu": (edit_doc("no longer reimburses", "still reimburses"), "không khớp"),
        "sai phiên bản": (edit_case(lambda c: c["target"].update(version="v0")), "sai phiên bản"),
        "sai vị trí": (edit_case(lambda c: c["target"].update(locator="Mục 0")), "không có vị trí"),
        "nguồn chưa có hiệu lực": (edit_case(lambda c: c.update(as_of="2026-07-14")), "chưa có hiệu lực"),
        "ngày sai dạng": (edit_case(lambda c: c.update(as_of="15/07/2026")), "không phải ngày"),
        "thiếu bằng chứng": (edit_case(lambda c: c.pop("evidence")), "thiếu evidence"),
        "bằng chứng lạ": (edit_case(lambda c: c.update(evidence="https://example.com")), "không phù hợp"),
        "cơ sở nhãn lạ": (edit_case(lambda c: c.update(label_basis="đoán")), "label_basis lạ"),
        "sai commit": (edit_doc("source_commit: d", "source_commit: e"), "source_commit"),
    }
    failed = 0
    for name, (apply, expected) in breaks.items():
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder)
            shutil.copytree(ROOT / "data/real", copy / "data/real")
            (copy / "eval/answers").mkdir(parents=True)
            shutil.copy(ROOT / "eval/answers/real.jsonl", copy / "eval/answers")
            before = check(copy)[0]
            apply(copy)
            found = [error for error in check(copy)[0] if error not in before and expected in error]
        failed += not found
        print(f"{'BẮT ĐƯỢC' if found else 'BỎ LỌT'}: {name}: {found[0] if found else '-'}")
    return failed


def fetch(url: str) -> str:
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=30) as response:
                return response.read().decode("utf-8")
        except (urllib.error.URLError, TimeoutError):
            if attempt == 3:
                raise
            time.sleep(5)
    raise AssertionError


def squeeze(text: str) -> str:
    return re.sub(r"[\s|]+", "", text)


def online_errors(docs: dict) -> list[str]:
    errors = []
    for name, doc in docs.items():
        url = doc["meta"]["source_url"]
        try:
            text = fetch(url.replace("/-/blob/", "/-/raw/"))
            if url.startswith(VBPL):
                markup = json.loads(text)["rows"][0]["row"]["content_html"]
                text = html.unescape(re.sub(r"<[^>]+>", "", markup))
        except (OSError, KeyError, IndexError, ValueError) as error:
            errors.append(f"{name}: không tải được nguồn: {error}")
            continue
        source = squeeze(text)
        lines = [line for line in doc["body"].splitlines() if line.strip() and not line.startswith("# ")]
        for line in lines:
            line = line.removeprefix("## ")
            if not re.fullmatch(r"[| -]+", line) and squeeze(line) not in source:
                errors.append(f"{name}: dòng không có trong nguồn: {line[:80]}")
        print(f"{name}: đã đối chiếu {len(lines)} dòng")
    return errors


def main() -> int:
    if "--self-test" in sys.argv:
        return bool(self_test())
    errors, docs, cases = check(ROOT)
    if "--online" in sys.argv:
        errors += online_errors(docs)
    if errors:
        print("\n".join(errors))
        return 1
    labels = dict(Counter(case["label"] for case in cases))
    bases = dict(Counter(case["label_basis"] for case in cases))
    print(f"OK: {len(docs)} tài liệu, {len(cases)} cặp, {labels}, {bases}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
