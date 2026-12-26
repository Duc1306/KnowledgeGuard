"""Lưu kết quả của tác vụ dưới dạng mã đoạn và lý do, rồi dựng lại từ kho.

Nội dung không được chép vào đây, nên người xem luôn nhận đúng phần họ được đọc vào lúc họ mở.
"""

import json
from collections.abc import Iterable
from datetime import date
from typing import Any

from knowledgeguard.audit import AuditResult, SkippedDocument
from knowledgeguard.coverage import Unread
from knowledgeguard.jobs import JobKind
from knowledgeguard.models import Alert, Chunk, DocVersion
from knowledgeguard.pipeline import (
    CheckedPair,
    Finding,
    PairOutcome,
    RescanResult,
    ScanError,
    ScanResult,
    Unchecked,
)
from knowledgeguard.store import Store

Result = ScanResult | AuditResult | RescanResult

_SCAN = ("doc_id", "judge", "duration_ms", "cost_usd")
_AUDIT = ("judge", "duration_ms", "cost_usd", "documents", "clauses", "pairs", "related_pairs")


def dump(result: Result) -> str:
    data: dict[str, Any] = {
        "unchecked": [
            [item.passage.chunk_id, item.reason, item.clause.chunk_id if item.clause else None]
            for item in result.unchecked
        ],
        "unread": [[*_ref(item.doc), item.reason] for item in result.unread],
    }
    if isinstance(result, RescanResult):
        data |= {name: _ids(getattr(result, name)) for name in ("resolved", "remaining", "held")}
    else:
        data |= {"as_of": result.as_of.isoformat(), "alerts": _ids(result.alerts)}
        data["compatible"] = _dump_findings(result.compatible)
    if isinstance(result, ScanResult):
        data |= {name: getattr(result, name) for name in _SCAN}
        data["upcoming"] = _dump_findings(result.upcoming)
        if result.pairs is not None:
            data["pairs"] = [
                [pair.source.chunk_id, pair.target.chunk_id, pair.outcome] for pair in result.pairs
            ]
    if isinstance(result, AuditResult):
        data |= {name: getattr(result, name) for name in (*_AUDIT, "out_of_budget")}
        data["skipped"] = [[*_ref(item.doc), item.reason] for item in result.skipped]
    return json.dumps(data, ensure_ascii=False)


def merge_resolved(before: str | None, after: str) -> str:
    """Quét lại chạy tiếp sau khi tạm dừng: cảnh báo đã đóng ở phần trước vẫn thuộc kết quả của tác vụ."""
    if before is None:
        return after
    data = json.loads(after)
    earlier = [alert_id for alert_id in json.loads(before)["resolved"] if alert_id not in data["remaining"]]
    data["resolved"] = list(dict.fromkeys([*earlier, *data["resolved"]]))
    return json.dumps(data, ensure_ascii=False)


def load(kind: JobKind, text: str, store: Store) -> Result:
    data = json.loads(text)
    unchecked = tuple(
        Unchecked(_chunk(store, passage), reason, _chunk(store, clause) if clause else None)
        for passage, reason, clause in data["unchecked"]
    )
    unread = tuple(Unread(_version(store, doc_id, v), reason) for doc_id, v, reason in data["unread"])
    if kind is JobKind.RESCAN:
        return RescanResult(
            resolved=_alerts(store, data["resolved"]),
            remaining=_alerts(store, data["remaining"]),
            unchecked=unchecked,
            held=_alerts(store, data["held"]),
            unread=unread,
        )
    shared = {
        "as_of": date.fromisoformat(data["as_of"]),
        "alerts": _alerts(store, data["alerts"]),
        "compatible": _load_findings(store, data["compatible"]),
        "unchecked": unchecked,
        "unread": unread,
    }
    if kind is JobKind.SCAN:
        upcoming = _load_findings(store, data["upcoming"])
        pairs = _load_pairs(store, data["pairs"]) if "pairs" in data else None
        return ScanResult(**{name: data[name] for name in _SCAN}, **shared, upcoming=upcoming, pairs=pairs)
    return AuditResult(
        **{name: data[name] for name in (*_AUDIT, "out_of_budget")},
        **shared,
        skipped=tuple(
            SkippedDocument(_version(store, doc_id, v), reason) for doc_id, v, reason in data["skipped"]
        ),
    )


def _ref(doc: DocVersion) -> tuple[str, str]:
    return doc.doc_id, doc.version


def _ids(alerts: Iterable[Alert]) -> list[str]:
    return [alert.alert_id for alert in alerts]


def _load_pairs(store: Store, rows: Iterable[list[str]]) -> tuple[CheckedPair, ...]:
    return tuple(
        CheckedPair(_chunk(store, source), _chunk(store, target), PairOutcome(outcome))
        for source, target, outcome in rows
    )


def _dump_findings(findings: Iterable[Finding]) -> list[list[Any]]:
    return [
        [
            item.source.chunk_id,
            item.target.chunk_id,
            item.reason,
            [_ref(doc) for doc in item.cited],
            item.applies_from.isoformat() if item.applies_from else None,
        ]
        for item in findings
    ]


def _load_findings(store: Store, rows: Iterable[list[Any]]) -> tuple[Finding, ...]:
    """Kết quả lưu từ trước chưa có ngày bắt đầu áp dụng ở cuối mỗi dòng."""
    return tuple(
        Finding(
            _chunk(store, source),
            _chunk(store, target),
            reason,
            tuple(_version(store, *ref) for ref in cited),
            date.fromisoformat(starts[0]) if starts and starts[0] else None,
        )
        for source, target, reason, cited, *starts in rows
    )


def _alerts(store: Store, alert_ids: Iterable[str]) -> tuple[Alert, ...]:
    return tuple(alert for alert_id in alert_ids if (alert := store.get_alert(alert_id)))


def _chunk(store: Store, chunk_id: str) -> Chunk:
    chunk = store.get_chunk(chunk_id)
    if chunk is None:
        raise ScanError(f"Kho không còn đoạn {chunk_id} mà kết quả này nhắc tới")
    return chunk


def _version(store: Store, doc_id: str, version: str) -> DocVersion:
    doc = store.get_version(doc_id, version)
    if doc is None:
        raise ScanError(f"Kho không còn {doc_id} {version} mà kết quả này nhắc tới")
    return doc
