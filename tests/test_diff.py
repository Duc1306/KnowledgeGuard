import time
from pathlib import Path

from knowledgeguard.diff import changed_clauses, removed_clauses
from knowledgeguard.ingest import parse_file
from knowledgeguard.models import Chunk

DATA = Path(__file__).parents[1] / "data"


def clauses(old_name: str, new_name: str) -> dict[str, str | None]:
    old = parse_file(DATA / "docs" / "dev" / old_name).chunks
    new = parse_file(DATA / "updates" / "dev" / new_name).chunks
    return {c.new.locator: c.old.locator if c.old else None for c in changed_clauses(old, new)}


def chunk(locator: str, quote: str, version: str = "v1") -> Chunk:
    return Chunk("D", version, locator, locator, quote)


def test_moved_and_edited_clause_is_matched() -> None:
    assert clauses("HR-01.md", "HR-02.md") == {"Mục 1": "Mục 1", "Mục 2.1": "Mục 2"}


def test_added_clause_has_no_old() -> None:
    assert clauses("LV-01.md", "LV-02.md") == {"Mục 1": "Mục 1", "Mục 3.1": "Mục 3.1", "Mục 3.2": None}


def test_whitespace_only_difference_is_not_a_change() -> None:
    old = [chunk("Mục 1", "Tối đa 2 ngày mỗi tuần.")]
    new = [chunk("Mục 1", "Tối đa 2\n  ngày   mỗi tuần.", "v2")]

    assert changed_clauses(old, new) == []


def test_inserted_clause_that_shifts_numbering() -> None:
    limit = "Nhân viên được làm từ xa tối đa 2 ngày mỗi tuần."
    old = [chunk("Mục 1", limit)]
    new = [
        chunk("Mục 1", "Định nghĩa các thuật ngữ dùng trong văn bản.", "v2"),
        chunk("Mục 2", limit, "v2"),
    ]

    [change] = changed_clauses(old, new)

    assert (change.new.locator, change.old) == ("Mục 1", None)


def test_removed_clause_is_returned_and_moved_clause_is_not() -> None:
    old = [
        chunk("Mục 1", "Nhân viên được làm từ xa tối đa 2 ngày mỗi tuần."),
        chunk("Mục 2", "Công ty hỗ trợ tiền gửi xe 200.000 đồng mỗi tháng."),
    ]
    new = [chunk("Mục 3", "Nhân viên được làm từ xa tối đa 1 ngày mỗi tuần.", "v2")]

    assert removed_clauses(old, new) == [old[1]]
    assert removed_clauses(old, old) == []


def test_matching_many_similar_clauses_is_fast() -> None:
    text = "Nhân viên nhóm {} khi làm việc số {} phải gửi báo cáo cho quản lý trong vòng {} ngày làm việc."
    old = [chunk(f"Mục {n}", text.format(n, n, 3)) for n in range(400)]
    new = [chunk(f"Mục {n}", text.format(n, n, 5), "v2") for n in range(400)]

    started = time.perf_counter()
    changes = changed_clauses(old, new)

    assert time.perf_counter() - started < 2
    assert all(change.old and change.old.locator == change.new.locator for change in changes)
    assert len(changes) == 400


def test_closest_text_wins_over_the_same_position() -> None:
    old = [
        chunk("Mục 1", "Nhân viên được làm từ xa tối đa 2 ngày mỗi tuần."),
        chunk("Mục 2", "Công ty hỗ trợ tiền gửi xe 200.000 đồng mỗi tháng."),
    ]
    new = [
        chunk("Mục 1", "Công ty hỗ trợ tiền gửi xe 300.000 đồng mỗi tháng.", "v2"),
        chunk("Mục 2", "Nhân viên được làm từ xa tối đa 1 ngày mỗi tuần.", "v2"),
    ]

    assert {c.new.locator: c.old.locator for c in changed_clauses(old, new) if c.old} == {
        "Mục 1": "Mục 2",
        "Mục 2": "Mục 1",
    }
