import unicodedata

import pytest

from knowledgeguard.privacy import mask, mask_all, restore


@pytest.mark.parametrize(
    "secret",
    [
        "lan.nguyen@congty.com.vn",
        "0912345678",
        "0912.345.678",
        "0912 345 678",
        "+84 912 345 678",
        "024 3825 1234",
        "123456789",
        "001099012345",
        "001 099 012 345",
        "19001234567890",
        "9704 3612 3456 7890",
    ],
)
def test_che_va_khoi_phuc_thong_tin_ca_nhan(secret: str) -> None:
    text = f"Liên hệ {secret}, trong giờ làm việc.\n{secret}"
    masked, mapping = mask(text)
    assert secret not in masked
    assert not any(part in masked for part in secret.replace("@", " ").split())
    assert len(mapping) == 1
    assert restore(masked, mapping) == text


@pytest.mark.parametrize(
    ("text", "masked"),
    [
        ("ĐT.0912345678", "ĐT.[SDT_1]"),
        ("ĐT0912345678", "ĐT[SDT_1]"),
        ("ĐT.0912.345.678", "ĐT.[SDT_1]"),
        ("ĐT: 84.912.345.678", "ĐT: [SDT_1]"),
        ("gọi 0912345678 đ/c An", "gọi [SDT_1] đ/c An"),
        ("SĐT 0912345678,0987654321", "SĐT [SDT_1],[SDT_2]"),
        ("CCCD 001.099.012.345", "CCCD [GIAY_TO_1]"),
        ("CCCD001099012345", "CCCD[GIAY_TO_1]"),
        ("CMND 012.345.678", "CMND [GIAY_TO_1]"),
        ("CMND 012 345 678", "CMND [GIAY_TO_1]"),
        ("CMND 123.456.789", "CMND [GIAY_TO_1]"),
        ("CMND: 123456789 đ/c An", "CMND: [GIAY_TO_1] đ/c An"),
        (
            "căn cước công dân của chị Lan là 079.300.001.234.",
            "căn cước công dân của chị Lan là [GIAY_TO_1].",
        ),
        ("số hộ chiếu c1234567", "số hộ chiếu [GIAY_TO_1]"),
        ("Passport: p12345678", "Passport: [GIAY_TO_1]"),
        ("Hai số 012.345.678 và 001.099.012.345", "Hai số [GIAY_TO_1] và [GIAY_TO_2]"),
    ],
)
def test_che_cac_cach_viet_thuong_gap(text: str, masked: str) -> None:
    result, mapping = mask(text)
    assert result == masked
    assert restore(result, mapping) == text


@pytest.mark.parametrize("number", ["0912345678", "012345678", "001099012345", "0011001234567"])
def test_day_so_viet_lien_bat_dau_bang_0_khong_phai_so_tien(number: str) -> None:
    for text in (f"{number} đồng", f"{number}đ", f"{number}%", f"TK{number}"):
        assert number not in mask(text)[0]


def test_che_ca_hai_so_viet_lien_bang_dau_gach() -> None:
    assert mask("Gọi 0912345678/0987654321 hoặc 0911111111-0922222222")[0] == (
        "Gọi [SDT_1]/[SDT_2] hoặc [SDT_3]-[SDT_4]"
    )


def test_so_tai_khoan_ngan_duoc_che_khi_co_tu_khoa() -> None:
    masked, mapping = mask("Số tài khoản: 12345678 tại ngân hàng")
    assert masked == "Số tài khoản: [TAI_KHOAN_1] tại ngân hàng"
    assert mapping == {"[TAI_KHOAN_1]": "12345678"}


@pytest.mark.parametrize(
    "text",
    [
        "Phụ cấp 400.000 đồng/ngày, tối đa 84.000.000.000 đồng.",
        "Ngân sách 400000000 đồng hoặc 400.000.000",
        "Từ 01/01/2027 đến 2027-12-31, xem Mục 4.2 và Điều 12.3.1.",
        "Lệ phí hộ chiếu 100.000.000 đồng, hỗ trợ 120000000 đ/người/năm.",
        "Chuyển vào tài khoản công ty 1.050.000.000 trong tháng.",
        "Họp ngày 08-12-2026 10 giờ, nghỉ từ 05.12.2026 15 ngày.",
        "Chính sách AB-01-2027 cho 36 tháng, 0,4 triệu đồng.",
    ],
)
def test_khong_che_so_tien_ngay_thang_so_dieu_khoan(text: str) -> None:
    assert mask(text) == (text, {})


def test_nhan_co_san_trong_van_ban_khong_bi_nham() -> None:
    text = "Mẫu [EMAIL_1] gửi tới a@b.vn"
    masked, mapping = mask(text)
    assert mapping == {"[EMAIL_2]": "a@b.vn"}
    assert restore(masked, mapping) == text


@pytest.mark.parametrize(
    ("text", "masked"),
    [
        ("Liên hệ 0912\u00a0345\u00a0678 để hỏi", "Liên hệ [SDT_1] để hỏi"),
        ("Liên hệ 0912\u200b345\u202f678 để hỏi", "Liên hệ [SDT_1] để hỏi"),
        ("ĐT: 0912\u2013345\u2013678", "ĐT: [SDT_1]"),
        ("ĐT: 0912 \u2013 345 \u2013 678", "ĐT: [SDT_1]"),
        ("Máy bàn 024  3826  1234", "Máy bàn [SDT_1]"),
        ("0987/654/321 gặp chị Hoa", "[SDT_1] gặp chị Hoa"),
        ("Gọi +84 (0) 987 654 321", "Gọi [SDT_1]"),
        ("Gọi (+84)(0)987654321", "Gọi [SDT_1]"),
        ("Gọi 0084 987 654 321", "Gọi [SDT_1]"),
        ("CCCD 001\u00a0099\u00a0012\u00a0345", "CCCD [GIAY_TO_1]"),
        ("CMND 212/345/678", "CMND [GIAY_TO_1]"),
        ("CCCD 001099012345 / 0912345678", "CCCD [GIAY_TO_1] / [SDT_1]"),
        ("Số TK 1903 4567 8901 23 tại ngân hàng", "Số TK [TAI_KHOAN_1] tại ngân hàng"),
        ("STK:\n0071\u20130012\u20133456\u20137", "STK:\n[TAI_KHOAN_1]"),
    ],
)
def test_che_so_viet_voi_dau_cach_la(text: str, masked: str) -> None:
    result, mapping = mask(text)
    assert result == masked
    assert restore(result, mapping) == text


@pytest.mark.parametrize(
    ("text", "masked"),
    [
        ("CMND 212345678 đồng chí Lan", "CMND [GIAY_TO_1] đồng chí Lan"),
        ("CCCD 212345678901 đồng nghiệp Minh", "CCCD [GIAY_TO_1] đồng nghiệp Minh"),
        ("Mã định danh cá nhân 0010 9901 2345", "Mã định danh cá nhân [GIAY_TO_1]"),
        ("Mã số của anh Bình: 0010 9901 2345", "Mã số của anh Bình: [GIAY_TO_1]"),
        ("CCCD\n2010 9901 2345", "CCCD\n[GIAY_TO_1]"),
        ("Hộ chiếu số:\r\n  b 7654321", "Hộ chiếu số:\r\n  [GIAY_TO_1]"),
        (
            "Số CMND của chị Hoa thuộc phòng kế toán chi nhánh Cần Thơ là 212 345 678.",
            "Số CMND của chị Hoa thuộc phòng kế toán chi nhánh Cần Thơ là [GIAY_TO_1].",
        ),
    ],
)
def test_che_giay_to_dung_xa_tu_khoa(text: str, masked: str) -> None:
    result, mapping = mask(text)
    assert result == masked
    assert restore(result, mapping) == text


@pytest.mark.parametrize(
    "address",
    ["hoa.le(at)vsf.vn", "hoa.le [at] vsf [dot] vn", "hoa.le @vsf.vn", "hoa.le@ vsf.vn", "hoa.le@noibo"],
)
def test_che_email_viet_tranh(address: str) -> None:
    text = f"Gửi về {address} trước thứ Sáu"
    masked, mapping = mask(text)
    assert masked == "Gửi về [EMAIL_1] trước thứ Sáu"
    assert restore(masked, mapping) == text


def test_tu_khoa_viet_bang_chu_dang_to_hop_van_duoc_nhan_ra() -> None:
    text = unicodedata.normalize("NFD", "Số căn cước của chị Hoa: 212 345 678, gửi trước thứ Sáu")
    masked, mapping = mask(text)
    assert unicodedata.normalize("NFC", masked) == "Số căn cước của chị Hoa: [GIAY_TO_1], gửi trước thứ Sáu"
    assert restore(masked, mapping) == text


@pytest.mark.parametrize(
    "text",
    [
        "Theo Nghị định 293/2025/NĐ-CP và Thông tư 08/2025/TT-BNV, từ 03/2027 – 05/2028.",
        "Nghỉ từ 03-05/08/2027, 05/03 – 08/2027 và 03/05/2027 15 ngày.",
        "Nghỉ từ 03/08/2027 – 05/08/2027 hoặc từ 30/04 – 03/05/2027.",
        "Bậc 05 – 10.000.000 đồng, bậc 06 – 12\u00a0500\u00a0000 đồng.",
        "Phụ cấp 1.500.000\u00a0đồng/tháng, mức 3.000.000 – 5.000.000 đồng, 25 000 000 VNĐ.",
        "Nhân viên nộp bản sao căn cước công dân khi nhận việc.\nQuỹ hỗ trợ là 400.000.000 mỗi năm.",
        "Hạch toán TK 334 338 và TK 6421, Điều 12.3.1, khoản 2 Điều 90/2019.",
        "Hotline nghỉ từ 03-05/08/2027, mở lại lúc 08:30 - 17:30.",
    ],
)
def test_so_can_cho_doi_chieu_van_doc_duoc(text: str) -> None:
    assert mask(text) == (text, {})


def test_nhieu_van_ban_dung_chung_bang_nhan() -> None:
    texts = ["Gọi 0912345678", "Email\x1elan@vsf.vn", "0912345678 hoặc [SDT_1]"]
    masked, mapping = mask_all(texts)
    assert masked == ["Gọi [SDT_2]", "Email\x1e[EMAIL_1]", "[SDT_2] hoặc [SDT_1]"]
    assert [restore(text, mapping) for text in masked] == texts


@pytest.mark.parametrize(
    "text, secret",
    [
        ("Gọi 0912\t345\t678 khi cần", "0912\t345\t678"),
        ("Gọi 0912, 345, 678 khi cần", "0912, 345, 678"),
        ("CMND cấp năm 2015 212 345 678", "212 345 678"),
        ("Chuyển vào 1903 4567 8901 23 trước thứ Sáu", "1903 4567 8901 23"),
        ("Vietcombank 0071 0012 3456 7", "0071 0012 3456 7"),
    ],
)
def test_so_bi_tach_bat_thuong_van_duoc_che_tron(text: str, secret: str) -> None:
    masked, mapping = mask(text)
    assert list(mapping.values()) == [secret]
    assert not any(part in masked for part in secret.replace(",", "").split())
    assert restore(masked, mapping) == text


@pytest.mark.parametrize(
    "text",
    [
        "Ngân sách các năm 2024 2025 2026 2027",
        "| 2024 | 2025 | 2026 |\n| 0,5 | 345 | 678 |",
        "Mức 0, 300, 400 và 500 nghìn đồng",
        "CMND cấp từ năm 2015, lệ phí 300 000 đồng",
    ],
)
def test_day_so_binh_thuong_khong_bi_che(text: str) -> None:
    assert mask(text) == (text, {})


@pytest.mark.parametrize(
    ("text", "masked"),
    [
        ("Gọi 0912 345\n678 khi cần", "Gọi [SDT_1] khi cần"),
        ("SĐT: 091\n  2345678", "SĐT: [SDT_1]"),
        ("Gọi +84 912\n345 678", "Gọi [SDT_1]"),
        ("CCCD 001 099 012\n345", "CCCD [GIAY_TO_1]"),
        ("CMND 212 345\n678", "CMND [GIAY_TO_1]"),
        ("Mã nhân viên: NV00123", "Mã nhân viên: [MA_NV_1]"),
        ("MNV 1234 và NV00456", "MNV [MA_NV_1] và [MA_NV_2]"),
        ("Lương của chị Lan là 25.000.000 đồng/tháng.", "Lương của chị Lan là [LUONG_1] đồng/tháng."),
        ("Anh Nam hưởng lương 30 triệu đồng", "Anh Nam hưởng lương [LUONG_1] triệu đồng"),
        ("Nguyễn Văn An, lương 25,5 triệu", "Nguyễn Văn An, lương [LUONG_1] triệu"),
        ("Mức lương của ông Bình: 18.000.000", "Mức lương của ông Bình: [LUONG_1]"),
    ],
)
def test_che_so_bi_ngat_dong_ma_nhan_vien_va_luong_ca_nhan(text: str, masked: str) -> None:
    result, mapping = mask(text)
    assert result == masked
    assert restore(result, mapping) == text


@pytest.mark.parametrize(
    "text",
    [
        "Làm việc từ xa tối đa 2 ngày/tuần, phụ cấp 400.000 đồng/ngày.",
        "Phòng 0912\n200.000 đồng/ngày",
        "Bậc lương\n03\n50\n10\n20\n12",
        "Lương thử việc bằng 85% lương chính thức, tối thiểu 5.310.000 đồng/tháng.",
        "Mức lương tối thiểu cho Hồ Chí Minh là 5.310.000 đồng/tháng.",
        "Nhân viên tại chi nhánh Bà Triệu có lương vùng 5.310.000 đồng.",
        "Mã nhân viên gồm 6 chữ số và được cấp trong 100 ngày.",
        "Lương của chị Lan không gồm công tác phí 400.000 đồng/ngày.",
    ],
)
def test_muc_chinh_sach_khong_bi_che_nham_la_luong_hay_ma_nhan_vien(text: str) -> None:
    assert mask(text) == (text, {})


def test_so_bi_ngat_khong_ghep_hai_van_ban() -> None:
    texts = ["Gọi 0912 345", "678 người"]
    assert mask_all(texts) == (texts, {})


def test_loai_khong_nhan_ra_duoc() -> None:
    """Ghi lại giới hạn đã biết. Tài liệu có nội dung này phải được đánh dấu không gửi ra ngoài."""
    text = "Nguyễn Văn An, sinh ở Huế | 25.000.000"
    assert mask(text) == (text, {})
