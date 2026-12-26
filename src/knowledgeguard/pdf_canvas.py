"""Vị trí của từng chữ và từng nét kẻ trên một trang PDF.

`pypdf` chỉ trả về chữ theo thứ tự vẽ. Muốn biết con số nằm ở cột nào, hay chữ nào bị gạch ngang, phải có tọa
độ. Phần giải mã phông vẫn dùng `pypdf`.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from math import hypot
from typing import Any, NamedTuple

from pypdf import PageObject
from pypdf.generic import ContentStream, DictionaryObject
from pypdf.generic._font import Font

from knowledgeguard.legacy_fonts import LegacyFont, font_of

Matrix = tuple[float, float, float, float, float, float]
Point = tuple[float, float]

_IDENTITY: Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
_TURNS: dict[int, Matrix] = {
    0: _IDENTITY,
    90: (0.0, -1.0, 1.0, 0.0, 0.0, 0.0),
    180: (-1.0, 0.0, 0.0, -1.0, 0.0, 0.0),
    270: (0.0, 1.0, -1.0, 0.0, 0.0, 0.0),
}
_BOLD = re.compile(r"bold|black|heavy|demi", re.IGNORECASE)
_FORCE_BOLD = 1 << 18
MAX_RULE_WIDTH = 3.0  # nét dày hơn mức này là nền màu, không phải nét kẻ
MAX_DEPTH = 10
MAX_FORMS = 500  # khối vẽ lồng nhau có thể nhân lên vô hạn trong file cố ý làm hỏng


class TooComplex(ValueError):
    """Trang có quá nhiều nét hoặc khối, thường là bản vẽ, nên không dựng lại được."""


@dataclass(frozen=True, slots=True)
class Glyph:
    text: str
    start: float  # theo hướng viết, thường là hoành độ
    end: float
    baseline: float
    size: float
    is_upright: bool
    is_bold: bool
    font: LegacyFont | None = None

    @property
    def center(self) -> Point:
        return (self.start + self.end) / 2, self.baseline + 0.3 * self.size


class Rule(NamedTuple):
    """Một nét kẻ ngang hoặc dọc."""

    is_horizontal: bool
    position: float
    start: float
    end: float
    width: float


@dataclass
class _Face:
    """Một phông của trang, kèm chữ và bề rộng của các mã đã gặp."""

    font: Font
    legacy: LegacyFont | None
    is_bold: bool
    known: dict[str, tuple[str, float]] = field(default_factory=dict)

    def look_up(self, code: str) -> tuple[str, float]:
        if code not in self.known:
            text = "".join(self.font.get_unicode_characters(code))
            self.known[code] = text, self.font.get_advance(code, font_size=1.0) / 1000
        return self.known[code]


@dataclass(frozen=True)
class _State:
    matrix: Matrix
    face: _Face | None = None
    size: float = 1.0
    char_spacing: float = 0.0
    word_spacing: float = 0.0
    scale: float = 1.0
    leading: float = 0.0
    rise: float = 0.0
    line_width: float = 1.0


def _times(m: Sequence[float], n: Matrix) -> Matrix:
    a, b, c, d, e, f = map(float, m)
    return (
        a * n[0] + b * n[2],
        a * n[1] + b * n[3],
        c * n[0] + d * n[2],
        c * n[1] + d * n[3],
        e * n[0] + f * n[2] + n[4],
        e * n[1] + f * n[3] + n[5],
    )


def _at(matrix: Matrix, x: float, y: float) -> Point:
    return x * matrix[0] + y * matrix[2] + matrix[4], x * matrix[1] + y * matrix[3] + matrix[5]


class Canvas:
    """Chữ theo thứ tự vẽ và các nét kẻ của một trang."""

    def __init__(self, page: PageObject) -> None:
        self.glyphs: list[Glyph] = []
        self.rules: list[Rule] = []
        self._pdf = page.pdf
        self._faces: dict[int, _Face | None] = {}
        self._forms = 0
        contents = page.get("/Contents")
        if contents is not None and (contents := contents.get_object()) is not None:
            turn = _TURNS.get(int(page.rotation) % 360, _IDENTITY)
            self._draw(contents, page.get("/Resources"), _State(turn), 0)

    def _draw(self, contents: Any, resources: Any, state: _State, depth: int) -> None:
        resources = resources.get_object() if resources is not None else DictionaryObject()
        stack: list[_State] = []
        text = line = _IDENTITY
        path: list[list[Point]] = []
        for operands, operator in ContentStream(contents, self._pdf, "bytes").operations:
            match operator:
                case b"q":
                    stack.append(state)
                case b"Q" if stack:
                    state = stack.pop()
                case b"cm":
                    state = replace(state, matrix=_times(operands, state.matrix))
                case b"w":
                    state = replace(state, line_width=float(operands[0]))
                case b"BT":
                    text = line = _IDENTITY
                case b"Tf":
                    face = self._face(resources, operands[0])
                    state = replace(state, face=face, size=float(operands[1]))
                case b"Tc":
                    state = replace(state, char_spacing=float(operands[0]))
                case b"Tw":
                    state = replace(state, word_spacing=float(operands[0]))
                case b"Tz":
                    state = replace(state, scale=float(operands[0]) / 100)
                case b"TL":
                    state = replace(state, leading=float(operands[0]))
                case b"Ts":
                    state = replace(state, rise=float(operands[0]))
                case b"Td" | b"TD":
                    if operator == b"TD":
                        state = replace(state, leading=-float(operands[1]))
                    text = line = _times((1, 0, 0, 1, operands[0], operands[1]), line)
                case b"Tm":
                    text = line = _times(operands, _IDENTITY)
                case b"T*":
                    text = line = _times((1, 0, 0, 1, 0, -state.leading), line)
                case b"Tj" | b"TJ" | b"'" | b'"':
                    if operator == b'"':
                        state = replace(
                            state, word_spacing=float(operands[0]), char_spacing=float(operands[1])
                        )
                    if operator in (b"'", b'"'):
                        text = line = _times((1, 0, 0, 1, 0, -state.leading), line)
                    shown = operands[0] if operator == b"TJ" else operands[-1:]
                    text = self._show(shown, text, state)
                case b"re":
                    x, y, w, h = map(float, operands)
                    corners = ((x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y))
                    path.append([_at(state.matrix, *corner) for corner in corners])
                case b"m":
                    path.append([_at(state.matrix, *map(float, operands))])
                case b"l" if path:
                    path[-1].append(_at(state.matrix, *map(float, operands)))
                case b"c" | b"v" | b"y" if path:
                    path[-1].append(_at(state.matrix, *map(float, operands[-2:])))
                case b"h" if path:
                    path[-1].append(path[-1][0])
                case b"S" | b"s" | b"f" | b"F" | b"f*" | b"B" | b"B*" | b"b" | b"b*" | b"n":
                    if operator in (b"s", b"b", b"b*"):
                        path = [[*points, points[0]] for points in path]
                    if operator not in (b"S", b"s", b"n"):
                        self.rules += filter(None, map(_filled_rule, path))
                    if operator not in (b"f", b"F", b"f*", b"n"):
                        width = state.line_width * hypot(state.matrix[0], state.matrix[1])
                        self.rules += (rule for points in path for rule in _stroked_rules(points, width))
                    path = []
                case b"Do" if depth < MAX_DEPTH:
                    self._draw_form(resources, operands[0], state, depth)

    def _draw_form(self, resources: DictionaryObject, name: str, state: _State, depth: int) -> None:
        form = (resources.get("/XObject") or DictionaryObject()).get_object().get(name)
        form = form.get_object() if form is not None else None
        if form is None or form.get("/Subtype") != "/Form":
            return
        self._forms += 1
        if self._forms > MAX_FORMS:
            raise TooComplex
        inner = _times(form.get("/Matrix") or _IDENTITY, state.matrix)
        self._draw(form, form.get("/Resources", resources), replace(state, matrix=inner), depth + 1)

    def _face(self, resources: DictionaryObject, name: str) -> _Face | None:
        fonts = (resources.get("/Font") or DictionaryObject()).get_object()
        found = fonts.get(name)
        found = found.get_object() if found is not None else None
        if not isinstance(found, DictionaryObject):
            return None
        if id(found) not in self._faces:
            self._faces[id(found)] = _read_face(found)
        return self._faces[id(found)]

    def _show(self, shown: Iterable[Any], text: Matrix, state: _State) -> Matrix:
        """Ghi lại các chữ được vẽ, trả về vị trí của chữ kế tiếp."""
        face = state.face
        if face is None:
            return text
        for item in shown:
            if not isinstance(item, bytes):
                move = -float(item) / 1000 * state.size * state.scale
                text = _times((1, 0, 0, 1, move, 0), text)
                continue
            for code in face.font.decode(item):
                char, width = face.look_up(code)
                spacing = face.font.get_spacing(
                    code, character_spacing=state.char_spacing, word_spacing=state.word_spacing
                )
                drawn = width * state.size * state.scale
                self.glyphs.append(_glyph(char, drawn, _times(text, state.matrix), state, face))
                text = _times((1, 0, 0, 1, drawn + spacing * state.scale, 0), text)
        return text


def _read_face(resource: DictionaryObject) -> _Face | None:
    try:
        font = Font.from_font_resource(resource)
    except (AttributeError, TypeError):  # `pypdf` cũng bỏ qua phông hỏng như vậy
        return None
    is_bold = _BOLD.search(font.name) is not None or bool(font.font_descriptor.flags & _FORCE_BOLD)
    return _Face(font, font_of(font.name), is_bold)


def _glyph(char: str, width: float, matrix: Matrix, state: _State, face: _Face) -> Glyph:
    length = hypot(matrix[0], matrix[1]) or 1.0
    right, up = matrix[0] / length, matrix[1] / length
    x, y = _at(matrix, 0, state.rise)
    start = x * right + y * up
    return Glyph(
        char,
        start,
        start + width * length,
        y * right - x * up,
        abs(state.size) * hypot(matrix[2], matrix[3]),
        right > 0.999,
        face.is_bold,
        face.legacy,
    )


def _filled_rule(points: list[Point]) -> Rule | None:
    """Nhiều phần mềm vẽ nét kẻ thành một hình chữ nhật rất mỏng được tô kín."""
    xs, ys = zip(*points, strict=True)
    width, height = max(xs) - min(xs), max(ys) - min(ys)
    if height <= MAX_RULE_WIDTH and width > 2 * height:
        return Rule(True, (max(ys) + min(ys)) / 2, min(xs), max(xs), height)
    if width <= MAX_RULE_WIDTH and height > 2 * width:
        return Rule(False, (max(xs) + min(xs)) / 2, min(ys), max(ys), width)
    return None


def _stroked_rules(points: list[Point], width: float) -> Iterable[Rule]:
    if width > MAX_RULE_WIDTH:
        return
    for (x0, y0), (x1, y1) in zip(points, points[1:], strict=False):
        if abs(y1 - y0) < 0.5 < abs(x1 - x0):
            yield Rule(True, (y0 + y1) / 2, min(x0, x1), max(x0, x1), width)
        elif abs(x1 - x0) < 0.5 < abs(y1 - y0):
            yield Rule(False, (x0 + x1) / 2, min(y0, y1), max(y0, y1), width)
