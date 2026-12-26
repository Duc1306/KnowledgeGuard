"""Các câu hỏi mà một việc đồng bộ chatbot còn phải chứng minh. `Store` tạo bảng này."""

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Self

# `fingerprint` là NULL khi việc có từ trước bảng này và không còn lượt chạy nào cho biết câu gốc.
SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_sync_questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL REFERENCES chat_sync_tasks (id),
    question_id TEXT NOT NULL, fingerprint TEXT, source TEXT,
    waived_by TEXT, waived_at TEXT, waived_note TEXT
);
CREATE INDEX IF NOT EXISTS chat_sync_questions_by_task ON chat_sync_questions (task_id);
"""


@dataclass(frozen=True)
class ExposedQuestion:
    """Một câu hỏi vừa lộ bản cũ, theo đúng nội dung lúc được hỏi."""

    id: str
    fingerprint: str
    source: str | None  # mã tài liệu của nguồn mong đợi

    @classmethod
    def of(cls, question_id: str, question: str, expected: str, expected_source: str | None) -> Self:
        source = expected_source.partition(", ")[0] if expected_source else None
        return cls(question_id, fingerprint(question, expected, expected_source), source)


@dataclass(frozen=True)
class Waiver:
    """Quyết định không đòi xác nhận lại một câu nữa."""

    waived_by: str
    note: str
    waived_at: datetime  # UTC


@dataclass(frozen=True)
class RequiredQuestion:
    key: int
    id: str
    fingerprint: str | None
    source: str | None
    waiver: Waiver | None


def fingerprint(question: str, expected: str, expected_source: str | None) -> str:
    """Dấu nhận diện nội dung một câu: câu hỏi, đáp án và nguồn mong đợi."""
    content = json.dumps([question, expected, expected_source], ensure_ascii=False)
    return hashlib.sha256(content.encode()).hexdigest()


def add(db: sqlite3.Connection, task_id: int | None, questions: list[ExposedQuestion]) -> None:
    """Thêm các câu chưa có vào việc.

    Cùng mã mà khác nội dung là một câu khác, nên câu cũ vẫn phải được giải quyết. Câu đã bỏ mà lại lộ bản
    cũ thì phải chứng minh lại từ đầu.
    """
    rows = db.execute(
        "SELECT question_id, fingerprint FROM chat_sync_questions WHERE task_id = ? AND waived_at IS NULL",
        (task_id,),
    )
    known = {tuple(row) for row in rows}
    fresh = [
        question for question in dict.fromkeys(questions) if (question.id, question.fingerprint) not in known
    ]
    db.executemany(
        "INSERT INTO chat_sync_questions (task_id, question_id, fingerprint, source) VALUES (?, ?, ?, ?)",
        [(task_id, question.id, question.fingerprint, question.source) for question in fresh],
    )


def upgrade(db: sqlite3.Connection) -> None:
    """Lập danh sách câu hỏi cho các việc đang mở từ trước khi có bảng này, theo các lượt chạy còn lưu."""
    old = db.execute(
        "SELECT * FROM chat_sync_tasks t WHERE closed_at IS NULL"
        " AND NOT EXISTS (SELECT 1 FROM chat_sync_questions q WHERE q.task_id = t.id)"
    ).fetchall()
    if not old:
        return
    runs = [json.loads(row["payload"]) for row in db.execute("SELECT payload FROM chat_runs ORDER BY id")]
    for task in old:
        found = _exposed(runs, task, _closed_before(db, task))
        add(db, task["id"], found)
        lost = set(json.loads(task["questions"])) - {question.id for question in found}
        db.executemany(
            "INSERT INTO chat_sync_questions (task_id, question_id) VALUES (?, ?)",
            [(task["id"], question_id) for question_id in sorted(lost)],
        )


def _closed_before(db: sqlite3.Connection, task: sqlite3.Row) -> datetime | None:
    """Lúc đóng việc trước đó của cùng chatbot và tài liệu. Lượt chạy trước lúc đó thuộc về việc đã đóng."""
    [closed_at] = db.execute(
        "SELECT MAX(closed_at) FROM chat_sync_tasks WHERE target = ? AND doc_id = ? AND id < ?",
        (task["target"], task["doc_id"], task["id"]),
    ).fetchone()
    return datetime.fromisoformat(closed_at) if closed_at else None


def _exposed(runs: list[dict], task: sqlite3.Row, since: datetime | None) -> list[ExposedQuestion]:
    ids = set(json.loads(task["questions"]))
    return [
        ExposedQuestion.of(answer["id"], answer["question"], answer["expected"], answer["expected_source"])
        for run in runs
        if run.get("target_name") == task["target"]
        and (since is None or datetime.fromisoformat(run["created_at"]) > since)
        for answer in run["answers"]
        if answer["id"] in ids and task["doc_id"] in answer.get("outdated", ())
    ]
