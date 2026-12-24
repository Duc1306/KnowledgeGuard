"""Bản sửa dạng Word: chỗ sửa nằm trong Track Changes, phần còn lại của file giữ nguyên."""

import io
import unicodedata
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


def cell(text: str, props: str = "") -> str:
    return f"<w:tc><w:tcPr>{props}</w:tcPr>{p(text)}</w:tc>"


def test_a_merged_cell_is_changed_once_and_text_the_reader_ignores_is_left_alone(tmp_path: Path) -> None:
    box = (
        "<w:p><w:r><w:pict><w:txbxContent>"
        + p("Riêng Đà Nẵng: 2 ngày")
        + "</w:txbxContent></w:pict></w:r></w:p>"
    )
    rows = "".join(
        f"<w:tr>{cell(who)}{cell(limit, merge)}</w:tr>"
        for who, limit, merge in [
            ("Chính thức", "2 ngày", '<w:vMerge w:val="restart"/>'),
            ("Thử việc", "", "<w:vMerge/>"),
        ]
    )
    path = docx(tmp_path / "a.docx", box + p("Điều 1. Hạn mức") + f"<w:tbl>{rows}</w:tbl>")
    found = section(path, "Điều 1")
    assert found.body.count("2 ngày") == 2

    fixed = tracked_fix(path.read_bytes(), found.heading, found.body, found.body.replace("2", "3"))

    assert tracked(fixed) == (["2"], ["3"])


def test_a_long_table_is_fixed_at_the_right_row(tmp_path: Path) -> None:
    rows = "".join(f"<w:tr>{cell(f'Nhóm {n}')}{cell('2 ngày')}</w:tr>" for n in range(100, 700))
    path = docx(tmp_path / "a.docx", p("Điều 1. Hạn mức") + f"<w:tbl>{rows}</w:tbl>")

    fixed = fix(path, "Điều 1", "Nhóm 699 | 2 ngày", "Nhóm 699 | 3 ngày")

    assert tracked(fixed) == (["2"], ["3"])


def test_decomposed_vietnamese_shows_only_the_real_change(tmp_path: Path) -> None:
    text = unicodedata.normalize("NFD", "Nhân viên được làm việc từ xa 2 ngày.")
    path = docx(tmp_path / "a.docx", p("Điều 1. Hạn mức") + p(text))
    found = section(path, "Điều 1")
    new = unicodedata.normalize("NFC", found.body).replace("2", "1")

    assert tracked(tracked_fix(path.read_bytes(), found.heading, found.body, new)) == (["2"], ["1"])


MATH = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'


@pytest.mark.parametrize(
    "inside",
    [
        f"<m:oMath {MATH}><m:r><m:t>12</m:t></m:r></m:oMath>",
        '<w:r><w:t>12</w:t><w:footnoteReference w:id="1"/></w:r>',
        '<w:fldSimple w:instr=" REF a "><w:r><w:t>12</w:t></w:r></w:fldSimple>',
        '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText> REF a </w:instrText></w:r>'
        '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>12</w:t></w:r>'
        '<w:r><w:fldChar w:fldCharType="end"/></w:r>',
    ],
    ids=["công thức", "chú thích", "trường đơn", "trường"],
)
def test_text_word_cannot_track_safely_gives_no_word_file(tmp_path: Path, inside: str) -> None:
    body = (
        f'<w:p><w:r><w:t xml:space="preserve">Phép là </w:t></w:r>{inside}<w:r><w:t> ngày.</w:t></w:r></w:p>'
    )
    path = docx(tmp_path / "a.docx", p("Điều 1. Phép") + body)

    assert fix(path, "Điều 1", "12", "14") is None


def test_a_damaged_part_or_control_character_gives_no_word_file(tmp_path: Path) -> None:
    path = docx(tmp_path / "a.docx", p("Điều 1. Phép") + p("Được 2 ngày."))
    assert fix(path, "Điều 1", "2 ngày", "1\x01 ngày") is None

    with zipfile.ZipFile(path, "a", zipfile.ZIP_STORED) as archive:
        archive.writestr("word/media/logo.png", b"LOGO-GOC")
    path.write_bytes(path.read_bytes().replace(b"LOGO-GOC", b"LOGO-HONG"[:8]))
    assert fix(path, "Điều 1", "2 ngày", "1 ngày") is None
