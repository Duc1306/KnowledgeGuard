import time
import unicodedata
from decimal import Decimal

import pytest

from knowledgeguard.units import CLOCK_UNIT, comparable, parse_quantities, same_kind, unread_amounts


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
        ("năm trăm nghìn đồng", "500.000 đồng"),
        ("bốn trăm ngàn đồng/ngày", "400 nghìn mỗi ngày"),
        ("bốn trăm linh năm nghìn đồng", "405.000 đồng"),
        ("bốn trăm lẻ năm nghìn đồng", "405.000 đồng"),
        ("một trăm mười lăm nghìn đồng", "115.000 đồng"),
        ("hai trăm năm mươi nghìn đồng", "250.000 đồng"),
        ("ba trăm hai mươi tư nghìn", "324.000 đồng"),
        ("một triệu hai trăm nghìn đồng", "1.200.000 đồng"),
        ("một triệu không trăm năm mươi nghìn đồng", "1.050.000 đồng"),
        ("nửa triệu đồng", "500.000 đồng"),
        ("năm trăm đồng", "500 đồng"),
        ("một trăm năm", "100 năm"),
        ("ba trăm km", "300 km"),
        ("500.000 (năm trăm nghìn) đồng", "500.000 đồng"),
        ("năm trăm nghìn (500.000) đồng", "500.000 đồng"),
        ("500.000 đồng (năm trăm nghìn đồng) mỗi ngày", "500.000 đồng/ngày"),
        ("1.200.000 (một triệu hai trăm nghìn) đồng", "1.200.000 đồng"),
        ("một triệu hai trăm nghìn (1.200.000) đồng", "1.200.000 đồng"),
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


@pytest.mark.parametrize(
    "text",
    [
        "400.000 (năm trăm nghìn) đồng",
        "năm trăm nghìn (400.000) đồng",
        "400.000 đồng (năm trăm nghìn đồng)",
    ],
)
def test_so_va_chu_trai_nhau_thi_giu_ca_hai_gia_tri(text: str) -> None:
    assert {q.value for q in parse_quantities(text)} == {Decimal(400_000), Decimal(500_000)}


@pytest.mark.parametrize("text", ["từ ba trăm đến năm trăm nghìn đồng", "300 - 500 nghìn đồng"])
def test_khoang_tien_giu_ca_hai_dau(text: str) -> None:
    assert [q.value for q in parse_quantities(text)] == [Decimal(300_000), Decimal(500_000)]


def test_so_viet_bang_chu_giu_dung_vi_tri_trong_nguyen_van() -> None:
    text = "Được hưởng năm trăm nghìn đồng (500.000 đồng) mỗi ngày."
    [amount] = parse_quantities(text)
    assert text[amount.start : amount.end] == amount.text == "năm trăm nghìn đồng (500.000 đồng)"


@pytest.mark.parametrize(
    ("text", "phrase"),
    [
        ("hưởng bốn trăm ngìn đồng mỗi ngày", "bốn trăm ngìn đồng"),
        ("hưởng vài trăm nghìn đồng mỗi ngày", "vài trăm nghìn đồng"),
        ("hưởng bốn trăm rưỡi nghìn đồng mỗi ngày", "bốn trăm rưỡi nghìn đồng"),
        ("hưởng hai trăm hai nghìn mỗi ngày", "hai trăm hai nghìn"),
        ("hưởng một triệu hai mỗi ngày", "một triệu hai"),
        ("hưởng 1 triệu 2/ngày", "1 triệu 2"),
        ("hưởng 5 trăm nghìn đồng mỗi ngày", "5 trăm nghìn đồng"),
        ("hưởng 400.000 đồng (bốn trăm ngìn đồng)", "bốn trăm ngìn đồng"),
    ],
)
def test_cum_tien_chua_doc_duoc_duoc_neu_ra_chu_khong_doan(text: str, phrase: str) -> None:
    assert unread_amounts(text) == (phrase,)
    assert not {q.value for q in parse_quantities(text)} - {Decimal(400_000)}


@pytest.mark.parametrize(
    "text",
    [
        "Hưởng 400.000 đồng mỗi ngày.",
        "Hưởng năm trăm nghìn đồng, trả trong 2 ngày.",
        "Thưởng 1 triệu hai lần mỗi năm.",
        "Nộp hồ sơ trước ngày 5 hằng tháng tại phòng Hành chính.",
        "Đồng nghiệp hỗ trợ nhau, đầu tư vào đào tạo.",
        "Tỷ lệ đạt một trăm phần trăm, mỗi năm một lần.",
        "Hàng triệu người dùng, hàng trăm nhân viên.",
        "Thứ hai và thứ tư hằng tuần.",
        "Mua hàng bán lẻ 2 lần mỗi tháng.",
    ],
)
def test_cau_khong_co_cum_tien_kho_doc(text: str) -> None:
    assert unread_amounts(text) == ()


def test_van_ban_lap_lai_so_bang_chu_khong_lam_treo_may() -> None:
    started = time.monotonic()
    parse_quantities("năm trăm nghìn " * 4_000)
    parse_quantities("một trăm (a " * 4_000)
    assert time.monotonic() - started < 5


@pytest.mark.parametrize(
    ("text", "phrase"),
    [
        ("hưởng bốn trăm năm nghìn mỗi ngày", "bốn trăm năm nghìn"),
        ("hưởng bốn trăm hai mươi năm nghìn đồng", "bốn trăm hai mươi năm nghìn đồng"),
        ("hưởng bốn đến năm trăm nghìn đồng", "bốn đến năm trăm nghìn đồng"),
        ("hưởng ba bốn trăm nghìn đồng", "ba bốn trăm nghìn đồng"),
        ("hưởng bốn năm trăm nghìn đồng", "bốn năm trăm nghìn đồng"),
        ("hưởng bốn, năm trăm nghìn đồng", "bốn, năm trăm nghìn đồng"),
        ("hưởng một triệu hai tiền ăn", "một triệu hai"),
        ("hưởng 1 triệu 2 vào lương", "1 triệu 2"),
        ("hưởng một triệu hai (tính theo tháng)", "một triệu hai"),
        ("hưởng hai triệu tư tiền ăn", "hai triệu tư"),
        ("hưởng một triệu mốt", "một triệu mốt"),
        ("hưởng 1 triệu 200", "1 triệu 200"),
        ("hưởng 2 triệu lẻ 5", "2 triệu lẻ 5"),
        ("hưởng năm trăm mỗi ngày", "năm trăm"),
        ("hưởng bốn trăm hai mỗi ngày", "bốn trăm hai"),
        ("hỗ trợ một triệu năm trăm cho nhân viên", "một triệu năm trăm"),
        ("hỗ trợ một triệu hai trăm năm mươi cho nhân viên", "một triệu hai trăm năm mươi"),
        ("hỗ trợ 1 triệu năm trăm cho nhân viên", "1 triệu năm trăm"),
        ("hỗ trợ một triệu năm cho nhân viên", "một triệu năm"),
        ("hỗ trợ 1 triệu 500.000 cho nhân viên", "1 triệu 500.000"),
        ("hỗ trợ hai nghìn sáu cho nhân viên", "hai nghìn sáu"),
        ("hỗ trợ bốn trăm cho nhân viên", "bốn trăm"),
        ("hỗ trợ hai trăm lẻ năm cho nhân viên", "hai trăm lẻ năm"),
        ("hưởng ba hay bốn trăm nghìn đồng", "ba hay bốn trăm nghìn đồng"),
        ("từ ba trăm lên bốn trăm nghìn đồng", "ba trăm lên bốn trăm nghìn đồng"),
        ("ba cho đến bốn trăm nghìn đồng", "ba cho đến bốn trăm nghìn đồng"),
        ("3 hay bốn trăm nghìn đồng", "3 hay bốn trăm nghìn đồng"),
        ("400.000 hoặc năm trăm nghìn đồng", "400.000 hoặc năm trăm nghìn đồng"),
        ("400.000 hoặc 500.000 đồng", "400.000 hoặc 500.000 đồng"),
        ("dăm bảy trăm nghìn đồng", "dăm bảy trăm nghìn đồng"),
        ("không phẩy năm triệu đồng", "không phẩy năm triệu đồng"),
        ("hưởng hai mươi, ba mươi nghìn đồng", "hai mươi, ba mươi nghìn đồng"),
    ],
)
def test_khong_doc_mot_phan_cua_cum_so(text: str, phrase: str) -> None:
    assert unread_amounts(text) == (phrase,)
    assert parse_quantities(text) == ()


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("một triệu rưởi", "1,5 triệu đồng"),
        ("bốn trăm nghìn năm trăm đồng", "400.500 đồng"),
        ("400.000 (bốn trăm nghìn đồng)", "400.000 đồng"),
        ("400.000 (Bốn trăm nghìn đồng chẵn)", "400.000 đồng"),
        ("400.000 đồng (bằng chữ: bốn trăm nghìn đồng)", "400.000 đồng"),
        ("400.000 (bằng chữ: bốn trăm nghìn) đồng", "400.000 đồng"),
        ("năm trăm nghìn Việt Nam đồng", "500.000 đồng"),
        ("mỗi năm hai trăm nghìn đồng", "200.000 đồng/năm"),
        ("một năm sáu trăm nghìn đồng", "một năm 600.000 đồng"),
        ("thứ hai ba trăm nghìn đồng", "300.000 đồng"),
    ],
)
def test_cach_viet_trong_hop_dong(left: str, right: str) -> None:
    assert parse_quantities(left) == parse_quantities(right) != ()
    assert unread_amounts(left) == ()


def test_chu_trong_ngoac_trai_voi_so_hoac_khong_doc_duoc() -> None:
    different = parse_quantities("400.000 (bằng chữ: năm trăm nghìn) đồng")
    assert {q.value for q in different} == {Decimal(400_000), Decimal(500_000)}
    assert unread_amounts("400.000 (năm trăm ngìn) đồng") == ("năm trăm ngìn",)


def test_khoang_tien_hang_chuc_giu_ca_hai_dau() -> None:
    values = [q.value for q in parse_quantities("hai mươi đến ba mươi nghìn đồng")]
    assert values == [Decimal(20_000), Decimal(30_000)]


def test_khoang_tien_co_dau_duoi_viet_day_du() -> None:
    values = [q.value for q in parse_quantities("từ 300.000 đến năm trăm nghìn đồng")]
    assert values == [Decimal(300_000), Decimal(500_000)]


@pytest.mark.parametrize(
    "text",
    [
        "Trả vào ngày hai mươi lăm hằng tháng.",
        "Nộp hồ sơ vào ngày hai mươi hằng tháng.",
        "Áp dụng từ hai mươi tuổi, theo Điều hai mươi mốt.",
        "Có hơn một trăm chi nhánh, mở cửa hai mươi tư trên hai mươi tư.",
        "Đi từ một trăm ki-lô-mét hoặc một trăm cây số.",
        "Hàng chục nghìn lượt truy cập.",
        "Thưởng 1 triệu hai bên thỏa thuận.",
        "Thưởng 1 triệu năm đầu, 2 triệu năm 2027.",
        "Từ một triệu 1.200.000 đồng.",
    ],
)
def test_so_bang_chu_thong_thuong_khong_bi_coi_la_tien(text: str) -> None:
    assert unread_amounts(text) == ()


@pytest.mark.parametrize("text", ["400.000đ-500.000đ", "400k-500k", "400.000đ/500.000đ"])
def test_hai_muc_viet_lien_deu_duoc_doc(text: str) -> None:
    assert [q.value for q in parse_quantities(text)] == [Decimal(400_000), Decimal(500_000)]


def test_so_dau_dong_sau_khong_dinh_vao_muc_tien() -> None:
    text = "Phụ cấp mỗi tháng là 2 triệu\n2. Hồ sơ gồm vé xe."
    assert [q.value for q in parse_quantities(text)] == [Decimal(2_000_000)]
    assert unread_amounts(text) == ()


@pytest.mark.parametrize(
    "text",
    [
        "1.000.000 (số tiền bằng chữ: Một triệu đồng) mỗi tháng",
        "1.000.000 đồng, làm tròn đến nghìn đồng",
        "Phụ cấp ăn (đơn vị: nghìn đồng) do kế toán chi",
        "nhóm một, một triệu đồng",
        "bậc hai - một triệu đồng",
        "hạng ba một triệu đồng",
        "thưởng 2 triệu năm mươi người",
    ],
)
def test_cach_viet_ro_rang_khong_bi_hoi(text: str) -> None:
    assert unread_amounts(text) == ()
