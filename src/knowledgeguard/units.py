"""Đọc số lượng trong văn bản tiếng Việt và quy về một đơn vị chuẩn để so sánh."""

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field, replace
from decimal import Decimal
from functools import lru_cache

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
    (r"(?:việt\s+nam\s+)?đồng(?!\s+(?:nghiệp|chí|phục|hồ|thời|ý)(?!\w))|vnđ|vnd|đ", "đồng", 1),
    (r"usd|đô\s+la(?:\s+mỹ)?|đô", "USD", 1),
    (r"eur|euro", "EUR", 1),
    (r"%|phần\s+trăm", "%", 1),
    (r"ngày\s+làm\s+việc(?!\s+(?:từ\s+xa|tại|ở|online))", "ngày làm việc", 1),
    (r"tuần", "ngày", 7),
    (r"ngày|hôm", "ngày", 1),
    (r"buổi", "buổi", 1),
    (r"năm(?!\s+(?:trăm|mươi|nghìn|ngàn|triệu|tỷ|tỉ)(?!\w))", "tháng", 12),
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
    "không": 0, "một": 1, "mốt": 1, "hai": 2, "ba": 3, "bốn": 4, "tư": 4, "năm": 5,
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
_TENS = rf"(?:mười|(?:{_ONES})\s+mươi)(?:\s+(?:{_ONES_AFTER_TEN}))?"
_HUNDREDS = rf"(?:không|{_ONES})\s+trăm(?:\s+(?:{_TENS}|(?:linh|lẻ)\s+(?:{_ONES}|tư)))?"
_WORD_NUMBER = (
    rf"(?:{_HUNDREDS}|{_TENS}|nửa(?=\s+(?:triệu|tỷ|tỉ)(?!\w))"
    rf"|{_FIVE}|{_ONES.replace('năm|', '')})(?!\w)"
)
# Số viết bằng chữ đứng cạnh chữ số, ví dụ "500.000 (năm trăm nghìn) đồng".
_SPOKEN = rf"{_WORD_NUMBER}(?:\s+(?:{_SCALE})(?!\w))?(?:\s+{_WORD_NUMBER}\s+(?:{_SCALE})(?!\w)){{0,3}}"
# "hai nghìn" trong "hai trăm hai nghìn" chỉ là phần đuôi của một số khác.
_NOT_A_TAIL = r"(?<!(?<!phần\s)trăm\s)" + "".join(
    rf"(?<!{words}\s)" for words in ("mươi", "chục", r"trăm\slinh", r"trăm\slẻ", r"trăm\srư[ỡở]i")
)
# "400.000đ-500.000đ" là hai mức. "200.000đ/2 người" thì không.
_AFTER_AMOUNT = (
    "(?:"
    + "|".join(
        rf"(?<={end}-)|(?<={end}/)(?=\d{{1,3}}[.,]\d{{3}})" for end in ("đ", "đồng", "k", "nghìn", "triệu")
    )
    + ")"
)
_PERIOD = r"ngày|tuần|tháng|quý|năm|lần|chuyến|đêm|giờ|buổi|người|nhân\s+viên"

_QUANTITY = re.compile(
    rf"(?:(?<![\w.,/-])|{_AFTER_AMOUNT}){_NOT_A_TAIL}(?:(?P<spoken_before>{_SPOKEN})\s*\(\s*)?"
    rf"(?:(?P<low>{_NUMBER}|{_HUNDREDS}|{_TENS})\s*(?:-|–|đến|tới)\s*)?(?P<number>{_NUMBER}|{_WORD_NUMBER})"
    rf"(?:\s*\((?P<spoken_after>[^)\d]{{0,80}})\)|\))?"
    rf"(?:\s*(?P<scale>{_SCALE})(?!\w))?(?:(?(scale)(?!\s*năm(?!\w)))\s*(?P<unit>{_UNIT})(?!\w))?(?P<half>\s+rư[ỡở]i(?!\w))?"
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

_BIG_WORD = rf"(?<!phần )trăm|chục|mươi|{_SCALE.replace('k|', '')}"
_NUMBER_WORD = rf"{_NUMBER}|{_ONES}|{_BIG_WORD}|mười|mốt|tư|lăm|linh|lẻ|nửa|rư[ỡở]i|vài|mấy|dăm"
_COUNTED = "|".join(pattern for pattern, name, _ in _UNITS if name not in MONEY_UNITS)
_NOT_MONEY = rf"{_COUNTED}|bên|đợt|kỳ|bữa|suất|khoản|lượt|khách|bản"
_AMOUNT_ENDS = (
    r"\s*(?:$|[/.,;:)\n])|\s+(?:mỗi|một|hằng|hàng|cho|khi|theo|trên|vào|từ|với|tiền|trong|để|và|hoặc)(?!\w)"
)
# Một dãy từ chỉ số lớn đọc không trọn. Có chữ "đồng" cách nhiều nhất một từ, có "nghìn", "triệu", hoặc
# là hàng trăm đứng một mình như "năm trăm mỗi ngày".
_AMOUNT_WORDS = re.compile(
    rf"(?<![\w.,/-])(?P<words>(?:{_NUMBER_WORD})(?:\s+(?:{_NUMBER_WORD}))*)(?!\w)"
    rf"(?!\s+(?:{_NOT_MONEY})(?!\w))(?:(?P<dong>\s+(?:\w+\s+)?(?:{_UNITS[0][0]})(?!\w))|(?P<ends>{_AMOUNT_ENDS}))?",
    re.IGNORECASE,
)
_HAS_BIG_WORD = re.compile(rf"(?<!\w)(?:{_BIG_WORD})(?!\w)", re.IGNORECASE)
_HAS_SCALE = re.compile(rf"(?<!\w)(?:{_SCALE})(?!\w)", re.IGNORECASE)
_NUMBERED = re.compile(r"(?<!\w)(?:ngày|điều|khoản|mục|chương|thứ|số|trang|câu|bước)\s+$", re.IGNORECASE)
# "làm tròn đến nghìn đồng", "đơn vị: nghìn đồng" nói về đơn vị, không nêu mức nào.
_NAMES_UNIT = re.compile(r"(?<!\w)(?:đơn vị(?: tính)?\s*:?|đến|theo|bằng|hàng)\s+$", re.IGNORECASE)

# Một số còn sót ngay cạnh mức tiền, trên cùng dòng, nghĩa là mức đó chỉ là một phần của cụm.
_GAP = r"[^\S\n]+"
# "1 triệu năm đầu", "1 triệu năm 2027" nói về năm lịch.
_CALENDAR_YEAR = r"năm(?=\s+(?:đầu|cuối|nay|sau|trước|tới|thứ|nào|đó|cũ|mới|học|tài|liền|một|¤|\d)|\s*¤)"
_NUMBER_RUN = rf"(?:{_NUMBER_WORD})(?!\w)(?:{_GAP}(?:{_NUMBER_WORD})(?!\w))*+"
# "một triệu hai", "1 triệu 500.000", "một triệu năm trăm cho nhân viên".
_TAIL = re.compile(
    rf"{_GAP}(?!{_CALENDAR_YEAR})(?>{_NUMBER_RUN})(?![/-]\d)(?!\s+(?:{_NOT_MONEY})(?!\w))(?!\s*%)",
    re.IGNORECASE,
)
_LABELS = "".join(
    rf"(?<!{name}\s)" for name in ("thứ", "tháng", "nhóm", "bậc", "hạng", "loại", "đợt", "lần", "quý", "vùng")
)
_OR = r"hoặc|hay|đến|tới|lên(?:\s+(?:đến|tới))?|cho\s+(?:đến|tới)|phẩy"
_YEAR_BEFORE = "(?:" + "|".join(rf"(?<={cue}\s)" for cue in (*_YEAR_CUES, "trong")) + ")"
# "bốn đến năm trăm nghìn", "ba bốn trăm nghìn", "bốn, năm trăm nghìn".
_HEAD_OF_WORDS = re.compile(
    rf"(?<![\w.,/-]){_LABELS}(?!{_YEAR_BEFORE}năm(?!\w))"
    rf"(?:không|{_NUMBER_RUN})(?:\s*[,–-]\s*|{_GAP}(?:(?:{_OR}){_GAP})?)$",
    re.IGNORECASE,
)
# Mức viết bằng chữ số chỉ tính khi có từ nối, vì "điều 3, 500.000 đồng" không phải một khoảng.
_HEAD_OF_DIGITS = re.compile(rf"(?<![\w.,/-]){_LABELS}{_NUMBER_RUN}{_GAP}(?:{_OR}){_GAP}$", re.IGNORECASE)
_IN_WORDS = r"(?:[^():\d]{0,20}?bằng\s+chữ\s*(?:là\s*)?:?\s*)?"
_ASIDE = re.compile(
    rf"\s*{_IN_WORDS}(?P<number>{_SPOKEN})(?P<dong>\s+(?:{_UNITS[0][0]}))?(?:\s+chẵn)?[\s./]*", re.IGNORECASE
)
_RESTATES = re.compile(rf"\s*\(\s*{_IN_WORDS}", re.IGNORECASE)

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
    return _read(text)[0]


def unread_amounts(text: str) -> tuple[str, ...]:
    """Các cụm nêu mức tiền mà `parse_quantities` không quy ra được giá trị, theo đúng nguyên văn."""
    original = normalize(text)
    return tuple(original[start:end] for start, end in _read(original)[1])


def blank_unread_amounts(text: str) -> str:
    """Thay các cụm tiền chưa đọc được bằng khoảng trắng cùng độ dài. `text` đã chuẩn hóa NFC."""
    for start, end in _read(text)[1]:
        text = text[:start] + " " * (end - start) + text[end:]
    return text


@lru_cache(maxsize=4096)
def _read(text: str) -> tuple[tuple[Quantity, ...], tuple[tuple[int, int], ...]]:
    """Trả về các số lượng và vị trí các cụm tiền chưa đọc được."""
    original = normalize(text)
    found = [_deadline(match) for match in _DEADLINE.finditer(original)]
    clean = _DEADLINE.sub(lambda match: "¤" * len(match.group()), original)
    clean = blank_references(clean)
    found += [_clock(match, original) for match in _CLOCK.finditer(clean)]
    clean = _CLOCK.sub(lambda match: "¤" * len(match.group()), clean)
    unread: list[tuple[int, int]] = []
    for match in _QUANTITY.finditer(clean):
        found.extend(_from_match(match, original))
        aside = match["spoken_after"] or ""
        if _HAS_BIG_WORD.search(aside) and not _ASIDE.fullmatch(aside):
            unread.append(match.span("spoken_after"))
    found.sort(key=lambda quantity: quantity.start)
    merged = _merge_restated(_merge_adjacent(found, original), original)
    known: list[Quantity] = []
    rest = _blank(clean, [(quantity.start, quantity.end) for quantity in merged])
    for quantity in merged:
        start, end = _whole_phrase(quantity, rest)
        if (start, end) == (quantity.start, quantity.end):
            known.append(quantity)
        else:
            unread.append((start, end))
    rest = _blank(rest, unread)
    for match in _AMOUNT_WORDS.finditer(rest):
        if _states_amount(match):
            unread.append((match.start(), match.end("dong" if match["dong"] else "words")))
    return _fill_periods(known, clean), tuple(sorted(unread))


def _states_amount(match: re.Match[str]) -> bool:
    words = match["words"]
    before = match.string[max(0, match.start() - 20) : match.start()]
    if not _HAS_BIG_WORD.search(words) or _NUMBERED.search(before):
        return False
    is_long = len(words.split()) > 1
    if match["dong"]:
        return is_long or not _NAMES_UNIT.search(before)
    is_bare_hundreds = match["ends"] is not None and "trăm" in words.lower()
    return is_long and (is_bare_hundreds or _HAS_SCALE.search(words) is not None)


def _whole_phrase(quantity: Quantity, rest: str) -> tuple[int, int]:
    """Mở rộng mức tiền ra các số còn sót ngay cạnh. `rest` đã xóa mọi số lượng đọc được."""
    start, end = quantity.start, quantity.end
    if quantity.unit != "đồng":
        return start, end
    is_words = not quantity.text[0].isdigit()
    line = rest.rfind("\n", 0, start) + 1
    head = (_HEAD_OF_WORDS if is_words else _HEAD_OF_DIGITS).search(rest, max(line, start - 60), start)
    has_scale = re.search(rf"(?:{_SCALE})$", quantity.text, re.IGNORECASE)
    tail = _TAIL.match(rest, end) if has_scale else None
    return head.start() if head else start, tail.end() if tail else end


def _blank(text: str, spans: list[tuple[int, int]]) -> str:
    for start, end in spans:
        text = text[:start] + "¤" * (end - start) + text[end:]
    return text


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
    aside = _ASIDE.fullmatch(match["spoken_before"] or match["spoken_after"] or "")
    if aside and aside["dong"] and not unit:
        unit = "đồng"  # "400.000 (bốn trăm nghìn đồng)"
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
    value = (_number(match["number"], grouped) + half) * multiplier
    found = [Quantity(value, name, period, original[start:end], start, end)]
    if match["low"]:
        low = _number(match["low"], name in MONEY_UNITS)
        low *= factor if scale and low >= 1000 else multiplier  # "300.000 đến 500 nghìn"
        a, b = match.span("low")
        found.insert(0, Quantity(low, name, period, original[a:b], a, b))
    spoken = _spoken_value(aside["number"]) if aside else None
    if spoken is not None and spoken not in (_number(match["number"], grouped), found[-1].value / factor):
        # Chữ và số trong cùng một mức trái nhau. Giữ cả hai để nơi gọi không coi mức này là chắc chắn.
        found.append(replace(found[-1], value=spoken * factor))
    return found


def _spoken_value(words: str) -> Decimal:
    """Giá trị của số viết bằng chữ, chưa gồm đơn vị."""
    parts = re.findall(rf"({_WORD_NUMBER})(?:\s+({_SCALE})(?!\w))?", words, re.IGNORECASE)
    return sum(
        (_word_number(number.lower()) * _SCALES.get(scale.lower(), 1) for number, scale in parts), Decimal(0)
    )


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
    if raw == "nửa":
        return Decimal("0.5")
    words = raw.split()
    if len(words) > 1 and words[1] == "trăm":
        rest = [word for word in words[2:] if word not in ("linh", "lẻ")]
        return _DIGIT_WORDS[words[0]] * 100 + (_word_number(" ".join(rest)) if rest else Decimal(0))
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


def _merge_restated(found: list[Quantity], original: str) -> list[Quantity]:
    """Gộp "500.000 đồng (năm trăm nghìn đồng)" thành một mức. Hai giá trị khác nhau thì giữ cả hai."""
    merged: list[Quantity] = []
    for current in found:
        last = merged[-1] if merged else None
        closing = re.compile(r"(?:\s+chẵn)?\s*\)").match(original, current.end)
        if (
            last
            and closing
            and (last.value, last.unit) == (current.value, current.unit)
            and _RESTATES.fullmatch(original, last.end, current.start)
        ):
            end = closing.end()
            merged[-1] = replace(last, text=original[last.start : end], end=end)
        else:
            merged.append(current)
    return merged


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
