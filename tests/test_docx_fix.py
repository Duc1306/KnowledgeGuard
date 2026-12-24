"""Bản sửa dạng Word: chỗ sửa nằm trong Track Changes, phần còn lại của file giữ nguyên."""

import io
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest
from test_docx import WORD_FILE, docx, p

from knowledgeguard.docx_fix import tracked_fix
from knowledgeguard.docx_reader import read_docx

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def section(path: Path, locator: str):  # noqa: ANN201
    return next(s for s in read_docx(path).sections if s.heading.startswith(locator))


def fix(path: Path, locator: str, old: str, new: str) -> bytes | None:
    found = section(path, locator)
    assert old in found.body
    return tracked_fix(path.read_bytes(), found.heading, found.body, found.body.replace(old, new, 1))


def tracked(content: bytes) -> tuple[list[str], list[str]]:
    """Chữ bị gạch và chữ được thêm."""
    root = ElementTree.fromstring(zipfile.ZipFile(io.BytesIO(content)).read("word/document.xml"))
    removed = ["".join(t.text for t in node.iter(f"{W}delText")) for node in root.iter(f"{W}del")]
    added = ["".join(t.text for t in node.iter(f"{W}t")) for node in root.iter(f"{W}ins")]
    return removed, added


def test_only_the_changed_word_is_marked_and_other_parts_are_untouched() -> None:
    fixed = fix(WORD_FILE, "Mục 2.1", "2 ngày/tuần", "1 ngày/tuần")

    assert tracked(fixed) == (["2"], ["1"])
    before, after = zipfile.ZipFile(WORD_FILE), zipfile.ZipFile(io.BytesIO(fixed))
    assert before.namelist() == after.namelist()
    assert all(
        before.read(name) == after.read(name) for name in before.namelist() if name != "word/document.xml"
    )


def test_a_table_cell_can_be_fixed() -> None:
    fixed = fix(WORD_FILE, "Mục 2.2", "300.000 đồng/ngày", "400.000 đồng/ngày")

    assert tracked(fixed) == (["300.000"], ["400.000"])


def test_change_across_differently_formatted_runs_keeps_the_format(tmp_path: Path) -> None:
    body = p("Điều 1. Phép năm") + (
        '<w:p><w:r><w:t xml:space="preserve">Được nghỉ </w:t></w:r>'
        "<w:r><w:rPr><w:b/></w:rPr><w:t>1</w:t></w:r>"
        "<w:r><w:rPr><w:b/></w:rPr><w:t>2 ngày</w:t></w:r><w:r><w:t> mỗi năm.</w:t></w:r></w:p>"
    )
    fixed = fix(docx(tmp_path / "a.docx", body), "Điều 1", "12 ngày", "15 ngày")

    assert tracked(fixed) == (["1", "2"], ["15"])
    xml = zipfile.ZipFile(io.BytesIO(fixed)).read("word/document.xml").decode()
    assert "<w:rPr><w:b/></w:rPr><w:t" in xml.partition("<w:ins ")[2].partition("</w:ins>")[0]


def test_the_right_section_is_fixed_when_the_sentence_repeats(tmp_path: Path) -> None:
    text = "Được làm từ xa 2 ngày."
    path = docx(tmp_path / "a.docx", p("Điều 1. Hà Nội") + p(text) + p("Điều 2. Đà Nẵng") + p(text))

    fixed = fix(path, "Điều 2", "2 ngày", "1 ngày")

    xml = zipfile.ZipFile(io.BytesIO(fixed)).read("word/document.xml").decode()
    assert xml.index("<w:del ") > xml.index("Đà Nẵng")


@pytest.mark.parametrize("new", ["Câu một.\nCâu hai thêm vào.", "Được 1 ngày."])
def test_text_that_cannot_be_placed_safely_gives_no_word_file(tmp_path: Path, new: str) -> None:
    path = docx(tmp_path / "a.docx", p("Điều 1. Phép") + p("Được 2 ngày."))
    heading = section(path, "Điều 1").heading
    old = "Được 2 ngày." if "\n" in new else "Đoạn không có trong file."

    assert tracked_fix(path.read_bytes(), heading, old, new) is None
