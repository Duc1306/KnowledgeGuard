"""Nhận ra hai quy định trái nhau ở phần chữ: bắt buộc và được miễn, cho phép và cấm, trước và sau."""

import re
from dataclasses import dataclass
from enum import Enum, auto

from knowledgeguard.rule_reader import EXCEPTION, Rule, content_words, content_words_in_order


class Opposition(Enum):
    NONE = auto()
    CLEAR = auto()
    POSSIBLE = auto()  # cùng một việc, nhưng chưa rõ có cùng trường hợp hay không


class Denial(Enum):
    FORBIDDEN = auto()
    EXEMPT = auto()
    ABSENT = auto()  # "không hưởng lương", "không có phụ cấp"


@dataclass(frozen=True)
class DeniedAction:
    kind: Denial
    words: tuple[str, ...]  # từ khóa của việc bị phủ định, theo thứ tự trong câu
    cue: frozenset[str]  # từ khóa nằm trong chính cụm phủ định, ví dụ "nghiêm cấm"


_DENIALS = {
    Denial.EXEMPT: r"không (?:bắt buộc|buộc|cần(?: thiết)?|yêu cầu|nhất thiết|phải(?! (?:là|do)(?!\w)))"
    r"|miễn(?! (?:phí|là|sao))",
    Denial.ABSENT: r"không (?:bị )?(?:hưởng|tính|có|trả|hoàn|hỗ trợ|cấp|nhận|thanh toán|chi trả)",
    Denial.FORBIDDEN: r"không (?:được(?: phép)?|cho phép)|nghiêm cấm|cấm",
}
_DENIAL = re.compile(
    "|".join(rf"(?P<{kind.name}>(?<!\w)(?:{pattern})(?!\w))" for kind, pattern in _DENIALS.items())
)
_NEGATOR = re.compile(r"(?<!\w)(?:không|chưa|đừng|cấm|miễn)(?!\w)")
_ACTION_END = re.compile(r"[.;:,\n]|(?<!\w)(?:khi|nếu|trừ|nhưng|mà|vì|để|còn)(?!\w)")
_CONDITION = re.compile(r"(?<!\w)(?:(?:nếu|trường hợp)(?!\w)[^,.;]*|khi\s*)$")
_LIMIT = re.compile(r"(?<!\w)(?:quá|vượt|hơn|dưới|muộn|trễ)(?!\w)")
_OPTIONAL = re.compile(r"(?<!\w)(?:có thể|nên|khuyến khích|được phép|được quyền|tự nguyện|tùy chọn)(?!\w)")
_HEAD = 2  # hai từ khóa đầu cho biết việc gì đang bị cấm hoặc được miễn
_MOSTLY = 2 / 3

# Mỗi dòng là hai cách nói trái nhau về cùng một việc.
_CONTRARIES = tuple(
    tuple(re.compile(rf"(?<!\w)(?:{side})(?!\w)") for side in sides)
    for sides in (
        (r"trước (?:khi|lúc)", r"sau (?:khi|lúc)"),
        (r"trả lại|hoàn trả|nộp lại|bàn giao lại", r"giữ lại|giữ luôn"),
        (r"phải|bắt buộc", r"tự nguyện|tùy chọn|khuyến khích"),
        (r"bật", r"tắt"),
    )
)


def opposition(source: Rule, target: Rule) -> Opposition:
    found = {_denied_by(source, target), _denied_by(target, source), _contrary(source, target)}
    return next((o for o in (Opposition.CLEAR, Opposition.POSSIBLE) if o in found), Opposition.NONE)


def denied_actions(rule: Rule) -> tuple[DeniedAction, ...]:
    found = []
    for hit in _DENIAL.finditer(rule.text):
        kind = Denial[hit.lastgroup or ""]
        action = _ACTION_END.split(rule.text[hit.end() :], maxsplit=1)[0]
        in_condition = kind is not Denial.EXEMPT and _CONDITION.search(rule.text[: hit.start()])
        if not (in_condition or _LIMIT.search(action)):
            found.append(DeniedAction(kind, content_words_in_order(action), content_words(hit.group())))
    return tuple(found)


def _action_after(hit: re.Match[str], text: str) -> tuple[str, ...]:
    return content_words_in_order(_ACTION_END.split(text[hit.end() :], maxsplit=1)[0])


def _denied_by(denying: Rule, other: Rule) -> Opposition:
    """`denying` cấm hoặc miễn một việc mà `other` cho phép hoặc đòi hỏi."""
    denied = {word for hit in _NEGATOR.finditer(other.text) for word in _action_after(hit, other.text)}
    words = frozenset(content_words_in_order(other.text))
    for action in denied_actions(denying):
        topic = denying.topic - action.cue
        head = set(action.words[:_HEAD]) or topic
        if not head or not head <= words or head & denied:
            continue
        if action.kind is Denial.EXEMPT and _OPTIONAL.search(other.text):
            continue
        aligned = len(topic & other.topic) >= _MOSTLY * len(topic)
        close = 2 * len(topic & other.topic) >= len(topic | other.topic)
        if action.kind is Denial.ABSENT and not close:
            continue
        if set(action.words) <= words and aligned and not EXCEPTION.search(denying.text):
            return Opposition.CLEAR
        if close:
            return Opposition.POSSIBLE
    return Opposition.NONE


def _contrary(source: Rule, target: Rule) -> Opposition:
    for sides in _CONTRARIES:
        for ours, theirs in (sides, sides[::-1]):
            mine, other = ours.search(source.text), theirs.search(target.text)
            if not (mine and other) or theirs.search(source.text) or ours.search(target.text):
                continue
            left = source.topic - content_words(mine.group())
            right = target.topic - content_words(other.group())
            is_same_event = left <= right or right <= left
            if is_same_event and 2 * len(left & right) >= len(left | right):
                return Opposition.CLEAR
    return Opposition.NONE
