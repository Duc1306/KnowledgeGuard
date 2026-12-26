from collections.abc import Callable
from dataclasses import replace
from datetime import date

import pytest

from knowledgeguard.models import Chunk, DocStatus, DocVersion, JudgeInput, Label, Verdict
from knowledgeguard.verify import caution, check, check_label

SOURCE = Chunk("CS-02", "v1", "Mục 1", "Mục 1. Gửi xe", "Nhân viên được hỗ trợ gửi xe 150.000 đồng/tháng.")
TARGET = Chunk("ST-01", "v1", "Mục 5", "Mục 5. Gửi xe", "Nhân viên nhận tiền gửi xe 100.000 đồng/tháng.")
FIXED = "Nhân viên nhận tiền gửi xe 0,15 triệu đồng mỗi tháng."
STALE = Verdict(Label.STALE, "Mức cũ", proposed_text=FIXED)


def make_pair() -> JudgeInput:
    source_doc = DocVersion(
        "CS-02", "v1", "Chính sách gửi xe", "HR", DocStatus.PUBLISHED, date(2027, 1, 1), supersedes="CS-01"
    )
    target_doc = DocVersion("ST-01", "v1", "Sổ tay", "Chủ sổ tay", DocStatus.PUBLISHED, date(2025, 1, 1))
    return JudgeInput(SOURCE, source_doc, TARGET, target_doc, date(2027, 1, 4))


def store(*chunks: Chunk) -> Callable[[str], Chunk | None]:
    return {chunk.chunk_id: chunk for chunk in chunks}.get


LOOKUP = store(SOURCE, TARGET)


@pytest.mark.parametrize(
    "verdict",
    [
        STALE,
        Verdict(Label.CONFLICT, "Khác mức", proposed_text=FIXED),
        Verdict(Label.CONFLICT, "Hai văn bản cùng cấp"),
        Verdict(Label.COMPATIBLE, "Khác phạm vi"),
        Verdict(Label.NEEDS_REVIEW, "Thiếu nhóm", question="Áp dụng cho ai?", ask="Chủ sổ tay"),
    ],
)
def test_ket_luan_hop_le_khong_co_van_de(verdict: Verdict) -> None:
    assert check(verdict, make_pair(), LOOKUP) == ()


@pytest.mark.parametrize("field", ["source", "target"])
def test_trich_dan_bia_bi_phat_hien(field: str) -> None:
    pair = make_pair()
    forged = replace(getattr(pair, field), quote="Nhân viên được gửi xe miễn phí.")
    problems = check(Verdict(Label.COMPATIBLE, "ổn"), replace(pair, **{field: forged}), LOOKUP)
    assert len(problems) == 1
    assert "không khớp nguyên văn" in problems[0]


def test_doan_khong_co_trong_kho_bi_phat_hien() -> None:
    problems = check(Verdict(Label.COMPATIBLE, "ổn"), make_pair(), store(SOURCE))
    assert len(problems) == 1
    assert f"{TARGET.doc_id}, {TARGET.locator}" in problems[0]
    assert TARGET.chunk_id not in problems[0]


@pytest.mark.parametrize("label", [Label.STALE, Label.CONFLICT])
def test_khong_canh_bao_khi_nguon_chua_hieu_luc_hoac_dich_da_het_han(label: Label) -> None:
    pair = make_pair()
    early = replace(pair, as_of=date(2026, 12, 31))
    expired = replace(pair, target_doc=replace(pair.target_doc, effective_to=date(2027, 1, 3)))
    for bad in (early, expired):
        assert len(check(Verdict(label, "Khác mức"), bad, LOOKUP)) == 1
        assert check(Verdict(Label.COMPATIBLE, "Khác thời gian"), bad, LOOKUP) == ()


def test_stale_thieu_bang_chung_thay_the_chi_bi_nhac_khong_bi_khoa() -> None:
    pair = make_pair()
    no_evidence = replace(pair, source_doc=replace(pair.source_doc, supersedes=None))
    old = Chunk("CS-02", "v0", "Mục 1", "Mục 1", "Nhân viên được hỗ trợ gửi xe 100.000 đồng/tháng.")
    assert check(STALE, no_evidence, LOOKUP) == ()
    assert "chưa ghi" in (caution(STALE, no_evidence) or "")
    assert caution(STALE, pair) is None
    assert caution(STALE, replace(no_evidence, superseded=old)) is None
    assert caution(Verdict(Label.CONFLICT, "Khác mức"), no_evidence) is None


def test_needs_review_can_cau_hoi_va_nguoi_xac_nhan() -> None:
    assert len(check(Verdict(Label.NEEDS_REVIEW, "Thiếu", question=" "), make_pair(), LOOKUP)) == 2


@pytest.mark.parametrize(
    "proposed",
    [
        TARGET.quote,
        "  ",
        "Nhân viên nhận tiền gửi xe.",
        "Nhân viên nhận tiền gửi xe 120.000 đồng/tháng.",
        "Nhân viên nhận 150.000 đồng/tháng, trước đây là 100 nghìn mỗi tháng.",
    ],
)
def test_ban_sua_sai_gia_tri_bi_chan(proposed: str) -> None:
    assert len(check(replace(STALE, proposed_text=proposed), make_pair(), LOOKUP)) == 1


def test_ban_sua_khong_di_kem_nhan_tuong_thich() -> None:
    assert len(check(Verdict(Label.COMPATIBLE, "ổn", proposed_text=FIXED), make_pair(), LOOKUP)) == 1


HUE = "Nhân viên tại Huế nhận tiền gửi xe {} đồng/tháng."
DA_LAT = "Nhân viên tại Đà Lạt nhận tiền gửi xe {} đồng/tháng."


def problems_of(proposed: str, target: str, source: str) -> tuple[str, ...]:
    pair = make_pair()
    pair = replace(pair, source=replace(pair.source, quote=source), target=replace(pair.target, quote=target))
    lookup = store(pair.source, pair.target)
    return check(replace(STALE, proposed_text=proposed), pair, lookup)


@pytest.mark.parametrize(
    "source",
    [HUE.format("150.000"), f"{HUE.format('150.000')} {DA_LAT.format('100.000')}"],
)
def test_ban_sua_giu_nguyen_muc_cua_nhom_khac_la_hop_le(source: str) -> None:
    target = f"{HUE.format('100.000')} {DA_LAT.format('100.000')}"
    kept = f"{HUE.format('150.000')} {DA_LAT.format('100.000')}"
    assert problems_of(kept, target, source) == ()
    merged = "Tiền gửi xe: nhân viên tại Huế nhận 150.000 đồng/tháng, tại Đà Lạt nhận 100.000 đồng/tháng."
    assert problems_of(merged, target, source) == ()


@pytest.mark.parametrize(
    "proposed",
    [
        f"{HUE.format('150.000')} {DA_LAT.format('150.000')}",
        HUE.format("150.000"),
        f"{HUE.format('100.000')} {DA_LAT.format('150.000')}",
        f"{HUE.format('100.000')} {DA_LAT.format('100.000')} Áp dụng từ năm 2027.",
        f"{HUE.format('150.000')} {HUE.format('100.000')} {DA_LAT.format('100.000')}",
    ],
)
def test_ban_sua_dung_den_muc_cua_nhom_khac_bi_chan(proposed: str) -> None:
    target = f"{HUE.format('100.000')} {DA_LAT.format('100.000')}"
    assert problems_of(proposed, target, HUE.format("150.000")) != ()


def test_ban_sua_chi_can_gia_tri_cua_quy_dinh_lien_quan() -> None:
    source = "Nhân viên được nghỉ phép 15 ngày mỗi năm, chuyển sang năm sau tối đa 3 ngày."
    target = "Nhân viên được chuyển tối đa 5 ngày phép sang năm sau."
    assert problems_of(target.replace("5", "3"), target, source) == ()
    assert problems_of(target.replace("5", "4"), target, source) != ()


def pair_of(source: str, target: str) -> JudgeInput:
    pair = make_pair()
    return replace(pair, source=replace(pair.source, quote=source), target=replace(pair.target, quote=target))


def problems_with(verdict: Verdict, pair: JudgeInput) -> tuple[str, ...]:
    return check(verdict, pair, store(pair.source, pair.target)) + check_label(verdict, pair)


@pytest.mark.parametrize("label", [Label.STALE, Label.CONFLICT])
@pytest.mark.parametrize(
    "target",
    [
        "Nhân viên được hỗ trợ gửi xe 0,15 triệu đồng mỗi tháng.",
        "Mỗi tháng nhân viên nhận hỗ trợ gửi xe 150 nghìn đồng.",
    ],
)
def test_bao_trai_nhau_khi_hai_muc_bang_nhau_sau_quy_doi_bi_khoa(label: Label, target: str) -> None:
    [problem] = problems_with(Verdict(label, "Khác mức"), pair_of(SOURCE.quote, target))
    assert "sau khi quy đổi" in problem


@pytest.mark.parametrize(
    ("source", "target"),
    [
        ("Nhân viên phải báo trước 3 ngày.", "Nhân viên không phải báo trước 3 ngày."),
        ("Nộp đơn trước 3 ngày.", "Nộp đơn sau 3 ngày."),
        ("Nghỉ tối đa 2 ngày.", "Nghỉ tối thiểu 2 ngày."),
        ("Theo CS-02, gửi xe 150.000 đồng/tháng.", "Theo CS-01, gửi xe 150.000 đồng/tháng."),
        ("Quản lý duyệt đơn trong 2 ngày.", "Kế toán duyệt đơn trong 2 ngày."),
        ("Huế 2 ngày, Đà Lạt 3 ngày.", "Huế 3 ngày, Đà Lạt 2 ngày."),
        ("Gửi xe 150.000 đồng/tháng.", "Gửi xe 150.000 đồng/ngày."),
        ("Gửi xe 150.000 đồng/tháng.", "Gửi xe 150.000 đồng/tháng, phải nộp vé."),
    ],
)
def test_bao_trai_nhau_khong_bi_khoa_khi_con_khac_nhau_o_cho_khac(source: str, target: str) -> None:
    assert problems_with(Verdict(Label.CONFLICT, "Trái nhau"), pair_of(source, target)) == ()


COMPATIBLE = Verdict(Label.COMPATIBLE, "Hai mức như nhau")


def test_bao_phu_hop_khi_cung_pham_vi_ma_khac_muc_bi_phat_hien() -> None:
    [problem] = problems_with(COMPATIBLE, pair_of(SOURCE.quote, SOURCE.quote.replace("150", "100")))
    assert "150.000 đồng/tháng" in problem and "100.000 đồng/tháng" in problem


@pytest.mark.parametrize(
    ("source", "target"),
    [
        (HUE.format("150.000"), DA_LAT.format("100.000")),
        (HUE.format("150.000"), HUE.format("0,15 triệu")),
        ("Nhân viên được hỗ trợ gửi xe 150.000 đồng/tháng.", "Nhân viên được nghỉ cưới 3 ngày."),
    ],
)
def test_bao_phu_hop_dung_thi_khong_bi_chan(source: str, target: str) -> None:
    assert problems_with(COMPATIBLE, pair_of(source, target)) == ()


def test_bao_phu_hop_nho_ngoai_le_trong_ngu_canh_khong_bi_chan() -> None:
    pair = pair_of("Nhân viên nhận tiền gửi xe 150.000 đồng/tháng.", HUE.format("100.000"))
    exception = Chunk("CS-02", "v1", "Mục 9", "Mục 9. Ngoại lệ", "Nhân viên tại Huế có mức riêng.")
    assert problems_with(COMPATIBLE, pair) != ()
    assert problems_with(COMPATIBLE, replace(pair, context=(exception,))) == ()


@pytest.mark.parametrize("field", ["source_quote", "target_quote"])
def test_cau_can_cu_khong_co_trong_doan_bi_khoa(field: str) -> None:
    quoted = replace(STALE, source_quote=SOURCE.quote, target_quote=TARGET.quote)
    assert check(quoted, make_pair(), LOOKUP) == ()
    [problem] = check(replace(quoted, **{field: "Gửi xe 300.000 đồng/tháng."}), make_pair(), LOOKUP)
    assert "Câu làm căn cứ" in problem


def test_cau_can_cu_chi_duoc_khac_o_khoang_trang() -> None:
    pair = pair_of("Gửi xe:\n- Mức   150.000 đồng/tháng.", TARGET.quote)
    quoted = replace(STALE, source_quote="Gửi xe: - Mức 150.000 đồng/tháng.", target_quote=TARGET.quote)
    assert problems_with(quoted, pair) == ()
    assert problems_with(replace(quoted, source_quote="gửi xe: mức 150.000 đồng/tháng."), pair) != ()


def test_muc_tien_truoc_dong_danh_so_van_duoc_kiem_cheo() -> None:
    """Số thứ tự ở dòng dưới từng bị ghép vào mức tiền, làm bước này bị bỏ qua."""
    source = replace(SOURCE, quote="Nhân viên được hỗ trợ gửi xe mỗi tháng là 1 triệu đồng.")
    target = replace(TARGET, quote="Nhân viên nhận tiền gửi xe mỗi tháng là 2 triệu\n2. Hồ sơ gồm vé xe.")
    problems = check_label(
        Verdict(Label.COMPATIBLE, "ổn"), replace(make_pair(), source=source, target=target)
    )
    assert len(problems) == 1 and "trái với kết quả so mức" in problems[0]
