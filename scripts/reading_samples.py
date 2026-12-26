"""File Word, PDF và Markdown tự sinh để đo bộ đọc. Mỗi mẫu biết trước nội dung đúng.

Đây là file giả lập, chưa phải file thật của công ty. Chữ TCVN3 trong mẫu được chuyển bằng `iconv`, không dùng
bảng mã của chương trình, để bảng mã sai thì mẫu phát hiện được.
"""

import zipfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape

LEAVE = "Nhân viên chính thức được nghỉ phép 12 ngày mỗi năm."
PARKING = "Phụ cấp gửi xe tối đa 150.000 đồng/tháng, chi trả trước ngày 5."
REPEALED = "Nhân viên thử việc được hoàn ứng 5.000.000 đồng."
TCVN3_LEAVE = "Nh©n viªn chÝnh thøc ®\xad\xeec nghØ phÐp 12 ngµy mçi n¨m."
TCVN3_PARKING = "Phô cÊp göi xe tèi ®a 150.000 ®ång/th¸ng, chi tr¶ tr\xadíc ngµy 5."
TCVN3_TITLE = "§iÒu 1. NghØ phÐp"
TCVN3_CAPITALS = "quy ®Þnh nghØ phÐp"  # phông .VnTimeH hiện thành chữ hoa
VNI_LEAVE = "Nhaân vieân chính thöùc ñöôïc nghæ pheùp 12 ngaøy moãi naêm."
VNI_PARKING = "Phuï caáp göûi xe toái ña 150.000 ñoàng/thaùng, chi traû tröôùc ngaøy 5."


@dataclass(frozen=True)
class Sample:
    """`facts` là các nhóm chữ phải nằm trên cùng một dòng. `banned` là chữ không được đọc như quy định."""

    name: str
    suffix: str
    write: Callable[[Path], object]
    facts: tuple[tuple[str, ...], ...] = ()
    banned: tuple[str, ...] = ()
    is_plain: bool = False  # file bình thường, không được báo thiếu phần quan trọng


# Word


_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def run(text: str, props: str = "") -> str:
    return f'<w:r><w:rPr>{props}</w:rPr><w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def para(*runs: str, style: str = "") -> str:
    chosen = f'<w:pStyle w:val="{style}"/>' if style else ""
    return f"<w:p><w:pPr>{chosen}</w:pPr>{''.join(runs)}</w:p>"


def face(name: str) -> str:
    return f'<w:rFonts w:ascii="{name}" w:hAnsi="{name}"/>'


def style(name: str, props: str, kind: str = "paragraph", more: str = "") -> str:
    return f'<w:style w:type="{kind}" w:styleId="{name}"{more}><w:rPr>{props}</w:rPr></w:style>'


def docx(body: str, styles: str = "") -> Callable[[Path], None]:
    def write(path: Path) -> None:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("word/document.xml", f"<w:document {_W}><w:body>{body}</w:body></w:document>")
            archive.writestr("word/styles.xml", f"<w:styles {_W}>{styles}</w:styles>")

    return write


# PDF


@dataclass
class Page:
    """Một trang vẽ bằng lệnh PDF. Tọa độ tính từ góc dưới bên trái, đơn vị point."""

    turn: int = 0
    drawing: list[str] = field(default_factory=list)

    def text(self, x: float, y: float, text: str, font: str = "Unicode", size: float = 10) -> "Page":
        if font.startswith("Unicode"):
            shown = f"<{text.encode('utf-16-be').hex()}>"
        else:
            shown = f"<{text.encode('latin-1').hex()}>"
        self.drawing.append(f"BT /{font} {size} Tf 1 0 0 1 {x} {y} Tm {shown} Tj ET")
        return self

    def line(self, x0: float, y0: float, x1: float, y1: float) -> "Page":
        self.drawing.append(f"0.5 w {x0} {y0} m {x1} {y1} l S")
        return self

    def bar(self, x: float, y: float, width: float, height: float = 0.5) -> "Page":
        """Nét kẻ vẽ bằng hình chữ nhật mỏng tô kín, như Word xuất ra."""
        self.drawing.append(f"{x} {y} {width} {height} re f")
        return self

    def frame(self, columns: Iterable[float], rows: Iterable[float]) -> "Page":
        columns, rows = list(columns), list(rows)
        for x in columns:
            self.line(x, rows[0], x, rows[-1])
        for y in rows:
            self.line(columns[0], y, columns[-1], y)
        return self


CHAR = 0.5  # mọi chữ trong PDF mẫu rộng nửa cỡ chữ
_LEGACY = {"Abc": ".VnTime", "AbcCapital": ".VnTimeH", "Vni": "VNI-Times", "Plain": "Helvetica"}


def pdf(*pages: Page) -> Callable[[Path], None]:
    chars = "".join(
        sorted({chr(code) for code in (*range(32, 127), *range(0xA0, 0x250), *range(0x1EA0, 0x1EFA))})
    )
    mapping = "\n".join(f"<{ord(c):04x}> <{ord(c):04x}>" for c in chars)
    cmap = (
        "begincmap\n1 begincodespacerange <0000> <ffff> endcodespacerange\n"
        f"{len(chars)} beginbfchar\n{mapping}\nendbfchar\nendcmap"
    )
    objects: list[str] = ["", "", f"<< /Length {len(cmap)} >>\nstream\n{cmap}\nendstream"]
    fonts = []
    for name, base in (("Unicode", "TimesNewRoman"), ("UnicodeBold", "TimesNewRoman-Bold")):
        objects.append(
            f"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /{base} /DW 500"
            " /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> >>"
        )
        objects.append(
            f"<< /Type /Font /Subtype /Type0 /BaseFont /{base} /Encoding /Identity-H"
            f" /DescendantFonts [{len(objects)} 0 R] /ToUnicode 3 0 R >>"
        )
        fonts.append(f"/{name} {len(objects)} 0 R")
    for name, base in _LEGACY.items():
        objects.append(
            f"<< /Type /Font /Subtype /TrueType /BaseFont /{base} /Encoding /WinAnsiEncoding"
            f" /FirstChar 0 /LastChar 255 /Widths [{' 500' * 256}] >>"
        )
        fonts.append(f"/{name} {len(objects)} 0 R")
    kids = []
    for page in pages:
        stream = "\n".join(page.drawing)
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Rotate {page.turn}"
            f" /Resources << /Font << {' '.join(fonts)} >> >> /Contents {len(objects)} 0 R >>"
        )
        kids.append(f"{len(objects)} 0 R")
    objects[0] = "<< /Type /Catalog /Pages 2 0 R >>"
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"

    def write(path: Path) -> None:
        out, offsets = b"%PDF-1.4\n", []
        for number, body in enumerate(objects, start=1):
            offsets.append(len(out))
            out += f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1")
        table = "".join(f"{offset:010d} 00000 n \n" for offset in offsets)
        out += (
            f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n{table}"
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{len(out)}\n%%EOF"
        ).encode()
        path.write_bytes(out)

    return write


COLUMNS = (60, 160, 260, 360, 460)
HEADER = ("Khu vực", "Đối tượng", "Phụ cấp", "Từ xa")
ROWS = (
    ("Hà Nội", "Chính thức", "300.000 đồng", "2 ngày"),
    ("Hà Nội", "Thử việc", "200.000 đồng", "1 ngày"),
    ("Đà Nẵng", "Chính thức", "250.000 đồng", "3 ngày"),
)
# Chỉ đòi con số nằm đúng hàng. Không đòi tên cột, để bộ đọc cũ không bị chấm sai vì thiếu tên cột.
TABLE_FACTS = ROWS


def _grid(page: Page, by_column: bool = False, top: float = 700, header: bool = True) -> Page:
    """Bảng kẻ khung 4 cột. `by_column` vẽ hết cột này sang cột khác, như vài phần mềm xuất báo cáo."""
    lines = ((HEADER,) if header else ()) + ROWS
    page.frame(COLUMNS, [top - 20 * n for n in range(len(lines) + 1)])
    cells = [(r, c) for r in range(len(lines)) for c in range(4)]
    for r, c in sorted(cells, key=lambda cell: cell[::-1]) if by_column else cells:
        font = "UnicodeBold" if header and r == 0 else "Unicode"
        page.text(COLUMNS[c] + 4, top - 14 - 20 * r, lines[r][c], font)
    return page


def _wrapped() -> Page:
    """Ô dài xuống dòng, và chữ được vẽ theo từng dòng ngang qua cả bảng."""
    page = Page().frame((60, 200, 340, 480), (700, 680, 640, 600))
    for x, text in ((64, "Nhóm"), (204, "Hạn mức ngày"), (344, "Hạn mức đêm")):
        page.text(x, 686, text, "UnicodeBold")
    for y, cells in (
        (668, ("Nhân viên văn", "300.000 đồng", "500.000 đồng")),
        (654, ("phòng Hà Nội", "mỗi người", "mỗi người")),
        (628, ("Nhân viên nhà", "200.000 đồng", "400.000 đồng")),
        (614, ("máy Hải Phòng", "mỗi người", "mỗi người")),
    ):
        for x, text in zip((64, 204, 344), cells, strict=True):
            page.text(x, y, text)
    return page


def _merged() -> Page:
    """Tiêu đề hai tầng, và ô "Hà Nội" gộp hai hàng."""
    page = Page()
    for x, top, bottom in (
        (60, 700, 600),
        (160, 700, 600),
        (260, 700, 600),
        (360, 680, 600),
        (460, 700, 600),
    ):
        page.line(x, top, x, bottom)
    for y, left in ((700, 60), (680, 260), (660, 60), (640, 160), (620, 60), (600, 60)):
        page.line(left, y, 460, y)
    page.text(64, 676, "Khu vực", "UnicodeBold").text(164, 676, "Đối tượng", "UnicodeBold")
    page.text(264, 686, "Phụ cấp", "UnicodeBold")
    page.text(264, 666, "Ngày thường", "UnicodeBold").text(364, 666, "Ngày lễ", "UnicodeBold")
    page.text(64, 636, "Hà Nội")
    for y, cells in (
        (646, ("Chính thức", "300.000 đồng", "600.000 đồng")),
        (626, ("Thử việc", "200.000 đồng", "400.000 đồng")),
    ):
        for x, text in zip((164, 264, 364), cells, strict=True):
            page.text(x, y, text)
    for x, text in zip(
        (64, 164, 264, 364), ("Đà Nẵng", "Chính thức", "250.000 đồng", "500.000 đồng"), strict=True
    ):
        page.text(x, 606, text)
    return page


def _loose() -> Page:
    page = Page()
    for number, row in enumerate((HEADER, *ROWS)):
        for x, text in zip(COLUMNS, row, strict=False):
            page.text(x, 700 - 16 * number, text)
    return page


def _split_row() -> tuple[Page, Page]:
    """Hàng cuối của bảng bị cắt đôi: tên khu vực ở trang trước, phần còn lại ở trang sau."""
    first = _grid(Page(), top=140)
    second = Page().frame(COLUMNS, (740, 720, 700))
    for x, text in zip(COLUMNS[1:], ("bán thời gian", "90.000 đồng", "4 ngày"), strict=False):
        second.text(x + 4, 726, text)
    for x, text in zip(COLUMNS, ("Huế", "Chính thức", "80.000 đồng", "5 ngày"), strict=False):
        second.text(x + 4, 706, text)
    return first, second


def _landscape() -> Page:
    """Trang nằm ngang: nội dung vẽ dọc trên giấy rồi xoay 90 độ khi hiển thị."""
    upright = _grid(Page(), top=500)
    page = Page(turn=90)
    page.drawing = ["q 0 1 -1 0 612 0 cm", *upright.drawing, "Q"]
    return page


def _form() -> Page:
    """Quốc hiệu và ô chữ ký xếp hai cột, danh sách đánh số có con số thẳng hàng."""
    page = Page()
    for y, left, right in (
        (740, "CÔNG TY A", "CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM"),
        (726, "PHÒNG NHÂN SỰ", "Độc lập - Tự do - Hạnh phúc"),
        (712, "Số: 12/QĐ-NS", "Hà Nội, ngày 5 tháng 1 năm 2026"),
    ):
        page.text(150 - 2.5 * len(left), y, left).text(430 - 2.5 * len(right), y, right)
    page.text(60, 680, LEAVE).text(60, 666, PARKING)
    for number, text in enumerate(("5 ngày khi kết hôn", "3 ngày khi có tang", "2 ngày khi chuyển nhà"), 1):
        page.text(60, 650 - 14 * number, f"{number}.").text(90, 650 - 14 * number, text)
    for y, left, right in ((560, "NGƯỜI LẬP", "GIÁM ĐỐC"), (546, "(Ký tên)", "(Ký, đóng dấu)")):
        page.text(150 - 2.5 * len(left), y, left).text(430 - 2.5 * len(right), y, right)
    return page


def _under(page: Page, x: float, y: float, text: str) -> Page:
    return page.text(x, y, text).bar(x, y - 1.5, len(text) * 10 * CHAR)


def _through(page: Page, x: float, y: float, text: str) -> Page:
    return page.text(x, y, text).bar(x, y + 2.6, len(text) * 10 * CHAR)


# Markdown


def markdown(body: str) -> Callable[[Path], None]:
    def write(path: Path) -> None:
        path.write_text(f"---\n{META}---\n\n## Điều 1. Nghỉ phép\n\n{body}\n", encoding="utf-8")

    return write


META = """id: MAU
version: v1
title: Tài liệu mẫu
owner: Phòng Nhân sự
status: published
effective_from: 2026-01-01
effective_to:
supersedes:
"""

ABC, ABC_CAPITAL, VNI = face(".VnTime"), face(".VnTimeH"), face("VNI-Times")
BOTH = ((LEAVE,), (PARKING,))

SAMPLES = (
    Sample("Word TCVN3, phông ghi ở từng chữ", ".docx",
           docx(para(run(TCVN3_LEAVE, ABC)) + para(run(TCVN3_PARKING, ABC))), BOTH),
    Sample("Word TCVN3, phông ghi ở kiểu mặc định, tiêu đề .VnTimeH", ".docx",
           docx(para(run(TCVN3_CAPITALS, ABC_CAPITAL)) + para(run(TCVN3_TITLE, "<w:b/>"))
                + para(run(TCVN3_LEAVE)) + para(run(TCVN3_PARKING)),
                style("Normal", ABC, more=' w:default="1"')),
           (("QUY ĐỊNH NGHỈ PHÉP",), *BOTH)),
    Sample("Word VNI, một từ bị cắt thành hai mẩu", ".docx",
           docx(para(run(VNI_LEAVE[:14], VNI), run(VNI_LEAVE[14:], VNI)) + para(run(VNI_PARKING, VNI))),
           BOTH),
    Sample("Word mang tên phông .VnTime nhưng chữ đã là Unicode", ".docx",
           docx(para(run(LEAVE, ABC)) + para(run(PARKING, ABC))), BOTH, is_plain=True),
    Sample("Word TCVN3 đã đổi phông sang Times New Roman", ".docx",
           docx(para(run(TCVN3_LEAVE, face("Times New Roman"))) + para(run(TCVN3_PARKING))), BOTH),
    Sample("Word có câu gạch ngang", ".docx",
           docx(para(run(LEAVE)) + para(run(REPEALED, "<w:strike/>"))), ((LEAVE,),), ("5.000.000",)),
    Sample("Word gạch ngang đặt theo kiểu chữ", ".docx",
           docx(para(run(LEAVE)) + para(run(REPEALED, '<w:rStyle w:val="Bo"/>')),
                style("Bo", "<w:strike/>", "character")), ((LEAVE,),), ("5.000.000",)),
    Sample("Word chữ ẩn đặt theo kiểu đoạn", ".docx",
           docx(para(run(LEAVE)) + para(run(REPEALED), style="An"), style("An", "<w:vanish/>")),
           ((LEAVE,),), ("5.000.000",)),
    Sample("Word bình thường", ".docx",
           docx(para(run(LEAVE)) + para(run(PARKING, "<w:u w:val='single'/>"))), BOTH, is_plain=True),
    Sample("PDF TCVN3", ".pdf",
           pdf(Page().text(60, 700, TCVN3_LEAVE, "Abc").text(60, 680, TCVN3_PARKING, "Abc")), BOTH),
    Sample("PDF TCVN3 có tiêu đề .VnTimeH", ".pdf",
           pdf(Page().text(60, 720, TCVN3_CAPITALS, "AbcCapital").text(60, 700, TCVN3_LEAVE, "Abc")),
           (("QUY ĐỊNH NGHỈ PHÉP",), (LEAVE,))),
    Sample("PDF VNI", ".pdf",
           pdf(Page().text(60, 700, VNI_LEAVE, "Vni").text(60, 680, VNI_PARKING, "Vni")), BOTH),
    Sample("PDF TCVN3 không rõ tên phông", ".pdf",
           pdf(Page().text(60, 700, TCVN3_LEAVE, "Plain").text(60, 680, TCVN3_PARKING, "Plain")), BOTH),
    Sample("PDF bảng kẻ khung", ".pdf", pdf(_grid(Page())), TABLE_FACTS),
    Sample("PDF bảng vẽ theo từng cột", ".pdf", pdf(_grid(Page(), by_column=True)), TABLE_FACTS),
    Sample("PDF bảng có ô xuống dòng", ".pdf", pdf(_wrapped()),
           (("Nhân viên văn phòng Hà Nội", "300.000 đồng", "500.000 đồng"),
            ("Nhân viên nhà máy Hải Phòng", "200.000 đồng", "400.000 đồng"))),
    Sample("PDF bảng gộp ô, tiêu đề hai tầng", ".pdf", pdf(_merged()),
           (("Hà Nội", "Chính thức", "300.000", "600.000"),
            ("Hà Nội", "Thử việc", "200.000", "400.000"), ("Đà Nẵng", "Chính thức", "250.000", "500.000"))),
    Sample("PDF bảng trên trang nằm ngang", ".pdf", pdf(_landscape()), TABLE_FACTS),
    Sample("PDF bảng kéo sang trang sau", ".pdf",
           pdf(_grid(Page(), top=140), _grid(Page(), top=740, header=False)), TABLE_FACTS),
    Sample("PDF một hàng bị cắt giữa hai trang", ".pdf", pdf(*_split_row()),
           (("Đà Nẵng", "bán thời gian", "90.000 đồng"),)),
    Sample("PDF bảng không kẻ khung", ".pdf", pdf(_loose()), TABLE_FACTS),
    Sample("PDF có câu gạch ngang", ".pdf",
           pdf(_through(Page().text(60, 700, LEAVE), 60, 680, REPEALED)), ((LEAVE,),), ("5.000.000",)),
    Sample("PDF gạch ngang giữa câu", ".pdf",
           pdf(_through(Page().text(60, 700, "Từ xa tối đa "), 125, 700, "3 ngày/tuần")
               .text(185, 700, "2 ngày/tuần.")),
           (("Từ xa tối đa 2 ngày/tuần.",),), ("3 ngày/tuần",)),
    Sample("PDF gạch chân, vẫn còn hiệu lực", ".pdf",
           pdf(_under(Page().text(60, 700, LEAVE), 60, 680, PARKING)), BOTH, is_plain=True),
    Sample("PDF có quốc hiệu, danh sách và ô chữ ký", ".pdf", pdf(_form()), BOTH, is_plain=True),
    Sample("Markdown có quy định trong chú thích HTML", ".md",
           markdown(f"{LEAVE}\n\n<!-- {REPEALED} -->"), ((LEAVE,),), ("5.000.000",)),
    Sample("Markdown có câu gạch ngang", ".md",
           markdown(f"{LEAVE}\n\n~~{REPEALED}~~"), ((LEAVE,),), ("5.000.000",)),
    Sample("Markdown lấy nội dung bằng shortcode", ".md",
           markdown(f'{LEAVE}\n\n{{{{< include "gui-xe.md" >}}}}'), BOTH),
    Sample("Markdown chép từ file TCVN3", ".md", markdown(f"{TCVN3_LEAVE}\n{TCVN3_PARKING}"), BOTH),
    Sample("Markdown có lệnh cho công cụ và shortcode bao quanh", ".md",
           markdown("<!-- markdownlint-disable MD013 -->\n{{% panel %}}\n"
                    f"{LEAVE}\n{{{{% /panel %}}}}\n{PARKING}"),
           BOTH, is_plain=True),
)  # fmt: skip
