"""So sánh điều khoản giữa hai phiên bản chính sách."""

import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher

from knowledgeguard.models import ChangedClause, Chunk
from knowledgeguard.observability import observed

_MIN_SIMILARITY = 0.6  # dưới mức này, hai đoạn khác vị trí không được coi là một điều khoản
_SAME_LOCATOR_BONUS = 0.3


@dataclass(frozen=True)
class ClausePair:
    """Một điều khoản ở hai bản. `old` là None khi mới thêm, `new` là None khi đã bị bỏ."""

    old: Chunk | None
    new: Chunk | None

    @property
    def changed(self) -> bool:
        """Tên mục cũng tính, vì nó có thể nêu phạm vi. Khoảng trắng và số thứ tự mục thì không."""
        if self.old is None or self.new is None:
            return True
        return _words(self.old) != _words(self.new) or title_of(self.old) != title_of(self.new)


@observed("kg.diff", lambda pairs: {"clauses": len(pairs), "changed": sum(p.changed for p in pairs)})
def align_clauses(old: Sequence[Chunk], new: Sequence[Chunk]) -> list[ClausePair]:
    """Ghép mọi điều khoản của hai bản theo thứ tự trong bản mới, điều khoản bị bỏ đứng cuối."""
    matches = _match(old, new, [_words(chunk) for chunk in old], [_words(chunk) for chunk in new])
    kept = [ClausePair(old[matches[n]] if n in matches else None, chunk) for n, chunk in enumerate(new)]
    used = set(matches.values())
    return kept + [ClausePair(chunk, None) for o, chunk in enumerate(old) if o not in used]


def changed_clauses(old: Sequence[Chunk], new: Sequence[Chunk]) -> list[ChangedClause]:
    """Trả về điều khoản mới hoặc đã sửa. Điều khoản bị bỏ nằm ở `removed_clauses`."""
    return [
        ChangedClause(new=pair.new, old=pair.old)
        for pair in align_clauses(old, new)
        if pair.new is not None and pair.changed
    ]


def removed_clauses(old: Sequence[Chunk], new: Sequence[Chunk]) -> list[Chunk]:
    """Điều khoản có trong bản cũ nhưng không còn trong bản mới."""
    return [pair.old for pair in align_clauses(old, new) if pair.new is None and pair.old is not None]


def title_of(chunk: Chunk) -> str:
    """Tên mục, không gồm số thứ tự."""
    return " ".join(unicodedata.normalize("NFC", chunk.heading).removeprefix(chunk.locator).split()).lstrip(
        ". "
    )


def _words(chunk: Chunk) -> list[str]:
    return unicodedata.normalize("NFC", chunk.quote).split()


def _match(
    old: Sequence[Chunk],
    new: Sequence[Chunk],
    old_words: list[list[str]],
    new_words: list[list[str]],
) -> dict[int, int]:
    """Ghép một-một, ưu tiên nội dung trùng khớp, rồi độ giống và vị trí. Trả về {mới: cũ}."""
    places = {chunk.locator: o for o, chunk in enumerate(old)}
    same_place = [(n, places[chunk.locator]) for n, chunk in enumerate(new) if chunk.locator in places]
    matches = {n: o for n, o in same_place if old_words[o] == new_words[n]}
    unused: dict[tuple[str, ...], list[int]] = {}
    for o in sorted(set(range(len(old))) - set(matches.values()), reverse=True):
        unused.setdefault(tuple(old_words[o]), []).append(o)
    for n, words in enumerate(new_words):
        if n not in matches and (same_text := unused.get(tuple(words))):
            matches[n] = same_text.pop()
    used = set(matches.values())
    for n, o in same_place:
        # Điểm từ 1 trở lên cao hơn mọi đoạn khác vị trí, nên không cần so với các đoạn đó.
        if n not in matches and o not in used:
            ratio = SequenceMatcher(None, old_words[o], new_words[n], autojunk=False).ratio()
            if ratio + _SAME_LOCATOR_BONUS >= 1:
                matches[n] = o
                used.add(o)
    _match_the_rest(old, new, old_words, new_words, matches)
    return matches


def _match_the_rest(
    old: Sequence[Chunk],
    new: Sequence[Chunk],
    old_words: list[list[str]],
    new_words: list[list[str]],
    matches: dict[int, int],
) -> None:
    """So từng cặp còn lại, thêm kết quả vào `matches`."""
    used = set(matches.values())
    scores: list[tuple[float, int, int]] = []
    for n in range(len(new)):
        for o in range(len(old)):
            if n in matches or o in used:
                continue
            matcher = SequenceMatcher(None, old_words[o], new_words[n], autojunk=False)
            if new[n].locator == old[o].locator:
                scores.append((-matcher.ratio() - _SAME_LOCATOR_BONUS, n, o))
            elif _may_be_similar(matcher) and (ratio := matcher.ratio()) >= _MIN_SIMILARITY:
                scores.append((-ratio, n, o))
    for _, n, o in sorted(scores):
        if n not in matches and o not in used:
            matches[n] = o
            used.add(o)


def _may_be_similar(matcher: SequenceMatcher) -> bool:
    """Hai cận trên tính nhanh, để chỉ so kỹ khi còn khả năng đạt ngưỡng."""
    return matcher.real_quick_ratio() >= _MIN_SIMILARITY and matcher.quick_ratio() >= _MIN_SIMILARITY
