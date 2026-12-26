"""Sao lưu, khôi phục, đối chiếu hai kho và dọn dữ liệu quá hạn."""

import json
import shutil
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from knowledgeguard import maintenance
from knowledgeguard.api import create_app
from knowledgeguard.settings import Settings
from knowledgeguard.store import Store

ROOT = Path(__file__).parents[1]
AS_HR = {"X-KG-User": "hr", "X-KG-Role": "hr"}
NOW = datetime(2027, 3, 1, 9, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def filled(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Kho dựng qua API: tài liệu, bản hạn chế, file Word gốc, quyết định, chatbot và một phiên đăng nhập."""
    path = tmp_path_factory.mktemp("maintenance") / "kho.db"
    with TestClient(create_app(Settings(db=str(path))), headers=AS_HR) as client:

        def upload(file: Path, **data: str) -> None:
            response = client.post(
                "/api/documents", files={"file": (file.name, file.read_bytes())}, data=data
            )
            assert response.status_code == 200, response.text

        for file in sorted((ROOT / "data/docs/dev").glob("*.md")):
            upload(file)
        meta = {"doc_id": "QC-LH", "version": "v1", "title": "Quy chế", "owner": "Hành chính Hà Nội"}
        meta |= {"effective_from": "2026-01-01", "visible_to": ["hr"]}
        upload(ROOT / "tests/fixtures/quy-che-word.docx", meta=json.dumps(meta))
        upload(ROOT / "data/updates/dev/HR-02.md", authoritative="true")
        alerts = client.post("/api/scans", json={"doc_id": "HR-02", "as_of": "2027-01-04"}).json()["alerts"]
        for alert, decision in zip(alerts, ("exception", "verify"), strict=False):
            decided = client.post(f"/api/alerts/{alert['alert_id']}/decisions", json={"decision": decision})
            assert decided.status_code == 200, decided.text
        client.post("/api/chat/runs", json={"as_of": "2027-01-04", "stage": "before"}).raise_for_status()
    with closing(sqlite3.connect(path)) as db, db:
        # Ở đây không ai đăng nhập, nên giá trị băm là giả.
        people = [("lan", "Lan", "hr", "mật-khẩu-đã-băm"), ("tu", "Tú", "staff", "mật-khẩu-đã-băm")]
        db.executemany(
            "INSERT INTO accounts (username, display_name, role, password_hash) VALUES (?, ?, ?, ?)", people
        )
        db.execute("INSERT INTO sessions VALUES ('mã-phiên', 'tu', 9999999999, 9999999999)")
        replies = [("cũ", "x", "2027-01-01T00:00:00+00:00"), ("mới", "x", "2027-02-28T00:00:00+00:00")]
        db.executemany("INSERT INTO llm_replies (key, reply, saved_at) VALUES (?, ?, ?)", replies)
        created = "json_set(payload, '$.created_at', '2027-01-01T00:00:00+00:00')"
        db.execute(f"UPDATE chat_runs SET payload = {created}")
    return path


@pytest.fixture
def db(tmp_path: Path, filled: Path) -> Path:
    return Path(shutil.copy(filled, tmp_path / "kho.db"))


def change(path: Path, *statements: str) -> None:
    with closing(sqlite3.connect(path)) as raw, raw:
        for statement in statements:
            raw.execute(statement)


def rows(path: Path, table: str) -> list[tuple]:
    with closing(sqlite3.connect(path)) as raw:
        return raw.execute(f"SELECT * FROM {table}").fetchall()


def test_restored_copy_matches_the_backup_and_opens_no_old_session(db: Path, tmp_path: Path) -> None:
    copy = maintenance.backup(db, tmp_path / "sao-luu", NOW)
    target = tmp_path / "moi.db"
    assert maintenance.main(["restore", str(copy), str(target)]) == 0
    tables = ("documents", "originals", "decisions", "authorities", "accounts", "chat_runs")
    for table in tables:
        assert rows(target, table) == rows(db, table) != []
    assert rows(db, "sessions") and not rows(target, "sessions")
    assert [path.name for path in tmp_path.glob("*dang-chep*")] == []


def test_restore_drops_sessions_kept_by_an_older_backup(db: Path, tmp_path: Path) -> None:
    target = tmp_path / "moi.db"  # bản do KnowledgeGuard.cmd sao lưu là bản chép nguyên, còn cả phiên
    assert maintenance.main(["restore", str(db), str(target)]) == 0
    assert not rows(target, "sessions")


@pytest.mark.parametrize("existing", ["moi.db", "moi.db-wal", "moi.db-journal"])
def test_restore_never_writes_over_a_file(
    db: Path, tmp_path: Path, existing: str, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / existing).write_bytes(b"cua nguoi dung")
    assert maintenance.main(["restore", str(db), str(tmp_path / "moi.db")]) == 1
    assert "không ghi đè" in capsys.readouterr().err
    assert (tmp_path / existing).read_bytes() == b"cua nguoi dung"


def test_damaged_backup_is_refused_and_leaves_nothing(
    db: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    content = bytearray(db.read_bytes())
    content[: len(content) // 2] = b"x" * (len(content) // 2)
    db.write_bytes(content)
    assert maintenance.main(["restore", str(db), str(tmp_path / "moi.db")]) == 1
    assert "đã hỏng" in capsys.readouterr().err
    assert sorted(path.name for path in tmp_path.iterdir()) == ["kho.db"]


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        (
            "UPDATE documents SET visible_to = '[]' WHERE doc_id = 'QC-LH'",
            'QC-LH v1: visible_to ["hr"] khác []',
        ),
        ("UPDATE documents SET raw_text = raw_text || 'x' WHERE doc_id = 'HB-04'", "HB-04 v3: khác raw_text"),
        ("UPDATE accounts SET active = 0 WHERE username = 'tu'", "tu: active 1 khác 0"),
        ("UPDATE accounts SET role = 'hr' WHERE username = 'tu'", "tu: role staff khác hr"),
        ("UPDATE accounts SET password_hash = 'bí-mật' WHERE username = 'tu'", "tu: khác password_hash"),
        ("DELETE FROM decisions WHERE id = 1", "1: chỉ có ở kho A"),
        ("DELETE FROM authorities", "HR-02 v2: chỉ có ở kho A"),
        ("UPDATE originals SET content = x'00'", "QC-LH v1: khác content"),
        ("DROP TABLE chat_runs", "chỉ kho A có bảng này"),
    ],
)
def test_compare_names_what_differs(
    db: Path, filled: Path, statement: str, expected: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert maintenance.main(["compare", str(filled), str(db)]) == 0
    assert "Hai kho cùng nội dung." in capsys.readouterr().out
    change(db, statement)
    assert maintenance.main(["compare", str(filled), str(db)]) == 1
    shown = capsys.readouterr().out
    assert expected in shown and "KHÁC NHAU" in shown
    assert "bí-mật" not in shown and "mật-khẩu-đã-băm" not in shown


def test_compare_reports_a_broken_reference_even_when_both_stores_match(
    db: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    change(db, "DELETE FROM alerts")  # quyết định còn lại trỏ tới cảnh báo không có thật
    same = shutil.copy(db, tmp_path / "ban-sao.db")
    assert maintenance.main(["compare", str(db), str(same)]) == 1
    assert "không còn tồn tại" in capsys.readouterr().out


def settings(db: Path, **days: float) -> Settings:
    return Settings(db=str(db), **days)


def old_backups(folder: Path) -> list[str]:
    folder.mkdir()
    names = ["kho-20261001-080000.db", "kho-20261002-080000.db", "khac-20200101-080000.db", "ghi-chu.txt"]
    for name in names:
        (folder / name).write_text("x", encoding="utf-8")
    return sorted(names)


def test_clean_keeps_everything_until_a_limit_is_set(db: Path, tmp_path: Path) -> None:
    folder, before = tmp_path / "sao-luu", db.read_bytes()
    names = old_backups(folder)
    maintenance.clean(settings(db), folder, NOW, delete=True)
    assert sorted(path.name for path in folder.iterdir()) == names
    assert db.read_bytes() == before


def test_clean_deletes_only_expired_data(db: Path, tmp_path: Path) -> None:
    folder, before = tmp_path / "sao-luu", maintenance.snapshot(db)
    names = old_backups(folder)
    limits = settings(db, keep_llm_replies_days=30, keep_chat_days=30, keep_backup_days=30)

    seen = maintenance.clean(limits, folder, NOW, delete=False)
    assert (seen.replies, len(seen.chats), [path.name for path in seen.backups]) == (["cũ"], 1, names[2:3])
    assert maintenance.snapshot(db) == before and len(list(folder.iterdir())) == len(names)

    maintenance.clean(limits, folder, NOW, delete=True)
    after = maintenance.snapshot(db)
    assert list(after.tables["llm_replies"]) == [("mới",)] and after.tables["chat_runs"] == {}
    for table in before.tables.keys() - {"llm_replies", "chat_runs"}:
        assert after.tables[table] == before.tables[table], table
    left = sorted(path.name for path in folder.iterdir())
    assert left == [*names[:2], *names[3:]], "giữ bản mới nhất và mọi file không phải bản sao của kho này"


def test_deleted_replies_cannot_be_read_from_the_file(db: Path, tmp_path: Path) -> None:
    secret = "Nội dung chỉ dành cho HR"
    change(db, f"UPDATE llm_replies SET reply = '{secret}' WHERE key = 'cũ'")
    assert secret.encode() in db.read_bytes()
    maintenance.clean(settings(db, keep_llm_replies_days=30), tmp_path, NOW, delete=True)
    assert secret.encode() not in db.read_bytes()


def test_command_line_only_deletes_when_told(
    db: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "sao-luu"
    names = old_backups(folder)
    change(db, "UPDATE llm_replies SET saved_at = '2020-01-01T00:00:00+00:00' WHERE key = 'cũ'")
    monkeypatch.setenv("KG_DB", str(db))
    monkeypatch.setenv("KG_KEEP_LLM_REPLIES_DAYS", "30")
    for arguments in (["clean"], ["clean", "--dry-run"]):
        assert maintenance.main(arguments) == 0
        assert "chưa xóa gì" in capsys.readouterr().out
        assert len(rows(db, "llm_replies")) == 2
    assert maintenance.main(["clean", "--delete"]) == 0
    assert len(rows(db, "llm_replies")) == 1
    assert sorted(path.name for path in folder.iterdir()) == names, "chưa đặt hạn thì giữ bản sao lưu"


def test_replies_saved_before_the_upgrade_count_from_the_upgrade(db: Path, tmp_path: Path) -> None:
    change(db, "ALTER TABLE llm_replies DROP COLUMN saved_at")
    limits = settings(db, keep_llm_replies_days=30)
    assert maintenance.clean(limits, tmp_path, datetime.now(UTC), delete=True).replies == []
    later = datetime.now(UTC) + timedelta(days=31)
    assert len(maintenance.clean(limits, tmp_path, later, delete=True).replies) == 2


def test_new_replies_record_when_they_were_saved(tmp_path: Path) -> None:
    store = Store(tmp_path / "kho.db")
    store.save_llm_reply("k", "trả lời")
    store.close()
    ((_, _, saved_at),) = rows(tmp_path / "kho.db", "llm_replies")
    assert abs(datetime.now(UTC) - datetime.fromisoformat(saved_at)) < timedelta(minutes=1)
