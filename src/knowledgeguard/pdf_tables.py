"""Dựng lại hàng và cột của bảng PDF có kẻ khung, từ vị trí nét kẻ và vị trí chữ."""

from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from itertools import pairwise

from knowledgeguard.pdf_canvas import Glyph, Rule, TooComplex

SNAP = 3.0  # hai nét cách nhau dưới mức này là một đường kẻ
MIN_COVER = 0.6  # đường ngăn hai ô phải dài ít nhất chừng này cạnh ô
WORD_GAP = 0.2  # khoảng trống tính theo cỡ chữ, từ mức này là hai từ
MAX_HEADER_ROWS = 3
MAX_RULES = 2000
MAX_CELLS = 5000


@dataclass
class Region:
    """Một ô, có thể đã gộp từ nhiều hàng và cột."""

    rows: set[int]
    columns: set[int]
    glyphs: list[Glyph] = field(default_factory=list)

    @property
    def text(self) -> str:
        return cell_text(self.glyphs)

    @property
    def is_bold(self) -> bool:
        letters = [glyph.is_bold for glyph in self.glyphs if glyph.text.strip()]
        return bool(letters) and all(letters)


@dataclass
class Table:
    columns: list[float]  # các đường kẻ dọc, từ trái sang
    rows: list[float]  # các đường kẻ ngang, từ trên xuống
    grid: list[list[Region]]  # ô tại từng hàng và cột
    is_certain: bool

    def contains(self, glyph: Glyph) -> bool:
        x, y = glyph.center
        return self.columns[0] <= x <= self.columns[-1] and self.rows[-1] <= y <= self.rows[0]

    def add(self, glyph: Glyph) -> None:
        x, y = glyph.center
        column = sum(x > line for line in self.columns[1:-1])
        row = sum(y < line for line in self.rows[1:-1])
        self.grid[row][column].glyphs.append(glyph)

    @property
    def header(self) -> tuple[str, ...]:
        """Tên từng cột. Trống khi không chắc hàng nào là tiêu đề."""
        kinds = [{id(region): region for region in row}.values() for row in self.grid]
        filled = [[region for region in row if region.text] for row in kinds]
        count = 0
        while count < len(filled) and all(region.is_bold for region in filled[count]):
            count += 1
        # Bảng in đậm toàn bộ, hoặc ô tiêu đề gộp xuống tận hàng dữ liệu, thì không phân biệt được.
        if not 0 < count < len(filled) or count > MAX_HEADER_ROWS:
            return ()
        if any(max(region.rows) >= count for row in filled[:count] for region in row):
            return ()
        rows = [row for row in self.grid[:count] if len({id(region) for region in row}) > 1]
        names = [
            " / ".join(dict.fromkeys(region.text for region in column if region.text))
            for column in zip(*rows, strict=True)
        ]
        return tuple(name.rstrip(" :") for name in names) if any(names) else ()

    def lines(self, header: Sequence[str]) -> Iterator[str]:
        """Mỗi hàng là một dòng như bảng của Word, thêm tên cột trước từng ô dữ liệu khi biết chắc."""
        own_header = self.header
        for row in self.grid:
            regions = list({id(region): region for region in row}.values())
            is_header = bool(own_header) and all(region.is_bold for region in regions if region.text)
            cells = []
            for region in regions:
                is_whole_row = len(region.columns) == len(row)  # tên nhóm, đứng trên các hàng của nhóm
                covered = [header[column] for column in sorted(region.columns)] if header else []
                name = " và ".join(filter(None, dict.fromkeys(covered)))
                has_name = name and region.text and not is_header and not is_whole_row
                cells.append(f"{name}: {region.text}" if has_name else region.text)
            if any(cells):
                yield " | ".join(cells) if len(cells) > 1 else cells[0]


def find_tables(rules: Iterable[Rule]) -> list[Table]:
    merged = _merge(rules)
    tables = [table for group in _connected(merged) if (table := _table(group))]
    return [
        table
        for table in tables
        if not any(other is not table and _encloses(other, table) for other in tables)
    ]


def _merge(rules: Iterable[Rule]) -> list[Rule]:
    """Nối các đoạn cùng nằm trên một đường. Mỗi ô thường tự vẽ khung của nó."""
    merged: list[Rule] = []
    line: list[Rule] = []  # các đoạn trên cùng một đường, chưa nối
    for rule in [*sorted(rules, key=lambda rule: rule[:3]), None]:
        is_same = line and rule and rule[0] == line[0][0] and rule.position - line[0].position < 1.0
        if not is_same:
            joined_line: list[Rule] = []
            for part in sorted(line, key=lambda rule: rule.start):
                if joined_line and part.start <= joined_line[-1].end + SNAP:
                    last = joined_line[-1]
                    joined_line[-1] = last._replace(end=max(last.end, part.end))
                else:
                    joined_line.append(part)
            merged += joined_line
            line = []
        if rule:
            line.append(rule)
    if len(merged) > MAX_RULES:
        raise TooComplex
    return merged


def _touch(a: Rule, b: Rule) -> bool:
    if a.is_horizontal == b.is_horizontal:
        return False
    return a.start - SNAP <= b.position <= a.end + SNAP and b.start - SNAP <= a.position <= b.end + SNAP


def _connected(rules: list[Rule]) -> Iterator[list[Rule]]:
    rest = list(rules)
    while rest:
        group = [rest.pop()]
        for rule in group:  # danh sách dài thêm trong lúc duyệt
            near = [other for other in rest if _touch(rule, other)]
            rest = [other for other in rest if not _touch(rule, other)]
            group += near
        yield group


def _levels(values: Iterable[float]) -> list[float]:
    found: list[float] = []
    for value in sorted(values):
        if not found or value - found[-1] > SNAP:
            found.append(value)
    return found


def _table(rules: list[Rule]) -> Table | None:
    across = [rule for rule in rules if rule.is_horizontal]
    down = [rule for rule in rules if not rule.is_horizontal]
    if not across or not down:
        return None
    columns = _levels([rule.position for rule in down] + [end for r in across for end in (r.start, r.end)])
    rows = _levels([rule.position for rule in across] + [end for r in down for end in (r.start, r.end)])
    if len(columns) < 3 or len(rows) < 3:
        return None  # khung một ô, hoặc một hàng
    if len(columns) * len(rows) > MAX_CELLS:
        raise TooComplex
    rows.reverse()
    grid = [[Region({row}, {column}) for column in range(len(columns) - 1)] for row in range(len(rows) - 1)]
    for row, (top, bottom) in enumerate(pairwise(rows)):
        for column, (left, right) in enumerate(pairwise(columns)):
            if column + 2 < len(columns) and not _covers(down, right, bottom, top):
                _join(grid, grid[row][column], grid[row][column + 1])
            if row + 2 < len(rows) and not _covers(across, bottom, left, right):
                _join(grid, grid[row][column], grid[row + 1][column])
    regions = {id(region): region for row in grid for region in row}
    sizes = Counter(id(region) for row in grid for region in row)
    is_certain = all(sizes[key] == len(region.rows) * len(region.columns) for key, region in regions.items())
    has_columns = any(len({id(cell) for cell in row}) > 1 for row in grid)
    return Table(columns, rows, grid, is_certain) if has_columns and len(regions) > 2 else None


def _covers(rules: list[Rule], position: float, start: float, end: float) -> bool:
    lengths = (
        min(rule.end, end) - max(rule.start, start) for rule in rules if abs(rule.position - position) <= SNAP
    )
    return sum(length for length in lengths if length > 0) >= MIN_COVER * (end - start)


def _join(grid: list[list[Region]], left: Region, right: Region) -> None:
    if left is right:
        return
    for row in right.rows:
        for column in right.columns:
            if grid[row][column] is right:
                grid[row][column] = left
    left.rows |= right.rows
    left.columns |= right.columns


def _encloses(outer: Table, inner: Table) -> bool:
    is_inside = (
        outer.columns[0] - SNAP <= inner.columns[0]
        and inner.columns[-1] <= outer.columns[-1] + SNAP
        and outer.rows[-1] - SNAP <= inner.rows[-1]
        and inner.rows[0] <= outer.rows[0] + SNAP
    )
    if is_inside:
        outer.is_certain = False  # bảng lồng trong bảng
    return is_inside


def cell_text(glyphs: Sequence[Glyph]) -> str:
    """Chữ trong một ô, đọc từng dòng từ trên xuống rồi từ trái sang."""
    lines: list[list[Glyph]] = []
    for glyph in sorted(glyphs, key=lambda glyph: -glyph.baseline):
        if lines and lines[-1][0].baseline - glyph.baseline <= 0.4 * lines[-1][0].size:
            lines[-1].append(glyph)
        else:
            lines.append([glyph])
    return " ".join(filter(None, (joined(sorted(line, key=lambda glyph: glyph.start)) for line in lines)))


def joined(glyphs: Sequence[Glyph]) -> str:
    """Ghép chữ trên một dòng, thêm dấu cách ở chỗ hai chữ đứng xa nhau."""
    text = ""
    for before, glyph in zip([None, *glyphs], glyphs, strict=False):
        if before is not None:
            space = glyph.start - before.end
            if space > WORD_GAP * glyph.size or space < -glyph.size:
                text += " "
        text += glyph.text
    return " ".join(text.split())
