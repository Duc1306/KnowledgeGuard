"""Những chỗ trên trang PDF mà đọc chữ theo thứ tự vẽ là chưa đủ: bảng, chữ gạch ngang và phông cũ.

Trang không có chỗ nào như vậy giữ nguyên chữ do `pypdf` trả về. Trang có thì được ghép lại từ vị trí từng
chữ, sau khi đối chiếu rằng hai cách đọc thấy cùng một bộ ký tự.
"""

import re
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import replace
from itertools import groupby, islice
from typing import NamedTuple

from pypdf import PageObject
from pypdf.errors import PyPdfError

from knowledgeguard import gaps
from knowledgeguard.legacy_fonts import decode, settle
from knowledgeguard.models import Gap
from knowledgeguard.pdf_canvas import Canvas, Glyph, Rule
from knowledgeguard.pdf_tables import Table, find_tables, joined

_FAILURES = (PyPdfError, ArithmeticError, AttributeError, LookupError, RecursionError, TypeError, ValueError)
# Nét gạch ngang nằm giữa thân chữ. Nét gạch chân nằm dưới đường chân chữ, khung bảng nằm trên đỉnh chữ.
STRIKE_ZONE = (0.12, 0.5)
MAX_STRIKE_WIDTH = 0.15
MARGIN_SHARE = 0.12  # phần đầu trang dành cho lề
COLUMN_GAP = 2.0  # khoảng trống tính theo cỡ chữ, từ mức này có thể là hai cột
MIN_ALIGNED = 3  # số dòng liên tiếp thẳng cột thì nghi là bảng
_LIST_MARK = re.compile(r"[-–•+*]|\(?\w{1,4}[.)]")


class Carried(NamedTuple):
    """Bảng cuối của trang trước, để hiểu phần kéo sang trang sau."""

    columns: tuple[float, ...]
    header: tuple[str, ...]


class Layout(NamedTuple):
    text: str | None  # None khi nên giữ chữ do `pypdf` trả về
    gaps: list[Gap]
    carried: Carried | None = None


def read_layout(page: PageObject, plain: str, carried: Carried | None) -> Layout:
    try:
        is_turned = page.rotation % 180 != 0
        height = page.mediabox.width if is_turned else page.mediabox.height
        return _read(Canvas(page), plain, carried, float(height))
    except _FAILURES:
        return Layout(None, [gaps.UNCHECKED_PAGE])


def _read(canvas: Canvas, plain: str, carried: Carried | None, height: float) -> Layout:
    is_same = _letters(plain) == _letters("".join(glyph.text for glyph in canvas.glyphs))
    glyphs, is_doubtful = _unicode(canvas.glyphs)
    found = [gaps.FONT] if is_doubtful else []
    struck, strikes = _strikes(glyphs, canvas.rules)
    tables = find_tables(rule for rule in canvas.rules if rule not in strikes)
    rows = _fill(tables, [glyph for index, glyph in enumerate(glyphs) if index not in struck])
    tables = [table for table in tables if rows.get(id(table))]
    loose = [glyph for glyph in glyphs if not any(table.contains(glyph) for table in tables)]
    if _has_loose_columns(loose):
        found.append(gaps.TABLE)
    is_converted = any(glyph.font for glyph in glyphs)
    if not (is_converted or struck or tables):
        return Layout(None, found)
    if not is_same:
        # Không chắc đã thấy đủ chữ thì không thay chữ của trang, chỉ báo lại.
        found += [gaps.FONT] * is_converted + [gaps.STRUCK_LEFT] * bool(struck) + [gaps.TABLE] * bool(tables)
        return Layout(None, list(dict.fromkeys(found)))
    found += [gaps.struck(text) for text in _struck_text(glyphs, struck)]
    if any(not table.is_certain or any(not g.is_upright for g in rows[id(table)]) for table in tables):
        found.append(gaps.TABLE)
    tables.sort(key=lambda table: -table.rows[0])
    headers = {id(table): table.header for table in tables}
    if tables and not headers[id(tables[0])] and carried and _continues(tables[0], carried, glyphs, height):
        headers[id(tables[0])] = carried.header
        if not tables[0].grid[0][0].text:
            found.append(gaps.SPLIT_ROW)
    kept = [glyph for index, glyph in enumerate(glyphs) if index not in struck]
    text = "\n".join(filter(None, _lines(kept, tables, headers)))
    last = Carried(tuple(tables[-1].columns), headers[id(tables[-1])]) if tables else None
    return Layout(text, list(dict.fromkeys(found)), last)


def _letters(text: str) -> Counter[str]:
    return Counter("".join(text.split()))


def _unicode(glyphs: list[Glyph]) -> tuple[list[Glyph], bool]:
    """Chuyển các đoạn dùng phông cũ. Dấu của VNI là một chữ riêng nên phải xét cả đoạn liền nhau."""
    groups = [(font, list(group)) for font, group in groupby(glyphs, key=lambda glyph: glyph.font)]
    readings = iter(settle([(joined(group), font) for font, group in groups if font]))
    found: list[Glyph] = []
    is_doubtful = False
    for font, group in groups:
        if font is not None and (reading := next(readings)):
            is_doubtful |= reading.is_doubtful
            if reading.is_legacy:
                chars = iter(decode("".join(glyph.text for glyph in group), *font))
                group = [replace(glyph, text="".join(islice(chars, len(glyph.text)))) for glyph in group]
        found += group
    return found, is_doubtful


def _strikes(glyphs: Sequence[Glyph], rules: Iterable[Rule]) -> tuple[set[int], set[Rule]]:
    """Các chữ bị gạch ngang, và các nét gạch đó."""
    lines = sorted((rule for rule in rules if rule.is_horizontal), key=lambda rule: rule.position)
    heights = [rule.position for rule in lines]
    through: dict[Rule, list[int]] = {}
    for index, glyph in enumerate(glyphs):
        if not glyph.is_upright or not glyph.text:
            continue
        low, high = (glyph.baseline + share * glyph.size for share in STRIKE_ZONE)
        for rule in lines[bisect_left(heights, low) : bisect_right(heights, high)]:
            if rule.start <= glyph.center[0] <= rule.end and rule.width <= MAX_STRIKE_WIDTH * glyph.size:
                through.setdefault(rule, []).append(index)
    # Nét dài hơn hẳn phần chữ nằm trên nó là đường kẻ của khung hoặc của giấy.
    used = {
        rule: indexes
        for rule, indexes in through.items()
        if sum(glyphs[index].end - glyphs[index].start for index in indexes) > (rule.end - rule.start) / 2
    }
    struck = {index for indexes in used.values() for index in indexes if glyphs[index].text.strip()}
    return struck, set(used)


def _struck_text(glyphs: Sequence[Glyph], struck: set[int]) -> Iterator[str]:
    """Mỗi đoạn bị gạch liền nhau. Dấu cách giữa hai chữ bị gạch thuộc cùng đoạn."""
    run: list[Glyph] = []
    for index, glyph in enumerate(glyphs):
        if index in struck or (run and not glyph.text.strip()):
            run.append(glyph)
        elif run:
            yield joined(run)
            run = []
    if run:
        yield joined(run)


def _fill(tables: list[Table], glyphs: Iterable[Glyph]) -> dict[int, list[Glyph]]:
    """Đặt chữ vào ô, trả về các chữ khác khoảng trắng của từng bảng."""
    found: dict[int, list[Glyph]] = {}
    for glyph in glyphs:
        for table in tables:
            if table.contains(glyph):
                table.add(glyph)
                if glyph.text.strip():
                    found.setdefault(id(table), []).append(glyph)
                break
    return found


def _continues(table: Table, carried: Carried, glyphs: Iterable[Glyph], height: float) -> bool:
    """Bảng này nằm đầu trang và có đúng các cột của bảng cuối trang trước."""
    same = len(table.columns) == len(carried.columns) and all(
        abs(a - b) < 3 for a, b in zip(table.columns, carried.columns, strict=True)
    )
    top = max((g.baseline for g in glyphs if g.text.strip()), default=0.0)
    return same and bool(carried.header) and top - table.rows[0] < MARGIN_SHARE * height


def _lines(
    glyphs: Iterable[Glyph], tables: list[Table], headers: dict[int, tuple[str, ...]]
) -> Iterator[str]:
    """Các dòng theo thứ tự vẽ. Cả bảng nằm ở chỗ chữ đầu tiên của nó."""
    line: list[Glyph] = []
    shown: set[int] = set()
    for glyph in glyphs:
        table = next((table for table in tables if table.contains(glyph)), None)
        if table is not None:
            if id(table) not in shown and glyph.text.strip():
                yield joined(line)
                line = []
                shown.add(id(table))
                yield from table.lines(headers[id(table)])
            continue
        if line and (
            glyph.is_upright != line[-1].is_upright
            or abs(glyph.baseline - line[-1].baseline) > 0.6 * min(glyph.size, line[-1].size)
        ):
            yield joined(line)
            line = []
        line.append(glyph)
    yield joined(line)


Span = tuple[float, float, str]


def _has_loose_columns(glyphs: Iterable[Glyph]) -> bool:
    """Có bảng không kẻ khung: nhiều dòng liền nhau thẳng cột với khoảng trống rộng ở giữa."""
    streak = 1
    before: list[Span] = []
    for spans in _spans(glyphs):
        streak = streak + 1 if _is_aligned(before, spans) else 1
        if streak >= MIN_ALIGNED:
            return True
        before = spans
    return False


def _spans(glyphs: Iterable[Glyph]) -> Iterator[list[Span]]:
    """Các cụm chữ cách xa nhau trên từng dòng."""
    line: list[Glyph] = []
    for glyph in [*(g for g in glyphs if g.is_upright and g.text.strip()), None]:
        if line and (glyph is None or abs(glyph.baseline - line[-1].baseline) > 0.6 * line[-1].size):
            spans: list[list[Glyph]] = []
            for item in sorted(line, key=lambda g: g.start):
                if spans and item.start - spans[-1][-1].end < COLUMN_GAP * item.size:
                    spans[-1].append(item)
                else:
                    spans.append([item])
            texts = [(span[0].start, span[-1].end, joined(span)) for span in spans]
            yield texts[1:] if _LIST_MARK.fullmatch(texts[0][2]) else texts
            line = []
        if glyph is not None:
            line.append(glyph)


def _is_aligned(before: list[Span], after: list[Span]) -> bool:
    """Hai cột chỉ tính khi cột sau có số, vì tiêu ngữ và ô chữ ký cũng xếp hai cột."""
    if len(before) != len(after) or len(after) < 2:
        return False
    if len(after) == 2 and not (re.search(r"\d", before[1][2]) and re.search(r"\d", after[1][2])):
        return False
    return all(
        abs(a[0] - b[0]) < 3 or abs(a[1] - b[1]) < 3 or abs(a[0] + a[1] - b[0] - b[1]) < 6
        for a, b in zip(before[1:], after[1:], strict=True)
    )
