"""Đọc số lượng trong văn bản tiếng Việt và quy về một đơn vị chuẩn để so sánh."""

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field, replace
from decimal import Decimal

CLOCK_UNIT = "giờ trong ngày"  # giá trị tính bằng phút kể từ 0 giờ
MONTH_DAY_UNIT = "ngày trong tháng"
YEAR_DAY_UNIT = "ngày trong năm"  # thứ tự trong năm, mỗi tháng tính 31 ngày
_CALENDAR_UNITS = frozenset({CLOCK_UNIT, MONTH_DAY_UNIT, YEAR_DAY_UNIT})
MONEY_UNITS = frozenset({"đồng", "USD", "EUR"})
TIME_UNITS = frozenset({"phút", "buổi", "ngày", "ngày làm việc", "tháng"})


@dataclass(frozen=True)
class Quantity:
    """Hai số lượng bằng nhau khi trùng giá trị, đơn vị và chu kỳ, dù cách viết khác nhau."""

    value: Decimal
    unit: str
    period: str | None = None
    text: str = field(default="", compare=False)  # số và đơn vị như trong bài, không gồm chu kỳ
    start: int = field(default=0, compare=False)  # vị trí trong văn bản đã chuẩn hóa NFC
    end: int = field(default=0, compare=False)

    @property
    def label(self) -> str:
        separator = " " if self.unit in _CALENDAR_UNITS else "/"
        return f"{self.text}{separator}{self.period}" if self.period else self.text


_SCALES = {
    "nghìn": 10**3,
    "ngàn": 10**3,
    "k": 10**3,
    "triệu": 10**6,
    "tỷ": 10**9,
    "tỉ": 10**9,
}

# (mẫu, đơn vị chuẩn, hệ số). Mẫu dài đứng trước mẫu ngắn.
_UNITS: tuple[tuple[str, str, int], ...] = (
    (r"đồng(?!\s+(?:nghiệp|chí|phục|hồ|thời|ý)(?!\w))|vnđ|vnd|đ", "đồng", 1),
    (r"usd|đô\s+la(?:\s+mỹ)?|đô", "USD", 1),
    (r"eur|euro", "EUR", 1),
    (r"%|phần\s+trăm", "%", 1),
    (r"ngày\s+làm\s+việc(?!\s+(?:từ\s+xa|tại|ở|online))", "ngày làm việc", 1),
    (r"tuần", "ngày", 7),
    (r"ngày|hôm", "ngày", 1),
    (r"buổi", "buổi", 1),
    (r"năm", "tháng", 12),
    (r"quý", "tháng", 3),
    (r"tháng", "tháng", 1),
    (r"giờ|tiếng|h", "phút", 60),
    (r"phút", "phút", 1),
    (r"đêm", "đêm", 1),
    (r"lần", "lần", 1),
    (r"người|nhân\s+viên", "người", 1),
    (r"chiếc|cái", "chiếc", 1),
    (r"km", "km", 1),
)

_DIGIT_WORDS = {
    "một": 1, "mốt": 1, "hai": 2, "ba": 3, "bốn": 4, "tư": 4, "năm": 5,
    "lăm": 5, "sáu": 6, "bảy": 7, "tám": 8, "chín": 9,
}  # fmt: skip
_ONES = "một|hai|ba|bốn|năm|sáu|bảy|tám|chín"
_ONES_AFTER_TEN = "một|mốt|hai|ba|bốn|tư|lăm|sáu|bảy|tám|chín"  # "mười năm" là 10 năm, không phải 15
_NUMBER = r"\d+(?:[.,]\d+)*"
_SCALE = "|".join(_SCALES)
_UNIT = "|".join(pattern for pattern, _, _ in _UNITS)
# "Năm" là số 5 khi đứng ngay trước đơn vị, trừ các cụm chỉ năm dương lịch như "mỗi năm", "phép năm".
_YEAR_CUES = (
    "mỗi",
    "hằng",
    "hàng",
    "một",
    "từng",
    "các",
    "cả",
    "đầu",
    "giữa",
    "cuối",
    "phép",
    "tháng",
    "theo",
)
_NOT_A_YEAR = "".join(rf"(?<!{cue}\s)" for cue in _YEAR_CUES)
_FIVE = rf"{_NOT_A_YEAR}năm(?=\s*\(|\s+(?:{_SCALE}|{_UNIT})(?!\w))"
_WORD_NUMBER = (
    rf"(?:(?:mười|(?:{_ONES})\s+mươi)(?:\s+(?:{_ONES_AFTER_TEN}))?"
    rf"|{_FIVE}|{_ONES.replace('năm|', '')})(?!\w)"
)
_PERIOD = r"ngày|tuần|tháng|quý|năm|lần|chuyến|đêm|giờ|buổi|người|nhân\s+viên"

_QUANTITY = re.compile(
    rf"(?<![\w.,/-])(?:(?:{_WORD_NUMBER})\s*\(\s*)?(?:(?P<low>{_NUMBER})\s*(?:-|–|đến|tới)\s*)?(?P<number>{_NUMBER}|{_WORD_NUMBER})"
    rf"(?:\s*\([^)\d]*\)|\))?"
    rf"(?:\s*(?P<scale>{_SCALE})(?!\w))?(?:\s*(?P<unit>{_UNIT})(?!\w))?(?P<half>\s+rưỡi(?!\w))?"
    rf"(?P<periods>(?:\s*(?:/\s*|(?:mỗi|một|hằng|hàng|trên|theo|trong(?:\s+(?:mỗi|một))?)\s+)"
    rf"(?:{_PERIOD})(?!\w))*)",
    re.IGNORECASE,
)
_CLOCK = re.compile(
    r"(?<![\w.,/-])(\d{1,2})(?:\s*(?:giờ|h)\s*|:)([0-5]\d)(?![\d.,]*\d)(?!\s*phút)", re.IGNORECASE
)
_CLOCK_CUE = re.compile(r"(?:lúc|từ|đến|tới|(?<!báo )trước|sau)\s+$", re.IGNORECASE)
_DISTANT_PERIOD = re.compile(
    rf"(?:/\s*|(?:mỗi|(?<!phép )(?<!nghỉ )(?:hằng|hàng))\s+)({_PERIOD})(?!\w)", re.IGNORECASE
)
_OWN_PERIOD = re.compile(rf"\s*(?:/\s*|(?:mỗi|một|hằng|hàng)\s+)(?:{_PERIOD})(?!\w)", re.IGNORECASE)
_FIVE_CUE = re.compile(
    r"(?:tối đa|tối thiểu|ít nhất|trong vòng|là|trước|sau|được|không quá)\s+$", re.IGNORECASE
)
_DEADLINE = re.compile(
    r"(?<!\w)(?:trước|(?:cho )?(?:đến|tới)(?: hết)?|(?:chậm|muộn) nhất(?: là)?(?: vào)?|không muộn hơn)\s+"
    r"(?:ngày\s+(?P<day>\d{1,2})|(?:ngày\s+)?(?P<date_day>\d{1,2})(?:/|\s+tháng\s+)(?P<month>\d{1,2}))"
    r"(?!\d|[/.-]\d|\s+tháng\s+\d|\s+năm\s+\d)(?:\s+(?P<period>(?:tháng|năm)\s+(?:sau|kế tiếp|tiếp theo)))?",
    re.IGNORECASE,
)
_SENTENCE_END = re.compile(r"[.;!?\n]")

_NOT_PERIODIC = r"(?<!mỗi )(?<!hằng )(?<!hàng )(?<!một )(?<!/)"
_NOT_QUANTITIES = re.compile(
    "|".join(
        (
            r"\d{4}-\d{2}-\d{2}",
            r"(?<!\d)\d{1,2}[/.-]\d{1,2}[/.-]\d{4}(?!\d)",
            rf"{_NOT_PERIODIC}ngày\s+\d{{1,2}}(?:\s+tháng\s+\d{{1,2}}(?:\s+năm\s+\d{{4}})?|\s+(?=h[ằà]ng\s+tháng))",
            r"(?:ngày|từ|đến|trước|sau|hết)\s+\d{1,2}/\d{1,2}(?![\d/])",
            r"(?<!\d)\d{1,2}/\d{4}(?!\d)",
            rf"{_NOT_PERIODIC}tháng\s+\d{{1,2}}(?!\d)(?:\s+năm\s+\d{{4}})?",
            r"năm\s+\d{4}(?!\d)",
            r"quý\s+(?:\d|[IV]+)(?!\w)",
            r"(?:mục|điều|khoản|điểm|câu|trang|chương|phần|phụ\s+lục|tin|bước|thứ|phiên\s+bản)\s+"
            rf"[A-Z]?\.?\d{{1,3}}(?:\.\d{{1,2}})*(?![.,]?\d)(?!\s*(?:{_SCALE}|đồng|đ|vnd|vnđ|usd|%)(?!\w))",
            r"(?<!\w)[^\W\d_]+(?:-[^\W\d_]+)*-?\d(?:[\w-]|\.\d)*",  # mã tài liệu, ví dụ AB-01
        )
    ),
    re.IGNORECASE,
)


def normalize(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def blank_references(text: str) -> str:
    """Thay ngày tháng, số điều khoản và mã tài liệu bằng ký tự trống cùng độ dài."""
    return _NOT_QUANTITIES.sub(lambda match: "¤" * len(match.group()), text)


def parse_quantities(text: str) -> tuple[Quantity, ...]:
    """Trả về các số lượng theo thứ tự xuất hiện. Bỏ qua ngày tháng, số điều khoản và mã tài liệu."""
    original = normalize(text)
    found = [_deadline(match) for match in _DEADLINE.finditer(original)]
    clean = _DEADLINE.sub(lambda match: "¤" * len(match.group()), original)
    clean = blank_references(clean)
    found += [_clock(match, original) for match in _CLOCK.finditer(clean)]
    clean = _CLOCK.sub(lambda match: "¤" * len(match.group()), clean)
    for match in _QUANTITY.finditer(clean):
        found.extend(_from_match(match, original))
    found.sort(key=lambda quantity: quantity.start)
    return _fill_periods(_merge_adjacent(found, original), clean)


def comparable(left: Quantity, right: Quantity) -> bool:
    """Cùng đơn vị và không khác chu kỳ. Thiếu chu kỳ ở một bên vẫn coi là so được."""
    same_period = left.period == right.period or left.period is None or right.period is None
    return left.unit == right.unit and same_period


def same_kind(left: Quantity, right: Quantity) -> bool:
    """Cùng đo tiền hoặc cùng đo thời lượng, kể cả khi đơn vị chưa quy đổi được cho nhau."""
    return left.unit == right.unit or any(
        {left.unit, right.unit} <= kind for kind in (MONEY_UNITS, TIME_UNITS)
    )


def words_and_quantities(text: str) -> list[str | Quantity | tuple[Quantity, str]]:
    """Đọc văn bản thành dãy từ và số lượng theo thứ tự, để so hai câu chỉ khác cách viết con số.

    Cụm chu kỳ như "mỗi tháng" được bỏ khi đã nằm trong một số lượng. Hạn và giờ giữ cả cách viết, vì
    "trước ngày 5" khác "đến hết ngày 5".
    """
    original = normalize(text)
    quantities = parse_quantities(original)
    known = Counter(name for quantity in quantities for name in (quantity.period or "").split("/"))

    def without_known_period(match: re.Match[str]) -> str:
        name = _period_name(match[1]) or ""
        if not known[name]:
            return match.group()
        known[name] -= 1
        return " "

    def words(part: str) -> list[str]:
        return re.findall(r"\w+", _DISTANT_PERIOD.sub(without_known_period, part).lower())

    found: list[str | Quantity | tuple[Quantity, str]] = []
    position = 0
    for quantity in quantities:
        found += words(original[position : quantity.start])
        is_calendar = quantity.unit in _CALENDAR_UNITS
        found.append((quantity, quantity.text.lower()) if is_calendar else quantity)
        position = quantity.end
    return found + words(original[position:])


def _deadline(match: re.Match[str]) -> Quantity:
    """Hạn không ghi năm, ví dụ "trước ngày 31/03". Giữ từ "trước" để bản sửa thay trọn cụm."""
    end = match.end("month") if match["month"] else match.end("day")
    period = re.sub(r"kế tiếp|tiếp theo", "sau", match["period"].lower()) if match["period"] else None
    text = match.string[match.start() : end]
    if match["month"]:
        value = Decimal(int(match["month"]) * 31 + int(match["date_day"]))
        return Quantity(value, YEAR_DAY_UNIT, period, text, match.start(), end)
    return Quantity(Decimal(match["day"]), MONTH_DAY_UNIT, period, text, match.start(), end)


def _clock(match: re.Match[str], original: str) -> Quantity:
    minutes = Decimal(int(match[1]) * 60 + int(match[2]))
    start, end = match.span()
    return Quantity(minutes, CLOCK_UNIT, None, original[start:end], start, end)


def _from_match(match: re.Match[str], original: str) -> list[Quantity]:
    scale, unit = match["scale"], match["unit"]
    before = match.string[: match.start()]
    if not (scale or unit):
        return []
    name, factor = _canonical_unit(unit)
    if name == "người" and match["number"].lower() == "năm" and not _FIVE_CUE.search(before):
        return []  # "trong năm người lao động được khám"
    period = _period_name(match["periods"])
    if name == "phút" and factor == 60 and period is None and _CLOCK_CUE.search(before):
        name = CLOCK_UNIT if _number(match["number"], False) < 24 else name
    multiplier = Decimal(factor * _SCALES.get((scale or "").lower(), 1))
    grouped = name in MONEY_UNITS and not scale
    half = Decimal("0.5") if match["half"] else Decimal(0)
    start = match.start("number") if match["low"] else match.start()
    end = match.start("periods")
    values = [(match["number"], half, start, end)]
    if match["low"]:
        values.insert(0, (match["low"], Decimal(0), *match.span("low")))
    return [
        Quantity((_number(raw, grouped) + extra) * multiplier, name, period, original[a:b], a, b)
        for raw, extra, a, b in values
    ]


def _canonical_unit(raw: str | None) -> tuple[str, int]:
    if raw is None:
        return "đồng", 1  # "400 nghìn" đứng một mình là tiền đồng
    for pattern, name, factor in _UNITS:
        if re.fullmatch(pattern, raw, re.IGNORECASE):
            return name, factor
    raise ValueError(f"Đơn vị chưa có trong bảng: {raw}")


def _period_name(raw: str) -> str | None:
    names = re.findall(rf"(?:{_PERIOD})(?!\w)", raw, re.IGNORECASE)
    cleaned = [re.sub(r"nhân\s+viên", "người", name.lower()) for name in names]
    return "/".join(sorted(cleaned)) or None


def _number(raw: str, grouped: bool) -> Decimal:
    """`grouped`: dấu phẩy trước đúng ba chữ số là dấu ngăn hàng nghìn, vì tiền không có ba số lẻ."""
    if not raw[0].isdigit():
        return _word_number(raw.lower())
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", raw):
        return Decimal(raw.replace(".", "").replace(",", "."))
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", raw) and (grouped or raw.count(",") > 1):
        return Decimal(raw.replace(",", ""))
    whole, *decimals = re.split(r"[.,]", raw)
    return Decimal(f"{whole}.{''.join(decimals)}") if decimals else Decimal(whole)


def _word_number(raw: str) -> Decimal:
    words = raw.split()
    if words[0] == "mười":
        return Decimal(10 + (_DIGIT_WORDS[words[1]] if len(words) > 1 else 0))
    if len(words) > 1:
        return Decimal(_DIGIT_WORDS[words[0]] * 10 + (_DIGIT_WORDS[words[2]] if len(words) > 2 else 0))
    return Decimal(_DIGIT_WORDS[words[0]])


def _merge_adjacent(found: list[Quantity], original: str) -> list[Quantity]:
    """Gộp "1 triệu 500 nghìn" hoặc "1 năm 6 tháng" thành một số lượng."""
    merged: list[Quantity] = []
    for current in found:
        last = merged[-1] if merged else None
        if last and _continues(last, current, original):
            text = original[last.start : current.end]
            merged[-1] = replace(current, value=last.value + current.value, text=text, start=last.start)
        else:
            merged.append(current)
    return merged


def _continues(last: Quantity, current: Quantity, original: str) -> bool:
    gap = original[last.end : current.start]
    same_unit = last.unit == current.unit and last.unit not in _CALENDAR_UNITS and last.period is None
    return same_unit and bool(gap) and gap.isspace() and last.value > current.value


def _fill_periods(found: list[Quantity], clean: str) -> tuple[Quantity, ...]:
    """Tìm "mỗi tuần" nằm cách xa con số trong cùng câu, ví dụ "Mỗi tuần được nghỉ 2 ngày"."""
    filled = []
    for index, quantity in enumerate(found):
        if quantity.period is None and quantity.unit not in _CALENDAR_UNITS:
            following = clean[quantity.end : found[index + 1].start if index + 1 < len(found) else None]
            leading = clean[found[index - 1].end if index else 0 : quantity.start]
            if index and (owned := _OWN_PERIOD.match(leading)):
                leading = leading[owned.end() :]
            segments = (_SENTENCE_END.split(following)[0], _SENTENCE_END.split(leading)[-1])
            hits = [hit for segment in segments if (hit := _DISTANT_PERIOD.search(segment))]
            if hits:
                quantity = replace(quantity, period=_period_name(hits[0][1]))
        filled.append(quantity)
    return tuple(filled)
