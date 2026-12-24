import unicodedata
from decimal import Decimal

import pytest

from knowledgeguard.units import CLOCK_UNIT, comparable, parse_quantities, same_kind


def read(text: str) -> list[tuple[Decimal, str, str | None]]:
    return [(q.value, q.unit, q.period) for q in parse_quantities(text)]


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("0,4 triệu đồng", "400.000 đồng"),
        ("400 nghìn", "400.000 đồng"),
        ("400k", "400.000 VNĐ"),
        ("1 triệu 500 nghìn", "1,5 triệu đồng"),
        ("1 triệu rưỡi", "1.500.000đ"),
        ("400,000 đồng", "400.000 đồng"),
        ("36 tháng", "3 năm"),
        ("1 năm 6 tháng", "18 tháng"),
        ("2 tuần", "14 ngày"),
        ("8 giờ mỗi ngày", "480 phút/ngày"),
        ("2 ngày/tuần", "2 ngày mỗi tuần"),
        ("2 ngày/tuần", "Mỗi tuần được nghỉ 2 ngày."),
        ("hai ngày một tuần", "2 ngày/tuần"),
        ("05 (năm) ngày làm việc", "5 ngày làm việc"),
        ("mười hai tháng", "1 năm"),
        ("mười năm", "10 năm"),
        ("12 ngày nghỉ/năm", "12 ngày mỗi năm"),
        ("200.000 đồng/người/ngày", "0,2 triệu/ngày/người"),
        ("nghỉ năm ngày", "nghỉ 5 ngày"),
        ("nghỉ tang năm ngày làm việc", "nghỉ tang 5 ngày làm việc"),
        ("thưởng năm triệu đồng", "thưởng 5 triệu đồng"),
        ("năm (05) ngày", "5 ngày"),
        ("mỗi năm một lần", "1 lần/năm"),
        ("mỗi năm hai lần", "2 lần/năm"),
        ("mỗi năm năm ngày", "5 ngày/năm"),
        ("trước ngày 31/03", "trước 31 tháng 3"),
        ("chậm nhất ngày 20 hằng tháng", "đến hết ngày 20 mỗi tháng"),
    ],
)
def test_cach_viet_khac_nhau_cung_gia_tri(left: str, right: str) -> None:
    assert parse_quantities(left) == parse_quantities(right) != ()


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("40 USD", "40 đồng"),
        ("5 ngày", "5 ngày làm việc"),
        ("2 ngày/tuần", "2 ngày/tháng"),
        ("300.000 đồng", "400.000 đồng"),
    ],
)
def test_gia_tri_khac_nhau(left: str, right: str) -> None:
    assert parse_quantities(left) != parse_quantities(right)


@pytest.mark.parametrize(
    "text",
    [
        "Có hiệu lực từ ngày 01/02/2027.",
        "Áp dụng đến 2026-12-31.",
        "Từ ngày 5 tháng 3 năm 2027",
        "Xem Mục 4.2, Điều 12 và Phụ lục XY-02-A.",
        "Quy trình AB-01 dùng trong quý 3 năm 2027",
        "Họp vào thứ 2 tuần sau",
        "Trong năm 2027",
        "Nghỉ phép năm ngày nào cũng phải báo.",
        "Mỗi năm người lao động khám sức khỏe.",
        "Trong năm, đồng nghiệp hỗ trợ nhau.",
        "Trong năm đồng thời có nhiều đợt.",
        "Áp dụng đến ngày 31/03/2027 hoặc đến ngày 5 tháng 3 năm 2027.",
        "Trả lương ngày 10 hằng tháng.",
    ],
)
def test_ngay_thang_va_so_dieu_khoan_khong_phai_so_luong(text: str) -> None:
    assert parse_quantities(text) == ()


def test_so_luong_canh_ngay_thang_van_duoc_doc() -> None:
    assert read("Theo Mục 3.1, từ ngày 01/02/2027 được 12 ngày phép mỗi năm.") == [
        (Decimal(12), "ngày", "năm")
    ]


def test_khoang_gia_tri_tra_ve_hai_dau() -> None:
    assert read("nghỉ từ 3 đến 5 ngày") == [(Decimal(3), "ngày", None), (Decimal(5), "ngày", None)]


def test_gio_trong_ngay_khac_thoi_luong() -> None:
    assert read("trước 17 giờ") == read("trước 17:00") == [(Decimal(1020), CLOCK_UNIT, None)]
    assert read("làm 8 giờ") == [(Decimal(480), "phút", None)]


def test_moi_so_luong_giu_chu_ky_rieng() -> None:
    text = "Mỗi tuần được làm 2 ngày, phụ cấp 50.000 đồng/ngày."
    assert read(text) == [(Decimal(2), "ngày", "tuần"), (Decimal(50_000), "đồng", "ngày")]


def test_chu_ky_cua_so_truoc_khong_gan_cho_so_sau() -> None:
    text = "Được nghỉ 15 ngày mỗi năm, chuyển sang năm sau tối đa 3 ngày."
    assert read(text) == [(Decimal(15), "ngày", "năm"), (Decimal(3), "ngày", None)]


def test_buoi_la_don_vi_rieng_va_hom_la_ngay() -> None:
    session, day = parse_quantities("3 buổi/tuần và 3 hôm/tuần")
    assert (day.value, day.unit) == (Decimal(3), "ngày")
    assert same_kind(session, day)
    assert not comparable(session, day)


def test_doc_duoc_chu_dang_to_hop_va_giu_nguyen_van() -> None:
    decomposed = unicodedata.normalize("NFD", "0,4 triệu đồng")
    assert read(decomposed) == [(Decimal(400_000), "đồng", None)]
    assert parse_quantities("tối đa 2 ngày/tuần.")[0].text == "2 ngày"
    assert parse_quantities("tối đa ba (03) ngày làm việc.")[0].text == "ba (03) ngày làm việc"


def test_so_duoc_khi_thieu_chu_ky_nhung_khong_khi_khac_chu_ky() -> None:
    week, month, bare = (parse_quantities(t)[0] for t in ("2 ngày/tuần", "2 ngày/tháng", "2 ngày"))
    assert comparable(week, bare)
    assert not comparable(week, month)


def test_usd_va_dong_cung_loai_nhung_khong_so_truc_tiep() -> None:
    usd, vnd = parse_quantities("40 USD và 400.000 đồng")
    assert same_kind(usd, vnd)
    assert not comparable(usd, vnd)


def test_han_theo_lich_so_duoc_voi_nhau() -> None:
    march, june, next_year, day = (
        parse_quantities(text)[0]
        for text in (
            "trước ngày 31/03",
            "đến hết ngày 30/06",
            "trước ngày 31/03 năm sau",
            "trước ngày 25 hằng tháng",
        )
    )
    assert comparable(march, june) and march.value < june.value
    assert comparable(march, next_year)
    assert not comparable(march, day)
    assert (next_year.label, day.label) == ("trước ngày 31/03 năm sau", "trước ngày 25")
