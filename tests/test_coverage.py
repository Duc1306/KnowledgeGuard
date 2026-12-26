"""Phần chưa đọc được của tài liệu: ghi vào kho, hiện cho người khác và chặn việc tự đóng cảnh báo."""

import json
import sqlite3
import zipfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date
from io import BytesIO
from pathlib import Path
from urllib.parse import quote

import pytest
from docx import Document
from fastapi.testclient import TestClient
from pypdf import PageObject, PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    TextStringObject,
)
from test_api import markdown, remote
from test_docx import bold, docx, p
from test_ingest import write_pdf

from knowledgeguard.api import create_app
from knowledgeguard.docx_reader import read_docx
from knowledgeguard.ingest import parse_dir, parse_file
from knowledgeguard.models import GapKind
from knowledgeguard.pdf_reader import read_pdf
from knowledgeguard.settings import Settings

DATA = Path(__file__).parents[1] / "data"
DAY = "2027-01-04"
EVERYONE = ["hr", "doc_owner", "ai_team", "staff"]
HR = {"X-KG-User": quote("Phòng Nhân sự"), "X-KG-Role": "hr"}
OWNER = {"X-KG-User": quote("Hành chính Hà Nội"), "X-KG-Role": "doc_owner"}
OTHER_OWNER = {"X-KG-User": quote("Phòng Tài chính"), "X-KG-Role": "doc_owner"}
STAFF = {"X-KG-User": quote("Nhân viên"), "X-KG-Role": "staff"}
AI_TEAM = {"X-KG-User": "AI", "X-KG-Role": "ai_team"}
CONFIRM = "/api/documents/{}/versions/{}/reading-confirmations"

PICTURE = (
    '<w:p><w:r><w:drawing><wp:inline xmlns:wp="wp"><wp:extent cx="{}" cy="{}"/>{}'
    '<a:blip xmlns:a="a"/></wp:inline></w:drawing></w:r></w:p>'
)
CM = 360_000
BIG, SMALL = PICTURE.format(12 * CM, 5 * CM, ""), PICTURE.format(3 * CM, 2 * CM, "")
SECRET = "Riêng khối Hà Nội được làm việc từ xa 4 ngày/tuần"
BOX = (
    "<w:p><w:r><w:pict><v:shape xmlns:v='v'><v:textbox><w:txbxContent>"
    + p(SECRET)
    + "</w:txbxContent></v:textbox></v:shape></w:pict></w:r></w:p>"
)


@pytest.fixture(autouse=True)
def no_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("ANTHROPIC_API_KEY", "AWS_BEARER_TOKEN_BEDROCK", "OPENAI_API_KEY", "KG_LLM", "KG_LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)


Opened = Callable[[], TestClient]


@pytest.fixture
def opened(tmp_path: Path) -> Opened:
    """Mở kho. Mỗi lần gọi là một lần khởi động máy chủ trên cùng một file dữ liệu."""

    @contextmanager
    def start() -> Iterator[TestClient]:
        with TestClient(create_app(Settings(db=str(tmp_path / "kg.db"), today=date(2027, 1, 5)))) as client:
            client.headers.update(HR)
            yield client

    return start


@pytest.fixture
def client(opened: Opened) -> Iterator[TestClient]:
    with opened() as client:
        yield client


def post_file(client: TestClient, path: Path, version: str = "v1", **meta: object):  # noqa: ANN201
    fields = {
        "doc_id": "QC",
        "version": version,
        "title": "Quy chế làm việc",
        "owner": "Hành chính Hà Nội",
        "effective_from": "2026-01-01",
        "visible_to": EVERYONE,
    } | meta
    files = {"file": (path.name, path.read_bytes())}
    return client.post("/api/documents", files=files, data={"meta": json.dumps(fields)})


def send(client: TestClient, path: Path, version: str = "v1", **meta: object) -> dict:
    response = post_file(client, path, version, **meta)
    assert response.status_code == 200, response.text
    return response.json()


def word(tmp_path: Path, days: int, *extra: str) -> Path:
    clauses = bold("Điều 1. Làm việc từ xa") + p(remote(days))
    return docx(tmp_path / f"quy-che-{days}.docx", clauses + "".join(extra))


def add_policy(client: TestClient) -> None:
    text = markdown("P-01", {"Mục 1. Hạn mức": remote(1)}, title="Chính sách làm việc từ xa")
    files = {"file": ("p.md", text.encode())}
    response = client.post("/api/documents", files=files, data={"authoritative": "true"})
    assert response.status_code == 200, response.text


def scan(client: TestClient, doc_id: str = "P-01", kind: str = "scans", **kwargs: object) -> dict:
    response = client.post(f"/api/{kind}", json={"doc_id": doc_id, "as_of": DAY}, **kwargs)
    assert response.status_code == 200, response.text
    return response.json()


def reading(client: TestClient, version: str = "v1", headers: dict = STAFF) -> dict:
    return client.get(f"/api/documents/QC/versions/{version}", headers=headers).json()["document"]["reading"]


def mixed_pdf(path: Path, *pages: str | None) -> Path:
    """Mỗi phần tử là chữ của một trang, hoặc None cho trang chỉ có một ảnh phủ kín."""
    write_pdf(path, [text or "x" for text in pages])
    writer = PdfWriter(clone_from=PdfReader(path))
    for page, text in zip(writer.pages, pages, strict=True):
        if text is None:
            draw_image(writer, page, 612, 792, keep_text=False)
    writer.write(path)
    return path


def draw_image(writer: PdfWriter, page: PageObject, width: int, height: int, keep_text: bool = True) -> None:
    image = DecodedStreamObject()
    image.set_data(b"\x00")
    for key, value in {"Width": 1, "Height": 1, "BitsPerComponent": 8}.items():
        image[NameObject(f"/{key}")] = NumberObject(value)
    for key, value in {"Type": "XObject", "Subtype": "Image", "ColorSpace": "DeviceGray"}.items():
        image[NameObject(f"/{key}")] = NameObject(f"/{value}")
    text = page.get_contents().get_data() if keep_text else b""
    stream = DecodedStreamObject()
    stream.set_data(text + f"\nq {width} 0 0 {height} 0 0 cm /Im0 Do Q".encode())
    page[NameObject("/Contents")] = writer._add_object(stream)
    images = DictionaryObject({NameObject("/Im0"): writer._add_object(image)})
    page["/Resources"][NameObject("/XObject")] = images


def test_mo_lai_kho_nguoi_khac_van_thay_phan_thieu(opened: Opened, tmp_path: Path) -> None:
    with opened() as client:
        assert send(client, word(tmp_path, 2, BOX))["warnings"] == [
            "Điều 1: chữ trong hộp chữ (Text Box) chưa được đọc."
        ]

    with opened() as client:
        seen = reading(client)
        listed = client.get("/api/documents", headers=STAFF).json()

    assert (seen["status"], seen["needs_review"], seen["parser"], seen["blocks"]) == (
        "partial",
        True,
        "docx-2",
        2,
    )
    [gap] = seen["gaps"]
    assert (gap["kind"], gap["place"], gap["excerpt"], gap["matters"]) == ("text_box", "Điều 1", SECRET, True)
    assert listed[0]["reading"] == seen


def test_pdf_lan_trang_anh_ghi_dung_trang_thieu(client: TestClient, tmp_path: Path) -> None:
    uploaded = send(client, mixed_pdf(tmp_path / "a.pdf", "Remote work", None, "Leave policy", None))

    seen = uploaded["document"]["reading"]

    assert (seen["status"], seen["pages"]) == ("partial", 4)
    assert [(gap["kind"], gap["place"]) for gap in seen["gaps"]] == [("page", "Trang 2"), ("page", "Trang 4")]
    assert uploaded["warnings"] == ["Trang 2, Trang 4: trang không có chữ đọc được, thường là ảnh scan."]
    chunks = client.get("/api/documents/QC/versions/v1").json()["chunks"]
    assert [chunk["locator"] for chunk in chunks] == ["Trang 1", "Trang 3"]


def test_pdf_toan_anh_bi_tu_choi_va_neu_cach_xu_ly(client: TestClient, tmp_path: Path) -> None:
    path = mixed_pdf(tmp_path / "a.pdf", None, None)
    meta = {"doc_id": "QC", "version": "v1", "title": "a", "owner": "b", "effective_from": "2026-01-01"}
    data = {"meta": json.dumps(meta | {"visible_to": EVERYONE})}

    response = client.post("/api/documents", files={"file": ("a.pdf", path.read_bytes())}, data=data)

    assert response.status_code == 400
    assert "gõ lại nội dung thành file Word" in response.json()["error"]["message"]
    assert client.get("/api/documents").json() == []


def test_pdf_co_chu_duoc_ghi_la_doc_du(client: TestClient, tmp_path: Path) -> None:
    write_pdf(tmp_path / "a.pdf", ["Remote work", "Leave policy"])

    seen = send(client, tmp_path / "a.pdf")["document"]["reading"]

    assert (seen["status"], seen["pages"], seen["gaps"], seen["needs_review"]) == ("full", 2, [], False)


def test_trang_pdf_trang_khong_bi_tinh_la_thieu(tmp_path: Path) -> None:
    write_pdf(tmp_path / "a.pdf", ["Remote work"])
    writer = PdfWriter(clone_from=PdfReader(tmp_path / "a.pdf"))
    writer.add_blank_page(612, 792)
    writer.write(tmp_path / "a.pdf")

    content = read_pdf(tmp_path / "a.pdf")

    assert (content.pages, content.gaps) == (2, ())


@pytest.mark.parametrize(
    ("text", "size", "matters"),
    [
        ("Scanned with CamScanner", (612, 792), True),
        ("Remote work policy text. " * 12, (612, 792), False),  # lớp chữ do OCR tạo
        ("Remote work", (400, 150), True),
        ("Remote work", (90, 50), False),
    ],
)
def test_anh_tren_trang_pdf_co_chu(tmp_path: Path, text: str, size: tuple[int, int], matters: bool) -> None:
    write_pdf(tmp_path / "a.pdf", [text])
    writer = PdfWriter(clone_from=PdfReader(tmp_path / "a.pdf"))
    draw_image(writer, writer.pages[0], *size)
    writer.write(tmp_path / "a.pdf")

    content = read_pdf(tmp_path / "a.pdf")

    assert [section.body for section in content.sections] == [text.strip()]
    assert [(gap.kind, gap.place, gap.matters) for gap in content.gaps] == [
        (GapKind.IMAGE, "Trang 1", matters)
    ]


DECORATIVE = '<adec:decorative xmlns:adec="d" val="1"/>'
OLE = '<w:p><w:r><w:object><v:shape xmlns:v="v"><v:imagedata/></v:shape></w:object></w:r></w:p>'
OLD_IMAGE = '<w:p><w:r><w:pict><v:shape xmlns:v="v"{}><v:imagedata/></v:shape></w:pict></w:r></w:p>'
CHART = '<w:p><w:r><w:drawing><c:chart xmlns:c="c"/></w:drawing></w:r></w:p>'


@pytest.mark.parametrize(
    ("part", "kind", "matters"),
    [
        (BIG, GapKind.IMAGE, True),
        (SMALL, GapKind.IMAGE, False),
        (PICTURE.format(12 * CM, 5 * CM, DECORATIVE), GapKind.IMAGE, False),
        (OLD_IMAGE.format(' style="width:400pt;height:120pt"'), GapKind.IMAGE, True),
        (OLD_IMAGE.format(' style="width:60pt;height:40pt"'), GapKind.IMAGE, False),
        (OLD_IMAGE.format(""), GapKind.IMAGE, True),  # không rõ cỡ
        (OLE, GapKind.EMBEDDED, True),
        ("<w:altChunk/>", GapKind.EMBEDDED, True),
        (CHART, GapKind.CHART, True),
    ],
)
def test_phan_loai_phan_word_chua_doc_duoc(tmp_path: Path, part: str, kind: GapKind, matters: bool) -> None:
    body = bold("Điều 1. Phụ cấp") + p("Mức ở bảng dưới.") + bold("Điều 2. Ăn ca") + part + p("Áp dụng ngay.")

    gaps = read_docx(docx(tmp_path / "a.docx", body)).gaps

    assert [(gap.kind, gap.place, gap.matters) for gap in gaps] == [(kind, "Điều 2", matters)]


def test_quet_lai_khong_dong_canh_bao_khi_ban_moi_doc_thieu(opened: Opened, tmp_path: Path) -> None:
    with opened() as client:
        send(client, word(tmp_path, 2))
        add_policy(client)
        [alert] = scan(client)["alerts"]
        send(client, word(tmp_path, 1, BOX), "v2", effective_from="2027-01-01")

        result = scan(client, "QC", "rescans")

        assert (result["resolved"], result["remaining"]) == ([], [])
        assert [held["alert_id"] for held in result["held"]] == [alert["alert_id"]]
        [missing] = result["unread"]
        assert (missing["document"]["doc_id"], missing["document"]["version"]) == ("QC", "v2")
        assert "Điều 1: chữ trong hộp chữ" in missing["reason"]

    with opened() as client:  # hôm sau, người khác mở lại
        seen = client.get(f"/api/alerts/{alert['alert_id']}", headers=STAFF).json()
        assert seen["status"] == "pending"
        assert [item["document"]["version"] for item in seen["unread"]] == ["v2"]

        confirm = CONFIRM.format("QC", "v2")
        document = client.post(confirm, json={"note": "Hộp chữ là ví dụ cũ."}, headers=OWNER).json()
        assert (document["reading"]["needs_review"], document["reading"]["confirmed"]) == (False, True)
        [signed] = document["reading"]["history"]
        assert (signed["changed_by"], signed["note"]) == ("Hành chính Hà Nội", "Hộp chữ là ví dụ cũ.")
        assert signed["changed_at"].startswith("20")

        result = scan(client, "QC", "rescans")
        assert [closed["alert_id"] for closed in result["resolved"]] == [alert["alert_id"]]
        assert (result["held"], result["unread"]) == ([], [])


def test_canh_bao_chi_nhac_ban_moi_khi_ca_hai_ban_doc_thieu(client: TestClient, tmp_path: Path) -> None:
    send(client, word(tmp_path, 2, BOX))
    add_policy(client)
    [alert] = scan(client)["alerts"]
    assert [item["document"]["version"] for item in alert["unread"]] == ["v1"]
    send(client, word(tmp_path, 1, BOX), "v2", effective_from="2027-01-01")

    seen = client.get(f"/api/alerts/{alert['alert_id']}").json()

    assert [item["document"]["version"] for item in seen["unread"]] == ["v2"]


def test_anh_trang_tri_khong_chan_viec_dong_canh_bao(client: TestClient, tmp_path: Path) -> None:
    send(client, word(tmp_path, 2))
    add_policy(client)
    scan(client)
    uploaded = send(client, word(tmp_path, 1, SMALL), "v2", effective_from="2027-01-01")
    assert uploaded["document"]["reading"]["status"] == "partial"
    assert uploaded["document"]["reading"]["needs_review"] is False

    result = scan(client, "QC", "rescans")

    assert len(result["resolved"]) == 1 and result["held"] == []


def test_ban_moi_van_sai_thi_khong_xep_vao_nhom_cho_doc(client: TestClient, tmp_path: Path) -> None:
    send(client, word(tmp_path, 2))
    add_policy(client)
    scan(client)
    send(client, word(tmp_path, 3, BOX), "v2", effective_from="2027-01-01")

    result = scan(client, "QC", "rescans")

    assert (result["resolved"], result["held"]) == ([], [])
    assert {alert["target"]["version"] for alert in result["remaining"]} == {"v1", "v2"}
    assert len(result["unread"]) == 1


def test_nguon_chuan_doc_thieu_cung_giu_canh_bao(client: TestClient, tmp_path: Path) -> None:
    send(client, word(tmp_path, 2))
    policy = docx(tmp_path / "p.docx", bold("Điều 1. Làm việc từ xa") + p(remote(1)) + BIG)
    send(client, policy, doc_id="P-01", title="Chính sách làm việc từ xa", owner="Phòng Nhân sự")
    client.put("/api/documents/P-01/versions/v1/authority", json={"confirmed": True})
    assert len(scan(client)["alerts"]) == 1
    send(client, word(tmp_path, 1), "v2", effective_from="2027-01-01")

    result = scan(client, "QC", "rescans")
    assert len(result["held"]) == 1
    assert [item["document"]["doc_id"] for item in result["unread"]] == ["P-01"]

    client.post(CONFIRM.format("P-01", "v1"), json={"note": "Ảnh là sơ đồ phòng họp."})
    assert len(scan(client, "QC", "rescans")["resolved"]) == 1


def test_rut_lai_tai_lieu_doc_thieu_van_dong_duoc_canh_bao(client: TestClient, tmp_path: Path) -> None:
    send(client, word(tmp_path, 2, BOX))
    add_policy(client)
    scan(client)
    retired = markdown("QC", {"Điều 1": remote(2)}, "v2", "2027-01-01", status="archived")
    client.post("/api/documents", files={"file": ("a.md", retired.encode())})

    assert len(scan(client, "QC", "rescans")["resolved"]) == 1


def test_luot_quet_va_ra_soat_liet_ke_tai_lieu_doc_thieu(client: TestClient, tmp_path: Path) -> None:
    send(client, word(tmp_path, 1, BOX))
    send(client, word(tmp_path, 1, SMALL), doc_id="QC-2")
    add_policy(client)

    audit = client.post("/api/audits", json={"as_of": DAY}).json()

    for result in (scan(client), audit):
        [item] = result["unread"]
        assert item["document"]["doc_id"] == "QC" and "hộp chữ" in item["reason"]


def test_nguoi_khong_duoc_xem_thi_khong_thay_chi_tiet(client: TestClient, tmp_path: Path) -> None:
    send(client, word(tmp_path, 1, BOX), visible_to=["hr"])
    add_policy(client)

    listed = client.get("/api/documents", headers=STAFF)
    scanned = client.post("/api/scans", json={"doc_id": "P-01", "as_of": DAY}, headers=AI_TEAM)
    report = "\n".join(line.text for line in Document(BytesIO(get_report(client, AI_TEAM))).paragraphs)

    document = next(item for item in listed.json() if item["doc_id"] == "QC")
    assert (document["reading"], document["can_confirm_reading"]) == (None, False)
    assert [item["document"]["doc_id"] for item in scanned.json()["unread"]] == ["QC"]
    for text in (listed.text, scanned.text, report):
        assert SECRET not in text and "hộp chữ" not in text.lower()
    assert "không rõ mức đọc: QC" in report


def test_ban_moi_bi_han_che_khong_lo_chi_tiet_qua_canh_bao_cu(client: TestClient, tmp_path: Path) -> None:
    send(client, word(tmp_path, 2))
    add_policy(client)
    [alert] = scan(client)["alerts"]
    send(client, word(tmp_path, 1, BOX), "v2", effective_from="2027-01-01", visible_to=["hr"])

    seen = client.get(f"/api/alerts/{alert['alert_id']}", headers=STAFF)

    assert seen.json()["hidden"] is False
    [item] = seen.json()["unread"]
    assert item["document"]["reading"] is None and "Chi tiết bị ẩn" in item["reason"]
    assert SECRET not in seen.text


def test_chi_nguoi_phu_trach_hoac_hr_duoc_xac_nhan(client: TestClient, tmp_path: Path) -> None:
    send(client, word(tmp_path, 1, BOX))
    url, body = CONFIRM.format("QC", "v1"), {"note": "Đã đọc."}

    for headers in (STAFF, AI_TEAM, OTHER_OWNER, HR | {"X-KG-User": ""}):
        assert client.post(url, json=body, headers=headers).status_code == 403
    assert client.post(url, json={"note": "  "}).status_code == 422
    assert reading(client)["history"] == []

    assert client.post(url, json=body, headers=OWNER).status_code == 200
    assert client.post(url, json=body, headers=HR).json()["error"]["code"] == "blocked"


def get_report(client: TestClient, headers: dict) -> bytes:
    response = client.get("/api/report", headers=headers)
    assert response.status_code == 200
    return response.content


def test_bao_cao_word_neu_phan_thieu_va_nguoi_da_doc(client: TestClient, tmp_path: Path) -> None:
    send(client, word(tmp_path, 2, BOX))
    add_policy(client)
    scan(client)

    def lines() -> str:
        return "\n".join(line.text for line in Document(BytesIO(get_report(client, HR))).paragraphs)

    before = lines()
    assert "Phần tài liệu chưa đọc được" in before and "QC v1. Điều 1: chữ trong hộp chữ" in before
    assert "Bằng chứng còn thiếu: QC v1 có phần chưa đọc được" in before

    client.post(CONFIRM.format("QC", "v1"), json={"note": "Là ví dụ cũ."})
    after = lines()
    assert "Bằng chứng còn thiếu" not in after
    assert "Phòng Nhân sự xác nhận đã tự đọc phần thiếu lúc" in after and "Ghi chú: Là ví dụ cũ." in after


def rows(tmp_path: Path, table: str) -> int:
    db = sqlite3.connect(tmp_path / "kg.db")
    try:
        return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        db.close()


def test_tai_lai_y_het_khong_tao_ban_ghi_thua(client: TestClient, tmp_path: Path) -> None:
    path = word(tmp_path, 1, BOX)
    send(client, path)
    client.post(CONFIRM.format("QC", "v1"), json={"note": "Đã đọc."})

    assert send(client, path)["kind"] == "unchanged"

    assert rows(tmp_path, "readings") == 1
    assert reading(client)["needs_review"] is False


def test_cung_chu_nhung_them_anh_thi_phai_xac_nhan_lai(client: TestClient, tmp_path: Path) -> None:
    send(client, word(tmp_path, 1, BOX))
    client.post(CONFIRM.format("QC", "v1"), json={"note": "Đã đọc."})
    newer = word(tmp_path, 1, BOX, BIG)

    # Người không phụ trách không đổi được file gốc, nên cũng không đổi được mức đọc đã ghi.
    client.headers.update(OTHER_OWNER)
    assert post_file(client, newer).status_code == 403
    assert len(reading(client)["gaps"]) == 1

    client.headers.update(HR)
    assert send(client, newer)["kind"] == "unchanged"
    seen = reading(client)
    assert (len(seen["gaps"]), seen["needs_review"], seen["confirmed"]) == (2, True, False)
    assert [change["is_current"] for change in seen["history"]] == [False]


def test_kho_cu_mo_duoc_va_khong_tu_nhan_la_doc_du(opened: Opened, tmp_path: Path) -> None:
    path = word(tmp_path, 1)
    with opened() as client:
        send(client, word(tmp_path, 2))
        add_policy(client)
        scan(client)
        send(client, path, "v2", effective_from="2027-01-01")
    db = sqlite3.connect(tmp_path / "kg.db")
    db.executescript("DROP TABLE readings; DROP TABLE reading_confirmations; DROP TABLE reading_closures;")
    db.close()

    with opened() as client:
        assert reading(client, "v2") | {"needs_review": None} == {
            "status": "unknown",
            "needs_review": None,
            "parser": None,
            "outdated": False,
            "pages": None,
            "blocks": None,
            "gaps": [],
            "confirmed": False,
            "history": [],
        }
        result = scan(client, "QC", "rescans")
        assert len(result["held"]) == 1 and "Tải lại đúng file đó" in result["unread"][0]["reason"]

        assert send(client, path, "v2", effective_from="2027-01-01")["kind"] == "unchanged"
        assert reading(client, "v2")["status"] == "full"
        assert len(scan(client, "QC", "rescans")["resolved"]) == 1


def test_nap_lai_kho_demo_xoa_ca_muc_doc_va_xac_nhan(client: TestClient, tmp_path: Path) -> None:
    client.post("/api/demo/reset")
    send(client, word(tmp_path, 1, BOX))
    client.post(CONFIRM.format("QC", "v1"), json={"note": "Đã đọc."})

    assert client.post("/api/demo/reset").json() == {"documents": 15}

    assert (rows(tmp_path, "readings"), rows(tmp_path, "reading_confirmations")) == (15, 0)
    assert {item["reading"]["status"] for item in client.get("/api/documents").json()} == {"full"}


def with_margins(path: Path, body: str, *margins: tuple[str, str]) -> Path:
    """File Word có đầu trang và chân trang, nối với phần nội dung như Word ghi."""
    docx(path, body)
    links = ""
    with zipfile.ZipFile(path, "a") as archive:
        for number, (kind, content) in enumerate(margins):
            links += f'<Relationship Id="r{number}" Type="http://x/{kind}" Target="{kind}{number}.xml"/>'
            root = f'<w:hdr xmlns:w="w" xmlns:v="v">{content}</w:hdr>'
            archive.writestr(f"word/{kind}{number}.xml", root)
        archive.writestr("word/_rels/document.xml.rels", f"<Relationships>{links}</Relationships>")
    return path


@pytest.mark.parametrize(
    ("text", "matters"),
    [
        ("Áp dụng cho chi nhánh Đà Nẵng", True),
        ("Quy chế làm việc, áp dụng từ 01/01/2027", True),
        ("Hiệu lực 01/2027", True),
        ("Trang 1/12", False),
        ("- iv -", False),
        ("QUY CHẾ  LÀM VIỆC", False),
        ("Quy chế làm việc | Page 2 of 9", False),
    ],
)
def test_le_trang_word_chi_bo_qua_so_trang_va_ten_tai_lieu(tmp_path: Path, text: str, matters: bool) -> None:
    path = with_margins(tmp_path / "a.docx", p("Nội dung."), ("header", p(text)))

    [gap] = read_docx(path, "Quy chế làm việc").gaps

    assert (gap.kind, gap.place, gap.matters) == (GapKind.MARGIN, "Đầu trang", matters)
    assert gap.excerpt == (" ".join(text.split()) if matters else None)


def test_le_trang_giong_nhau_o_nhieu_phan_chi_ghi_mot_lan(tmp_path: Path) -> None:
    split = "<w:p><w:r><w:t>Chi nhánh Đà N</w:t></w:r><w:r><w:t>ẵng</w:t></w:r></w:p>"
    stamp = "<w:p><w:r><w:pict><v:shape><v:textpath string='HẾT HIỆU LỰC'/></v:shape></w:pict></w:r></w:p>"
    margins = [
        ("header", split),
        ("header", split),
        ("footer", split),
        ("footer", "<w:p/>"),
        ("header", stamp),
    ]

    gaps = read_docx(with_margins(tmp_path / "a.docx", p("Nội dung."), *margins)).gaps

    assert [(gap.place, gap.excerpt) for gap in gaps] == [
        ("Đầu trang", "Chi nhánh Đà Nẵng"),
        ("Chân trang", "Chi nhánh Đà Nẵng"),
        ("Đầu trang", "HẾT HIỆU LỰC"),
    ]


def test_dau_trang_neu_pham_vi_giu_canh_bao_mo(client: TestClient, tmp_path: Path) -> None:
    send(client, word(tmp_path, 2))
    add_policy(client)
    scan(client)
    body = bold("Điều 1. Làm việc từ xa") + p(remote(1))
    v2 = with_margins(tmp_path / "v2.docx", body, ("header", p("Áp dụng cho chi nhánh Đà Nẵng")))
    seen = send(client, v2, "v2", effective_from="2027-01-01")["document"]["reading"]

    assert (seen["status"], seen["needs_review"]) == ("partial", True)
    assert len(scan(client, "QC", "rescans")["held"]) == 1


def test_ten_tai_lieu_nhap_tay_duoc_dung_de_so_dau_trang(client: TestClient, tmp_path: Path) -> None:
    path = with_margins(tmp_path / "a.docx", p("Nội dung."), ("header", p("Quy chế làm việc")))

    seen = send(client, path)["document"]["reading"]

    assert (seen["status"], seen["needs_review"]) == ("partial", False)


FORM_BOX = "<w:p><w:r><w:fldChar><w:ffData><w:checkBox/></w:ffData></w:fldChar></w:r></w:p>"
EQUATION = "<w:p><m:oMath xmlns:m='m'><m:r><m:t>10</m:t></m:r></m:oMath></w:p>"
WRAPPED_ROW = (
    f"<w:tbl><w:sdt><w:sdtContent><w:tr><w:tc>{p('300.000')}</w:tc></w:tr></w:sdtContent></w:sdt></w:tbl>"
)


@pytest.mark.parametrize(
    ("part", "kind", "matters"),
    [
        ('<w:p><w:r><w:commentReference w:id="1"/></w:r></w:p>', GapKind.COMMENT, False),
        ('<w:p><w:r><w:sym w:font="Symbol" w:char="F0B3"/></w:r></w:p>', GapKind.SYMBOL, True),
        (FORM_BOX, GapKind.SYMBOL, True),
        (EQUATION, GapKind.EQUATION, True),
        ("<w:subDoc/>", GapKind.EMBEDDED, True),
        (WRAPPED_ROW, GapKind.OTHER, True),
    ],
)
def test_word_ghi_ca_phan_it_gap(tmp_path: Path, part: str, kind: GapKind, matters: bool) -> None:
    body = bold("Điều 1. Phụ cấp") + p("Mức ở dưới.") + bold("Điều 2. Ăn ca") + part + p("Áp dụng ngay.")

    gaps = read_docx(docx(tmp_path / "a.docx", body)).gaps

    assert [(gap.kind, gap.place, gap.matters) for gap in gaps] == [(kind, "Điều 2", matters)]


def test_word_doc_het_thi_khong_bao_thieu(tmp_path: Path) -> None:
    contents = '<w:p><w:pPr><w:pStyle w:val="TOC1"/></w:pPr><w:r><w:t>Điều 1</w:t></w:r></w:p>'
    styles = '<w:style w:type="paragraph" w:styleId="TOC1"><w:name w:val="toc 1"/></w:style>'
    table = f"<w:tbl><w:tr><w:tc>{p('Hà Nội')}</w:tc><w:tc>{p('300.000')}</w:tc></w:tr></w:tbl>"
    link = "<w:p><w:hyperlink><w:r><w:t>Xem phụ lục.</w:t></w:r></w:hyperlink></w:p>"

    path = docx(tmp_path / "a.docx", contents + bold("Điều 1. Ăn ca") + table + link, styles=styles)

    assert read_docx(path).gaps == ()


def annotated_pdf(path: Path, **fields: object) -> Path:
    write_pdf(path, ["Remote work"])
    writer = PdfWriter(clone_from=PdfReader(path))
    item = DictionaryObject({NameObject("/Type"): NameObject("/Annot")})
    item.update({NameObject(f"/{key}"): value for key, value in fields.items()})
    writer.pages[0][NameObject("/Annots")] = ArrayObject([writer._add_object(item)])
    writer.write(path)
    return path


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"Subtype": "/FreeText", "Contents": "Bo sung"}, (GapKind.ANNOTATION, True)),
        ({"Subtype": "/Stamp"}, (GapKind.ANNOTATION, True)),
        ({"Subtype": "/Widget", "FT": "/Tx", "V": "2 days"}, (GapKind.ANNOTATION, True)),
        ({"Subtype": "/Widget", "FT": "/Btn", "V": "/Yes"}, (GapKind.ANNOTATION, True)),
        ({"Subtype": "/Widget", "FT": "/Btn", "V": "/Off"}, None),
        ({"Subtype": "/Widget", "FT": "/Tx"}, None),
        ({"Subtype": "/Widget", "FT": "/Sig", "V": "signed"}, (GapKind.ANNOTATION, False)),
        ({"Subtype": "/Text", "Contents": "Xem lai"}, (GapKind.COMMENT, False)),
        ({"Subtype": "/Link"}, None),
    ],
)
def test_lop_chu_thich_cua_pdf(tmp_path: Path, fields: dict, expected: tuple | None) -> None:
    values = {
        key: NameObject(value) if value.startswith("/") else TextStringObject(value)
        for key, value in fields.items()
    }

    gaps = read_pdf(annotated_pdf(tmp_path / "a.pdf", **values)).gaps

    assert [(gap.kind, gap.matters, gap.place) for gap in gaps] == (
        [(*expected, "Trang 1")] if expected else []
    )


def test_pdf_co_file_dinh_kem(tmp_path: Path) -> None:
    write_pdf(tmp_path / "a.pdf", ["Remote work"])
    writer = PdfWriter(clone_from=PdfReader(tmp_path / "a.pdf"))
    writer.add_attachment("phu-luc.xlsx", b"x")
    writer.write(tmp_path / "a.pdf")

    assert [gap.kind for gap in read_pdf(tmp_path / "a.pdf").gaps] == [GapKind.EMBEDDED]


@pytest.mark.parametrize(
    ("text", "kind", "excerpt"),
    [
        ("![Bảng phụ cấp](bang.png)", GapKind.IMAGE, "Bảng phụ cấp"),
        ("![][bang]", GapKind.IMAGE, None),
        ('<img src="a.png" alt="Mức ăn ca">', GapKind.IMAGE, "Mức ăn ca"),
        ("<TABLE><tr><td>300.000</td></tr></TABLE>", GapKind.TABLE, None),
        ('<iframe src="x"></iframe>', GapKind.EMBEDDED, None),
    ],
)
def test_markdown_ghi_anh_va_khoi_html(tmp_path: Path, text: str, kind: GapKind, excerpt: str | None) -> None:
    path = tmp_path / "a.md"
    path.write_text(markdown("A", {"Mục 1. Ăn ca": "Áp dụng ngay.", "Mục 2. Mức": text}), encoding="utf-8")

    [gap] = parse_file(path).reading.gaps

    assert (gap.kind, gap.place, gap.matters, gap.excerpt) == (kind, "Mục 2", True, excerpt)


def test_tieu_de_markdown_khac_ten_tai_lieu_duoc_ghi(tmp_path: Path) -> None:
    text = markdown("A", {"Mục 1": "Áp dụng ngay."})
    path = tmp_path / "a.md"

    def gaps(title: str) -> list[str | None]:
        path.write_text(text.replace("## Mục 1", f"# {title}\n\n## Mục 1"), encoding="utf-8")
        return [gap.excerpt for gap in parse_file(path).reading.gaps]

    assert gaps("Tài liệu A") == []
    assert gaps("Chỉ áp dụng cho Đà Nẵng") == ["Chỉ áp dụng cho Đà Nẵng"]


def test_kho_demo_khong_co_phan_nao_bi_bo_qua() -> None:
    docs = [doc for name in ("docs", "updates", "fixes") for doc in parse_dir(DATA / name / "dev")]

    assert len(docs) == 24
    assert {doc.version.doc_id: doc.reading.gaps for doc in docs if doc.reading.gaps} == {}


def test_rut_xac_nhan_mo_lai_canh_bao_va_giu_lich_su(client: TestClient, tmp_path: Path) -> None:
    send(client, word(tmp_path, 2))
    add_policy(client)
    [alert] = scan(client)["alerts"]
    client.post(f"/api/alerts/{alert['alert_id']}/decisions", json={"decision": "approve"})
    send(client, word(tmp_path, 1, BOX), "v2", effective_from="2027-01-01")
    url = CONFIRM.format("QC", "v2")
    client.post(url, json={"note": "Không ảnh hưởng."})
    assert len(scan(client, "QC", "rescans")["resolved"]) == 1

    for headers in (STAFF, AI_TEAM, OTHER_OWNER):
        assert client.post(url, json={"confirmed": False, "note": "x"}, headers=headers).status_code == 403
    withdrawn = client.post(url, json={"confirmed": False, "note": "Đọc nhầm file."}, headers=OWNER).json()

    seen = withdrawn["reading"]
    assert (seen["needs_review"], seen["confirmed"]) == (True, False)
    assert [(change["confirmed"], change["changed_by"], change["note"]) for change in seen["history"]] == [
        (True, "Phòng Nhân sự", "Không ảnh hưởng."),
        (False, "Hành chính Hà Nội", "Đọc nhầm file."),
    ]
    reopened = client.get(f"/api/alerts/{alert['alert_id']}").json()
    assert (reopened["status"], len(reopened["unread"])) == ("approved", 1)
    result = scan(client, "QC", "rescans")
    assert (len(result["held"]), result["resolved"]) == (1, [])
    again = client.post(url, json={"confirmed": False, "note": "x"})
    assert again.json()["error"]["code"] == "blocked"

    client.post(url, json={"note": "Đã đọc lại đúng file."})
    assert len(scan(client, "QC", "rescans")["resolved"]) == 1


def test_rut_xac_nhan_khong_mo_canh_bao_dong_vi_ly_do_khac(client: TestClient, tmp_path: Path) -> None:
    """Bản v3 đọc đủ mới là căn cứ đóng, nên rút xác nhận của v2 không ảnh hưởng."""
    send(client, word(tmp_path, 2))
    add_policy(client)
    [alert] = scan(client)["alerts"]
    send(client, word(tmp_path, 1, BOX), "v2", effective_from="2027-01-01")
    url = CONFIRM.format("QC", "v2")
    client.post(url, json={"note": "Không ảnh hưởng."})
    send(client, word(tmp_path, 1), "v3", effective_from="2027-01-02")
    assert len(scan(client, "QC", "rescans")["resolved"]) == 1

    client.post(url, json={"confirmed": False, "note": "Đọc nhầm."})

    assert client.get(f"/api/alerts/{alert['alert_id']}").json()["status"] == "resolved"
