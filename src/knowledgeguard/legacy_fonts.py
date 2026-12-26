"""Chuyển chữ gõ bằng phông tiếng Việt cũ (TCVN3 và VNI) sang Unicode.

Hai bảng mã này mượn chỗ của ký tự Tây Âu: "được" gõ bằng phông .VnTime được lưu là "®­îc", bằng phông
VNI-Times là "ñöôïc". Tên phông cho biết bảng mã. Cấu tạo âm tiết tiếng Việt cho biết đoạn chữ có thật sự
theo bảng mã đó không, vì nhiều file để phông cũ nhưng bên trong đã là Unicode.
"""

import re
import unicodedata
from collections.abc import Iterator, Sequence
from enum import StrEnum
from typing import NamedTuple


class Encoding(StrEnum):
    TCVN3 = "tcvn3"
    VNI = "vni"


class LegacyFont(NamedTuple):
    encoding: Encoding
    is_capital: bool  # phông .VnTimeH vẽ chữ thường thành chữ hoa


_SUBSET = re.compile(r"^/?(?:[A-Z]{6}\+)?")
_TCVN3_FONT = re.compile(r"\.?Vn[A-Z]")
_VNI_FONT = re.compile(r"VNI[- ]", re.IGNORECASE)
_CAPITAL_FONT = re.compile(r"H(?:[-, ]?(?:Bold|Italic|Regular|Normal|MT))*$")


def font_of(name: str | None) -> LegacyFont | None:
    """Bảng mã theo tên phông trong Word hoặc PDF. None với phông Unicode hoặc phông chưa biết."""
    name = _SUBSET.sub("", name or "")
    if _TCVN3_FONT.match(name):
        return LegacyFont(Encoding.TCVN3, _CAPITAL_FONT.search(name) is not None)
    return LegacyFont(Encoding.VNI, False) if _VNI_FONT.match(name) else None


_GRAVE, _HOOK, _TILDE, _ACUTE, _DOT = "\u0300\u0309\u0303\u0301\u0323"
_ROOF, _BREVE = "\u0302\u0306"


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


_TCVN3 = dict(
    zip(
        bytes.fromhex(
            "a1a2a3a4a5a6a7a8a9aaabacadaeb5b6b7b8b9bbbcbdbec6c7c8c9cacbcccecfd0d1d2d3d4d5d6d7d8dcdddedf"
            "e1e2e3e4e5e6e7e8e9eaebecedeeeff1f2f3f4f5f6f7f8f9fafbfcfdfe"
        ).decode("latin-1"),
        "ĂÂÊÔƠƯĐăâêôơưđàảãáạằẳẵắặầẩẫấậèẻẽéẹềểễếệìỉĩíịòỏõóọồổỗốộờởỡớợùủũúụừửữứựỳỷỹýỵ",
        strict=True,
    )
)
_VNI = dict(zip("ñÑæÆóÓòÒîÎôÔöÖ", "đĐỉỈĩĨịỊỵỴơƠưƯ", strict=True))
_VNI_TONES = dict(zip("ùøûõï", (_ACUTE, _GRAVE, _HOOK, _TILDE, _DOT), strict=True))
_VNI_ROOFS = dict(zip("âáàåãä", ("", _ACUTE, _GRAVE, _HOOK, _TILDE, _DOT), strict=True))
_VNI_BREVES = dict(zip("êéèúüë", ("", _ACUTE, _GRAVE, _HOOK, _TILDE, _DOT), strict=True))
_VNI_MARKS = {
    base: _VNI_TONES
    | ({mark: _ROOF + tone for mark, tone in _VNI_ROOFS.items()} if base in "aeo" else {})
    | ({mark: _BREVE + tone for mark, tone in _VNI_BREVES.items()} if base == "a" else {})
    for base in "aeouyôö"
}
_VNI_CODES = frozenset(_VNI) | {c for marks in _VNI_MARKS.values() for m in marks for c in (m, m.upper())}
_CODES = {Encoding.TCVN3: frozenset(_TCVN3), Encoding.VNI: _VNI_CODES | frozenset("íìÍÌ")}


def _byte_name(char: str) -> str:
    """Ký tự Tây Âu ứng với mã một byte. Windows tiếng Việt và phông ký hiệu ghi cùng mã bằng ký tự khác."""
    if "\uf020" <= char <= "\uf0ff":
        return chr(ord(char) - 0xF000)
    if char < "\u0100":
        return char
    try:
        return char.encode("cp1258").decode("latin-1")
    except UnicodeEncodeError:
        return char


def decode(text: str, encoding: Encoding, is_capital: bool = False) -> list[str]:
    """Chữ Unicode của từng ký tự gốc, để người gọi trả chữ về đúng chỗ. Dấu rời của VNI thành chuỗi rỗng."""
    chars = [_byte_name(char) if char > "\x7f" and ord(char) not in _PUNCTUATION else char for char in text]
    if encoding == Encoding.TCVN3:
        found = [_TCVN3.get(char, char) for char in chars]
    else:
        found = _decode_vni(chars)
    return [char.upper() for char in found] if is_capital else found


# Dấu câu nằm ở nửa trên của bảng mã Windows, trùng nhau ở mọi phông.
_PUNCTUATION = frozenset(map(ord, "–—‘’“”…•€™‹›†‡‰‚„"))


def _decode_vni(chars: list[str]) -> list[str]:
    found: list[str] = []
    for index, char in enumerate(chars):
        before = chars[index - 1] if index else ""
        mark = _VNI_MARKS.get(before.lower(), {}).get(char.lower())
        if mark is not None and found[-1]:
            found[-1] = _nfc(_VNI.get(before, before) + mark)
            found.append("")
        else:
            found.append(_VNI.get(char, char))
    return found


_ONSET = "ngh|ng|gh|gi|kh|nh|ch|th|tr|ph|qu|[bcdđghklmnprstvx]"
_RHYMES = (
    "a ai ao au ay am an ang anh ap ac at ach ăm ăn ăng ăp ăc ăt âu ây âm ân âng âp âc ât"
    " e eo em en eng ep ec et ê êu êm ên ênh êng êp êt êch"
    " i ia iu im in inh ip it ich iêu iêm iên iêng iêp iêc iêt"
    " o oi om on ong oong op oc ot ooc oa oai oao oay oam oan oang oanh oap oac oat oach oăm oăn oăng oăc oăt"
    " oe oen oeo oet ô ôi ôm ôn ông ôp ôc ôt ơ ơi ơm ơn ơp ơt"
    " u ua ui um un ung up uc ut uân uâng uât uây uê uêch uênh uơ uôi uôm uôn uông uôc uôt"
    " uy uya uyu uynh uyên uyêt uyt uych uyp ư ưa ưi ưu ưm ưng ưc ưt ươi ươu ươm ươn ương ươp ươc ươt"
    " y yêu yêm yên yêng yêt ynh yt ych"
).split()
_SYLLABLE = re.compile(rf"(?:{_ONSET})?(?:{'|'.join(sorted(_RHYMES, key=len, reverse=True))})")
_TONE = re.compile(f"[{_GRAVE}{_HOOK}{_TILDE}{_ACUTE}{_DOT}]")
_STOPPED = re.compile(r"(?:c|p|t|ch)$")


def is_syllable(word: str) -> bool:
    """Từ này viết được trong tiếng Việt. "đươc" và "cafộ" thì không."""
    split = unicodedata.normalize("NFD", word.lower())
    tones = _TONE.findall(split)
    plain = _nfc(_TONE.sub("", split))
    if len(tones) > 1 or not _SYLLABLE.fullmatch(plain):
        return False
    return not _STOPPED.search(plain) or (tones[:1] or [""])[0] in (_ACUTE, _DOT)


class Evidence(NamedTuple):
    """Số từ có dấu chỉ đọc được theo một cách."""

    decoded: int = 0  # chỉ thành từ tiếng Việt sau khi chuyển mã
    as_is: int = 0  # chỉ thành từ tiếng Việt khi giữ nguyên
    unreadable: int = 0  # cách nào cũng không thành từ

    def __add__(self, other: "Evidence") -> "Evidence":  # type: ignore[override]
        return Evidence(*(a + b for a, b in zip(self, other, strict=True)))

    @property
    def is_legacy(self) -> bool | None:
        """None khi chưa đủ căn cứ để chọn một cách đọc."""
        return None if self.decoded == self.as_is else self.decoded > self.as_is

    @property
    def is_doubtful(self) -> bool:
        """Lẫn hai cách đọc, hoặc phần lớn từ có dấu không đọc được bằng cách nào."""
        clear = max(self.decoded, self.as_is)
        return min(self.decoded, self.as_is) > clear // 5 or (self.unreadable > 2 and self.unreadable > clear)


def weigh(text: str, encoding: Encoding) -> Evidence:
    decoded = as_is = unreadable = 0
    for word in _marked_words(text, encoding):
        is_decoded = is_syllable("".join(decode(word, encoding)))
        is_plain = is_syllable(word)
        decoded += is_decoded and not is_plain
        as_is += is_plain and not is_decoded
        unreadable += not is_plain and not is_decoded and len(word) > 1 and not word.isupper()
    return Evidence(decoded, as_is, unreadable)


class Reading(NamedTuple):
    is_legacy: bool  # cần chuyển mã
    is_doubtful: bool  # chưa chắc đọc đúng


def settle(pieces: Sequence[tuple[str, LegacyFont]]) -> list[Reading]:
    """Cách đọc từng đoạn chữ mang tên phông cũ trong một tài liệu.

    Đoạn quá ngắn để tự chứng minh thì theo cách đọc chung của các đoạn còn lại, rồi mới theo tên phông.
    """
    evidence = [weigh(text, font.encoding) for text, font in pieces]
    common = sum(evidence, Evidence()).is_legacy
    found = []
    for (text, _), own in zip(pieces, evidence, strict=True):
        chosen = own.is_legacy if own.is_legacy is not None else common
        is_western = all(char < "\u0100" or ord(char) in _PUNCTUATION for char in text)
        is_unproven = chosen is None and not is_western
        found.append(Reading(is_western if chosen is None else chosen, own.is_doubtful or is_unproven))
    return found


def _marked_words(text: str, encoding: Encoding) -> Iterator[str]:
    """Các từ có ký tự ngoài bảng chữ cái tiếng Anh. Mã TCVN3 có cả ký hiệu như "®" và "µ"."""
    codes = _CODES[encoding]
    word = ""
    for char in f"{text} ":
        if char.isalpha() or _byte_name(char) in codes or unicodedata.combining(char):
            word += char
        elif word:
            if not word.isascii():
                yield word
            word = ""


MIN_SUSPECTS = 2


def suspects(text: str) -> set[str]:
    """Từ chỉ có nghĩa khi hiểu theo bảng mã cũ, trong đoạn không có tên phông cũ để làm chứng."""
    found: set[str] = set()
    for encoding in Encoding:
        for word in _marked_words(_nfc(text), encoding):
            is_western = all(char < "\u0100" for char in word) and re.search("[A-Za-z]", word)
            if is_western and not is_syllable(word) and is_syllable("".join(decode(word, encoding))):
                found.add(word)
    return found
