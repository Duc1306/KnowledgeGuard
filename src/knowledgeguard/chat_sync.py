"""Việc đồng bộ chatbot: chatbot đích còn dùng bản cũ của một tài liệu, dù tài liệu trong kho đã sửa.

Việc này tách khỏi cảnh báo tài liệu và không đổi trạng thái của cảnh báo nào.
"""

from collections.abc import Iterable
from typing import Literal

from knowledgeguard.chat_sources import check_sources
from knowledgeguard.chatbot import (
    ChatAnswer,
    ChatRun,
    Outcome,
    asked_date,
    expected_place,
    list_runs,
    outcome_of,
)
from knowledgeguard.store import Store, SyncTask
from knowledgeguard.sync_questions import ExposedQuestion, RequiredQuestion, fingerprint

# Vì sao một câu chưa được coi là đã xác nhận lại.
Gap = Literal[
    "question_unknown",  # việc có từ trước khi lưu nội dung câu hỏi, và không còn lượt chạy nào cho biết
    "not_asked",
    "duplicate_id",  # hai câu cùng mã trong một lượt thì không biết câu nào được xác nhận
    "question_changed",
    "too_early",
    "no_answer",
    "wrong_source",
    "not_reviewed",
    "wrong_answer",
]
# Chỉ bỏ được câu không còn trong bộ câu hỏi. Câu vẫn đang được hỏi thì phải trả lời đúng.
WAIVABLE: frozenset[Gap] = frozenset({"question_unknown", "not_asked", "question_changed"})
_GAPS: dict[Outcome, Gap] = {
    "needs_review": "not_reviewed",
    "index_outdated": "wrong_source",
    "source_missing": "wrong_source",
    "wrong_answer": "wrong_answer",
    "unchecked": "no_answer",
    "error": "no_answer",
}


def open_tasks(store: Store, run: ChatRun) -> None:
    """Mỗi tài liệu còn bản cũ ở chatbot đích có một việc đang mở. Chạy lại chỉ thêm câu hỏi vào việc đó."""
    found: dict[str, list[ExposedQuestion]] = {}
    for answer in run.answers:
        for doc_id in answer.outdated:
            exposed = ExposedQuestion.of(answer.id, answer.question, answer.expected, answer.expected_source)
            found.setdefault(doc_id, []).append(exposed)
    for doc_id, questions in found.items():
        store.open_sync_task(run.target_name, doc_id, run.as_of, questions)


def latest_run(runs: Iterable[ChatRun], target: str) -> ChatRun | None:
    """`runs` xếp mới nhất trước, như `chatbot.list_runs`."""
    return next((run for run in runs if run.target_name == target), None)


def close_tasks(store: Store, run: ChatRun, closed_by: str) -> None:
    """Đóng việc khi ở lượt chạy mới nhất, mọi câu từng lộ bản cũ đều đúng cả nguồn lẫn câu trả lời."""
    latest = latest_run(list_runs(store), run.target_name)
    if latest is None or latest.run_id != run.run_id:
        return
    for task in store.sync_tasks():
        if task.closed_at is None and task.target == run.target_name and _is_done(store, run, task):
            store.close_sync_task(task.id, closed_by)


def waive(
    store: Store, run: ChatRun | None, task: SyncTask, question: RequiredQuestion, waived_by: str, note: str
) -> None:
    """Bỏ một câu khỏi phần còn phải xác nhận, rồi đóng việc nếu không còn câu nào thiếu.

    Bỏ câu cuối cùng là tự tay đóng việc. Người gọi phải đã hỏi lại người dùng, xem `closes_task`.
    """
    rest = [other for other in required(task) if other.key != question.key]
    with store.transaction():
        store.waive_sync_question(question.key, waived_by, note)
        if not any(gap_of(store, task, other, run) for other in rest):
            store.close_sync_task(task.id, waived_by)


def required(task: SyncTask) -> list[RequiredQuestion]:
    """Các câu còn phải được xác nhận đúng, gồm cả câu đã đúng ở lượt mới nhất."""
    return [question for question in task.required if question.waiver is None]


def closes_task(task: SyncTask, question: RequiredQuestion) -> bool:
    """Bỏ câu này thì không còn câu nào, nên việc đóng mà chưa có câu trả lời nào được xác nhận đúng."""
    return [other.key for other in required(task)] == [question.key]


def _is_done(store: Store, run: ChatRun, task: SyncTask) -> bool:
    left = required(task)
    return bool(left) and not any(gap_of(store, task, question, run) for question in left)


def gap_of(store: Store, task: SyncTask, question: RequiredQuestion, run: ChatRun | None) -> Gap | None:
    """Câu này còn thiếu gì ở `run`, lượt mới nhất của chatbot. None khi đã được xác nhận đúng."""
    if question.fingerprint is None:
        return "question_unknown"
    found = [answer for answer in run.answers if answer.id == question.id] if run else []
    if run is None or not found:
        return "not_asked"
    if len(found) > 1:
        return "duplicate_id"
    [answer] = found
    if fingerprint_of(answer) != question.fingerprint:
        return "question_changed"
    # Hỏi cho ngày sớm hơn thì bản cũ có thể vẫn đúng, nên lượt đó không chứng minh được gì.
    if run.as_of < task.as_of:
        return "too_early"
    if gap := _GAPS.get(outcome_of(answer)):
        return gap
    # So lại với kho hiện tại, vì tài liệu có thể đã đổi từ lúc chạy tới lúc người duyệt chốt.
    on = asked_date(answer.question, run.as_of)
    now = check_sources(store, expected_place(answer), on, answer.sources)
    return None if now.check in ("current", "no_expected") else "wrong_source"


def fingerprint_of(answer: ChatAnswer) -> str:
    return fingerprint(answer.question, answer.expected, answer.expected_source)
