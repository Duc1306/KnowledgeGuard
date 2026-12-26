"""KG-13: đổi cách viết một mức tiền sai không được làm mất việc.

Mỗi ca đi trọn đường của HR: quét chính sách, tải bản sửa, quét lại, rồi quét chính sách lần nữa.
"""

from datetime import date
from pathlib import Path

import pytest
from test_cases import Site, markdown
from test_jobs import create, get, open_app, work

from knowledgeguard.settings import Settings

RULE = "Nhân viên chính thức được hưởng phụ cấp ăn {} khi công tác trong nước."
AS_OF = "2027-01-04"


class Direct(Site):
    """Quét ngay trong yêu cầu."""

    def run(self, kind: str, doc_id: str) -> dict:
        response = self.client.post(f"/api/{kind}s", json={"doc_id": doc_id, "as_of": AS_OF})
        assert response.status_code == 200, response.text
        return response.json()


class Background(Site):
    """Quét bằng tác vụ nền rồi mở lại kết quả đã lưu."""

    def open(self, today: date) -> None:
        self.client = open_app(Settings(db=str(self._path), today=today))

    def run(self, kind: str, doc_id: str) -> dict:
        job_id = create(self.client, {"kind": kind, "doc_id": doc_id, "as_of": AS_OF})
        work(self.client)
        job = get(self.client, job_id)
        assert job["status"] == "done"
        return job["result"]


@pytest.fixture(params=[Direct, Background], ids=["trực tiếp", "chạy nền"])
def site(request: pytest.FixtureRequest, tmp_path: Path) -> Site:
    """POL ghi 400.000 đồng, TGT v1 ghi 500.000 đồng và đã có một vụ việc."""
    site = request.param(tmp_path / "kho.db")
    site.add(markdown("POL", {"Mục 1": RULE.format("400.000 đồng mỗi ngày")}), authoritative=True)
    site.add(markdown("TGT", {"Mục 1": RULE.format("500.000 đồng mỗi ngày")}))
    assert len(site.run("scan", "POL")["alerts"]) == 1
    return site


def revise(site: Site, text: str) -> dict:
    site.add(markdown("TGT", {"Mục 1": text}, "v2", starts="2027-01-02"))
    return site.run("rescan", "TGT")


def unread(site: Site) -> int:
    return site.client.get("/api/notifications").json()["unread"]


@pytest.mark.parametrize(
    ("amount", "label"),
    [
        ("500 nghìn đồng mỗi ngày", "CONFLICT"),
        ("năm trăm nghìn đồng mỗi ngày", "CONFLICT"),
        ("năm trăm ngàn đồng/ngày", "CONFLICT"),
        ("bốn trăm linh năm nghìn đồng mỗi ngày", "CONFLICT"),
        ("400.000 đồng (năm trăm nghìn đồng) mỗi ngày", "NEEDS_REVIEW"),
        ("bốn trăm nghìn đồng mỗi chuyến", "NEEDS_REVIEW"),
        ("bốn trăm ngìn đồng mỗi ngày", "NEEDS_REVIEW"),
        ("bốn trăm năm nghìn mỗi ngày", "NEEDS_REVIEW"),
        ("bốn đến năm trăm nghìn đồng mỗi ngày", "NEEDS_REVIEW"),
    ],
)
def test_rewording_a_wrong_amount_keeps_the_same_case_open(site: Site, amount: str, label: str) -> None:
    [before] = site.cases()

    assert revise(site, RULE.format(amount))["resolved"] == []
    notices = unread(site)
    for _ in range(2):  # quét lại nhiều lần không được tạo thêm việc hay thông báo
        assert site.run("rescan", "TGT")["resolved"] == []
        [alert] = site.run("scan", "POL")["alerts"]
        [case] = site.cases()
        assert (case["case_id"], case["status"], case["label"]) == (before["case_id"], "pending", label)
        assert alert["alert_id"] == case["alert"]["alert_id"]
        assert case["alert"]["target"]["version"] == "v2"
        assert amount in case["alert"]["target"]["quote"]
        assert "400.000 đồng" in case["alert"]["source"]["quote"]
    assert unread(site) == notices


@pytest.mark.parametrize(
    "text",
    [
        RULE.format("400.000 đồng mỗi ngày"),
        RULE.format("bốn trăm nghìn đồng mỗi ngày"),
        RULE.format("400.000 đồng (bốn trăm nghìn đồng) mỗi ngày"),
        RULE.format("năm trăm nghìn đồng mỗi ngày").replace("chính thức", "thử việc"),
        "Nhân viên gửi đơn công tác cho quản lý trực tiếp.",
    ],
    ids=["số", "chữ", "số kèm chữ", "khác đối tượng", "bỏ khoản phụ cấp"],
)
def test_a_correct_revision_still_closes_the_case(site: Site, text: str) -> None:
    result = revise(site, text)

    assert len(result["resolved"]) == 1 and result["remaining"] == []
    assert [case["status"] for case in site.cases()] == ["resolved"]
    assert site.run("scan", "POL")["alerts"] == []


def test_wrong_amount_in_words_moved_to_another_section_keeps_the_case_open(site: Site) -> None:
    wrong = RULE.format("năm trăm nghìn đồng mỗi ngày")
    moved = {"Mục 1": "Nhân viên gửi đơn công tác cho quản lý trực tiếp.", "Mục 2": wrong}
    site.add(markdown("TGT", moved, "v2", starts="2027-01-02"))

    result = site.run("rescan", "TGT")

    assert result["resolved"] == []
    assert [item["target"]["locator"] for item in result["remaining"]].count("Mục 2") == 1


def test_question_names_the_unread_amount_and_offers_no_replacement(site: Site) -> None:
    revise(site, RULE.format("bốn trăm ngìn đồng mỗi ngày"))

    alert = site.cases()[0]["alert"]
    assert alert["proposed_text"] is None
    assert "“bốn trăm ngìn đồng”" in alert["question"] and "bao nhiêu đồng" in alert["question"]
