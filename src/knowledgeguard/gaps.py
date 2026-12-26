"""Phân loại phần của file gốc mà bộ đọc bỏ qua.

Quy tắc mức ảnh hưởng: phần bị bỏ mà người đọc file vẫn thấy và có thể nêu quy định, phạm vi hay hiệu lực thì
`matters` là True. Phần khác chỉ được ghi lại cho người xem biết: ảnh nhỏ hoặc trang trí, ảnh dưới lớp chữ đã
đọc, chữ ẩn, bình luận, chữ ký số, và đầu trang hay chân trang chỉ có số trang hoặc tên tài liệu.
"""

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import replace

from knowledgeguard.models import Gap, GapKind

MAX_EXCERPT = 160
MAX_PLACES = 8  # số vị trí được kể tên trong một câu
# Ảnh hẹp hoặc thấp hơn cỡ này thường là logo hay hình trang trí, không đủ chỗ cho một bảng quy định.
READABLE_IMAGE_CM = (6.0, 2.0)
SCAN_SHARE = 0.5  # ảnh phủ từ nửa trang trở lên thì trang có thể là bản scan
OCR_TEXT_LENGTH = 200  # trang scan có ít chữ hơn mức này thì lớp chữ chỉ là dấu của máy quét

NOTE = Gap(GapKind.NOTE, "Chú thích cuối trang hoặc cuối tài liệu chưa được đọc.", True)
EMBEDDED = Gap(GapKind.EMBEDDED, "Bảng tính hoặc file nhúng chưa được đọc.", True)
CHART = Gap(GapKind.CHART, "Biểu đồ hoặc sơ đồ chưa được đọc.", True)
HIDDEN_TEXT = Gap(GapKind.HIDDEN_TEXT, "Chữ ẩn trong file đã bị bỏ qua.", False)
PAGE = Gap(GapKind.PAGE, "Trang không có chữ đọc được, thường là ảnh scan.", True)
SYMBOL = Gap(GapKind.SYMBOL, "Ký hiệu đặc biệt hoặc ô đánh dấu chưa được đọc.", True)
EQUATION = Gap(GapKind.EQUATION, "Công thức bị đọc thành một dòng, có thể sai phân số hoặc số mũ.", True)
COMMENT = Gap(GapKind.COMMENT, "Bình luận chưa được đọc.", False)
FILLED = Gap(GapKind.ANNOTATION, "Ô đã điền, con dấu hoặc chữ gõ thêm lên PDF chưa được đọc.", True)
SIGNATURE = Gap(GapKind.ANNOTATION, "Chữ ký số chưa được đọc.", False)
HTML_TABLE = Gap(GapKind.TABLE, "Bảng viết bằng HTML chưa được đọc thành từng dòng.", True)
OTHER = Gap(GapKind.OTHER, "Có chữ nằm trong cấu trúc chưa được hỗ trợ nên chưa được đọc.", True)
FONT = Gap(
    GapKind.FONT, "Chữ có thể gõ bằng phông cũ TCVN3 hoặc VNI, nội dung đọc ra có thể sai ký tự.", True
)
TABLE = Gap(GapKind.TABLE, "Bảng chưa dựng lại được chắc chắn, con số có thể nằm sai hàng hoặc cột.", True)
SPLIT_ROW = Gap(GapKind.TABLE, "Một hàng của bảng bị ngắt giữa hai trang nên có thể thiếu ô.", True)
UNCHECKED_PAGE = Gap(
    GapKind.OTHER, "Chưa kiểm tra được bảng, chữ gạch ngang và phông cũ vì trang có cấu trúc lạ.", True
)
STRUCK_LEFT = Gap(GapKind.STRUCK, "Có chữ gạch ngang nhưng chưa tách ra được, nên vẫn được đọc.", True)
STRUCK_MARK = Gap(
    GapKind.STRUCK, "Có chữ bị gạch bằng công cụ ghi chú của PDF nhưng vẫn được đọc như còn hiệu lực.", True
)
OCR = Gap(GapKind.OCR, "Trang ảnh được đọc bằng OCR, chữ và con số có thể sai.", True)
OCR_FAILED = Gap(GapKind.PAGE, "Trang ảnh chưa đọc được, OCR trên máy không nhận ra chữ.", True)
SCAN = Gap(GapKind.IMAGE, "Trang gần như chỉ có ảnh, phần chữ đọc được rất ít.", True)
_SCAN_WITH_TEXT = Gap(GapKind.IMAGE, "Ảnh phủ trang chưa được đọc, chỉ lớp chữ đi kèm được đọc.", False)
_IMAGE = Gap(GapKind.IMAGE, "Hình ảnh chưa được đọc. Nếu quy định nằm trong ảnh, hãy gõ lại thành chữ.", True)
_SMALL_IMAGE = Gap(GapKind.IMAGE, "Ảnh nhỏ hoặc ảnh trang trí chưa được đọc.", False)

# Phần còn lại của đầu trang sau khi bỏ tên tài liệu, ví dụ "trang 1/5", "page 2 of 9" hay "iv".
_PAGE_NUMBER = re.compile(
    r"(?:(?:trang|page|tr) ?)?(?:(?:\d{1,3}|[ivxl]{1,6})(?: (?:(?:of|trên) )?\d{1,3})?)?"
)

Size = tuple[float, float]  # rộng và cao, tính bằng cm


def text_box(text: str) -> Gap:
    return Gap(GapKind.TEXT_BOX, "Chữ trong hộp chữ (Text Box) chưa được đọc.", True, excerpt=_excerpt(text))


def struck(text: str) -> Gap:
    return Gap(
        GapKind.STRUCK, "Chữ gạch ngang được coi là đã bỏ nên không được đọc.", True, excerpt=_excerpt(text)
    )


def struck_markdown(text: str) -> Gap:
    return Gap(GapKind.STRUCK, "Chữ gạch ngang vẫn được đọc như còn hiệu lực.", True, excerpt=_excerpt(text))


def comment_markup(text: str) -> Gap:
    """Chú thích HTML. Lệnh cho công cụ như "markdownlint-disable MD013" không phải là nội dung."""
    return Gap(
        GapKind.MARKUP,
        "Chú thích HTML không hiện trên trang nhưng vẫn được đọc như nội dung.",
        len(text.split()) > 2,
        excerpt=_excerpt(text) or None,
    )


def shortcode(text: str, has_content: bool) -> Gap:
    """Mã chèn bao quanh một đoạn thì đoạn đó vẫn được đọc. Mã đứng riêng lấy nội dung từ nơi khác."""
    if has_content:
        reason = "Mã chèn bao quanh nội dung chưa được dựng, phần chữ bên trong vẫn được đọc."
    else:
        reason = "Mã chèn (shortcode) chưa được dựng, nội dung do nó tạo ra chưa được đọc."
    return Gap(GapKind.MARKUP, reason, not has_content, excerpt=_excerpt(text))


def margin(text: str, title: str) -> Gap:
    """Chữ ở đầu trang hoặc chân trang, có thể nêu nơi áp dụng hay hiệu lực của cả tài liệu."""
    rest = _plain(text).replace(_plain(title), " ") if title.strip() else _plain(text)
    if _PAGE_NUMBER.fullmatch(" ".join(re.findall(r"\w+", rest))):
        return Gap(GapKind.MARGIN, "Số trang hoặc tên tài liệu ở lề trang không được đọc.", False)
    return Gap(GapKind.MARGIN, "Chữ ở lề trang chưa được đọc.", True, excerpt=_excerpt(text))


def heading(text: str, title: str) -> Gap | None:
    """Tiêu đề lớn của Markdown không thuộc mục nào. Trùng tên tài liệu thì không mất gì."""
    if _plain(text) == _plain(title):
        return None
    return Gap(
        GapKind.OTHER, "Tiêu đề đầu file khác tên tài liệu và chưa được đọc.", True, excerpt=_excerpt(text)
    )


def outdated(old_parser: str, new_parser: str) -> Gap:
    return Gap(
        GapKind.OTHER,
        f"Bản này được đọc bằng bộ đọc {old_parser}. Bộ đọc hiện nay ({new_parser}) đọc ra nội dung khác.",
        True,
    )


def linked_image(caption: str) -> Gap:
    return replace(_IMAGE, excerpt=_excerpt(caption) or None)


def _excerpt(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= MAX_EXCERPT else f"{text[:MAX_EXCERPT].rstrip()}…"


def _plain(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def image(size: Size | None, is_decorative: bool = False) -> Gap:
    """Không biết cỡ ảnh thì coi như ảnh có thể chứa quy định."""
    is_small = size is not None and any(
        side < least for side, least in zip(size, READABLE_IMAGE_CM, strict=True)
    )
    return _SMALL_IMAGE if is_decorative or is_small else _IMAGE


def page_images(sizes: Sequence[Size | None], page: Size, text_length: int) -> list[Gap]:
    """Ảnh trên một trang PDF có chữ. Máy quét có thể cắt một trang thành nhiều dải ảnh nên tính tổng."""
    covered = sum(width * height for width, height in filter(None, sizes))
    if covered >= SCAN_SHARE * page[0] * page[1]:
        return [SCAN if text_length < OCR_TEXT_LENGTH else _SCAN_WITH_TEXT]
    return [image(size) for size in sizes]


def describe(gaps: Iterable[Gap]) -> list[str]:
    """Một câu cho mỗi lý do, kèm các vị trí."""
    places: dict[str, list[str]] = {}
    for gap in gaps:
        found = places.setdefault(gap.reason, [])
        if gap.place and gap.place not in found:
            found.append(gap.place)
    return [f"{_join(found)}: {_lower(reason)}" if found else reason for reason, found in places.items()]


def _join(places: list[str]) -> str:
    rest = len(places) - MAX_PLACES
    return ", ".join(places[:MAX_PLACES]) + (f" và {rest} vị trí khác" if rest > 0 else "")


def _lower(reason: str) -> str:
    return reason[:1].lower() + reason[1:]
