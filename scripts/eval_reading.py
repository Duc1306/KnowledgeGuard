"""Đo bộ đọc tài liệu trên file tự sinh. Chạy: python scripts/eval_reading.py

Số cần giữ bằng 0 là "sai mà không báo": chữ đọc ra sai, hoặc đọc quy định đã bỏ như còn hiệu lực, trong khi
tài liệu vẫn được ghi là đọc đủ.
"""

import argparse
import sys
import tempfile
from collections import Counter
from enum import StrEnum
from pathlib import Path

from reading_samples import META, SAMPLES, Sample

from knowledgeguard.ingest import parse_file


class Outcome(StrEnum):
    RIGHT = "đọc đúng"
    REPORTED = "đọc sai hoặc thiếu, có báo"
    SILENT = "đọc sai mà không báo"
    FALSE_ALARM = "file bình thường nhưng báo thiếu"


def measure(sample: Sample, folder: Path) -> tuple[Outcome, str]:
    path = folder / f"mau{sample.suffix}"
    sample.write(path)
    if sample.suffix != ".md":
        path.with_suffix(".meta").write_text(META, encoding="utf-8")
    parsed = parse_file(path)
    text = "\n".join(f"{chunk.heading}\n{chunk.quote}" for chunk in parsed.chunks)
    lines = text.split("\n")
    is_right = all(any(all(part in line for part in fact) for line in lines) for fact in sample.facts)
    is_right = is_right and not any(phrase in text for phrase in sample.banned)
    is_reported = parsed.reading is not None and any(gap.matters for gap in parsed.reading.gaps)
    if sample.is_plain and is_reported:
        return Outcome.FALSE_ALARM, text
    if is_right:
        return Outcome.RIGHT, text
    return Outcome.REPORTED if is_reported else Outcome.SILENT, text


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--show", metavar="TÊN", help="in chữ đọc được của các mẫu có tên chứa TÊN")
    args = parser.parse_args()
    found: Counter[Outcome] = Counter()
    with tempfile.TemporaryDirectory(prefix="kg-reading-") as folder:
        for sample in SAMPLES:
            outcome, text = measure(sample, Path(folder))
            found[outcome] += 1
            print(f"{outcome.value:34} {sample.name}")
            if args.show and args.show in sample.name:
                print(text)
    print(f"\nTổng {len(SAMPLES)} file tự sinh")
    for outcome in Outcome:
        print(f"- {outcome.value}: {found[outcome]}")
    return 1 if found[Outcome.SILENT] or found[Outcome.FALSE_ALARM] else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
