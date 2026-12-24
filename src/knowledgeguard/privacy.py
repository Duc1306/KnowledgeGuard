"""Che thông tin cá nhân trước khi gửi văn bản ra ngoài và khôi phục lại sau đó."""

import re
import unicodedata
from collections.abc import Mapping, Sequence

# "đ/c", "đồng chí", "triệu tập" và "tỷ lệ" không phải đơn vị tiền.
_AMOUNT_UNIT = re.compile(
    r"\s*(?:đồng(?! (?:chí|nghiệp))|đ(?!/c)|vnđ|vnd|usd|eur|nghìn|ngàn|triệu(?! tập)|t[ỷỉ](?! lệ)|%)(?!\w)",
    re.IGNORECASE,
)
_GROUPED_AMOUNT = re.compile(r"[1-9]\d{0,2}(?:[.,]\d{3})+")
_ENDS_WITH_AMOUNT = re.compile(r"\D[1-9]\d{0,2}(?:[., ]\d{3}){2,}$")

# Mỗi ký tự lạ đổi thành đúng một ký tự thường, để vị trí tìm thấy vẫn đúng trong văn bản gốc.
_PLAIN = {
    ord("\t"): " ",
    **dict.fromkeys(map(ord, "\u00a0\u00ad\u2007\u2009\u200a\u200b\u200c\u200d\u202f\u2060\ufeff"), " "),
    **dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"), "-"),
    **{0xFF10 + digit: str(digit) for digit in range(10)},
    ord("\uff20"): "@",
}
_HIDDEN = "\x00"

# Chữ được phép đứng sát con số, như "ĐT0912345678". Chỉ loại phần giữa của một số khác.
_START, _END = r"(?<!\d)(?<!\d[.,])", r"(?!\d|[.,]\d{1,3}(?![\d/]))"
_NOT_DATE = r"(?!\d{1,2}[/.-]\d{1,2}[/.-](?:19|20)\d{2}(?!\d))"
_NOT_YEARS = r"(?!(?:19|20)\d{2}(?:[ -](?:19|20)\d{2}){2})"
_GAP = r"[ ./-]{0,3}"
_PHONE_CUE = rf"(?:(?:đt|điện thoại|di động|hotline|zalo|tel|phone|mobile)[^\d\n;+({_HIDDEN}]{{0,20}})"
_IDENTITY = r"(?:cccd|cmnd|cmt|căn cước|chứng minh|hộ chiếu|passport|định danh)"
_IDENTITY_CUE = rf"(?:{_IDENTITY}[^\d\n;{_HIDDEN}]{{0,40}}?)"
_DISTANT_IDENTITY_CUE = rf"(?:{_IDENTITY}[^\d{_HIDDEN}]{{0,120}}?)"
_IDENTITY_NUMBER = rf"(?:(?<!\w)[a-z] ?\d{{7,8}}|\d(?:{_GAP}\d){{11}}|\d(?:{_GAP}\d){{8}})"
_ACCOUNT_CUE = rf"(?:(?:tài khoản|stk|(?<!\w)tk)[^\d.;{_HIDDEN}]{{0,20}})"


# Thứ tự có ý nghĩa: giấy tờ có từ khóa đứng trước, rồi đến số điện thoại, sau cùng là dãy số chung.
# Nhóm "near" là từ khóa đứng sát, đủ để biết dãy số không phải số tiền.
_PATTERNS = tuple(
    (kind, re.compile(pattern, re.IGNORECASE))
    for kind, pattern in (
        (
            "EMAIL",
            r"[\w.+%-]+(?:@|\s?[(\[]\s?(?:at|@)\s?[)\]]\s?)"
            r"[\w-]+(?:(?:\.|\s?[(\[]\s?dot\s?[)\]]\s?)[\w-]+)*",
        ),
        ("EMAIL", r"(?<!\w)[a-z\d._+%-]+ {0,2}@ {0,2}[a-z\d-]+(?:\.[a-z\d-]+)+"),
        ("GIAY_TO", rf"(?P<near>{_IDENTITY_CUE})(?P<value>{_IDENTITY_NUMBER}){_END}"),
        ("SDT", r"(?<!\d)0(?:[35789]\d{8}|2\d{9})(?!\d)"),
        (
            "SDT",
            rf"(?P<near>{_PHONE_CUE})?{_START}{_NOT_DATE}"
            rf"(?P<value>(?:(?:\(?\+?84\)?|0084){_GAP}(?:\(0\){_GAP})?|\(?0)"
            rf"(?:[35789](?:\)?{_GAP}\d){{8}}|2(?:\)?{_GAP}\d){{9}})){_END}",
        ),
        ("SDT", rf"{_START}(?P<value>0[35789]\d{{2}}, ?\d{{3}}, ?\d{{3}}){_END}"),
        ("TAI_KHOAN", rf"{_ACCOUNT_CUE}(?P<value>\d{{6,19}}|\d(?:[ .-]{{0,2}}\d){{7,18}}){_END}"),
        # Năm cấp đứng giữa từ khóa và con số: "CMND cấp năm 2015 212 345 678".
        (
            "GIAY_TO",
            rf"{_IDENTITY}[^\d\n;{_HIDDEN}]{{0,40}}(?:19|20)\d{{2}}[^\d\n;{_HIDDEN}]{{1,20}}"
            rf"(?P<value>{_IDENTITY_NUMBER}){_END}",
        ),
        ("GIAY_TO", rf"{_DISTANT_IDENTITY_CUE}(?P<value>{_START}{_NOT_DATE}{_IDENTITY_NUMBER}){_END}"),
        ("TAI_KHOAN", rf"{_START}{_NOT_YEARS}\d{{4}}(?: \d{{4}}){{2}} \d{{1,3}}{_END}"),
        (
            "GIAY_TO",
            rf"{_START}(?:\d{{9}}|\d{{12}}|\d{{3}}(?: \d{{3}}){{3}}|0\d{{2}}(?:[ .-]\d{{3}}){{2,3}}"
            rf"|0\d{{3}}(?:{_GAP}\d{{4}}){{2}}){_END}",
        ),
        ("GIAY_TO", rf"(?<!\w)(?-i:[A-Z])\d{{7,8}}{_END}"),
        (
            "TAI_KHOAN",
            rf"{_START}{_NOT_YEARS}(?:\d{{10,19}}|\d{{4}}(?:[ -]\d{{4}}){{3}}(?:[ -]\d{{1,3}})?){_END}",
        ),
    )
)
# "03-05/08/2027" hoặc "03/05 - 08/05 10 ngày" có đủ chữ số của một số điện thoại.
_DATE_INSIDE = re.compile(
    r"(?<!\d)\d{1,2}/\d{1,2}/(?:19|20)\d{2}(?!\d)|(?<![\d/])\d{1,2}/(?:19|20)\d{2}(?!\d)"
    r"|(?<![\d/.-])(?:0?[1-9]|[12]\d|3[01])[/.](?:0?[1-9]|1[0-2])(?![\d/.-])"
)
MASK_TOKEN = re.compile(r"\[(?:EMAIL|SDT|GIAY_TO|TAI_KHOAN)_\d+\]")


def mask(text: str) -> tuple[str, dict[str, str]]:
    """Thay thông tin cá nhân bằng nhãn. Trả về văn bản đã che và bảng nhãn sang giá trị gốc."""
    [masked], mapping = mask_all([text])
    return masked, mapping


def mask_all(texts: Sequence[str]) -> tuple[list[str], dict[str, str]]:
    """Che nhiều văn bản trong một lần để cùng một giá trị luôn nhận cùng một nhãn.

    Phải gọi trước khi mã hóa JSON, vì "\\n" đã mã hóa làm chữ "n" dính vào số đứng đầu dòng.
    """
    mapping: dict[str, str] = {}
    tokens: dict[str, str] = {}
    taken = {token for text in texts for token in MASK_TOKEN.findall(text)}

    def token_for(kind: str, value: str) -> str:
        if value not in tokens:
            number = 1
            while (token := f"[{kind}_{number}]") in taken:
                number += 1
            taken.add(token)
            tokens[value], mapping[token] = token, value
        return tokens[value]

    joined = "\n".join(texts)  # không giá trị nào chứa dấu xuống dòng, nên không nhãn nào vắt qua hai văn bản
    pieces, position = [], 0
    for start, end, kind in _find(joined):
        pieces += (joined[position:start], token_for(kind, joined[start:end]))
        position = end
    pieces.append(joined[position:])
    lines = iter("".join(pieces).split("\n"))
    return ["\n".join(next(lines) for _ in range(text.count("\n") + 1)) for text in texts], mapping


def restore(text: str, mapping: Mapping[str, str]) -> str:
    return MASK_TOKEN.sub(lambda match: mapping.get(match.group(), match.group()), text)


def _find(text: str) -> list[tuple[int, int, str]]:
    """Vị trí của từng giá trị cần che, theo thứ tự xuất hiện."""
    plain, origin = _simplify(text)
    found = []
    for kind, regex in _PATTERNS:
        for match in regex.finditer(plain):
            start, end = match.span("value" if "value" in regex.groupindex else 0)
            if _is_readable(plain, start, end, named=bool(match.groupdict().get("near"))):
                continue
            found.append((origin[start], origin[end], kind))
            plain = plain[:start] + _HIDDEN * (end - start) + plain[end:]
    return sorted(found)


def _simplify(text: str) -> tuple[str, list[int]]:
    """Văn bản để tìm và vị trí gốc của từng ký tự. Dấu tổ hợp được ghép vào chữ đứng trước."""
    plain, origin = [], []
    for index, char in enumerate(text.translate(_PLAIN)):
        composed = unicodedata.normalize("NFC", plain[-1] + char) if plain else ""
        if len(composed) == 1 and unicodedata.combining(char):
            plain[-1] = composed
        else:
            plain.append(char)
            origin.append(index)
    return "".join(plain), [*origin, len(text)]


def _is_readable(plain: str, start: int, end: int, named: bool) -> bool:
    """Số tiền và ngày tháng phải giữ nguyên vì bước đối chiếu cần đọc chúng."""
    value = plain[start:end]
    if value[0] not in "0123456789":
        return False
    if _DATE_INSIDE.search(value):
        return True
    amount = _AMOUNT_UNIT.match(plain, end) is not None
    if value[0] == "0":
        return amount and _ENDS_WITH_AMOUNT.search(value) is not None
    return amount or (not named and _GROUPED_AMOUNT.fullmatch(value) is not None)
