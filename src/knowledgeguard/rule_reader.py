"""Đọc các quy định trong một đoạn: phạm vi, nội dung, giá trị và thời hạn."""

import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from datetime import date
from itertools import takewhile, zip_longest

from knowledgeguard.models import Chunk, DocVersion
from knowledgeguard.units import (
    Quantity,
    blank_references,
    blank_unread_amounts,
    normalize,
    parse_quantities,
    unread_amounts,
)

ANY = "mọi nhóm"

_PLACES = """
hà nội|đà nẵng|hải phòng|cần thơ|huế|an giang|bà rịa|vũng tàu|bắc giang|bắc kạn|bạc liêu|bắc ninh|bến tre
|bình định|bình dương|bình phước|bình thuận|cà mau|cao bằng|đắk lắk|đắk nông|điện biên|đồng nai|đồng tháp
|gia lai|hà giang|hà nam|hà tĩnh|hải dương|hậu giang|hòa bình|hưng yên|khánh hòa|nha trang|kiên giang
|kon tum|lai châu|lâm đồng|đà lạt|lạng sơn|lào cai|long an|nam định|nghệ an|ninh bình|ninh thuận|phú thọ
|phú yên|quảng bình|quảng nam|quảng ngãi|quảng ninh|quảng trị|sóc trăng|sơn la|tây ninh|thái bình
|thái nguyên|thanh hóa|tiền giang|trà vinh|tuyên quang|vĩnh long|vĩnh phúc|yên bái
""".replace("\n", "")

# Mỗi chiều phạm vi có các giá trị loại trừ nhau. Chiều địa điểm lấy tên theo bảng địa danh.
_FACETS: Mapping[str, Mapping[str, str]] = {
    "loại nhân viên": {
        "chính thức": r"chính thức",
        "thử việc": r"thử việc",
        "thực tập": r"thực tập(?: sinh)?",
        "thời vụ": r"thời vụ",
        "bán thời gian": r"bán thời gian|part[- ]time",
        "cộng tác viên": r"cộng tác viên",
    },
    "khối công việc": {
        "văn phòng": r"khối văn phòng|(?:nhân viên|nhân sự) văn phòng",
        "theo ca": r"(?:vận hành |làm việc |làm )?theo ca",
        "sản xuất": r"(?:khối|nhân viên) (?:sản xuất|nhà máy)|công nhân(?! viên)",
        "kinh doanh": r"(?:khối|nhân viên) (?:kinh doanh|bán hàng)",
        "kỹ thuật": r"(?:khối|nhân viên) (?:kỹ thuật|công nghệ)",
        "quản lý": r"cấp quản lý|cán bộ quản lý",
    },
    "địa điểm": {
        "Thành phố Hồ Chí Minh": r"(?:tp\.? ?|thành phố )(?:hồ chí minh|hcm)|hồ chí minh|tphcm|sài gòn",
    },
    "loại chuyến đi": {"trong nước": r"trong nước|nội địa", "nước ngoài": r"nước ngoài|quốc tế"},
    "loại ngày": {
        "ngày thường": r"ngày thường|ngày làm việc bình thường",
        "ngày nghỉ hằng tuần": r"ngày nghỉ (?:hằng |hàng )?tuần|(?:ngày )?cuối tuần",
        "ngày lễ": r"(?:ngày )?(?:nghỉ )?lễ,? tết|ngày (?:nghỉ )?lễ",
    },
    "ca làm việc": {"ban đêm": r"ban đêm|ca đêm|làm đêm", "ban ngày": r"ban ngày|ca ngày"},
    "loại hợp đồng": {
        "không xác định thời hạn": r"không (?:xác định )?thời hạn|vô thời hạn",
        "xác định thời hạn": r"(?<!không )xác định thời hạn|(?<!không )có thời hạn",
    },
}
_PEOPLE_DIMENSIONS = ("loại nhân viên", "khối công việc", "địa điểm")
_PLACE = re.compile(rf"(?<!\w)(?:{_PLACES})(?!\w)")
_EVERYONE = re.compile(
    r"toàn (?:công ty|thể|bộ nhân viên|quốc)|(?:mọi|tất cả(?: các)?) (?:nhân viên|cán bộ|đối tượng)"
)
EXCLUSION = re.compile(r"(?:ngoại trừ|trừ|không áp dụng (?:cho|với|đối với)|không bao gồm)\s[^.;\n]*")
EXCEPTION = re.compile(r"ngoại lệ|(?:mức|quy định|chính sách) riêng|(?<!\w)trừ(?!\w)|không áp dụng")
_SCOPE_STATEMENT = re.compile(r"áp dụng|đối tượng|phạm vi")
_EXPIRY = re.compile(r"đến hết (?:ngày )?(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})")
_WHOLE_DOCUMENT = re.compile(r"(?:tài liệu|chính sách|quy định|hướng dẫn|phụ lục|mục|phần) này")
_OWN_SCOPE = re.compile(rf"{_WHOLE_DOCUMENT.pattern}.*áp dụng|(?:đối tượng|phạm vi)(?!\w)")
_CONTINUATION = re.compile(r"(?:kể )?(?:sau|từ) (?:đó|thời (?:hạn|gian|điểm) (?:này|đó))(?!\w)")

_BULLET = re.compile(r"\s*(?:[-*+•–]|\d{1,2}[.)]|[a-zđ][.)])\s+", re.IGNORECASE)
_SENTENCE = re.compile(r"(?<=[.;!?])(?<!tp\.)\s+", re.IGNORECASE)
_PART = re.compile(r",\s+|\s+(?:và|còn|nhưng)\s+", re.IGNORECASE)
_TABLE_RULER = re.compile(r"[\s|:-]*-[\s|:-]*")
_ORDINAL_COLUMN = re.compile(r"stt|tt|no\.?|#", re.IGNORECASE)
_NAMED = re.compile(
    r"(?<!\w)(?:thứ (?:hai|ba|tư|năm|sáu|bảy|[2-7])|chủ nhật|tháng \d{1,2}|quý (?:\d|[ivx]+)"
    r"|ngày \d{1,2}(?:/\d{1,2}(?:/\d{4})?)?|\d{1,2}/\d{1,2}(?:/\d{4})?"
    r"|(?:phòng|bộ phận) (?:hành chính|nhân sự|kế toán|tài chính|kinh doanh|kỹ thuật|pháp chế|đào tạo"
    r"|mua hàng|công nghệ thông tin|it|bảo vệ|an ninh|sản xuất|marketing))(?!\w)"
)
_BARE_NUMBER = re.compile(r"(?<![\w¤.,])\d+(?:[.,]\d+)*(?![\w¤])")

# Mức được nêu mà không quy ra con số so được. Danh từ đi kèm cho biết mức đó đo cái gì.
UNMEASURED = re.compile(
    r"(?:không (?:bị )?(?:giới hạn|hạn chế|khống chế)|tùy ý|(?<!nhân viên )toàn thời gian"
    r"|cả tuần|linh hoạt|thoải mái|bao nhiêu(?: \w+)? cũng được"
    r"|\d+(?:[.,]\d+)?\s*(?:%|phần trăm)|(?:một trăm|(?:\w+ )?mươi(?: \w+)?|mười) phần trăm)"
    r"(?:\s+(?:về |của |trong )?(?:tổng )?(?:số |mức )?(?:(?P<time>thời gian|ngày|giờ|buổi|tuần)"
    r"|(?P<money>tiền|chi phí|lương|giá))(?!\w))?"
)

_ROLE_CUES = (
    ("báo trước", re.compile(r"trước(?: (?:ít nhất|tối thiểu|là))*\s*$")),
    ("tối đa", re.compile(r"(?:tối đa|không quá|không vượt quá|nhiều nhất)(?: là)?\s*$")),
    ("tối thiểu", re.compile(r"(?:tối thiểu|ít nhất)(?: là)?\s*$")),
    ("dưới", re.compile(r"(?:dưới|chưa (?:đến|tới|đủ)|ít hơn)\s*$")),
)

_SYNONYMS = tuple(
    (re.compile(rf"(?<!\w)(?:{pattern})(?!\w)"), name)
    for pattern, name in (
        (r"(?:làm|làm việc) (?:từ xa|tại nhà|ở nhà)|remote|wfh|work from home", "lamtuxa"),
        (r"chưa (?:dùng|sử dụng|nghỉ)|còn (?:lại|thừa|dư)", "conlai"),
        (r"chuyển|mang|bảo lưu|cộng dồn", "chuyen"),
        (r"(?:làm |làm việc )?(?:thêm|ngoài) giờ|tăng ca|overtime", "lamthem"),
        (r"thôi việc|nghỉ việc|chấm dứt hợp đồng(?: lao động)?", "thoiviec"),
        (r"việc riêng", "viecrieng"),
        (r"gửi(?! xe)|nộp", "nop"),
        (r"hỗ trợ|phụ cấp|trợ cấp", "phucap"),
        (r"chi trả|thanh toán|hoàn trả|hoàn tiền|hoàn ứng", "thanhtoan"),
        (r"hạn mức|mức|hạn|thời hạn|thời gian|hiệu lực|số", ""),
    )
)
STOPWORDS = frozenset(
    "ai áp bắt bộ bởi buộc cả các cán cần cho chỉ chính có công của cùng cũng dành do dụng đa được đi"
    " đó đối đến đang đã đều định gì hàng hằng hết hoặc hơn hưởng khi khối không là lên lúc mà mỗi một"
    " mọi mục này nào nếu người ngày nhân nhận nhất những ở phải quá quy ra riêng rồi sau sẽ sách kể như"
    " ít tại tháng thể theo thì thiểu tối toàn tới trên trong trước tuần từ và vào vẫn về viên việc vòng"
    " với xem nên năm nghiệp tiền ty nhóm chi nhánh văn phòng bạn tôi mình".split()
)


@dataclass(frozen=True)
class Measure:
    quantity: Quantity
    role: str | None


@dataclass(frozen=True)
class Expiry:
    text: str
    on: date | None  # None khi ngày ghi trong tài liệu không có thật


@dataclass(frozen=True)
class Rule:
    """Một quy định trong đoạn: một câu, một gạch đầu dòng, một ô trong bảng hoặc một vế có số riêng."""

    raw: str  # phần nguyên văn chứa quy định, đã chuẩn hóa NFC
    text: str
    scope: Mapping[str, frozenset[str]]  # chỉ gồm phạm vi nêu ngay trong quy định này
    topic: frozenset[str]  # không gồm từ chỉ phạm vi
    words: frozenset[str]  # gồm cả từ chỉ phạm vi, dùng khi topic rỗng
    measures: tuple[Measure, ...]
    heading: frozenset[str]  # nội dung của tiêu đề mục, dùng khi quy định không tự nói về việc gì
    numbers: tuple[str, ...]  # số không có đơn vị, ví dụ ô bảng có đơn vị nằm ở tên cột
    named: frozenset[str]  # thứ, ngày, tháng và phòng ban được gọi tên
    expiry: Expiry | None = None
    follows: Expiry | None = None  # quy định chỉ bắt đầu sau khi hạn này kết thúc
    unread: tuple[str, ...] = ()  # cụm nêu mức tiền mà code không quy ra được giá trị

    @property
    def is_about_document(self) -> bool:
        return _WHOLE_DOCUMENT.match(self.text) is not None

    def applies(self, on: date) -> bool:
        ended = self.expiry and self.expiry.on and self.expiry.on < on
        waiting = self.follows and self.follows.on and on <= self.follows.on
        return not (ended or waiting)


def read_rules(quote: str, heading: str = "") -> list[Rule]:
    """Tách đoạn thành từng quy định. Quy định thiếu nội dung lấy nội dung chung của đoạn.

    Phạm vi nêu ở câu bên cạnh không được gán sang, trừ khi câu đó nói về cả đoạn.
    """
    rules: list[Rule] = []
    common: dict[str, frozenset[str]] = {}
    common_expiry: Expiry | None = None
    for raw, text in _statements(normalize(quote)):
        parts = _rules_of(raw, text)
        first = parts[0]
        whole_document = first.is_about_document
        if _OWN_SCOPE.match(first.text) and not (first.measures or EXCEPTION.search(first.text)):
            common.update(first.scope)
        if first.expiry and not (first.topic or first.measures):
            if whole_document or not rules:
                common_expiry = first.expiry
                rules = [replace(rule, expiry=rule.expiry or common_expiry) for rule in rules]
            else:
                rules[-1] = replace(rules[-1], expiry=rules[-1].expiry or first.expiry)
            continue
        if rules and _CONTINUATION.match(first.text):
            last = rules[-1]
            parts = [
                replace(
                    part,
                    scope={**last.scope, **part.scope},
                    topic=part.topic or last.topic,
                    follows=last.expiry,
                )
                for part in parts
            ]
        rules.extend(replace(part, expiry=part.expiry or common_expiry) for part in parts)
    topic, about = read_rule(quote).topic, read_rule(heading).topic
    return [
        replace(rule, scope={**common, **rule.scope}, topic=rule.topic or topic, heading=about)
        for rule in rules
    ] or [read_rule(quote)]


def _statements(quote: str) -> Iterator[tuple[str, str]]:
    """Trả về (nguyên văn, văn bản để đọc) của từng câu. Gạch đầu dòng được ghép với câu dẫn đứng trước."""
    lines = [line.strip() for line in quote.split("\n") if line.strip()]
    lead = ""
    for index, line in enumerate(lines):
        if line.startswith("|"):
            if index == 0 or not lines[index - 1].startswith("|"):
                yield from _table_rows(list(takewhile(lambda row: row.startswith("|"), lines[index:])))
            continue
        bullet = _BULLET.match(line)
        if not bullet:
            lead = ""
        if line.endswith(":") and index + 1 < len(lines) and _BULLET.match(lines[index + 1]):
            lead = line
            continue
        for sentence in _SENTENCE.split(line[bullet.end() :] if bullet else line):
            yield sentence, f"{lead} {sentence}".strip()


def _table_rows(lines: list[str]) -> Iterator[tuple[str, str]]:
    """Mỗi ô có số là một quy định, đọc cùng tên cột của nó và các ô chữ trong hàng."""
    rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in lines]
    has_header = len(rows) > 1 and _TABLE_RULER.fullmatch(lines[1]) is not None
    names = [re.sub(r"\([^)]*\)", "", name).strip() for name in rows[0]] if has_header else []
    for line, row in list(zip(lines, rows, strict=True))[2 if has_header else 0 :]:
        cells = [
            (name, cell)
            for name, cell in zip_longest(names, row, fillvalue="")
            if cell and not _ORDINAL_COLUMN.fullmatch(name)
        ]
        labels = " ".join(cell for _, cell in cells if not _has_value(cell))
        numbers = [(name, cell) for name, cell in cells if _has_value(cell)]
        for name, cell in numbers:
            yield line, f"{labels} {name} {cell}"
        if not numbers:
            yield line, " ".join(f"{name} {cell}" for name, cell in cells)


def _has_value(cell: str) -> bool:
    return bool(re.search(r"\d", cell) or parse_quantities(cell) or unread_amounts(cell))


def _rules_of(raw: str, text: str) -> list[Rule]:
    """Tách câu thành các vế có số riêng. Vế sau thừa hưởng đối tượng và nội dung của vế trước."""
    if not raw.startswith("|") and len(parts := _measured_parts(raw)) > 1:
        lead = text[: len(text) - len(raw)]
        rules = [read_rule(part, lead + part) for part in parts]
        for index, rule in enumerate(rules[1:], start=1):
            before = rules[index - 1]
            rules[index] = replace(
                rule, scope={**before.scope, **rule.scope}, topic=before.topic | rule.topic
            )
        return rules
    return [read_rule(raw, text)]


def _measured_parts(sentence: str) -> list[str]:
    parts, start = [], 0
    for separator in _PART.finditer(sentence):
        rest = sentence[separator.end() :]
        upcoming = _PART.split(rest, maxsplit=1)[0]
        if parse_quantities(sentence[start : separator.start()]) and parse_quantities(upcoming):
            parts.append(sentence[start : separator.start()])
            start = separator.end()
    return [*parts, sentence[start:]]


def read_rule(raw: str, text: str | None = None) -> Rule:
    plain = plain_text(raw if text is None else text)
    measures = tuple(Measure(quantity, _role(plain, quantity)) for quantity in parse_quantities(plain))
    wording = _without_values(blank_unread_amounts(plain), measures)
    remainder = blank_references(wording)
    numbers = tuple(_BARE_NUMBER.findall(remainder))
    named = frozenset(_NAMED.findall(_EXPIRY.sub(" ", wording)))
    remainder = UNMEASURED.sub(" ", remainder)
    topic, words = content_words(_without_scope(remainder)), content_words(remainder)
    return Rule(
        raw,
        plain,
        scope_of(plain),
        topic,
        words,
        measures,
        frozenset(),
        numbers,
        named,
        _expiry(plain),
        unread=unread_amounts(plain),
    )


def _expiry(plain: str) -> Expiry | None:
    found = _EXPIRY.search(plain)
    if not found:
        return None
    day, month, year = map(int, found.groups())
    try:
        return Expiry(found.group(), date(year, month, day))
    except ValueError:
        return Expiry(found.group(), None)


def background_scope(chunk: Chunk, doc: DocVersion, context: Iterable[Chunk]) -> dict[str, frozenset[str]]:
    """Phạm vi nêu ở tiêu đề mục, tên tài liệu và mục phạm vi. Nơi đứng trước được ưu tiên."""
    statements = [part.quote for part in context if part.doc_id == doc.doc_id and _states_scope(part)]
    merged: dict[str, frozenset[str]] = {}
    for text in (chunk.heading, doc.title, *statements):
        merged = {**scope_of(plain_text(text)), **merged}
    return merged


def _states_scope(part: Chunk) -> bool:
    """Mục ngoại lệ nói về nhóm khác, nên không dùng làm phạm vi chung của tài liệu."""
    text = plain_text(f"{part.heading}\n{part.quote}")
    return bool(_SCOPE_STATEMENT.search(text)) and not EXCEPTION.search(text)


def plain_text(text: str) -> str:
    return normalize(text).lower()


def scope_of(plain: str) -> dict[str, frozenset[str]]:
    plain = EXCLUSION.sub(" ", plain)
    scope = named_facets(plain)
    if _EVERYONE.search(plain):
        scope = {k: v or (frozenset({ANY}) if k in _PEOPLE_DIMENSIONS else v) for k, v in scope.items()}
    return {name: values for name, values in scope.items() if values}


def named_facets(plain: str) -> dict[str, frozenset[str]]:
    return {name: _facet_values(name, plain) for name in _FACETS}


def _facet_values(name: str, plain: str) -> frozenset[str]:
    found = {
        value for value, pattern in _FACETS[name].items() if re.search(rf"(?<!\w)(?:{pattern})(?!\w)", plain)
    }
    if name == "địa điểm":
        found.update(place.title() for place in _PLACE.findall(plain))
    return frozenset(found)


def _without_values(plain: str, measures: Iterable[Measure]) -> str:
    for measure in measures:
        start, end = measure.quantity.start, measure.quantity.end
        plain = plain[:start] + " " * (end - start) + plain[end:]
    return plain


def _without_scope(plain: str) -> str:
    plain = _PLACE.sub(" ", plain)
    for patterns in _FACETS.values():
        plain = re.sub(rf"(?<!\w)(?:{'|'.join(patterns.values())})(?!\w)", " ", plain)
    return plain


def content_words(plain: str) -> frozenset[str]:
    return frozenset(content_words_in_order(plain))


def content_words_in_order(plain: str) -> tuple[str, ...]:
    for pattern, name in _SYNONYMS:
        plain = pattern.sub(f" {name} ", plain)
    return tuple(word for word in re.findall(r"[^\W\d_]+", plain) if word not in STOPWORDS)


def _role(plain: str, quantity: Quantity) -> str | None:
    before = plain[max(0, quantity.start - 40) : quantity.start]
    return next((name for name, cue in _ROLE_CUES if cue.search(before)), None)
