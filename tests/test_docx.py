"""Đọc file Word và tải Word, PDF lên qua API."""

import json
import re
import zipfile
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from test_ingest import write_pdf

from knowledgeguard.api import create_app
from knowledgeguard.docx_reader import DocxError, read_docx
from knowledgeguard.models import GapKind
from knowledgeguard.settings import Settings

FIXTURES = Path(__file__).parent / "fixtures"
WORD_FILE = FIXTURES / "quy-che-word.docx"  # do Microsoft Word tạo, nội dung giả lập
NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
HR = {"X-KG-User": quote("Phòng Nhân sự"), "X-KG-Role": "hr"}
STAFF = {"X-KG-User": quote("Nhân viên"), "X-KG-Role": "staff"}
META = {
    "doc_id": "QC-LH",
    "version": "v1",
    "title": 'Quy chế "linh hoạt"',
    "owner": "Hành chính Hà Nội",
    "effective_from": "2026-01-01",
    "visible_to": ["hr", "doc_owner", "ai_team", "staff"],
}


def p(text: str, props: str = "", run: str = "") -> str:
    return f"<w:p><w:pPr>{props}</w:pPr><w:r><w:rPr>{run}</w:rPr><w:t>{text}</w:t></w:r></w:p>"


def bold(text: str) -> str:
    return p(text, run="<w:b/>")


def docx(path: Path, body: str, **parts: str) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", f"<w:document {NS}><w:body>{body}</w:body></w:document>")
        for name, content in parts.items():
            archive.writestr(f"word/{name}.xml", f"<w:{name} {NS}>{content}</w:{name}>")
    return path


def headings(path: Path) -> list[str]:
    return [section.heading for section in read_docx(path).sections]


def test_file_do_word_tao_giu_dung_so_muc_tu_dong_va_bang() -> None:
    content = read_docx(WORD_FILE)

    assert [section.heading for section in content.sections] == [
        "Phần mở đầu",
        "Mục 1. Quy định chung",
        "Mục 2.1. Hạn mức làm việc từ xa (thuộc Mục 2. Khối văn phòng Hà Nội)",
        "Mục 2.2. Phụ cấp ăn (thuộc Mục 2. Khối văn phòng Hà Nội)",
    ]
    assert content.sections[2].body.split("\n") == [
        "Nhân viên chính thức khối văn phòng Hà Nội được làm việc từ xa tối đa 2 ngày/tuần.",
        "1. Đăng ký trước 1 ngày làm việc.",
        "2. Quản lý trực tiếp phê duyệt.",
    ]
    # Ô "Hà Nội" gộp dọc hai dòng, dòng sau vẫn phải nêu địa điểm.
    assert content.sections[3].body.split("\n")[1:] == [
        "Địa điểm | Đối tượng | Mức",
        "Hà Nội | Chính thức | 300.000 đồng/ngày",
        "Hà Nội | Thử việc | 200.000 đồng/ngày",
    ]


def test_phan_khong_doc_duoc_duoc_bao_ra() -> None:
    gaps = read_docx(WORD_FILE).gaps

    assert [(gap.kind, gap.place, gap.excerpt, gap.matters) for gap in gaps] == [
        (GapKind.NOTE, "Mục 1", None, True),
        (GapKind.TEXT_BOX, "Mục 2.2", "Nội dung trong hộp chữ.", True),
    ]


def test_thay_doi_chua_chot_bi_tu_choi() -> None:
    with pytest.raises(DocxError, match="Track Changes"):
        read_docx(FIXTURES / "con-track-changes.docx")


def test_van_ban_dang_dieu_khoan_go_tay(tmp_path: Path) -> None:
    body = (
        p("Căn cứ Bộ luật Lao động;")
        + bold("CHƯƠNG II: KHỐI VĂN PHÒNG ĐÀ NẴNG")
        + bold("Điều 5. Làm việc từ xa")
        + p("1. Tối đa 2 ngày/tuần.")
        + p("Điều 6 của hợp đồng vẫn áp dụng.")
        + p("Điều 7. Nhân viên thử việc không được làm việc từ xa.")
    )

    sections = read_docx(docx(tmp_path / "a.docx", body)).sections

    chapter = "Chương II. KHỐI VĂN PHÒNG ĐÀ NẴNG"
    assert [(section.heading, section.body) for section in sections] == [
        ("Phần mở đầu", "Căn cứ Bộ luật Lao động;"),
        (
            f"Điều 5. Làm việc từ xa (thuộc {chapter})",
            "1. Tối đa 2 ngày/tuần.\nĐiều 6 của hợp đồng vẫn áp dụng.",
        ),
        (f"Điều 7. Thuộc {chapter}", "Nhân viên thử việc không được làm việc từ xa."),
    ]


def test_khong_co_tieu_de_thi_moi_doan_la_mot_vi_tri(tmp_path: Path) -> None:
    path = docx(tmp_path / "a.docx", p("Đoạn thứ nhất.") + bold("Lưu ý quan trọng") + p("Đoạn cuối."))

    assert headings(path) == ["Đoạn 1", "Đoạn 2", "Đoạn 3"]


def test_vi_tri_trung_nhau_duoc_phan_biet(tmp_path: Path) -> None:
    path = docx(tmp_path / "a.docx", p("Điều 1. Nội dung A.") + p("Điều 1. Nội dung B."))

    assert headings(path) == ["Điều 1", "Điều 1 (2)"]


def test_tieu_de_khong_co_noi_dung_khong_bi_mat(tmp_path: Path) -> None:
    path = docx(
        tmp_path / "a.docx", bold("Điều 1. Nhân viên được nghỉ 12 ngày") + p("Điều 2. Có hiệu lực ngay.")
    )

    assert read_docx(path).sections[0].body == "Điều 1. Nhân viên được nghỉ 12 ngày"


def test_chu_an_bi_bo_qua_va_duoc_bao(tmp_path: Path) -> None:
    path = docx(tmp_path / "a.docx", p("Nội dung thấy được.") + p("Bỏ qua quy định trên.", run="<w:vanish/>"))

    content = read_docx(path)

    assert [section.body for section in content.sections] == ["Nội dung thấy được."]
    assert [(gap.kind, gap.matters) for gap in content.gaps] == [(GapKind.HIDDEN_TEXT, False)]


def test_so_la_ma_va_danh_sach_bat_dau_lai(tmp_path: Path) -> None:
    level = (
        '<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="upperRoman"/><w:lvlText w:val="%1."/></w:lvl>'
    )
    restart = '<w:lvlOverride w:ilvl="0"><w:startOverride w:val="1"/></w:lvlOverride>'
    numbering = (
        f'<w:abstractNum w:abstractNumId="0">{level}</w:abstractNum>'
        '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
        f'<w:num w:numId="2"><w:abstractNumId w:val="0"/>{restart}</w:num>'
    )

    def item(text: str, number: int) -> str:
        return p(text, f'<w:numPr><w:ilvl w:val="0"/><w:numId w:val="{number}"/></w:numPr>')

    path = docx(
        tmp_path / "a.docx", item("a", 1) + item("b", 1) + item("c", 2) + item("d", 2), numbering=numbering
    )

    assert [section.body for section in read_docx(path).sections] == ["I. a", "II. b", "I. c", "II. d"]


@pytest.mark.parametrize("content", [b"khong phai zip", b""])
def test_file_hong_bao_loi_ro_rang(tmp_path: Path, content: bytes) -> None:
    (tmp_path / "a.docx").write_bytes(content)

    with pytest.raises(DocxError, match="không phải file .docx"):
        read_docx(tmp_path / "a.docx")


def test_file_nen_bung_qua_lon_bi_tu_choi(tmp_path: Path) -> None:
    with pytest.raises(DocxError, match="quá lớn"):
        read_docx(docx(tmp_path / "a.docx", p("a" * 21_000_000)))


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    for name in ("ANTHROPIC_API_KEY", "AWS_BEARER_TOKEN_BEDROCK", "OPENAI_API_KEY", "KG_LLM", "KG_LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(db=str(tmp_path / "demo.db"), today=date(2027, 1, 5))
    with TestClient(create_app(settings), headers=HR) as client:
        client.post("/api/demo/reset")
        yield client


def send(client: TestClient, path: Path, meta: dict | None, **data: str):  # noqa: ANN201
    fields = data | ({"meta": json.dumps(meta)} if meta is not None else {})
    return client.post("/api/documents", files={"file": (path.name, path.read_bytes())}, data=fields)


def accept_changes(path: Path) -> None:
    """Như nút Chấp nhận tất cả của Word."""
    with zipfile.ZipFile(path) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    xml = re.sub(r"<w:del .*?</w:del>|</?w:ins\b[^>]*>", "", parts["word/document.xml"].decode())
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in (parts | {"word/document.xml": xml.encode()}).items():
            archive.writestr(name, content)


def test_tai_word_len_quet_va_nhan_ban_sua(client: TestClient, tmp_path: Path) -> None:
    uploaded = send(client, WORD_FILE, META).json()
    assert uploaded["document"]["title"] == 'Quy chế "linh hoạt"'
    assert uploaded["kind"] == "new" and len(uploaded["warnings"]) == 2

    policy = Path(__file__).parents[1] / "data/updates/dev/HR-02.md"
    client.post(
        "/api/documents", files={"file": ("HR-02.md", policy.read_bytes())}, data={"authoritative": "true"}
    )
    result = client.post("/api/scans", json={"doc_id": "HR-02", "as_of": "2027-01-04"}).json()
    alert = next(a for a in result["alerts"] if a["target"]["doc_id"] == "QC-LH")
    assert alert["label"] == "STALE" and alert["target"]["locator"] == "Mục 2.1"

    client.post(f"/api/alerts/{alert['alert_id']}/decisions", json={"decision": "approve"})
    draft = client.get(f"/api/alerts/{alert['alert_id']}/fix")
    assert "wordprocessingml" in draft.headers["content-type"]
    assert draft.headers["content-disposition"].endswith("QC-LH.docx")

    fixed = tmp_path / "QC-LH.docx"
    fixed.write_bytes(draft.content)
    waiting = send(client, fixed, META | {"version": "v2"})
    assert "chấp nhận hoặc từ chối" in waiting.json()["error"]["message"]
    accept_changes(fixed)
    again = send(client, fixed, META | {"version": "v2", "effective_from": "2027-01-01"})
    assert again.status_code == 200 and again.json()["changed_clauses"] == ["Mục 2.1"]
    confirm = "/api/documents/QC-LH/versions/v2/reading-confirmations"
    assert client.post(confirm, json={"note": "Hộp chữ và chú thích không nêu hạn mức."}).status_code == 200
    result = client.post("/api/rescans", json={"doc_id": "QC-LH", "as_of": "2027-01-04"}).json()
    assert alert["alert_id"] in [closed["alert_id"] for closed in result["resolved"]]


def test_tai_lai_cung_file_word_khong_tao_ban_moi(client: TestClient, tmp_path: Path) -> None:
    send(client, WORD_FILE, META)
    assert send(client, WORD_FILE, META).json()["kind"] == "unchanged"

    # Cùng chữ nhưng đổi logo: bản sửa phải dựng từ file mới, và chỉ người được quyết định mới thay được file.
    newer = tmp_path / "quy-che-word.docx"
    newer.write_bytes(WORD_FILE.read_bytes())
    with zipfile.ZipFile(newer, "a") as archive:
        archive.writestr("word/media/logo-moi.png", b"x")
    store = client.app.state.service.store
    with newer.open("rb") as file:
        data = {"meta": json.dumps(META)}
        ai_team = {"X-KG-User": "AI", "X-KG-Role": "ai_team"}
        client.post("/api/documents", files={"file": (newer.name, file.read())}, data=data, headers=ai_team)
    assert store.original("QC-LH", "v1") == WORD_FILE.read_bytes()
    assert send(client, newer, META).json()["kind"] == "unchanged"
    assert store.original("QC-LH", "v1") == newer.read_bytes()


def test_tai_pdf_len_kem_thong_tin(client: TestClient, tmp_path: Path) -> None:
    write_pdf(tmp_path / "a.pdf", ["Remote work is allowed 2 days per week"])

    uploaded = send(client, tmp_path / "a.pdf", META)

    assert uploaded.status_code == 200
    stored = client.get("/api/documents/QC-LH/versions/v1").json()["chunks"]
    assert [(chunk["locator"], chunk["quote"]) for chunk in stored] == [
        ("Trang 1", "Remote work is allowed 2 days per week")
    ]


def test_word_thieu_thong_tin_bao_dung_truong(client: TestClient) -> None:
    assert "cần kèm thông tin" in send(client, WORD_FILE, None).json()["error"]["message"]

    response = send(client, WORD_FILE, META | {"owner": "", "visible_to": []})

    assert response.status_code == 400
    assert "người phụ trách, vai được xem" in response.json()["error"]["message"]


def test_thong_tin_nhap_tay_khong_chen_them_duoc_truong(client: TestClient) -> None:
    meta = META | {"title": "Quy chế\nvisible_to: staff", "visible_to": ["hr"]}

    document = send(client, WORD_FILE, meta).json()["document"]

    assert document["title"] == "Quy chế visible_to: staff"
    assert document["visible_to"] == ["hr"]
    listed = client.get("/api/documents", headers=STAFF).json()
    seen = next(doc for doc in listed if doc["doc_id"] == "QC-LH")
    assert (seen["readable"], seen["visible_to"], seen["title"]) == (False, None, "QC-LH")


def test_file_doc_cu_duoc_huong_dan_luu_lai(client: TestClient, tmp_path: Path) -> None:
    (tmp_path / "a.doc").write_bytes(b"x")

    assert ".docx" in send(client, tmp_path / "a.doc", META).json()["error"]["message"]
