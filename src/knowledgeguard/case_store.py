"""Bảng vụ việc, lần quan sát và liên kết giữa hai vụ việc. `Store` kế thừa `CaseTables`."""

import hashlib
import json
import sqlite3
from collections.abc import Iterable
from contextlib import AbstractContextManager
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from enum import StrEnum

from knowledgeguard.models import Chunk, Label, Observation, Verdict

CASE_SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (
    case_id TEXT PRIMARY KEY,
    policy TEXT NOT NULL, clause TEXT NOT NULL, target_doc TEXT NOT NULL, scope TEXT NOT NULL,
    period_from TEXT NOT NULL, period_to TEXT, opened_at TEXT NOT NULL,
    merged_into TEXT REFERENCES cases (case_id), continued_in TEXT REFERENCES cases (case_id)
);
CREATE TABLE IF NOT EXISTS observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT NOT NULL REFERENCES cases (case_id), alert_id TEXT REFERENCES alerts (alert_id),
    run_key TEXT, source_id TEXT NOT NULL, target_id TEXT NOT NULL,
    as_of TEXT NOT NULL, applies_from TEXT, label TEXT NOT NULL, evidence TEXT NOT NULL,
    judge TEXT NOT NULL, model TEXT, prompt_hash TEXT, observed_at TEXT,
    UNIQUE (run_key, source_id, target_id, as_of)
);
CREATE INDEX IF NOT EXISTS observations_by_case ON observations (case_id, id);
CREATE INDEX IF NOT EXISTS observations_by_alert ON observations (alert_id, id);
CREATE TRIGGER IF NOT EXISTS observations_are_final BEFORE UPDATE ON observations
BEGIN SELECT RAISE(ABORT, 'Lần quan sát chỉ được thêm, không được sửa'); END;
CREATE TABLE IF NOT EXISTS case_links (
    case_id TEXT NOT NULL REFERENCES cases (case_id), other_id TEXT NOT NULL REFERENCES cases (case_id),
    state TEXT NOT NULL, decided_by TEXT, decided_at TEXT,
    PRIMARY KEY (case_id, other_id)
);
"""
CASE_TABLES = ("case_links", "observations", "cases")


class LinkState(StrEnum):
    SUGGESTED = "suggested"
    LINKED = "linked"
    SEPARATE = "separate"


@dataclass(frozen=True)
class CaseFacts:
    """Điều gì làm nên một vụ việc. Mã đoạn chỉ tới nơi quy định được nêu lần đầu với đúng lời văn này."""

    policy: str  # mã tài liệu đầu tiên của dòng chính sách
    clause: str
    target_doc: str
    scope: str  # nhóm áp dụng ghi trong điều khoản nguồn, rỗng khi điều khoản không ghi
    period_from: date
    period_to: date | None


@dataclass(frozen=True)
class Case:
    case_id: str
    facts: CaseFacts
    opened_at: datetime  # UTC
    merged_into: str | None  # người duyệt xác nhận là cùng vấn đề với vụ việc này
    continued_in: str | None  # chính sách sang giai đoạn hiệu lực mới, việc còn lại nằm ở đó


@dataclass(frozen=True)
class CaseLink:
    """Hai vụ việc có thể là một vấn đề. `other_id` là vụ việc có trước."""

    case_id: str
    other_id: str
    state: LinkState
    decided_by: str | None
    decided_at: datetime | None  # UTC


@dataclass(frozen=True)
class Sighting:
    """Tóm tắt mọi lần quan sát cùng một cặp đoạn trong một vụ việc. Các trường lấy từ lần cuối."""

    case_id: str
    alert_id: str | None
    source_id: str
    target_id: str
    last_id: int
    as_of: date
    applies_from: date | None
    label: Label
    count: int
    first_as_of: date
    last_as_of: date


class CaseTables:
    """Phần của `Store` lo vụ việc. Không tự quyết định hai đoạn có cùng vấn đề không."""

    def _transaction(self) -> AbstractContextManager[sqlite3.Connection]:
        raise NotImplementedError

    def _rows(self, sql: str, *params: object) -> list[sqlite3.Row]:
        raise NotImplementedError

    def cases(self) -> list[Case]:
        return [
            Case(
                row["case_id"],
                CaseFacts(
                    row["policy"],
                    row["clause"],
                    row["target_doc"],
                    row["scope"],
                    date.fromisoformat(row["period_from"]),
                    _date(row["period_to"]),
                ),
                datetime.fromisoformat(row["opened_at"]),
                row["merged_into"],
                row["continued_in"],
            )
            for row in self._rows("SELECT * FROM cases ORDER BY rowid")
        ]

    def open_case(self, facts: CaseFacts) -> Case:
        with self._transaction() as db:
            # Tính theo số thứ tự, để cùng các bước trên hai kho giống nhau cho cùng một mã.
            number = db.execute("SELECT COUNT(*) FROM cases").fetchone()[0] + 1
            key = f"{number}|{facts.clause}|{facts.target_doc}|{facts.period_from}"
            case_id = f"VV-{hashlib.sha256(key.encode()).hexdigest()[:10]}"
            case = Case(case_id, facts, datetime.now(UTC), None, None)
            db.execute(
                "INSERT INTO cases (case_id, policy, clause, target_doc, scope, period_from, period_to,"
                " opened_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (case.case_id, *_facts_row(facts), case.opened_at.isoformat()),
            )
        return case

    def describe_case(self, case_id: str, facts: CaseFacts) -> None:
        """Vụ việc chuyển sang căn cứ mới. Căn cứ trước đó vẫn nằm trong các lần quan sát."""
        with self._transaction() as db:
            db.execute(
                "UPDATE cases SET policy = ?, clause = ?, target_doc = ?, scope = ?, period_from = ?,"
                " period_to = ?, continued_in = NULL WHERE case_id = ?",
                (*_facts_row(facts), case_id),
            )

    def continue_case(self, case_id: str, next_id: str) -> None:
        with self._transaction() as db:
            db.execute("UPDATE cases SET continued_in = ? WHERE case_id = ?", (next_id, case_id))

    def add_observation(self, case_id: str, seen: Observation) -> int | None:
        """Ghi thêm một lần quan sát và trả về số của nó.

        Một lượt chạy ghi mỗi cặp đoạn một lần, kể cả khi được chạy tiếp. Lần lặp lại trả về None.
        """
        verdict = asdict(seen.verdict)
        del verdict["label"]
        evidence = {
            "source": asdict(seen.source),
            "target": asdict(seen.target),
            "verdict": verdict,
            "problems": seen.problems,
            "read_docs": seen.read_docs,
            "dropped_by": seen.dropped_by,
        }
        with self._transaction() as db:
            added = db.execute(
                "INSERT INTO observations (case_id, alert_id, run_key, source_id, target_id, as_of,"
                " applies_from, label, evidence, judge, model, prompt_hash, observed_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT (run_key, source_id, target_id, as_of) DO NOTHING",
                (
                    case_id,
                    seen.alert_id,
                    seen.run_key,
                    seen.source.chunk_id,
                    seen.target.chunk_id,
                    seen.as_of.isoformat(),
                    seen.applies_from.isoformat() if seen.applies_from else None,
                    seen.verdict.label.value,
                    json.dumps(evidence, ensure_ascii=False),
                    seen.judge,
                    seen.model,
                    seen.prompt_hash,
                    seen.observed_at.isoformat() if seen.observed_at else None,
                ),
            )
            return added.lastrowid if added.rowcount == 1 else None

    def sightings(self) -> list[Sighting]:
        """Các lần quan sát gộp theo cặp đoạn, lần gần nhất đứng cuối. Không đọc phần chứng cứ."""
        rows = self._rows(
            "SELECT o.case_id, o.alert_id, o.source_id, o.target_id, o.id, o.as_of, o.applies_from, o.label,"
            " pair.seen, pair.first_as_of, pair.last_as_of"
            " FROM (SELECT MAX(id) AS id, COUNT(*) AS seen, MIN(as_of) AS first_as_of,"
            " MAX(as_of) AS last_as_of FROM observations"
            " GROUP BY case_id, alert_id, source_id, target_id) pair"
            " JOIN observations o ON o.id = pair.id ORDER BY o.id"
        )
        return [
            Sighting(
                row["case_id"],
                row["alert_id"],
                row["source_id"],
                row["target_id"],
                row["id"],
                date.fromisoformat(row["as_of"]),
                _date(row["applies_from"]),
                Label(row["label"]),
                row["seen"],
                date.fromisoformat(row["first_as_of"]),
                date.fromisoformat(row["last_as_of"]),
            )
            for row in rows
        ]

    def observations(self, case_ids: Iterable[str]) -> list[tuple[Observation, int | None]]:
        """Mọi lần quan sát của các vụ việc, cũ nhất trước, kèm số của lượt chạy nếu lượt đó đã ghi xong."""
        return self._observations("case_id IN (SELECT value FROM json_each(?))", json.dumps([*case_ids]))

    def observations_of_alert(self, alert_id: str) -> list[Observation]:
        return [seen for seen, _ in self._observations("alert_id = ?", alert_id)]

    def observation(self, observation_id: int) -> Observation:
        [(seen, _)] = self._observations("o.id = ?", observation_id)
        return seen

    def _observations(self, where: str, *params: object) -> list[tuple[Observation, int | None]]:
        rows = self._rows(
            "SELECT o.*, r.id AS run_id FROM observations o LEFT JOIN runs r ON r.run_key = o.run_key"
            f" WHERE {where} ORDER BY o.id",
            *params,
        )
        return [(_observation(row), row["run_id"]) for row in rows]

    def case_ids_of_alerts(self) -> dict[str, str]:
        """Vụ việc của từng cảnh báo, sau khi đã tính các lần gộp."""
        merged = {case.case_id: case.merged_into for case in self.cases()}
        rows = self._rows("SELECT DISTINCT alert_id, case_id FROM observations WHERE alert_id IS NOT NULL")
        return {row["alert_id"]: root_of(row["case_id"], merged) for row in rows}

    def case_links(self) -> list[CaseLink]:
        return [
            CaseLink(
                row["case_id"],
                row["other_id"],
                LinkState(row["state"]),
                row["decided_by"],
                datetime.fromisoformat(row["decided_at"]) if row["decided_at"] else None,
            )
            for row in self._rows("SELECT * FROM case_links ORDER BY rowid")
        ]

    def suggest_link(self, case_id: str, other_id: str) -> None:
        """Gợi ý hai vụ việc là một vấn đề. Điều người duyệt đã trả lời thì không hỏi lại."""
        with self._transaction() as db:
            db.execute(
                "INSERT INTO case_links (case_id, other_id, state) VALUES (?, ?, ?)"
                " ON CONFLICT (case_id, other_id) DO NOTHING",
                (case_id, other_id, LinkState.SUGGESTED.value),
            )

    def decide_link(self, link: CaseLink, is_same: bool, decided_by: str) -> None:
        """Gộp vụ việc sau vào vụ việc trước, hoặc giữ riêng. Đổi ý thì tách ra được."""
        state = LinkState.LINKED if is_same else LinkState.SEPARATE
        with self._transaction() as db:
            db.execute(
                "UPDATE case_links SET state = ?, decided_by = ?, decided_at = ?"
                " WHERE case_id = ? AND other_id = ?",
                (state.value, decided_by, datetime.now(UTC).isoformat(), link.case_id, link.other_id),
            )
            if is_same:
                db.execute(
                    "UPDATE cases SET merged_into = ? WHERE case_id = ?", (link.other_id, link.case_id)
                )
            else:
                db.execute(
                    "UPDATE cases SET merged_into = NULL WHERE case_id = ? AND merged_into = ?",
                    (link.case_id, link.other_id),
                )


def root_of(case_id: str, merged: dict[str, str | None]) -> str:
    """Vụ việc cuối cùng sau các lần gộp. Hai vụ việc không gộp vòng được, vì chỉ gộp vào vụ việc có trước."""
    while parent := merged.get(case_id):
        case_id = parent
    return case_id


def _facts_row(facts: CaseFacts) -> tuple[object, ...]:
    return (
        facts.policy,
        facts.clause,
        facts.target_doc,
        facts.scope,
        facts.period_from.isoformat(),
        facts.period_to.isoformat() if facts.period_to else None,
    )


def _date(text: str | None) -> date | None:
    return date.fromisoformat(text) if text else None


def _observation(row: sqlite3.Row) -> Observation:
    data = json.loads(row["evidence"])
    return Observation(
        source=Chunk(**data["source"]),
        target=Chunk(**data["target"]),
        as_of=date.fromisoformat(row["as_of"]),
        verdict=Verdict(Label(row["label"]), **data["verdict"]),
        judge=row["judge"],
        applies_from=_date(row["applies_from"]),
        problems=tuple(data["problems"]),
        read_docs=tuple((doc_id, version) for doc_id, version in data["read_docs"]),
        dropped_by=tuple(data["dropped_by"]) if data["dropped_by"] else None,
        model=row["model"],
        prompt_hash=row["prompt_hash"],
        alert_id=row["alert_id"],
        run_key=row["run_key"],
        observed_at=datetime.fromisoformat(row["observed_at"]) if row["observed_at"] else None,
    )
