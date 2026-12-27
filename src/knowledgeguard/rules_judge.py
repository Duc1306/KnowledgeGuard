"""Đối chiếu bằng luật, không dùng LLM. Dùng để chạy thử ngoại tuyến."""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date
from enum import Enum, auto

from knowledgeguard.models import Chunk, DocVersion, JudgeInput, Label, Verdict
from knowledgeguard.rule_reader import (
    ANY,
    EXCEPTION,
    EXCLUSION,
    STOPWORDS,
    UNMEASURED,
    Expiry,
    Measure,
    Rule,
    background_scope,
    content_words,
    named_facets,
    plain_text,
    read_rule,
    read_rules,
    scope_of,
)
from knowledgeguard.stance import Opposition, denied_actions, opposition
from knowledgeguard.units import MONEY_UNITS, TIME_UNITS, comparable, normalize, parse_quantities, same_kind

SAME_TOPIC = 0.5
# Phần chữ chung để coi hai câu là cùng một quy định. Ở mức 0,5 các đoạn chỉ gần chủ đề đã bị hỏi, ví dụ
# "gửi kế hoạch nghỉ cho quản lý" với "quản lý duyệt đơn nghỉ".
SAME_RULE = 0.6
_POLICY_TITLE = re.compile(r"^(?:chính sách|quy định|quy chế|nội quy)")
_FIXED_DAY = re.compile(
    r"thứ (?:hai|ba|tư|năm|sáu|bảy|[2-7])(?!\w)|chủ nhật|ngày \d{1,2}(?= (?:hằng|hàng|mỗi) tháng)"
)

_TITLE = (
    r"(?:phó )?(?:tổng )?giám đốc|(?:trưởng|phó) \w+|quản lý|cấp trên|lãnh đạo|chủ tịch|hội đồng|kế toán"
    r"|ban (?=giám|lãnh|điều)|phòng \w+|bộ phận \w+|hr|ceo"
)
_APPROVAL = r"phê duyệt|duyệt|chấp thuận|phê chuẩn"
_TITLE_REST = (
    rf"(?: (?!(?:{_APPROVAL}|để|và|hoặc|rồi|sẽ|phải|thì|khi|trước|sau|trong|cho|theo)(?!\w))\w+){{0,3}}"
)
_APPROVER = re.compile(
    rf"(?<!\w)(?P<before>(?:{_TITLE}){_TITLE_REST})(?: (?:sẽ|phải))? (?:{_APPROVAL})(?!\w)"
    rf"|(?:{_APPROVAL}) (?:của|bởi) (?P<after>(?:{_TITLE}){_TITLE_REST})"
)
# Mức đọc được chỉ là một phần của cụm trong bài, ví dụ "500 000 đồng" hoặc "(500 nghìn) đồng".
_IS_PART = re.compile(r"\d\s$|nửa của\s$|gấp (?:đôi|\w+ lần)\s$", re.IGNORECASE)
_REPEATS_UNIT = re.compile(r"[\s*_)]*(?:đồng|vnđ|vnd)(?!\w)", re.IGNORECASE)
# Từ đứng ngay trước mức. Giữ lại khi thay số thì mức đúng 400.000 đồng thành "hơn 400.000 đồng".
_HEDGE = re.compile(
    r"(?<!\w)(?:(?P<loose>(?:vào )?khoảng|(?<!không )(?<!nhiều )(?<!ít )(?<!cao )(?<!thấp )(?<!lớn )(?<!nhỏ )"
    r"(?<!lâu )(?<!dài )(?<!sớm )(?<!muộn )hơn|gần|chừng|xấp xỉ)|hơn|trên|dưới)\s+$",
    re.IGNORECASE,
)
_APPROVAL_WORDS = frozenset("phê duyệt chấp thuận chuẩn đơn yêu cầu đề nghị gửi cần".split())


class Relation(Enum):
    NONE = auto()  # không có giá trị cùng loại để so
    SAME = auto()
    DIFFERENT = auto()
    UNCLEAR = auto()


_BY_OPPOSITION = {Opposition.CLEAR: Relation.DIFFERENT, Opposition.POSSIBLE: Relation.UNCLEAR}


@dataclass(frozen=True)
class Comparison:
    pair: JudgeInput
    source: Rule
    target: Rule
    source_scope: Mapping[str, frozenset[str]]  # gồm cả phạm vi nêu ở tiêu đề và mục khác của nguồn
    relation: Relation

    @property
    def missing(self) -> list[str]:
        return [name for name in self.source.scope if name not in self.target.scope]

    @property
    def narrower(self) -> dict[str, frozenset[str]]:
        """Phần phạm vi mà đích nêu cụ thể hơn nguồn."""
        return {
            name: values
            for name, values in self.target.scope.items()
            if ANY not in values and ANY in self.source_scope.get(name, {ANY})
        }


_URGENCY = {Label.COMPATIBLE: 0, Label.NEEDS_REVIEW: 1, Label.CONFLICT: 2, Label.STALE: 2}


class RulesJudge:
    name = "rules"

    def judge(self, pair: JudgeInput) -> Verdict:
        """Đoạn có nhiều quy định thì lấy kết luận cần xử lý nhất."""
        if verdict := _outside_validity(pair):
            return verdict
        sources, targets = (_rules_in_force(chunk, pair.as_of) for chunk in (pair.source, pair.target))
        for chunk, rules in ((pair.source, sources), (pair.target, targets)):
            if not rules:
                return _compatible(f"{chunk.doc_id} {chunk.locator} đã hết thời hạn ghi trong đoạn.")
        related = any(
            same_topic(source, target) and _relate(source, target) is not Relation.NONE
            for source in sources
            for target in targets
        )
        if not related and len(targets) > 1:
            targets.append(_whole_passage(targets, sources))
        verdicts = [_judge_rule(pair, sources, target) for target in targets]
        chosen = max(verdicts, key=lambda verdict: _URGENCY[verdict.label])
        alerts = [verdict for verdict in verdicts if _URGENCY[verdict.label] == 2]
        return replace(chosen, proposed_text=None) if len(alerts) > 1 else chosen


def _outside_validity(pair: JudgeInput) -> Verdict | None:
    for doc in (pair.source_doc, pair.target_doc):
        if not doc.in_force(pair.as_of):
            return _compatible(f"{doc.doc_id} không có hiệu lực vào ngày {pair.as_of:%d/%m/%Y}.")
    return None


def _whole_passage(rules: list[Rule], sources: list[Rule]) -> Rule:
    """Đọc cả đoạn như một câu, khi việc và mức nằm ở hai câu. Đoạn nói nhiều việc thì chỉ xét phần chữ."""
    whole = read_rule(" ".join(rule.raw for rule in rules))
    if any(_similarity(source, whole) >= SAME_TOPIC for source in sources):
        return whole
    return replace(whole, measures=(), numbers=())


def _rules_in_force(chunk: Chunk, on: date) -> list[Rule]:
    return [rule for rule in read_rules(chunk.quote, chunk.heading) if rule.applies(on)]


def _judge_rule(pair: JudgeInput, sources: list[Rule], target: Rule) -> Verdict:
    """So một quy định của đoạn với các quy định gần nhất và cùng phạm vi trong nguồn chuẩn."""
    background = background_scope(pair.source, pair.source_doc, pair.context)
    own = background_scope(pair.target, pair.target_doc, pair.context)
    target = replace(target, scope={**own, **target.scope})
    cases = [
        Comparison(pair, source, target, {**background, **source.scope}, _relate(source, target))
        for source in sources
        if same_topic(source, target)
    ]
    if not cases:
        return _compatible("Hai đoạn quy định hai nội dung khác nhau.")
    reasons = [scope_difference(c.source_scope, c.target.scope) or _valid_exception(c) for c in cases]
    applicable = [case for case, reason in zip(cases, reasons, strict=True) if reason is None]
    if not applicable:
        return _compatible(next(reason for reason in reasons if reason))
    nearest = nearest_rules([case.source for case in applicable], target)
    chosen_cases = [case for case in applicable if case.source in nearest]
    chosen = max(map(_decide, chosen_cases), key=lambda verdict: _URGENCY[verdict.label])
    if chosen.label is Label.COMPATIBLE:
        # Câu gần nhất có thể không nêu mức tiền. Cụm chưa đọc được vẫn phải so với câu có mức tiền.
        questions = ((case, _unread_amount(case)) for case in applicable)
        if found := next(((case, question) for case, question in questions if question), None):
            return _ask_scope(found[0]) if found[0].missing else found[1]
    if _URGENCY[chosen.label] == 2 and any(case.relation is Relation.SAME for case in chosen_cases):
        return _ask_which(chosen_cases[0])
    return replace(chosen, proposed_text=None) if len(chosen_cases) > 1 else chosen


def nearest_rules(sources: list[Rule], target: Rule) -> list[Rule]:
    """Ưu tiên quy định có giá trị so được, rồi đến cùng nội dung, rồi đến cùng nhóm được nêu đích danh."""

    def closeness(source: Rule) -> tuple[int, float, int]:
        pairs = [(s, t) for s in source.measures for t in target.measures if _same_question(s, t)]
        exact = any(comparable(s.quantity, t.quantity) for s, t in pairs)
        named = sum(
            bool(values & target.scope.get(name, frozenset())) for name, values in source.scope.items()
        )
        return bool(pairs) + exact, _similarity(source, target), named

    best = max(map(closeness, sources), default=None)
    return [source for source in sources if closeness(source) == best]


def _decide(case: Comparison) -> Verdict:
    dates = (case.target.expiry, case.target.follows, case.source.expiry, case.source.follows)
    bad_date = next((e for e in dates if e and e.on is None), None)
    if case.relation in (Relation.NONE, Relation.SAME) and (unread := _unread_amount(case)):
        return _ask_scope(case) if case.missing else unread
    if case.relation is Relation.NONE and not _dropped_words_kept(case):
        if gap := _incomparable(case):
            return _ask_scope(case) if case.missing else gap
        return _compatible("Hai đoạn nói về hai khía cạnh khác nhau, không có giá trị nào trái nhau.")
    if bad_date:
        return _ask_date(case, bad_date)
    if case.relation is Relation.DIFFERENT and _names_replaced(case.pair):
        return _alert(case, Label.STALE)
    if case.missing:
        return _ask_scope(case)
    if case.relation is Relation.UNCLEAR and not _restates_old_value(case):
        return _ask_value(case)
    if case.relation is Relation.SAME:
        return (
            _other_approver(case)
            or _other_name(case)
            or _compatible("Cùng phạm vi và cùng giá trị sau khi quy đổi đơn vị.")
        )
    if unclear := _unclear_source_scope(case):
        return unclear
    if case.narrower and case.pair.can_request_context and not case.pair.context:
        return _ask_exception(case)
    return _alert(case, Label.STALE if _keeps_old_value(case) else Label.CONFLICT)


def _subjects(source: Rule, target: Rule) -> tuple[frozenset[str], frozenset[str]]:
    """Từ khóa dùng để so nội dung. Câu chỉ nêu nhóm và mức thì lấy nội dung từ tiêu đề mục."""
    left, right = source.topic or source.heading, target.topic or target.heading
    if (source.topic or target.topic) and left and right:
        return left, right
    return source.words, target.words


def same_topic(source: Rule, target: Rule) -> bool:
    return _share(*_subjects(source, target)) >= SAME_TOPIC


def _share(left: frozenset[str], right: frozenset[str]) -> float:
    return len(left & right) / min(len(left), len(right)) if left and right else 0.0


def _similarity(source: Rule, target: Rule) -> float:
    """Khắt khe hơn `same_topic`: đoạn có thêm nhiều nội dung khác thì không còn là cùng một quy định."""
    left, right = _subjects(source, target)
    return len(left & right) / len(left | right) if left | right else 0.0


def _relate(source: Rule, target: Rule) -> Relation:
    values = _relate_values(source, target)
    if values in (Relation.DIFFERENT, Relation.UNCLEAR):
        return values
    # "Từ 3 ngày phải nộp giấy" và "dưới 3 ngày không cần nộp giấy" chia nhau hai trường hợp.
    if values is Relation.SAME and _is_upper_bound(source) != _is_upper_bound(target):
        return values
    return _BY_OPPOSITION.get(opposition(source, target), values)


def _is_upper_bound(rule: Rule) -> bool:
    return any(measure.role in ("dưới", "tối đa") for measure in rule.measures)


def _relate_values(source: Rule, target: Rule) -> Relation:
    rivals = [(s, t) for s in source.measures for t in target.measures if _same_question(s, t)]
    if not rivals:
        return Relation.NONE
    if any(not comparable(s.quantity, t.quantity) for s, t in rivals):
        if not any(comparable(s.quantity, t.quantity) for s, t in rivals):
            return Relation.UNCLEAR
        rivals = [(s, t) for s, t in rivals if comparable(s.quantity, t.quantity)]
    matched = {t for s, t in rivals if _agree(s, t)}
    compared = {t for _, t in rivals}
    if matched == compared:
        return Relation.SAME
    if matched or any(s.quantity.period != t.quantity.period for s, t in rivals):
        return Relation.UNCLEAR
    return Relation.DIFFERENT


def _same_question(source: Measure, target: Measure) -> bool:
    if ("báo trước" in (source.role, target.role)) and source.role != target.role:
        return False
    opposite = _opposite_bounds(source, target)
    return same_kind(source.quantity, target.quantity) and not (opposite and _agree(source, target))


def _opposite_bounds(source: Measure, target: Measure) -> bool:
    return {source.role, target.role} == {"tối đa", "tối thiểu"}


def _agree(source: Measure, target: Measure) -> bool:
    if _opposite_bounds(source, target) and source.quantity.unit == target.quantity.unit:
        low, high = (source, target) if source.role == "tối thiểu" else (target, source)
        return low.quantity.value <= high.quantity.value
    return source.quantity.value == target.quantity.value


def scope_difference(
    source: Mapping[str, frozenset[str]], target: Mapping[str, frozenset[str]]
) -> str | None:
    """Nêu chiều phạm vi mà hai bên không giao nhau. None khi có thể cùng áp dụng cho một người."""
    for name, values in target.items():
        expected = source.get(name)
        if expected and ANY not in expected | values and not expected & values:
            return f"Khác {name}: nguồn áp dụng cho {_join(expected)}, đoạn này áp dụng cho {_join(values)}."
    return None


def _valid_exception(case: Comparison) -> str | None:
    pair, extra = case.pair, case.narrower
    target_id = plain_text(pair.target_doc.doc_id)
    for excluded in EXCLUSION.finditer(plain_text(pair.source.quote)):
        if hit := _shared_facet(named_facets(excluded.group()), extra):
            return f"Nguồn chuẩn loại trừ {hit}."
    for part in pair.context:
        text = plain_text(f"{part.heading}\n{part.quote}")
        if part.doc_id == pair.source_doc.doc_id and EXCEPTION.search(text):
            named = _mentions(text, target_id)
            if named or _shared_facet(named_facets(text), extra):
                return f"Ngoại lệ hợp lệ theo {part.doc_id} {part.locator}."
    if (
        extra
        and "phụ lục" in plain_text(pair.target_doc.title)
        and _mentions(target_id, plain_text(pair.source_doc.doc_id))
    ):
        return f"Phụ lục của {pair.source_doc.doc_id} quy định riêng cho {_join(*extra.values())}."
    return None


def _shared_facet(left: Mapping[str, frozenset[str]], right: Mapping[str, frozenset[str]]) -> str | None:
    shared = [value for name, values in right.items() for value in values & left.get(name, frozenset())]
    return ", ".join(sorted(shared)) or None


def _mentions(text: str, doc_id: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(doc_id)}(?!\w)", text) is not None


def _replaced_id(pair: JudgeInput) -> str | None:
    if pair.source_doc.supersedes:
        return pair.source_doc.supersedes
    if pair.superseded and pair.superseded.doc_id != pair.source.doc_id:
        return pair.superseded.doc_id
    return None


def _names_replaced(pair: JudgeInput) -> bool:
    replaced = _replaced_id(pair)
    return replaced is not None and _mentions(plain_text(pair.target.quote), plain_text(replaced))


def _old_rules(case: Comparison) -> list[Rule]:
    if case.pair.superseded is None:
        return []
    return [
        rule
        for rule in read_rules(case.pair.superseded.quote)
        if same_topic(rule, case.target) and not scope_difference(rule.scope, case.target.scope)
    ]


def _keeps_old_value(case: Comparison) -> bool:
    same = any(_states_the_same(rule, case.target) for rule in _old_rules(case))
    return same or bool(_dropped_words_kept(case))


def _restates_old_value(case: Comparison) -> bool:
    """Đoạn ghi đúng mức cũ, nên biết là đã cũ dù mức mới dùng đơn vị hoặc chu kỳ khác."""
    return any(
        _relate_values(old, case.target) is Relation.SAME
        and _relate_values(case.source, old) is not Relation.SAME
        for old in _old_rules(case)
    )


def _states_the_same(old: Rule, target: Rule) -> bool:
    relation = _relate(old, target)
    if relation is Relation.NONE:
        return _shared_wording(old, target) >= SAME_RULE and not _changed_details(old, target)
    return relation is Relation.SAME


def _dropped_words_kept(case: Comparison) -> str:
    """Phần chữ mà chính sách mới đã bỏ nhưng đoạn này còn giữ, ví dụ người duyệt hoặc ngày trong tháng."""
    if case.pair.superseded is None:
        return ""
    old = re.findall(r"\w+", plain_text(case.pair.superseded.quote))
    new = set(re.findall(r"\w+", plain_text(case.pair.source.quote)))
    kept = set(re.findall(r"\w+", case.target.text))
    dropped = [word for word in dict.fromkeys(old) if word not in new]
    added = new - set(old)
    meaningful = [word for word in dropped if word.isdigit() or word not in STOPWORDS]
    return " ".join(meaningful) if meaningful and set(meaningful) <= kept and not added & kept else ""


def _alert(case: Comparison, label: Label) -> Verdict:
    pair = case.pair
    ours, theirs = (_values(rule) or "nội dung cấm hoặc cho phép" for rule in (case.source, case.target))
    reason = f"Cùng phạm vi, nguồn chuẩn ghi {ours}, đoạn này ghi {theirs}."
    if case.relation is Relation.NONE:
        reason = f"Cùng phạm vi, đoạn này còn giữ “{_dropped_words_kept(case)}” mà nguồn chuẩn đã bỏ."
    if label is Label.STALE:
        replaced = _replaced_id(pair) or f"bản {pair.superseded.version if pair.superseded else 'trước'}"
        reason += f" Đây là nội dung cũ của {replaced}, đã được {pair.source_doc.doc_id} thay thế."
        return Verdict(label, reason, proposed_text=_propose(case))
    if _POLICY_TITLE.search(plain_text(pair.target_doc.title)):
        return Verdict(label, f"{reason} Hai văn bản cùng cấp, chủ chính sách cần phân xử.")
    return Verdict(label, reason, proposed_text=_propose(case))


def _propose(case: Comparison) -> str | None:
    """Chỉ đề xuất khi có đúng một giá trị cần thay, để không sửa nhầm phần khác của đoạn."""
    quote, raw = normalize(case.pair.target.quote), case.target.raw
    source, target = parse_quantities(case.source.raw), parse_quantities(raw)
    pairs = [(s, t) for s in source for t in target if comparable(s, t)]
    if case.source.unread or case.target.unread:
        return None
    if quote.count(raw) != 1 or len(pairs) != 1 or pairs[0][0].value == pairs[0][1].value:
        return None
    new, old = pairs[0]
    if _IS_PART.search(raw[: old.start]) or _REPEATS_UNIT.match(raw[old.end :]):
        return None
    before = raw[: old.start]
    ours, theirs = _HEDGE.search(case.source.raw[: new.start]), _HEDGE.search(before)
    if (ours and ours.group().lower()) != (theirs and theirs.group().lower()):
        if ours or not theirs["loose"]:
            return None  # bỏ hoặc thêm từ chỉ giới hạn có thể đổi nghĩa cả câu
        before = before[: theirs.start()]
    fixed = quote.replace(raw, before + new.text + raw[old.end :])
    replaced = _replaced_id(case.pair)
    if replaced:
        fixed = re.sub(rf"(?<!\w){re.escape(replaced)}(?![\w-])", case.pair.source_doc.doc_id, fixed)
    return fixed


def _ask_scope(case: Comparison) -> Verdict:
    pair, missing = case.pair, _join(case.missing)
    query = None
    if pair.can_request_context and not pair.context:
        query = f"{pair.target_doc.doc_id} đối tượng phạm vi áp dụng {missing}"
    elif pair.can_request_context:
        query = f"{pair.source_doc.doc_id} ngoại lệ quy định riêng {pair.target_doc.doc_id} {missing}"
    return _review(
        pair,
        f"Đoạn này chưa nêu {missing} nên chưa thể kết luận.",
        f"{_subject(case)} áp dụng cho {missing} nào?",
        query,
    )


def _ask_exception(case: Comparison) -> Verdict:
    group = _join(*case.narrower.values())
    return _review(
        case.pair,
        f"Đoạn này nói riêng về {group}, cần tìm ngoại lệ trước khi kết luận.",
        f"{_subject(case)} có phải là mức riêng cho {group} không?",
        f"{case.pair.source_doc.doc_id} ngoại lệ mức riêng {group}",
    )


def _incomparable(case: Comparison) -> Verdict | None:
    """Câu hỏi cho cặp cùng quy định mà không so được. None khi hai bên nói về hai khía cạnh khác."""
    source, target = case.source, case.target
    if verdict := _other_approver(case):
        return verdict
    for s in source.measures:
        for t in target.measures:
            # "Tối thiểu 1" và "tối đa 3" cùng đúng được. Khi hai đầu bằng nhau thì chỉ còn một mức,
            # nên một trong hai câu nhiều khả năng đã ghi nhầm.
            if _opposite_bounds(s, t) and (s.quantity.unit, s.quantity.value) == (
                t.quantity.unit,
                t.quantity.value,
            ):
                return _ask_wording(case, f"{t.role} {t.quantity.label}")
    days = _FIXED_DAY.findall(target.text)
    if days and (ours := _FIXED_DAY.findall(source.text)) and not set(days) & set(ours):
        return _ask_wording(case, ", ".join(days))
    if wording := _unmeasured(target, source):
        return _ask_wording(case, wording)
    if _unmeasured(source, target):
        return _ask_wording(case, target.raw)
    return _other_detail(case)


def _unread_amount(case: Comparison) -> Verdict | None:
    """Câu hỏi khi một bên nêu mức tiền mà code chưa đọc được, còn bên kia có mức tiền để so.

    Hai câu không có số chung có thể nói về hai khía cạnh khác nhau. Ở đây thì không, vì đã thấy mức tiền.
    """
    source, target = case.source, case.target
    if source.unread == target.unread:
        return None
    if target.unread and _money(source):
        return _ask_amount(case.pair.target, case.pair.target_doc, target, case.pair.source, source, case)
    if source.unread and _money(target):
        return _ask_amount(case.pair.source, case.pair.source_doc, source, case.pair.target, target, case)
    return None


def _money(rule: Rule) -> str:
    """Các mức tiền của quy định, gồm cả cụm chưa đọc được."""
    known = [m.quantity.label for m in rule.measures if m.quantity.unit in MONEY_UNITS]
    return ", ".join(dict.fromkeys([*known, *rule.unread]))


def _other_detail(case: Comparison) -> Verdict | None:
    source, target = case.source, case.target
    # "Chính sách này thay thế ... từ ngày ..." chỉ nói về chính tài liệu chứa nó.
    if source.is_about_document or target.is_about_document:
        return None
    if _shared_wording(source, target) < SAME_RULE:
        return None
    changed = _changed_details(source, target)
    return _ask_detail(case, *changed) if changed else None


def _other_name(case: Comparison) -> Verdict | None:
    """Cùng mức nhưng khác phòng ban hoặc ngày tháng. Các từ khác thường chỉ là cách diễn đạt."""
    ours, theirs = case.source.named - case.target.named, case.target.named - case.source.named
    return _other_detail(case) if ours and theirs else None


def _shared_wording(source: Rule, target: Rule) -> float:
    longest = max(len(source.topic), len(target.topic))
    return len(source.topic & target.topic) / longest if longest else 0.0


def _changed_details(source: Rule, target: Rule) -> tuple[str, str] | None:
    """Chỗ hai câu ghi khác nhau. None khi chỉ một câu nói thêm, vì khi đó cả hai vẫn cùng đúng được."""
    ours, theirs = _details_missing_from(target, source), _details_missing_from(source, target)
    return (ours, theirs) if ours and theirs else None


def _details_missing_from(other: Rule, rule: Rule) -> str:
    """Các cụm từ chỉ `rule` có, theo đúng nguyên văn."""
    denied = {word for action in denied_actions(rule) for word in (*action.words, *action.cue)}
    dates, words = sorted(rule.named - other.named), rule.topic - other.topic - denied
    values = [_values(rule)] if rule.measures and not other.measures else []
    known, runs = set(re.findall(r"\w+", other.text)), [[]]
    for word in re.findall(r"\w+", rule.raw):
        if word.lower() in known:
            runs.append([])
        else:
            runs[-1].append(word)
    phrases = [" ".join(run) for run in runs if words & {word.lower() for word in run}]
    if words and not phrases:
        return rule.raw.strip()
    return ", ".join([*values, *dates, *phrases])


def _unmeasured(rule: Rule, other: Rule) -> str | None:
    """Cách nêu mức không có đơn vị để so, trong khi bên kia có mức cho cùng quy định."""
    if not (other.measures or other.numbers):
        return None
    units = {measure.quantity.unit for measure in other.measures}
    similar = _similarity(rule, other) >= SAME_TOPIC
    for hit in UNMEASURED.finditer(rule.text):
        family = TIME_UNITS if hit["time"] else MONEY_UNITS if hit["money"] else None
        if units & family if family else similar:
            return hit.group()
    return rule.raw if similar and rule.numbers and rule.numbers != other.numbers else None


def _other_approver(case: Comparison) -> Verdict | None:
    """Hai chức danh khác nhau có thể là cùng một người hoặc hai bước duyệt, nên cần hỏi."""
    pair = case.pair
    ours, theirs = _approvers(case.source.text), _approvers(case.target.text)
    if not (ours and theirs) or any(a in b or b in a for a in ours for b in theirs):
        return None
    named = frozenset(re.findall(r"\w+", " ".join((*ours, *theirs)))) | _APPROVAL_WORDS
    subjects = (
        (rule.topic - named) or (content_words(plain_text(chunk.heading)) - named)
        for rule, chunk in ((case.source, pair.source), (case.target, pair.target))
    )
    if _share(*subjects) < SAME_TOPIC:
        return None
    return _review(
        pair,
        f"Nguồn chuẩn ghi người duyệt là {_join(ours)}, đoạn này ghi {_join(theirs)}.",
        f"Ai duyệt theo {pair.target.locator} của {pair.target_doc.doc_id}:"
        f" {_join(ours)} như {pair.source_doc.doc_id} hay {_join(theirs)}?",
        None,
    )


def _approvers(text: str) -> frozenset[str]:
    return frozenset(hit["before"] or hit["after"] for hit in _APPROVER.finditer(text))


def _unclear_source_scope(case: Comparison) -> Verdict | None:
    """Quy định của nguồn không ghi phạm vi, trong khi câu bên cạnh lại nhắc một nhóm khác với đoạn này."""
    pair = case.pair
    nearby = {k: v for k, v in scope_of(plain_text(pair.source.quote)).items() if k not in case.source_scope}
    difference = scope_difference(nearby, case.target.scope)
    if difference is None:
        return None
    question = f"Mức {_values(case.source)} tại {pair.source.locator} của {pair.source_doc.doc_id}"
    group = _join(*(case.target.scope[name] for name in nearby if name in case.target.scope))
    return _review(
        pair,
        "Nguồn chuẩn chưa ghi rõ quy định này áp dụng cho nhóm nào.",
        f"{question} có áp dụng cho {group} không?",
        None,
        pair.source_doc.owner,
    )


def _ask_date(case: Comparison, expiry: Expiry) -> Verdict:
    pair = case.pair
    in_target = expiry in (case.target.expiry, case.target.follows)
    chunk, doc = (pair.target, pair.target_doc) if in_target else (pair.source, pair.source_doc)
    return _review(
        pair,
        f"{chunk.locator} của {doc.doc_id} ghi “{expiry.text}”, một ngày không có trên lịch.",
        f"Ngày hết hạn đúng của {chunk.locator} trong {doc.doc_id} là ngày nào, thay cho “{expiry.text}”?",
        None,
        doc.owner,
    )


def _ask_which(case: Comparison) -> Verdict:
    source = case.pair.source
    return _review(
        case.pair,
        f"{source.locator} của {source.doc_id} có nhiều mức gần giống nhau, chưa rõ đoạn này theo mức nào.",
        f"{_subject(case)} thuộc trường hợp nào trong {source.locator} của {source.doc_id}?",
        None,
    )


def _ask_wording(case: Comparison, wording: str) -> Verdict:
    source = case.pair.source
    return _review(
        case.pair,
        f"Hai đoạn cùng nói về một quy định nhưng cách ghi “{wording}” không so được với nguồn chuẩn.",
        f"“{wording}” có đúng với {_values(case.source) or 'nội dung'} tại {source.locator}"
        f" của {source.doc_id} không?",
        None,
    )


def _ask_detail(case: Comparison, ours: str, theirs: str) -> Verdict:
    source, target = case.pair.source, case.pair.target
    return _review(
        case.pair,
        f"Hai đoạn viết về cùng một quy định nhưng nguồn chuẩn ghi “{ours}”, đoạn này ghi “{theirs}”.",
        f"“{theirs}” tại {target.locator} của {target.doc_id} có đúng không, khi {source.locator}"
        f" của {source.doc_id} ghi “{ours}”?",
        None,
    )


def _ask_amount(
    chunk: Chunk, doc: DocVersion, rule: Rule, other_chunk: Chunk, other: Rule, case: Comparison
) -> Verdict:
    periods = [m.quantity.period for m in other.measures if m.quantity.unit in MONEY_UNITS]
    each = f" mỗi {periods[0]}" if periods and periods[0] else ""
    wording = ", ".join(rule.unread)
    return _review(
        case.pair,
        f"Chưa đọc chắc được mức “{wording}” tại {chunk.locator} của {chunk.doc_id} nên chưa thể kết luận.",
        f"“{wording}” tại {chunk.locator} của {chunk.doc_id} là bao nhiêu đồng{each},"
        f" khi {other_chunk.locator} của {other_chunk.doc_id} ghi {_money(other)}?",
        None,
        doc.owner,
    )


def _ask_value(case: Comparison) -> Verdict:
    if not (case.source.measures and case.target.measures):
        return _ask_wording(case, case.target.raw)
    question = (
        f"{_subject(case)} tương ứng thế nào với {_values(case.source)} trong {case.pair.source_doc.doc_id}?"
    )
    is_same_measure = all(
        comparable(s.quantity, t.quantity) for s in case.source.measures for t in case.target.measures
    )
    reason = (
        "Có đoạn ghi nhiều mức khác nhau nên chưa rõ mức nào áp dụng."
        if is_same_measure
        else "Hai giá trị khác đơn vị hoặc chu kỳ nên chưa so được."
    )
    return _review(case.pair, reason, question, None)


def _review(
    pair: JudgeInput, reason: str, question: str, query: str | None, ask: str | None = None
) -> Verdict:
    ask = ask or pair.target_doc.owner
    return Verdict(Label.NEEDS_REVIEW, reason, question=question, ask=ask, context_query=query)


def _subject(case: Comparison) -> str:
    target = case.pair.target
    values = _values(case.target)
    return f"{f'Mức {values}' if values else 'Quy định'} tại {target.locator} của {target.doc_id}"


def _values(rule: Rule) -> str:
    return ", ".join(dict.fromkeys(measure.quantity.label for measure in rule.measures))


def _join(*groups: Iterable[str]) -> str:
    return ", ".join(sorted({value for group in groups for value in group}))


def _compatible(reason: str) -> Verdict:
    return Verdict(Label.COMPATIBLE, reason)
