"""Bộ đọc: phông cũ, bảng PDF, chữ gạch ngang, chữ ẩn, OCR và việc tải lại file sau khi đổi bộ đọc."""

import importlib
import json
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PageObject, PdfReader, PdfWriter
from pypdf.annotations import Rectangle
from pypdf.generic import NameObject
from test_coverage import (  # noqa: F401
    Opened,
    add_policy,
    client,
    mixed_pdf,
    no_api_key,
    opened,
    post_file,
    reading,
    scan,
    send,
    word,
)
from test_docx import bold, docx, p
from test_ingest import META, write_pdf

from knowledgeguard import ocr, pdf_layout
from knowledgeguard.api import create_app
from knowledgeguard.docx_fix import tracked_fix
from knowledgeguard.docx_reader import read_docx
from knowledgeguard.ingest import parse_file
from knowledgeguard.models import GapKind
from knowledgeguard.pdf_reader import read_pdf
from knowledgeguard.settings import Settings, SettingsError

ROOT = Path(__file__).parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
sys.path.append(str(ROOT / "scripts"))
eval_reading = importlib.import_module("eval_reading")
samples = importlib.import_module("reading_samples")

ABC = '<w:rFonts w:ascii=".VnTime" w:hAnsi=".VnTime"/>'
STRIKE = "<w:strike/>"


@pytest.mark.parametrize("sample", samples.SAMPLES, ids=lambda sample: sample.name)
def test_file_tu_sinh_khong_bi_doc_sai_ma_khong_bao(tmp_path: Path, sample) -> None:  # noqa: ANN001
    outcome, text = eval_reading.measure(sample, tmp_path)

    assert outcome in (eval_reading.Outcome.RIGHT, eval_reading.Outcome.REPORTED), text


# Phông cũ


def test_file_phong_cu_do_word_luu_doc_ra_unicode() -> None:
    content = read_docx(FIXTURES / "phong-cu-word.docx")  # Word chuyển từ .doc sang .docx, nội dung giả lập

    assert [section.body for section in content.sections] == [
        samples.LEAVE,
        samples.PARKING,
        "QUY ĐỊNH NGHỈ PHÉP",
        samples.LEAVE,
    ]
    assert content.gaps == ()


def test_chu_unicode_hiem_gap_khong_bi_nghi_la_phong_cu(tmp_path: Path) -> None:
    text = "Café Zürich® 25°C, 3×4 m², 5 µm, «quy định» año, naïve, © 2026, §5, 1½ ngày, Đắk Lắk, ĐHQGHN."

    samples.markdown(text)(tmp_path / "a.md")

    assert parse_file(tmp_path / "a.md").reading.gaps == ()


def test_doan_ngan_theo_cach_doc_chung_cua_file(tmp_path: Path) -> None:
    # "cã" có nghĩa ở cả hai cách đọc, chỉ các đoạn khác mới cho biết đây là chữ "có".
    legacy = docx(tmp_path / "a.docx", p(samples.TCVN3_LEAVE, run=ABC) + p("Cã", run=ABC))
    modern = docx(tmp_path / "b.docx", p(samples.LEAVE, run=ABC) + p("Cã", run=ABC))

    assert read_docx(legacy).sections[1].body == "Có"
    assert read_docx(modern).sections[1].body == "Cã"


def test_phong_cu_lan_hai_cach_doc_thi_bao_chua_chac(tmp_path: Path) -> None:
    path = docx(tmp_path / "a.docx", p(f"{samples.TCVN3_LEAVE} {samples.PARKING}", run=ABC))

    assert [(gap.kind, gap.matters) for gap in read_docx(path).gaps] == [(GapKind.FONT, True)]


def test_ban_sua_word_khong_ghi_unicode_vao_doan_dung_phong_cu(tmp_path: Path) -> None:
    path = docx(
        tmp_path / "a.docx",
        bold("Điều 1. Phép") + p(samples.TCVN3_LEAVE, run=ABC) + bold("Điều 2. Từ xa") + p("Được 2 ngày."),
    )
    legacy, modern = read_docx(path).sections
    content = path.read_bytes()

    assert legacy.body == samples.LEAVE
    assert tracked_fix(content, legacy.heading, legacy.body, legacy.body.replace("12", "14")) is None
    assert tracked_fix(content, modern.heading, modern.body, "Được 1 ngày.") is not None


def test_doan_phong_cu_khong_dau_cung_khong_ghi_ban_sua_word(tmp_path: Path) -> None:
    path = docx(tmp_path / "a.docx", p("Hanoi: 2 ngay.", run=ABC))
    [section] = read_docx(path).sections

    assert tracked_fix(path.read_bytes(), section.heading, section.body, "Hanoi: hai ngày.") is None


def test_canh_bao_tren_file_phong_cu_tra_ban_nhap_markdown(client: TestClient, tmp_path: Path) -> None:  # noqa: F811
    old = "Nh©n viªn chÝnh thøc khèi v¨n phßng Hµ Néi ®\xad\xeec lµm viÖc tõ xa tèi ®a 2 ngµy/tuÇn."
    client.post("/api/demo/reset")
    send(client, docx(tmp_path / "a.docx", bold("Điều 1. Làm việc từ xa") + p(old, run=ABC)))
    policy = (ROOT / "data/updates/dev/HR-02.md").read_bytes()
    client.post("/api/documents", files={"file": ("HR-02.md", policy)}, data={"authoritative": "true"})
    alerts = client.post("/api/scans", json={"doc_id": "HR-02", "as_of": "2027-01-04"}).json()["alerts"]
    alert = next(item for item in alerts if item["target"]["doc_id"] == "QC")
    assert alert["target"]["quote"].startswith("Nhân viên chính thức khối văn phòng Hà Nội được làm việc")
    client.post(f"/api/alerts/{alert['alert_id']}/decisions", json={"decision": "approve"})

    draft = client.get(f"/api/alerts/{alert['alert_id']}/fix")

    assert draft.status_code == 200 and "markdown" in draft.headers["content-type"]
    assert "tối đa 1 ngày/tuần" in draft.text


# Chữ gạch ngang và chữ ẩn trong Word


def test_doan_bi_gach_van_duoc_danh_so(tmp_path: Path) -> None:
    number = '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>'
    numbering = (
        '<w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/>'
        '<w:lvlText w:val="%1."/></w:lvl></w:abstractNum>'
        '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
    )
    body = p("Một", number) + p("Hai đã bỏ", number, STRIKE) + p("Ba", number)

    content = read_docx(docx(tmp_path / "a.docx", body, numbering=numbering))

    assert [section.body for section in content.sections] == ["1. Một", "3. Ba"]
    [gap] = content.gaps
    assert (gap.kind, gap.matters, gap.excerpt) == (GapKind.STRUCK, True, "Hai đã bỏ")


@pytest.mark.parametrize(
    ("run", "style", "is_read"),
    [
        ('<w:rStyle w:val="An"/>', "", False),
        ('<w:rStyle w:val="An"/><w:vanish w:val="0"/>', "", True),
        # Kiểu chữ và kiểu đoạn cùng đặt ẩn thì Word lại hiện chữ.
        ('<w:rStyle w:val="An"/>', '<w:pStyle w:val="DoanAn"/>', True),
        ("", '<w:pStyle w:val="Con"/>', False),
    ],
)
def test_chu_an_theo_kieu(tmp_path: Path, run: str, style: str, is_read: bool) -> None:
    styles = (
        '<w:style w:type="character" w:styleId="An"><w:rPr><w:vanish/></w:rPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="DoanAn"><w:rPr><w:vanish/></w:rPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Con"><w:basedOn w:val="DoanAn"/></w:style>'
    )
    content = read_docx(docx(tmp_path / "a.docx", p("Thấy được.") + p("Câu ẩn.", style, run), styles=styles))

    assert ("Câu ẩn." in [section.body for section in content.sections]) is is_read
    assert [gap.kind for gap in content.gaps] == ([] if is_read else [GapKind.HIDDEN_TEXT])


# PDF


def test_pdf_do_word_xuat_giu_dung_hang_cot_va_bo_chu_gach() -> None:
    content = read_pdf(FIXTURES / "bang-word.pdf")  # do Microsoft Word xuất, nội dung giả lập

    assert content.sections[0].body.split("\n") == [
        "Điều 1. Nhân viên được làm từ xa tối đa 2 ngày/tuần.",
        "Câu gạch chân này vẫn còn hiệu lực.",
        "Khu vực | Đối tượng | Phụ cấp ăn | Từ xa",
        "Khu vực: Hà Nội | Đối tượng: Chính thức | Phụ cấp ăn: 300.000 đồng/ngày | Từ xa: 2 ngày/tuần",
        "Khu vực: Hà Nội | Đối tượng: Thử việc | Phụ cấp ăn: 200.000 đồng/ngày | Từ xa: 1 ngày/tuần",
        "Khu vực: Đà Nẵng | Đối tượng: Chính thức, làm tại văn phòng khu công nghệ cao"
        " | Phụ cấp ăn: 250.000 đồng/ngày | Từ xa: 3 ngày/tuần",
        "Bảng trên áp dụng từ ngày 01/01/2026.",
    ]
    assert [(gap.kind, gap.excerpt) for gap in content.gaps] == [
        (GapKind.STRUCK, "3 ngày/tuần"),
        (GapKind.STRUCK, "Nhân viên thử việc được hoàn ứng 5.000.000 đồng."),
    ]


def test_tieu_de_khong_in_dam_thi_khong_doan_ten_cot(tmp_path: Path) -> None:
    samples.pdf(samples._grid(samples.Page(), header=False))(tmp_path / "a.pdf")

    lines = read_pdf(tmp_path / "a.pdf").sections[0].body.split("\n")

    assert lines[0] == "Hà Nội | Chính thức | 300.000 đồng | 2 ngày"


def test_bang_khac_o_trang_sau_khong_muon_ten_cot(tmp_path: Path) -> None:
    """Bảng ở trang sau nằm giữa trang, nên không phải phần kéo dài của bảng trước."""
    second = samples._grid(samples.Page().text(60, 740, samples.LEAVE), top=400, header=False)
    samples.pdf(samples._grid(samples.Page(), top=140), second)(tmp_path / "a.pdf")

    lines = read_pdf(tmp_path / "a.pdf").sections[1].body.split("\n")

    assert lines[1] == "Hà Nội | Chính thức | 300.000 đồng | 2 ngày"


def table_gaps(path: Path) -> list[bool]:
    return [gap.matters for gap in read_pdf(path).gaps if gap.kind is GapKind.TABLE]


def test_bang_khong_ke_khung_va_bang_long_nhau_duoc_bao(tmp_path: Path) -> None:
    samples.pdf(samples._loose())(tmp_path / "a.pdf")
    nested = samples._grid(samples.Page()).frame((270, 300, 350), (696, 690, 684))
    samples.pdf(nested)(tmp_path / "b.pdf")

    assert table_gaps(tmp_path / "a.pdf") == table_gaps(tmp_path / "b.pdf") == [True]


def test_bang_thieu_chu_thi_giu_chu_cua_pypdf_va_bao(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class MissesOne(pdf_layout.Canvas):
        def __init__(self, page: PageObject) -> None:
            super().__init__(page)
            self.glyphs.pop()

    samples.pdf(samples._grid(samples.Page()))(tmp_path / "a.pdf")
    monkeypatch.setattr(pdf_layout, "Canvas", MissesOne)

    assert "Đà Nẵng Chính thức 250.000 đồng 3 ngày" in read_pdf(tmp_path / "a.pdf").sections[0].body
    assert table_gaps(tmp_path / "a.pdf") == [True]


def test_trang_co_cau_truc_la_thi_bao_chua_kiem_tra_duoc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_pdf(tmp_path / "a.pdf", ["Remote work"])
    monkeypatch.setattr(pdf_layout, "Canvas", lambda page: 1 / 0)

    content = read_pdf(tmp_path / "a.pdf")

    assert content.sections[0].body == "Remote work"
    assert [(gap.kind, gap.matters) for gap in content.gaps] == [(GapKind.OTHER, True)]


def test_gach_bang_cong_cu_ghi_chu_cua_pdf_duoc_bao(tmp_path: Path) -> None:
    write_pdf(tmp_path / "a.pdf", ["Remote work"])
    writer = PdfWriter(clone_from=PdfReader(tmp_path / "a.pdf"))
    mark = Rectangle(rect=(70, 715, 140, 730))
    mark[NameObject("/Subtype")] = NameObject("/StrikeOut")
    writer.add_annotation(0, mark)
    writer.write(tmp_path / "a.pdf")

    assert [(gap.kind, gap.matters) for gap in read_pdf(tmp_path / "a.pdf").gaps] == [(GapKind.STRUCK, True)]


# OCR


class FakeOcr:
    def __init__(self, text: str) -> None:
        self.text = text

    def read(self, png: bytes) -> str:
        assert png.startswith(b"\x89PNG")
        return self.text


def parse_with(path: Path, engine: FakeOcr | None):  # noqa: ANN201
    path.with_suffix(".meta").write_text(META, encoding="utf-8")
    return parse_file(path, engine)


def test_trang_ocr_mang_dau_va_khong_thanh_doc_du(tmp_path: Path) -> None:
    path = mixed_pdf(tmp_path / "a.pdf", "Remote work", None)

    without = parse_with(path, None)
    parsed = parse_with(path, FakeOcr("Tối đa 2 ngày/tuần."))
    unread = parse_with(path, FakeOcr(""))

    assert [chunk.heading for chunk in without.chunks] == ["Trang 1"]
    assert [(c.locator, c.heading, c.quote) for c in parsed.chunks][1] == (
        "Trang 2",
        "Trang 2. Đọc bằng OCR",
        "Tối đa 2 ngày/tuần.",
    )
    assert [(g.kind, g.place, g.matters) for g in parsed.reading.gaps] == [(GapKind.OCR, "Trang 2", True)]
    assert parsed.reading.parser != without.reading.parser
    assert [(g.kind, g.matters) for g in unread.reading.gaps] == [(GapKind.PAGE, True)]


def test_ocr_chi_dong_canh_bao_khi_nguoi_phu_trach_xac_nhan(client: TestClient, tmp_path: Path) -> None:  # noqa: F811
    send(client, word(tmp_path, 2))
    add_policy(client)
    [alert] = scan(client)["alerts"]
    text = alert["target"]["quote"].replace("2 ngày", "1 ngày")
    client.app.state.service.ocr = FakeOcr(f"Điều 1. Làm việc từ xa\n{text}")
    fixed = mixed_pdf(tmp_path / "v2.pdf", None)
    send(client, fixed, "v2", effective_from="2027-01-01")

    held = scan(client, "QC", "rescans")
    assert held["resolved"] == [] and "OCR" in held["unread"][0]["reason"]

    confirm = client.post(
        "/api/documents/QC/versions/v2/reading-confirmations", json={"note": "Đã so bản in."}
    )
    assert confirm.status_code == 200
    assert [item["alert_id"] for item in scan(client, "QC", "rescans")["resolved"]] == [alert["alert_id"]]


def test_ocr_mac_dinh_tat_va_bat_thi_phai_co_tesseract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert Settings.from_env({}).ocr is False
    chosen = Settings.from_env({"KG_OCR": "on", "KG_DB": str(tmp_path / "kg.db")})

    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(SettingsError, match="chưa có lệnh tesseract"):
        create_app(chosen)

    monkeypatch.setattr(shutil, "which", lambda name: "tesseract")
    monkeypatch.setattr(ocr.subprocess, "run", lambda *_, **__: subprocess.CompletedProcess([], 0, b"eng\n"))
    with pytest.raises(SettingsError, match="gói tiếng Việt"):
        create_app(chosen)


# Tải lại file sau khi bộ đọc đổi


def pretend_read_by_old_parser(tmp_path: Path, wrong: str | None = None) -> None:
    """Sửa kho như thể tài liệu QC đã được bộ đọc cũ đọc, có thể đọc sai con số."""
    with sqlite3.connect(tmp_path / "kg.db") as db:
        db.execute("UPDATE readings SET parser = 'docx-1', gaps = '[]'")
        if wrong:
            db.execute("UPDATE documents SET raw_text = replace(raw_text, '2 ngày', ?)", (wrong,))
            db.execute("UPDATE chunks SET quote = replace(quote, '2 ngày', ?)", (wrong,))
    db.close()


def test_tai_lai_file_ma_bo_doc_moi_doc_khac(client: TestClient, tmp_path: Path) -> None:  # noqa: F811
    path = word(tmp_path, 2)
    send(client, path)
    pretend_read_by_old_parser(tmp_path, wrong="9 ngày")
    assert reading(client)["outdated"] is True and reading(client)["needs_review"] is False

    replies = [post_file(client, path) for _ in range(2)]

    assert {reply.status_code for reply in replies} == {409}
    error = replies[0].json()["error"]
    assert error["code"] == "version_conflict"
    assert "bộ đọc cũ" in error["message"] and '"v2"' in error["message"]
    quotes = [c["quote"] for c in client.get("/api/documents/QC/versions/v1").json()["chunks"]]
    assert "9 ngày" in quotes[0]  # chữ cũ còn nguyên, vì cảnh báo cũ trích từ đó
    marked = reading(client)
    assert marked["needs_review"] is True and [gap["matters"] for gap in marked["gaps"]] == [True]

    assert send(client, path, "v2")["changed_clauses"] == ["Điều 1"]
    assert reading(client, "v2")["outdated"] is False


def test_tai_lai_file_doc_ra_y_het_thi_cap_nhat_bo_doc(client: TestClient, tmp_path: Path) -> None:  # noqa: F811
    path = word(tmp_path, 2)
    send(client, path)
    pretend_read_by_old_parser(tmp_path)

    assert send(client, path)["kind"] == "unchanged"
    assert (reading(client)["outdated"], reading(client)["status"]) == (False, "full")


def test_file_khac_noi_dung_van_bao_trung_phien_ban(client: TestClient, tmp_path: Path) -> None:  # noqa: F811
    send(client, word(tmp_path, 2))

    message = post_file(client, word(tmp_path, 3)).json()["error"]["message"]

    assert "Tăng số phiên bản" in message and "bộ đọc" not in message
    assert reading(client)["gaps"] == []


def test_api_nhan_dung_loai_phan_thieu_moi() -> None:
    contract = (ROOT / "web/lib/contract.ts").read_text(encoding="utf-8")

    assert all(json.dumps(kind.value) in contract for kind in GapKind)
