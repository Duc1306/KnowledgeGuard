"""Kiểm tra kết luận bằng mã trước khi lưu cảnh báo. Không dùng LLM."""

from collections.abc import Callable, Iterator
from dataclasses import replace

from knowledgeguard.models import Chunk, JudgeInput, Label, Verdict
from knowledgeguard.rule_reader import Rule, background_scope, read_rules
from knowledgeguard.rules_judge import nearest_rules, same_topic, scope_difference
from knowledgeguard.units import Quantity, comparable, normalize

ALERT_LABELS = frozenset({Label.STALE, Label.CONFLICT})


def check(verdict: Verdict, pair: JudgeInput, lookup: Callable[[str], Chunk | None]) -> tuple[str, ...]:
    """Trả về các vấn đề tìm thấy. Rỗng nghĩa là kết luận hợp lệ."""
    return (
        *_quote_problems("nguồn chuẩn", pair.source, lookup),
        *_quote_problems("đoạn cần kiểm tra", pair.target, lookup),
        *_validity_problems(verdict, pair),
        *_review_problems(verdict),
        *_proposal_problems(verdict, pair),
    )


def _quote_problems(role: str, chunk: Chunk, lookup: Callable[[str], Chunk | None]) -> Iterator[str]:
    stored = lookup(chunk.chunk_id)
    place = f"{chunk.doc_id}, {chunk.locator}"
    if stored is None or stored.chunk_id != chunk.chunk_id:
        yield f"Không tìm thấy {role} {place} trong kho lưu trữ."
    elif stored.quote != chunk.quote:
        yield f"Trích dẫn {role} {place} không khớp nguyên văn đã lưu."


def _validity_problems(verdict: Verdict, pair: JudgeInput) -> Iterator[str]:
    if verdict.label not in ALERT_LABELS:
        return
    for role, doc in (("Nguồn chuẩn", pair.source_doc), ("Tài liệu cần kiểm tra", pair.target_doc)):
        if not doc.in_force(pair.as_of):
            yield f"{role} {doc.doc_id} không có hiệu lực vào ngày {pair.as_of:%d/%m/%Y}."
    if verdict.label is Label.STALE and pair.superseded is None and pair.source_doc.supersedes is None:
        yield "Nhãn STALE thiếu bằng chứng về điều khoản hoặc tài liệu bị thay thế."


def _review_problems(verdict: Verdict) -> Iterator[str]:
    if verdict.label is not Label.NEEDS_REVIEW:
        return
    if not (verdict.question or "").strip():
        yield "Nhãn NEEDS_REVIEW thiếu câu hỏi cần xác minh."
    if not (verdict.ask or "").strip():
        yield "Nhãn NEEDS_REVIEW thiếu người cần xác nhận."


def _proposal_problems(verdict: Verdict, pair: JudgeInput) -> Iterator[str]:
    if verdict.proposed_text is None:
        return
    if verdict.label not in ALERT_LABELS:
        yield f"Nhãn {verdict.label} không được kèm bản sửa đề xuất."
        return
    proposed = normalize(verdict.proposed_text).strip()
    if not proposed:
        yield "Bản sửa đề xuất đang trống."
    elif proposed == normalize(pair.target.quote).strip():
        yield "Bản sửa đề xuất giống hệt đoạn hiện tại."
    else:
        yield from _value_problems(proposed, pair)


def _value_problems(proposed: str, pair: JudgeInput) -> Iterator[str]:
    """Bản sửa phải mang mức mới cho nhóm bị ảnh hưởng và giữ nguyên mức của nhóm khác."""
    background = background_scope(pair.source, pair.source_doc, pair.context)
    source = [
        replace(rule, scope={**background, **rule.scope})
        for rule in read_rules(pair.source.quote, pair.source.heading)
        if rule.measures
    ]
    if not source:
        return
    target, others = _split_by_scope(read_rules(pair.target.quote, pair.target.heading), source)
    result, result_others = _split_by_scope(read_rules(proposed, pair.target.heading), source)
    governed = [rule for rule in target if any(same_topic(s, rule) for s in source)] or target
    required = [
        q
        for rule in governed
        for q in _standards(rule, source)
        if any(comparable(q, o) for o in _values([rule]))
    ]
    missing = [q for q in required if not _contains(_values(result), q)]
    if not required and not any(_contains(_values(result), q) for q in _values(source)):
        missing = _values(source)
    if missing:
        yield f"Bản sửa đề xuất thiếu giá trị của nguồn chuẩn: {_labels(missing)}."
    unrelated = _values([rule for rule in target if rule not in governed])
    leftover = [
        q
        for rule in result
        for q in _values([rule])
        if _conflicts(q, _standards(rule, source))
        and _contains(_values(governed), q)
        and not _contains(unrelated, q)
    ]
    if leftover:
        yield f"Bản sửa đề xuất vẫn còn giá trị mâu thuẫn: {_labels(leftover)}."
    changed = [q for q in _values(others) if not _contains(_values(result_others), q)]
    changed += [q for q in _values(result_others) if not _contains(_values([*target, *others]), q)]
    if changed:
        yield f"Bản sửa đề xuất làm đổi mức của nhóm không thuộc phạm vi nguồn chuẩn: {_labels(changed)}."


def _split_by_scope(rules: list[Rule], source: list[Rule]) -> tuple[list[Rule], list[Rule]]:
    """Tách quy định có thể chịu tác động của nguồn chuẩn khỏi quy định nêu đích danh nhóm khác."""
    affected = [rule for rule in rules if any(not scope_difference(s.scope, rule.scope) for s in source)]
    return affected, [rule for rule in rules if rule not in affected]


def _standards(rule: Rule, source: list[Rule]) -> list[Quantity]:
    applicable = [s for s in source if not scope_difference(s.scope, rule.scope)]
    return _values(nearest_rules(applicable, rule))


def _values(rules: list[Rule]) -> list[Quantity]:
    return [measure.quantity for rule in rules for measure in rule.measures]


def _conflicts(quantity: Quantity, standards: list[Quantity]) -> bool:
    rivals = [other for other in standards if comparable(quantity, other)]
    return bool(rivals) and all(other.value != quantity.value for other in rivals)


def _contains(quantities: list[Quantity], wanted: Quantity) -> bool:
    return any(comparable(q, wanted) and q.value == wanted.value for q in quantities)


def _labels(quantities: list[Quantity]) -> str:
    return ", ".join(dict.fromkeys(q.label for q in quantities))
