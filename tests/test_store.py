from dataclasses import replace
from datetime import UTC, date
from pathlib import Path
from threading import Thread

import pytest

from knowledgeguard.ingest import parse_dir, parse_file
from knowledgeguard.models import Alert, AlertStatus, DocStatus, Label, ParsedDoc, Verdict
from knowledgeguard.store import Store, StoreError

DATA = Path(__file__).parents[1] / "data"


@pytest.fixture
def handbook() -> ParsedDoc:
    return parse_file(DATA / "docs" / "dev" / "HB-04.md")


@pytest.fixture
def alert(handbook: ParsedDoc) -> Alert:
    source = parse_file(DATA / "updates" / "dev" / "HR-02.md").chunks[1]
    return Alert(
        alert_id="KG-001",
        source=source,
        target=handbook.chunks[1],
        as_of=date(2027, 1, 4),
        verdict=Verdict(Label.STALE, "Vẫn ghi mức cũ", proposed_text="1 ngày/tuần"),
        judge="fake",
        assignee="Chủ tài liệu Handbook",
        due_on=date(2027, 1, 11),
    )


def new_version(doc: ParsedDoc, version: str) -> ParsedDoc:
    chunks = tuple(replace(c, version=version) for c in doc.chunks)
    return ParsedDoc(replace(doc.version, version=version), chunks, doc.raw_text + "\nsửa")


def test_round_trips_the_dev_corpus_from_a_file(tmp_path: Path) -> None:
    docs = parse_dir(DATA / "docs" / "dev")
    store = Store(tmp_path / "kg.db")
    for doc in docs:
        store.add_document(doc)
    store.close()

    reopened = Store(tmp_path / "kg.db")

    assert reopened.list_documents() == sorted((d.version for d in docs), key=lambda v: v.doc_id)
    for doc in docs:
        key = (doc.version.doc_id, doc.version.version)
        assert reopened.chunks(*key) == list(doc.chunks)
        assert reopened.raw_text(*key) == doc.raw_text
        assert reopened.get_chunk(doc.chunks[0].chunk_id) == doc.chunks[0]


def test_new_version_becomes_current_and_old_is_kept(handbook: ParsedDoc) -> None:
    store = Store(":memory:")
    updated = new_version(handbook, "v4")
    for doc in (handbook, updated, handbook):
        store.add_document(doc)

    assert store.current_version("HB-04") == updated.version
    assert store.versions("HB-04") == [handbook.version, updated.version]
    assert store.current_chunks() == list(updated.chunks)
    assert store.chunks("HB-04", "v3") == list(handbook.chunks)


def test_same_version_with_different_content_is_rejected(handbook: ParsedDoc) -> None:
    store = Store(":memory:")
    store.add_document(handbook)

    with pytest.raises(StoreError, match="HB-04"):
        store.add_document(replace(handbook, raw_text="khác"))

    assert store.raw_text("HB-04", "v3") == handbook.raw_text


def test_unknown_things(alert: Alert) -> None:
    store = Store(":memory:")

    assert store.current_version("X") is None
    assert store.get_chunk("X@v1#Mục 1") is None
    assert store.get_alert("X") is None
    with pytest.raises(StoreError):
        store.raw_text("X", "v1")
    with pytest.raises(StoreError):
        store.record_decision("X", AlertStatus.APPROVED, "an")


def test_rescan_does_not_duplicate_or_reset_a_decision(alert: Alert) -> None:
    store = Store(":memory:")
    store.save_alert(alert)
    store.record_decision(alert.alert_id, AlertStatus.APPROVED, "an", "đồng ý")

    store.save_alert(replace(alert, verdict=Verdict(Label.CONFLICT, "khác")))

    approved = replace(alert, status=AlertStatus.APPROVED)
    assert store.list_alerts() == [approved]
    assert store.list_alerts(AlertStatus.APPROVED) == [approved]
    assert store.list_alerts(AlertStatus.PENDING) == []


def test_rescan_refreshes_an_open_alert(alert: Alert) -> None:
    store = Store(":memory:")
    store.save_alert(alert)
    store.record_decision(alert.alert_id, AlertStatus.VERIFYING, "an")

    store.save_alert(replace(alert, problems=("Trích dẫn không khớp",)))

    found = store.get_alert(alert.alert_id)
    assert found is not None
    assert (found.status, found.can_approve) == (AlertStatus.VERIFYING, False)


def test_decisions_are_an_append_only_history(alert: Alert) -> None:
    store = Store(":memory:")
    store.save_alert(alert)
    store.record_decision(alert.alert_id, AlertStatus.VERIFYING, "an", "hỏi lại")
    store.record_decision(alert.alert_id, AlertStatus.APPROVED, "bình")

    history = store.decisions(alert.alert_id)

    assert [(d.decision, d.decided_by, d.note) for d in history] == [
        (AlertStatus.VERIFYING, "an", "hỏi lại"),
        (AlertStatus.APPROVED, "bình", ""),
    ]
    assert all(d.decided_at.tzinfo == UTC for d in history)


def test_alert_with_problems_cannot_be_approved(alert: Alert) -> None:
    store = Store(":memory:")
    store.save_alert(replace(alert, problems=("Trích dẫn không khớp",)))

    with pytest.raises(StoreError, match="Trích dẫn không khớp"):
        store.record_decision(alert.alert_id, AlertStatus.APPROVED, "an")

    assert store.decisions(alert.alert_id) == []
    assert store.list_alerts(AlertStatus.APPROVED) == []
    store.record_decision(alert.alert_id, AlertStatus.EXCEPTION, "an")


def test_runs_keep_unknown_cost_and_error() -> None:
    store = Store(":memory:")
    store.record_run("scan", "fake", 12, None, "error", "hết giờ")
    store.record_run("scan", "fake", 8, 0.5, "ok")

    assert [(r.cost_usd, r.status, r.error) for r in store.list_runs()] == [
        (None, "error", "hết giờ"),
        (0.5, "ok", None),
    ]


def test_usable_from_several_threads() -> None:
    store = Store(":memory:")
    threads = [Thread(target=store.record_run, args=("scan", "fake", i, None, "ok")) for i in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(r.duration_ms for r in store.list_runs()) == list(range(20))


def test_version_in_force_depends_on_the_date(handbook: ParsedDoc) -> None:
    store = Store(":memory:")
    fixed = new_version(handbook, "v4")
    fixed = replace(fixed, version=replace(fixed.version, effective_from=date(2027, 1, 1)))
    for doc in (handbook, fixed):
        store.add_document(doc)

    assert store.versions_in_force(date(2026, 12, 31)) == {"HB-04": handbook.version}
    assert store.versions_in_force(date(2027, 1, 1)) == {"HB-04": fixed.version}
    assert store.versions_in_force(date(2024, 1, 1)) == {}


def test_replaced_document_stops_applying_even_without_an_end_date(handbook: ParsedDoc) -> None:
    store = Store(":memory:")
    heir = replace(
        handbook,
        version=replace(
            handbook.version, doc_id="HB-05", supersedes="HB-04", effective_from=date(2027, 1, 1)
        ),
        chunks=tuple(replace(chunk, doc_id="HB-05") for chunk in handbook.chunks),
    )
    for doc in (handbook, heir):
        store.add_document(doc)

    assert set(store.versions_in_force(date(2026, 12, 31))) == {"HB-04"}
    assert set(store.versions_in_force(date(2027, 1, 1))) == {"HB-05"}


def test_demo_reset_never_touches_a_real_store(handbook: ParsedDoc, alert: Alert) -> None:
    real = Store(":memory:")
    real.add_document(handbook)
    with pytest.raises(StoreError):
        real.reset_demo([])
    assert real.list_documents() == [handbook.version]

    demo = Store(":memory:")
    demo.reset_demo([handbook])
    demo.save_alert(alert)
    demo.record_decision(alert.alert_id, AlertStatus.VERIFYING, "an")
    demo.set_authority("HB-04", "v3", True, "HR")
    demo.reset_demo([handbook])
    assert demo.list_documents() == [handbook.version]
    assert demo.list_alerts() == []
    assert not demo.is_authoritative("HB-04", "v3")


def dated(doc: ParsedDoc, version: str, starts: date, **fields: object) -> ParsedDoc:
    made = new_version(doc, version)
    return replace(made, version=replace(made.version, effective_from=starts, **fields))


def test_confirming_a_policy_makes_what_it_replaced_official_for_its_own_time(handbook: ParsedDoc) -> None:
    store = Store(":memory:")
    oldest, old = policy(handbook, "P0", date(2025, 1, 1)), policy(handbook, "P1", date(2026, 1, 1), "P0")
    first, confirmed = (
        policy(handbook, "P2", date(2026, 6, 1)),
        policy(handbook, "P2", date(2027, 1, 1), "P1", "v2"),
    )
    later = policy(handbook, "P2", date(2027, 6, 1), "FAQ", "v3")
    faq = policy(handbook, "FAQ", date(2026, 1, 1))
    for doc in (oldest, old, first, confirmed, later, faq):
        store.add_document(doc)

    assert not any(store.is_official(doc.version) for doc in (oldest, old, first, confirmed, later, faq))
    store.set_authority("P2", "v2", True, "HR")

    assert all(store.is_official(doc.version) for doc in (oldest, old, first, confirmed))
    assert not store.is_official(later.version), "bản mới hơn phải được xác nhận riêng"
    assert not store.is_official(faq.version), "bản chưa xác nhận không trao quyền cho tài liệu khác"


def policy(
    doc: ParsedDoc, doc_id: str, starts: date, supersedes: str | None = None, version: str = "v1"
) -> ParsedDoc:
    made = dated(doc, version, starts, doc_id=doc_id, supersedes=supersedes)
    return replace(made, chunks=tuple(replace(chunk, doc_id=doc_id) for chunk in made.chunks))


def test_older_version_uploaded_later_does_not_take_over(handbook: ParsedDoc) -> None:
    store = Store(":memory:")
    newer = dated(handbook, "v5", date(2026, 6, 1))
    older = dated(handbook, "v2", date(2024, 6, 1))
    for doc in (newer, older):
        store.add_document(doc)

    assert store.versions_in_force(date(2027, 1, 4)) == {"HB-04": newer.version}
    assert store.current_version("HB-04") == newer.version
    assert store.list_documents() == [newer.version]
    assert store.versions("HB-04") == [older.version, newer.version]


def test_upload_order_breaks_a_tie_on_the_effective_date(handbook: ParsedDoc) -> None:
    store = Store(":memory:")
    corrected = new_version(handbook, "v2")
    for doc in (handbook, corrected):
        store.add_document(doc)

    assert store.versions_in_force(date(2027, 1, 4)) == {"HB-04": corrected.version}


def test_archived_document_without_an_end_date_never_applies(handbook: ParsedDoc) -> None:
    store = Store(":memory:")
    store.add_document(handbook)
    store.add_document(dated(handbook, "v9", date(2026, 1, 1), status=DocStatus.ARCHIVED))

    assert store.versions_in_force(date(2027, 1, 4)) == {}


def test_archived_version_without_an_end_date_applies_until_its_heir_starts(handbook: ParsedDoc) -> None:
    store = Store(":memory:")
    archived = dated(handbook, "v3", date(2025, 1, 1), status=DocStatus.ARCHIVED)
    heir = dated(handbook, "v4", date(2027, 1, 1))
    for doc in (archived, heir):
        store.add_document(doc)

    assert store.versions_in_force(date(2026, 12, 31)) == {"HB-04": archived.version}
    assert store.versions_in_force(date(2027, 1, 1)) == {"HB-04": heir.version}


def test_alert_is_resolved_only_when_nobody_decided_meanwhile(alert: Alert) -> None:
    store = Store(":memory:")
    store.save_alert(alert)
    seen = store.decision_count(alert.alert_id)
    store.record_decision(alert.alert_id, AlertStatus.EXCEPTION, "an")

    assert not store.resolve_alert(alert, seen)
    assert store.list_alerts() == [replace(alert, status=AlertStatus.EXCEPTION)]


def test_repeating_the_same_decision_also_stops_the_resolution(alert: Alert) -> None:
    store = Store(":memory:")
    store.save_alert(alert)
    store.record_decision(alert.alert_id, AlertStatus.VERIFYING, "an")
    seen = store.decision_count(alert.alert_id)
    store.record_decision(alert.alert_id, AlertStatus.VERIFYING, "bình", "chờ thêm")

    assert not store.resolve_alert(replace(alert, status=AlertStatus.VERIFYING), seen)
    assert store.resolve_alert(replace(alert, status=AlertStatus.VERIFYING), seen + 1)


def test_resolved_alert_reopens_when_found_again_and_takes_no_decision_before(alert: Alert) -> None:
    store = Store(":memory:")
    store.save_alert(alert)
    assert store.resolve_alert(alert, 0)
    with pytest.raises(StoreError, match="đã xử lý xong"):
        store.record_decision(alert.alert_id, AlertStatus.APPROVED, "an")
    assert store.decisions(alert.alert_id) == []

    store.save_alert(alert)

    assert store.list_alerts() == [alert]


def test_carried_exception_keeps_its_history_and_never_replaces_a_decision(alert: Alert) -> None:
    store = Store(":memory:")
    later, decided = replace(alert, alert_id="KG-002"), replace(alert, alert_id="KG-003")
    for item in (alert, later, decided):
        store.save_alert(item)
    store.record_decision("KG-001", AlertStatus.VERIFYING, "an", "hỏi")
    store.record_decision("KG-001", AlertStatus.EXCEPTION, "bình", "đã ký")
    store.record_decision("KG-003", AlertStatus.APPROVED, "chi")

    store.carry_exception("KG-001", "KG-002")
    store.carry_exception("KG-001", "KG-003")

    assert [d.status for d in store.list_alerts()] == [
        AlertStatus.EXCEPTION,
        AlertStatus.EXCEPTION,
        AlertStatus.APPROVED,
    ]
    original, copied = store.decisions("KG-001"), store.decisions("KG-002")
    assert [replace(d, alert_id="KG-001") for d in copied] == original
    assert [d.decided_by for d in store.decisions("KG-003")] == ["chi"]


def test_confirming_a_source_needs_a_name() -> None:
    store = Store(":memory:")
    with pytest.raises(StoreError):
        store.set_authority("HB-04", "v3", True, "  ")


def test_rut_xac_nhan_chi_mo_canh_bao_ma_lan_dong_gan_nhat_dua_vao_no(
    handbook: ParsedDoc, alert: Alert
) -> None:
    store = Store(":memory:")
    store.add_document(handbook)
    store.save_alert(alert)
    assert store.resolve_alert(alert, 0, [handbook.version])
    store.save_alert(alert)  # lượt quét sau mở lại
    assert store.resolve_alert(alert, 0)  # lần này không dựa vào xác nhận nào

    store.confirm_reading("HB-04", "v3", False, "HR", "Đọc nhầm")

    assert store.get_alert("KG-001").status is AlertStatus.RESOLVED
