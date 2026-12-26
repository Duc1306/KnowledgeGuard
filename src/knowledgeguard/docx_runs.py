"""Định dạng thật của từng mẩu chữ (run) trong Word: phông cũ, chữ ẩn và chữ gạch ngang.

Định dạng có thể ghi ngay ở mẩu chữ, hoặc đến từ kiểu chữ, kiểu đoạn và mặc định của file. Chỉ xem chỗ ghi
trực tiếp thì chữ ẩn hay chữ gạch ngang đặt theo kiểu sẽ được đọc như quy định còn hiệu lực.
"""

from collections.abc import Iterator
from itertools import groupby
from typing import NamedTuple
from xml.etree.ElementTree import Element

from knowledgeguard.docx_xml import attribute, characters, child, is_on, name, value
from knowledgeguard.legacy_fonts import LegacyFont, decode, font_of, settle


class RunFormat(NamedTuple):
    font: LegacyFont | None
    is_hidden: bool
    is_struck: bool


class RunFormats:
    def __init__(self, styles: Element | None) -> None:
        found = [node for node in styles if name(node) == "style"] if styles is not None else []
        self._styles = {attribute(node, "styleId"): node for node in found}
        self._default = {
            attribute(node, "type"): attribute(node, "styleId")
            for node in found
            if attribute(node, "default") in ("1", "true")
        }
        self._base = child(styles, "docDefaults", "rPrDefault", "rPr")

    def _chain(self, style_id: str | None) -> list[Element]:
        """Thuộc tính chữ của kiểu này, rồi của các kiểu mà nó kế thừa."""
        seen: list[str | None] = []
        found: list[Element] = []
        while style_id in self._styles and style_id not in seen:
            seen.append(style_id)
            style = self._styles[style_id]
            if (properties := child(style, "rPr")) is not None:
                found.append(properties)
            style_id = value(style, "basedOn")
        return found

    def of(self, run: Element, paragraph: Element) -> RunFormat:
        own = child(run, "rPr")
        by_character = self._chain(value(own, "rStyle") or self._default.get("character"))
        by_paragraph = self._chain(value(paragraph, "pPr", "pStyle") or self._default.get("paragraph"))

        def toggled(flag: str) -> bool:
            if (direct := is_on(own, flag)) is not None:
                return direct
            levels = [next((on for item in chain if (on := is_on(item, flag)) is not None), False)
                      for chain in (by_character, by_paragraph)]  # fmt: skip
            # Word đảo trạng thái khi cả kiểu chữ và kiểu đoạn cùng bật.
            return levels[0] != levels[1] or (not any(levels) and is_on(self._base, flag) is True)

        sources = [item for item in (own, *by_character, *by_paragraph, self._base) if item is not None]
        double = next((on for item in sources if (on := is_on(item, "dstrike")) is not None), False)
        return RunFormat(_font(sources), toggled("vanish"), toggled("strike") or double)


def _font(sources: list[Element]) -> LegacyFont | None:
    """Phông của chữ có dấu, hoặc của chữ không dấu khi chỉ phông đó là phông cũ."""
    return _resolved(sources, "hAnsi") or _resolved(sources, "ascii")


def _resolved(sources: list[Element], slot: str) -> LegacyFont | None:
    for source in sources:
        fonts = child(source, "rFonts")
        if attribute(fonts, f"{slot}Theme"):
            return None  # phông theo chủ đề của Office luôn là Unicode
        if chosen := attribute(fonts, slot):
            return font_of(chosen)
    return None


class Runs:
    """Định dạng của mọi mẩu chữ trong một file. Chữ phông cũ được chuyển sang Unicode ngay trong `parts`."""

    def __init__(self, formats: RunFormats, parts: list[Element]) -> None:
        self.hidden: set[Element] = set()
        self.struck: set[Element] = set()
        self.struck_text: dict[Element, str] = {}  # chữ bị gạch của từng đoạn văn
        self.doubtful: list[Element] = []  # đoạn văn có chữ phông cũ chưa chắc đọc đúng
        # Đoạn văn mà chữ đọc ra khác chữ nằm trong file, nên không ghi Track Changes vào được.
        self.altered: set[Element] = set()
        legacy: list[tuple[Element, LegacyFont, list[tuple[Element, str]]]] = []
        for paragraph in (node for part in parts for node in part.iter() if name(node) == "p"):
            runs = [(run, formats.of(run, paragraph)) for run in _runs(paragraph)]
            for run, style in runs:
                self._note(paragraph, run, style)
            for font, group in groupby(runs, key=lambda item: item[1].font):
                texts = [(node, characters(node)) for run, _ in group for node in run]
                if font is not None and any(text for _, text in texts):
                    legacy.append((paragraph, font, texts))
        self._convert(legacy)
        for paragraph in self.struck_text:
            struck = (run for run in _runs(paragraph) if run in self.struck and run not in self.hidden)
            self.struck_text[paragraph] = "".join(characters(node) for run in struck for node in run)

    def _note(self, paragraph: Element, run: Element, style: RunFormat) -> None:
        if style.is_hidden:
            self.hidden.add(run)
        if not any(characters(node).strip() for node in run):
            return
        if style.is_struck and not style.is_hidden:
            self.struck.add(run)
            self.struck_text[paragraph] = ""
        is_marked_directly = is_on(child(run, "rPr"), "vanish") is True
        if style.font is not None or run in self.struck or style.is_hidden != is_marked_directly:
            self.altered.add(paragraph)

    def _convert(self, legacy: list[tuple[Element, LegacyFont, list[tuple[Element, str]]]]) -> None:
        pieces = [("".join(text for _, text in texts), font) for _, font, texts in legacy]
        for (paragraph, font, texts), (text, _), reading in zip(legacy, pieces, settle(pieces), strict=True):
            has_soft_hyphen = any(name(node) == "softHyphen" for node, _ in texts)
            if reading.is_doubtful or has_soft_hyphen:
                self.doubtful.append(paragraph)  # dấu nối ẩn có thể là chữ "ư" của TCVN3
            if not reading.is_legacy:
                continue
            found = decode(text, *font)
            start = 0
            for node, before in texts:
                if name(node) == "t":
                    node.text = "".join(found[start : start + len(before)])
                start += len(before)


def _runs(paragraph: Element) -> Iterator[Element]:
    """Các mẩu chữ của đoạn văn, không tính đoạn văn khác nằm bên trong như hộp chữ."""
    for node in paragraph:
        if name(node) == "r":
            yield node
        if name(node) != "p":
            yield from _runs(node)
