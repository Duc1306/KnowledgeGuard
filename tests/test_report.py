"""Màn hình Tổng quan và báo cáo Word, kiểm tra qua API."""

from collections.abc import Iterator
from datetime import date
from io import BytesIO
from pathlib import Path
from urllib.parse import quote

import pytest
from docx import Document
from fastapi.testclient import TestClient

from knowledgeguard.api import create_app
from knowledgeguard.settings import Settings

DATA = Path(__file__).parents[1] / "data"
HR = {"X-KG-User": quote("Phòng Nhân sự"), "X-KG-Role": "hr"}
AI_TEAM = {"X-KG-User": "ai", "X-KG-Role": "ai_team"}
STAFF = {"X-KG-User": "nv", "X-KG-Role": "staff"}
SECRET = "được làm tại nhà tối đa 3 ngày/tuần"


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    for name in ("ANTHROPIC_API_KEY", "AWS_BEARER_TOKEN_BEDROCK", "OPENAI_API_KEY", "KG_LLM", "KG_LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)
    # Hạn xử lý của lượt quét ngày 04/01/2027 là 11/01/2027.
    settings = Settings(db=str(tmp_path / "demo.db"), today=date(2027, 1, 12))
    with TestClient(create_app(settings), headers=HR) as client:
        client.post("/api/demo/reset")
        yield client


def scan(client: TestClient) -> list[dict]:
    faq = (DATA / "docs/dev/FAQ-HN.md").read_text(encoding="utf-8")
    faq = faq.replace("version: v2", "version: v2b\nvisible_to: hr")
    client.post("/api/documents", files={"file": ("a.md", faq.encode())})
    policy = (DATA / "updates/dev/HR-02.md").read_bytes()
    client.post("/api/documents", files={"file": ("a.md", policy)}, data={"authoritative": "true"})
    return client.post("/api/scans", json={"doc_id": "HR-02", "as_of": "2027-01-04"}).json()["alerts"]


def report_text(client: TestClient, headers: dict = HR) -> str:
    response = client.get("/api/report", headers=headers)
    assert response.status_code == 200
    document = Document(BytesIO(response.content))
    cells = [cell.text for table in document.tables for row in table.rows for cell in row.cells]
    return "\n".join([*(paragraph.text for paragraph in document.paragraphs), *cells])


def test_kho_chua_quet_khong_co_viec_nao(client: TestClient) -> None:
    overview = client.get("/api/overview").json()

    assert (overview["documents"], overview["unfinished"], overview["owners"]) == (15, 0, [])
    assert "Không còn cảnh báo nào" in report_text(client)


def test_tong_hop_theo_nguoi_phu_trach_va_viec_qua_han(client: TestClient) -> None:
    alerts = scan(client)

    overview = client.get("/api/overview").json()

    assert overview["unfinished"] == overview["overdue"] == len(alerts) == 3
    assert overview["labels"] == {"CONFLICT": 1, "STALE": 1, "NEEDS_REVIEW": 1}
    assert sum(owner["overdue"] for owner in overview["owners"]) == 3
    assert {owner["next_due"] for owner in overview["owners"]} == {"2027-01-11"}


def test_dong_y_sua_van_la_viec_chua_xong_con_ngoai_le_thi_khong(client: TestClient) -> None:
    alerts = {alert["label"]: alert["alert_id"] for alert in scan(client)}
    client.post(f"/api/alerts/{alerts['STALE']}/decisions", json={"decision": "approve"})
    client.post(
        f"/api/alerts/{alerts['CONFLICT']}/decisions",
        json={"decision": "exception", "note": "Đã có\x0b phép"},
    )

    overview = client.get("/api/overview").json()

    assert overview["unfinished"] == 2
    assert overview["statuses"]["approved"] == overview["statuses"]["exception"] == 1
    text = report_text(client)
    assert "Đã đồng ý sửa, chờ bản sửa" in text
    assert "Phòng Nhân sự đánh dấu ngoại lệ" in text and "Ghi chú: Đã có phép" in text


def test_bao_cao_co_du_hai_trich_dan_va_de_xuat(client: TestClient) -> None:
    scan(client)

    text = report_text(client)

    assert "Còn 3 cảnh báo chưa xử lý xong, 3 cảnh báo đã quá hạn" in text
    assert "làm việc từ xa tối đa 1 ngày/tuần" in text and "làm việc từ xa tối đa 2 ngày/tuần" in text
    lines = text.split("\n")
    [total] = [index for index, line in enumerate(lines) if line.startswith("Kho có")]
    assert "không phải kết quả của cả kho" in lines[total + 1] and "chưa chắc đã đúng" in lines[total + 1]


def test_bao_cao_khong_lo_noi_dung_bi_han_che(client: TestClient) -> None:
    scan(client)

    assert SECRET in report_text(client)
    text = report_text(client, AI_TEAM)

    assert SECRET not in text and "Câu 8" not in text
    assert "Nội dung bị ẩn" in text
    assert client.get("/api/report", headers=STAFF).status_code == 403
