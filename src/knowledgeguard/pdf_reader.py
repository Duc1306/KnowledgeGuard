"""Đọc PDF có lớp văn bản, mỗi trang là một mục, và ghi lại trang hoặc ảnh không đọc được."""

import io
from dataclasses import dataclass, field, replace
from math import hypot
from pathlib import Path
from typing import Any, NamedTuple

from pypdf import PageObject, PdfReader
from pypdf.errors import PyPdfError
from pypdf.generic import DictionaryObject

from knowledgeguard import gaps
from knowledgeguard.docx_reader import Section
from knowledgeguard.models import Gap, GapKind
from knowledgeguard.ocr import OcrEngine, OcrError
from knowledgeguard.pdf_layout import Carried, read_layout

OCR_HEADING = "Đọc bằng OCR"
MAX_OCR_PAGES = 30  # mỗi trang mất vài giây, người tải file đang chờ
_CM_PER_POINT = 2.54 / 72
_INLINE_IMAGE = b"INLINE IMAGE"  # tên mà pypdf đặt cho ảnh nằm ngay trong nội dung trang
_PAINTS = frozenset((*b"Tj TJ ' \" Do sh S s f F f* B B* b b*".split(), _INLINE_IMAGE))


class PdfContent(NamedTuple):
    sections: list[Section]  # chỉ gồm trang có chữ, giữ đúng số trang của file
    gaps: tuple[Gap, ...]
    pages: int
    used_ocr: bool = False


@dataclass
class _Drawn:
    """Những gì một trang vẽ ra, ghi lại trong lúc pypdf lấy chữ."""

    images: frozenset[str]  # tên các ảnh mà trang dùng
    sizes: list[gaps.Size | None] = field(default_factory=list)  # None khi không tính được cỡ
    is_blank: bool = True
    depth: int = 0  # đang ở trong bao nhiêu khối lồng nhau

    def before(self, operator: bytes, operands: Any, matrix: list[float], _: list[float]) -> None:
        self.is_blank = self.is_blank and operator not in _PAINTS
        if operator == _INLINE_IMAGE or (operator == b"Do" and operands and operands[0] in self.images):
            a, b, c, d = matrix[:4]
            size = hypot(a, b) * _CM_PER_POINT, hypot(c, d) * _CM_PER_POINT
            self.sizes.append(None if self.depth else size)  # khối lồng có hệ tọa độ riêng
        self.depth += operator == b"Do"

    def after(self, operator: bytes, *_: Any) -> None:
        self.depth -= operator == b"Do"


def read_pdf(path: Path, ocr: OcrEngine | None = None) -> PdfContent:
    """Đọc các trang có chữ. Có `ocr` thì trang chỉ là một ảnh được đọc thử và mang dấu riêng."""
    sections: list[Section] = []
    found: list[Gap] = []
    reader = PdfReader(path)
    pages = reader.pages
    carried: Carried | None = None
    scanned = 0
    if len(reader.attachments) or reader.xfa:
        found.append(gaps.EMBEDDED)
    for number, page in enumerate(pages, start=1):
        name = f"Trang {number}"
        text, missing = _read_page(page)
        layout = read_layout(page, text, carried) if text else None
        carried = layout.carried if layout else None
        if layout:
            text = text if layout.text is None else layout.text
            missing += layout.gaps
        heading = name
        if ocr and any(gap in (gaps.PAGE, gaps.SCAN) for gap in missing) and scanned < MAX_OCR_PAGES:
            scanned += 1
            missing = [gap for gap in missing if gap not in (gaps.PAGE, gaps.SCAN)]
            if seen := _read_image(page, ocr):
                text, heading = f"{text}\n{seen}".strip(), f"{name}. {OCR_HEADING}"
            missing.append(gaps.OCR if seen else gaps.OCR_FAILED)
        if text:
            sections.append(Section(heading, text))
        found += [replace(gap, place=name) for gap in missing]
    used_ocr = any(gap.kind is GapKind.OCR for gap in found)
    return PdfContent(sections, tuple(dict.fromkeys(found)), len(pages), used_ocr)


def _read_image(page: PageObject, ocr: OcrEngine) -> str:
    """Chữ của trang chỉ có một ảnh. Trang ghép từ nhiều ảnh thì không chắc thứ tự nên không đọc."""
    try:
        if len(page.images) != 1:
            return ""
        picture = page.images[0].image
        if picture is None:
            return ""
        output = io.BytesIO()
        picture.convert("L").rotate(-page.rotation, expand=True).save(output, "PNG")
        return ocr.read(output.getvalue())
    except (OcrError, PyPdfError, OSError, ValueError, KeyError, NotImplementedError):
        return ""


def _read_page(page: PageObject) -> tuple[str, list[Gap]]:
    drawn = _Drawn(_image_names(page.get("/Resources"), set()))
    text = page.extract_text(visitor_operand_before=drawn.before, visitor_operand_after=drawn.after).strip()
    if text:
        missing = [gaps.SYMBOL] if "\ufffd" in text else []
        missing += filter(None, map(_annotation_gap, _items(page.get("/Annots"))))
        size = float(page.mediabox.width) * _CM_PER_POINT, float(page.mediabox.height) * _CM_PER_POINT
        return text, [*missing, *gaps.page_images(drawn.sizes, size, len(text))]
    is_empty = drawn.is_blank and not _items(page.get("/Annots"))
    return "", [] if is_empty else [gaps.PAGE]


def _items(array: Any) -> list[Any]:
    return [item.get_object() for item in (array.get_object() if array is not None else None) or ()]


def _annotation_gap(item: DictionaryObject) -> Gap | None:
    """Nội dung nằm trên lớp chú thích của trang, pypdf không trả về cùng chữ của trang."""
    parent = item.get("/Parent", DictionaryObject()).get_object()
    match item.get("/Subtype"):
        case "/Widget" if "/Sig" in (item.get("/FT"), parent.get("/FT")):
            return gaps.SIGNATURE if item.get("/V") or parent.get("/V") else None
        case "/Widget":
            value = item.get("/V", parent.get("/V"))
            return gaps.FILLED if value and str(value).strip() not in ("", "/Off") else None
        case "/FreeText" | "/Stamp" | "/Ink" | "/FileAttachment":
            return gaps.FILLED
        case "/StrikeOut":
            return gaps.STRUCK_MARK
        case "/Link" | "/Popup" | None:
            return None
    return gaps.COMMENT if str(item.get("/Contents", "")).strip() else None


def _image_names(resources: Any, seen: set[int]) -> frozenset[str]:
    """Tên ảnh trong tài nguyên của trang và của các khối lồng bên trong."""
    resources = resources.get_object() if resources is not None else None
    if not isinstance(resources, DictionaryObject) or id(resources) in seen:
        return frozenset()
    seen.add(id(resources))
    names: set[str] = set()
    for name, item in (resources.get("/XObject") or DictionaryObject()).get_object().items():
        drawing = item.get_object()
        if drawing.get("/Subtype") == "/Image":
            names.add(name)
        else:
            names |= _image_names(drawing.get("/Resources"), seen)
    return frozenset(names)
