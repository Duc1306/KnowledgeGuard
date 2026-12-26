"""Việc đồng bộ chatbot: chatbot đích còn dùng bản cũ của một tài liệu, dù tài liệu trong kho đã sửa.

Việc này tách khỏi cảnh báo tài liệu và không đổi trạng thái của cảnh báo nào.
"""

from datetime import date

from knowledgeguard.chat_sources import check_sources
from knowledgeguard.chatbot import ChatAnswer, ChatRun, asked_date, expected_place, list_runs, outcome_of
from knowledgeguard.store import Store, SyncTask


def open_tasks(store: Store, run: ChatRun) -> None:
    """Mỗi tài liệu còn bản cũ ở chatbot đích có một việc đang mở. Chạy lại chỉ thêm câu hỏi vào việc đó."""
    found: dict[str, list[str]] = {}
    for answer in run.answers:
        for doc_id in answer.outdated:
            found.setdefault(doc_id, []).append(answer.id)
    for doc_id, questions in found.items():
        store.open_sync_task(run.target_name, doc_id, run.as_of, questions)


def close_tasks(store: Store, run: ChatRun, closed_by: str) -> None:
    """Đóng việc khi ở lượt chạy mới nhất, mọi câu từng lộ bản cũ đều đúng cả nguồn lẫn câu trả lời."""
    latest = next((known for known in list_runs(store) if known.target_name == run.target_name), None)
    if latest is None or latest.run_id != run.run_id:
        return
    for task in store.sync_tasks():
        if task.closed_at is None and task.target == run.target_name and _is_done(store, run, task):
            store.close_sync_task(task.id, closed_by)


def _is_done(store: Store, run: ChatRun, task: SyncTask) -> bool:
    # Hỏi cho ngày sớm hơn thì bản cũ có thể vẫn đúng, nên lượt đó không chứng minh được gì.
    if run.as_of < task.as_of:
        return False
    linked = [answer for answer in run.answers if answer.id in task.questions]
    return bool(linked) and all(_is_right_now(store, answer, run.as_of) for answer in linked)


def _is_right_now(store: Store, answer: ChatAnswer, as_of: date) -> bool:
    """So lại với kho hiện tại, vì tài liệu có thể đã đổi từ lúc chạy tới lúc người duyệt chốt."""
    if outcome_of(answer) != "correct":
        return False
    on = asked_date(answer.question, as_of)
    now = check_sources(store, expected_place(answer), on, answer.sources)
    return now.check in ("current", "no_expected")
