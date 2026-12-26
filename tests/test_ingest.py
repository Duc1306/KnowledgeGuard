from datetime import date
from pathlib import Path

import pytest
from pypdf import PdfWriter

from knowledgeguard.ingest import IngestError, parse_dir, parse_file
from knowledgeguard.models import DocStatus

DATA = Path(__file__).parents[1] / "data"

META = """id: PDF-1
version: v1
title: "Ghi chú: bản PDF"
owner: Phòng Nhân sự
status: published
effective_from: 2026-01-01
effective_to:
supersedes:
"""


def markdown(meta: str = META, body: str = "## Mục 1. Phạm vi\n\nNội dung.\n") -> str:
    return f"---\n{meta}---\n\n# Tiêu đề\n\n{body}"


def write_pdf(path: Path, pages: list[str]) -> None:
    """PDF tối thiểu, mỗi trang một dòng chữ ASCII."""
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i, text in enumerate(pages):
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET"
        objects.append(
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]"
            f" /Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>"
        )
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    out = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{offset:010d} 00000 n \n" for offset in offsets).encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    path.write_bytes(out)


def test_reads_real_markdown_document() -> None:
    doc = parse_file(DATA / "updates" / "dev" / "HR-02.md")

    assert doc.version.doc_id == "HR-02"
    assert doc.version.title == "Chính sách làm việc từ xa HR-02"
    assert doc.version.status is DocStatus.PUBLISHED
    assert doc.version.effective_from == date(2027, 1, 1)
    assert doc.version.effective_to is None
    assert doc.version.supersedes == "HR-01"
    assert [c.locator for c in doc.chunks] == ["Mục 1", "Mục 2.1", "Mục 3"]
    assert doc.chunks[1].heading == "Mục 2.1. Hạn mức"
    assert doc.chunks[1].quote == (
        "Nhân viên chính thức khối văn phòng Hà Nội được làm việc từ xa tối đa 1 ngày/tuần."
    )


def test_every_quote_in_dev_corpus_is_verbatim() -> None:
    docs = parse_dir(DATA / "docs" / "dev") + parse_dir(DATA / "updates" / "dev")

    assert len(docs) == len(list(DATA.glob("docs/dev/*.md"))) + len(list(DATA.glob("updates/dev/*.md")))
    assert all(chunk.quote in doc.raw_text for doc in docs for chunk in doc.chunks)


@pytest.mark.parametrize(
    ("name", "locator"),
    [("FAQ-HN.md", "Câu 8"), ("OB-REMOTE.md", "Trang 2"), ("LV-02-A.md", "Mục A.2")],
)
def test_locator_is_heading_up_to_first_period(name: str, locator: str) -> None:
    assert locator in [c.locator for c in parse_file(DATA / "docs" / "dev" / name).chunks]


def test_visible_to_is_split_on_commas(tmp_path: Path) -> None:
    path = tmp_path / "a.md"
    path.write_text(markdown(META + "visible_to: hr, doc_owner\n"), encoding="utf-8")

    assert parse_file(path).version.visible_to == frozenset({"hr", "doc_owner"})


@pytest.mark.parametrize(
    ("content", "problem"),
    [
        (markdown(META.replace("owner: Phòng Nhân sự\n", "")), "owner"),
        (markdown(META.replace("effective_to:\n", "")), "effective_to"),
        (markdown(META.replace("2026-01-01", "01/01/2026")), "effective_from"),
        (markdown(META.replace("published", "draft")), "draft"),
        (markdown(META + "visible-to: hr\n"), "visible-to"),
        (markdown(META + "visible_to: hr, manager\n"), "'manager'.*hr, doc_owner, ai_team, staff"),
        (markdown(META + "visible_to: HR\n"), "'HR'.*hr, doc_owner, ai_team, staff"),
        (markdown(body="## Mục 1. A\n\nx\n\n## Mục 1. B\n\ny\n"), "trùng"),
        (markdown(body="## Mục 1. A\n\n## Mục 2. B\n\ny\n"), "không có nội dung"),
        (markdown(body="Đoạn mở đầu.\n\n## Mục 1. A\n\nx\n"), "ngoài mọi mục"),
        (markdown(body=""), "không có mục"),
        ("## Mục 1. A\n\nx\n", "frontmatter"),
    ],
)
def test_bad_markdown_names_file_and_problem(tmp_path: Path, content: str, problem: str) -> None:
    path = tmp_path / "bad.md"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(IngestError, match=problem) as caught:
        parse_file(path)

    assert "bad.md" in str(caught.value)


def test_unknown_extension_in_directory_raises(tmp_path: Path) -> None:
    (tmp_path / "note.docx").write_bytes(b"x")

    with pytest.raises(IngestError, match="note.docx"):
        parse_dir(tmp_path)


def test_pdf_gives_one_chunk_per_page(tmp_path: Path) -> None:
    write_pdf(tmp_path / "p.pdf", ["First page", "Second page"])
    (tmp_path / "p.meta").write_text(META, encoding="utf-8")

    [doc] = parse_dir(tmp_path)

    assert doc.version.title == "Ghi chú: bản PDF"
    assert [(c.locator, c.quote) for c in doc.chunks] == [
        ("Trang 1", "First page"),
        ("Trang 2", "Second page"),
    ]


def test_pdf_without_any_text_raises(tmp_path: Path) -> None:
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.write(tmp_path / "scan.pdf")
    (tmp_path / "scan.meta").write_text(META, encoding="utf-8")

    with pytest.raises(IngestError, match="không trang nào trong 1 trang có chữ"):
        parse_file(tmp_path / "scan.pdf")


@pytest.mark.parametrize(("meta", "problem"), [(None, "p.meta"), (META, "không đọc được PDF")])
def test_bad_pdf_raises(tmp_path: Path, meta: str | None, problem: str) -> None:
    (tmp_path / "p.pdf").write_bytes(b"not a pdf")
    if meta:
        (tmp_path / "p.meta").write_text(meta, encoding="utf-8")

    with pytest.raises(IngestError, match=problem):
        parse_file(tmp_path / "p.pdf")


def test_tai_lieu_that_co_truong_ghi_nguon_van_doc_duoc() -> None:
    root = Path(__file__).resolve().parents[1] / "data" / "real"
    paths = [path for folder in ("gitlab", "vbpl") for path in sorted((root / folder).glob("*.md"))]
    assert len(paths) == 17
    assert all(parse_file(path).chunks for path in paths)
