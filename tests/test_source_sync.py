"""Bộ đọc thư mục: mỗi thay đổi có đúng một kết quả, và nội dung bị thu hồi biến mất ở lần tìm kế tiếp.

Thời gian do test điều khiển qua `Site.clock`. Không test nào mở luồng nền hay phải chờ.
"""

import json
import os
import shutil
import subprocess
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_access import PEOPLE, WORD, WORD_META, markdown
from test_outbound import ON, Recorder

from knowledgeguard.accounts import Accounts
from knowledgeguard.api import create_app
from knowledgeguard.settings import Settings, SettingsError
from knowledgeguard.source_sync import MAX_READS, SourceSync
from knowledgeguard.sources import FolderSource, SourceRefused

PASSWORD = "mật khẩu để thử 2027"
AS_OF = "2027-01-04"
EVERYONE = ["hr", "doc_owner", "ai_team", "staff"]


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2027, 1, 5, 5, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


class Site:
    """Máy chủ có đăng nhập và một thư mục nguồn."""

    def __init__(self, tmp_path: Path, **settings: object) -> None:
        self.folder = tmp_path / "nguon"
        self.folder.mkdir(exist_ok=True)
        self.clock = Clock()
        self.recorder = Recorder()
        questions = tmp_path / "cau-hoi.jsonl"
        row = {"id": "Q", "question": "Được làm việc từ xa mấy ngày?", "expected": "2", "citation": None}
        questions.write_text(json.dumps(row), encoding="utf-8")
        self.settings = Settings(
            db=str(tmp_path / "x.db"),
            auth="password",
            today=date(2027, 1, 5),
            outbound=ON,
            questions=questions,
            source_dir=self.folder,
            **settings,
        )
        accounts = Accounts(self.settings.db)
        for name, (role, unit) in PEOPLE.items():
            accounts.add(name, name.upper(), role, PASSWORD, unit=unit)
        accounts.close()
        self.open()

    def open(self) -> None:
        self.app = create_app(self.settings, self.recorder, self.clock)
        self.people = {}
        for name in PEOPLE:
            self.people[name] = TestClient(self.app)
            login = {"username": name, "password": PASSWORD}
            assert self.people[name].post("/api/session", json=login).status_code == 200

    def __getitem__(self, name: str) -> TestClient:
        return self.people[name]

    def write(self, name: str, content: str | bytes) -> Path:
        path = self.folder / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
        return path

    def sync(self, **kwargs: bool) -> bool:
        sync = self.app.state.folder.sync
        found = sync.poll(**kwargs)
        sync.handle()
        return found

    def file(self, path: str) -> dict:
        return next(file for file in self["hr"].get("/api/source").json()["files"] if file["path"] == path)

    def documents(self) -> dict[str, dict]:
        return {doc["doc_id"]: doc for doc in self["hr"].get("/api/documents").json()}

    def classify(self, doc_id: str, version: str = "v1", roles: list[str] = EVERYONE) -> None:
        url = f"/api/documents/{doc_id}/versions/{version}/access"
        assert self["hr"].put(url, json={"visible_to": roles, "local_only": False}).status_code == 200

    def rows(self, sql: str) -> list[tuple]:
        return [tuple(row) for row in self.app.state.service.store.rows(sql)]

    def found_by_chat(self) -> set[str]:
        """Mã tài liệu mà chatbot tìm thấy cho câu hỏi về làm việc từ xa."""
        body = {"as_of": AS_OF, "stage": "before"}
        answer = self["hr"].post("/api/chat/runs", json=body).json()["answers"][0]
        return {passage["doc_id"] for passage in answer["retrieved"]}


@pytest.fixture
def site(tmp_path: Path) -> Site:
    return Site(tmp_path)


@pytest.fixture
def make(tmp_path: Path) -> Iterator[Callable[..., Site]]:
    yield lambda **settings: Site(tmp_path, **settings)


# Tạo và sửa


def test_new_file_waits_for_classification_whatever_it_says(site: Site) -> None:
    site.write("chinh-sach.md", markdown("P-01"))
    site.sync()
    doc = site.documents()["P-01"]
    assert (doc["awaiting_classification"], doc["visible_to"], doc["confirmed"]) == (True, [], False)
    assert site["staff"].get("/api/documents/P-01/versions/v1").status_code == 403
    assert site.found_by_chat() == set()
    assert site.recorder.requests == []


def test_edited_file_becomes_one_new_version(site: Site) -> None:
    path = site.write("a.md", markdown("P-01"))
    site.sync()
    site.classify("P-01")
    path.write_text(markdown("P-01", 3, version="v2", effective_from="2026-06-01"), encoding="utf-8")
    site.sync()
    site.sync()
    doc = site.documents()["P-01"]
    assert (doc["version"], doc["versions"], sorted(doc["visible_to"])) == (
        "v2",
        ["v1", "v2"],
        sorted(EVERYONE),
    )
    outcomes = site.rows("SELECT kind, outcome FROM source_events ORDER BY seq")
    assert outcomes == [("content", "new"), ("content", "new_version")]


def test_file_gives_itself_no_rights(site: Site) -> None:
    """Bản mới ghi người phụ trách khác và mở rộng người xem. Kho giữ người phụ trách và quyền đang lưu."""
    path = site.write("a.md", markdown("P-01"))
    site.sync()
    site.classify("P-01", roles=["hr", "doc_owner"])
    path.write_text(markdown("P-01", 3, version="v2", owner="Đơn vị B"), encoding="utf-8")
    site.sync()
    doc = site.documents()["P-01"]
    assert (doc["version"], doc["owner"], doc["visible_to"]) == ("v2", "Đơn vị A", ["doc_owner", "hr"])
    path.write_text(markdown("P-01", 4, version="v3", visible_to="hr"), encoding="utf-8")
    site.sync()
    assert site.documents()["P-01"]["visible_to"] == ["hr"]


def test_newer_file_time_does_not_change_the_effective_date_or_the_source(site: Site) -> None:
    site.write("a.md", markdown("P-01", version="v2", effective_from="2026-06-01"))
    site.sync()
    site.classify("P-01", "v2")
    url = "/api/documents/P-01/versions/v2/authority"
    assert site["hr"].put(url, json={"confirmed": True}).status_code == 200
    late = site.write("ban-cu.md", markdown("P-01", 5, version="v1", effective_from="2026-01-01"))
    os.utime(late, (1_800_000_000, 1_800_000_000))
    site.sync()
    doc = site.documents()["P-01"]
    assert (doc["version"], doc["effective_from"], doc["confirmed"]) == ("v2", "2026-06-01", True)


def test_changed_text_with_the_same_version_number_is_reported(site: Site) -> None:
    path = site.write("a.md", markdown("P-01"))
    site.sync()
    path.write_text(markdown("P-01", 9), encoding="utf-8")
    site.sync()
    file = site.file("a.md")
    assert file["state"] == "needs_fix" and "Tăng số phiên bản" in file["problem"]
    assert site.documents()["P-01"]["versions"] == ["v1"]
    path.write_text(markdown("P-01", 9, version="v2"), encoding="utf-8")
    site.sync()
    assert (site.file("a.md")["state"], site.documents()["P-01"]["version"]) == ("imported", "v2")


def test_replacing_another_document_needs_a_person(site: Site) -> None:
    site.write("a.md", markdown("P-01"))
    site.sync()
    site.write("b.md", markdown("P-02", 1, supersedes="P-01", effective_from="2026-06-01"))
    site.sync()
    file = site.file("b.md")
    assert file["state"] == "needs_approval" and "P-01" in file["problem"]
    assert "P-02" not in site.documents()
    url = f"/api/source/files/{file['file_key']}/import"
    body = {"checksum": file["checksum"]}
    assert site["chu-b"].post(url, json=body).status_code == 403
    assert site["hr"].post(url, json=body).status_code == 200
    doc = site.documents()["P-02"]
    assert (doc["supersedes"], doc["awaiting_classification"]) == ("P-01", True)
    site.sync()
    assert site.file("b.md")["state"] == "imported"


# Word và PDF


def import_word(site: Site, person: str = "hr", **fields: object):  # noqa: ANN201
    file = site.file("quy-che.docx")
    body = {"checksum": file["checksum"], "meta": {**WORD_META, **fields}}
    return site[person].post(f"/api/source/files/{file['file_key']}/import", json=body)


def test_word_file_waits_for_its_details(site: Site) -> None:
    path = site.write("quy-che.docx", WORD)
    os.utime(path, (1_790_000_000, 1_790_000_000))
    site.sync()
    file = site.file("quy-che.docx")
    assert (file["state"], file["needs_meta"], file["can_import"]) == ("needs_info", True, True)
    assert site.documents() == {}
    assert site["chu-a"].get("/api/source").json()["files"] == []  # chưa rõ của ai thì chỉ HR thấy

    response = import_word(site)
    assert response.status_code == 200, response.text
    doc = site.documents()["W-01"]
    assert (doc["effective_from"], doc["owner"]) == ("2026-01-01", "Đơn vị A")
    os.utime(path, (1_790_000_100, 1_790_000_100))  # chỉ đổi giờ sửa
    site.sync()
    assert site.file("quy-che.docx")["state"] == "imported"
    assert [file["path"] for file in site["chu-a"].get("/api/source").json()["files"]] == ["quy-che.docx"]


def test_details_are_refused_when_the_file_changed_meanwhile(site: Site) -> None:
    path = site.write("quy-che.docx", WORD)
    site.sync()
    path.write_bytes(WORD + b"\0")
    response = import_word(site)
    assert (response.status_code, response.json()["error"]["code"]) == (409, "version_conflict")
    assert site.documents() == {}


def test_word_file_with_a_details_file_is_imported(site: Site) -> None:
    site.write("quy-che.docx", WORD)
    header = markdown("W-01").split("---\n")[1]
    site.write("quy-che.meta", header)
    site.sync()
    assert site.documents()["W-01"]["awaiting_classification"] is True


# Đổi tên


def test_renamed_file_stays_the_same_document(site: Site) -> None:
    path = site.write("a.md", markdown("P-01"))
    site.sync()
    key = site.file("a.md")["file_key"]
    (site.folder / "luu").mkdir()
    path.rename(site.folder / "luu" / "ten-moi.md")
    site.sync()
    moved = site.file("luu/ten-moi.md")
    assert (moved["file_key"], moved["state"]) == (key, "imported")
    assert len(site["hr"].get("/api/source").json()["files"]) == 1
    doc = site.documents()["P-01"]
    assert (doc["versions"], doc["withdrawn"]) == (["v1"], False)
    assert site.rows("SELECT kind FROM source_events ORDER BY seq") == [("content",), ("renamed",)]


@pytest.mark.skipif(not hasattr(os.stat_result, "st_birthtime_ns"), reason="ổ đĩa có thể cấp lại mã tệp cũ")
def test_file_renamed_and_edited_at_once_is_still_the_same_file(site: Site) -> None:
    path = site.write("quy-che.docx", WORD)
    site.sync()
    assert import_word(site).status_code == 200
    key = site.file("quy-che.docx")["file_key"]
    path.write_bytes(WORD + b"\0")
    path.rename(site.folder / "quy-che-moi.docx")
    site.sync()
    file = site.file("quy-che-moi.docx")
    assert (file["file_key"], file["doc_id"], file["state"]) == (key, "W-01", "needs_info")
    assert site.documents()["W-01"]["withdrawn"] is False


def test_word_file_replaced_or_moved_by_a_sync_program_is_recognised(site: Site) -> None:
    """Word lưu bằng cách thay tệp mới cùng tên. Chương trình đồng bộ chuyển tệp bằng cách chép rồi xóa."""
    path = site.write("quy-che.docx", WORD)
    site.sync()
    assert import_word(site).status_code == 200
    key = site.file("quy-che.docx")["file_key"]
    copy = site.write("moi.tmp", WORD)
    os.replace(copy, path)
    site.sync()
    assert (site.file("quy-che.docx")["file_key"], site.file("quy-che.docx")["state"]) == (key, "imported")
    site.write("thu-muc/quy-che.docx", WORD)
    path.unlink()
    site.sync()
    assert site.file("thu-muc/quy-che.docx")["file_key"] == key
    assert list(site.documents()) == ["W-01"]
    assert site.documents()["W-01"]["withdrawn"] is False


# Nhận lại sự kiện, tắt máy giữa chừng


def test_event_received_twice_has_one_result(make: Callable[..., Site]) -> None:
    site = make(source_autoscan=True)
    site.write("a.md", markdown("P-01"))
    site.sync()
    before = site.rows("SELECT * FROM documents")
    store = site.app.state.service.store
    with store.transaction() as db:
        db.execute("UPDATE source_events SET status = 'pending'")
        db.execute(
            "INSERT OR IGNORE INTO source_events (event_key, file_key, kind, revision, status, seen_at)"
            " SELECT event_key, file_key, kind, revision, 'pending', seen_at FROM source_events"
        )
    site.sync()
    assert site.rows("SELECT * FROM documents") == before
    assert site.rows("SELECT COUNT(*) FROM source_events") == [(1,)]
    assert site.rows("SELECT COUNT(*) FROM jobs") == [(1,)]


def test_crash_between_seeing_and_reading_loses_nothing(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    for number in range(3):
        site.write(f"{number}.md", markdown(f"P-{number}"))
    sync = site.app.state.folder.sync
    link, seen = sync.link, []

    def fail_once(*args: object) -> None:
        link(*args)
        seen.append(args)
        if len(seen) == 2:
            raise SystemExit("mất điện")

    monkeypatch.setattr(sync, "link", fail_once)
    sync.poll()
    with pytest.raises(SystemExit):
        sync.handle()
    assert list(site.documents()) == ["P-0"]
    site.open()
    site.sync()
    assert list(site.documents()) == ["P-0", "P-1", "P-2"]
    assert site.rows("SELECT COUNT(*), COUNT(DISTINCT file_key) FROM source_events") == [(3, 3)]


# Mất kết nối, xóa, thu hồi, nối lại


def test_lost_folder_withdraws_nothing_and_catches_up_later(site: Site) -> None:
    site.write("a.md", markdown("P-01"))
    site.write("b.md", markdown("P-02"))
    site.sync()
    away = site.folder.rename(site.folder.with_name("mat-ket-noi"))
    lost_at = site.clock.now
    assert site.sync() is False
    site.clock.now += timedelta(hours=2)
    assert site.sync() is False
    status = site["hr"].get("/api/source").json()["status"]
    assert datetime.fromisoformat(status["lost_since"]) == lost_at
    assert "Không đọc được thư mục" in status["problem"]
    assert not any(doc["withdrawn"] for doc in site.documents().values())

    (away / "a.md").write_text(markdown("P-01", 3, version="v2"), encoding="utf-8")
    (away / "b.md").unlink()
    away.rename(site.folder)
    assert site.sync() is True
    status = site["hr"].get("/api/source").json()["status"]
    assert (status["lost_since"], status["problem"]) == (None, None)
    docs = site.documents()
    assert (docs["P-01"]["version"], docs["P-02"]["withdrawn"]) == ("v2", True)


def test_removed_file_disappears_from_search_chat_alerts_and_drafts(site: Site) -> None:
    site.write("chuan.md", markdown("P-01", 1, title="Chính sách làm việc từ xa"))
    faq = site.write("faq.md", markdown("FAQ", 3))
    site.sync()
    for doc_id in ("P-01", "FAQ"):
        site.classify(doc_id)
    url = "/api/documents/P-01/versions/v1/authority"
    site["hr"].put(url, json={"confirmed": True})
    found = site["hr"].post("/api/audits", json={"as_of": AS_OF}).json()["alerts"]
    assert len(found) == 1
    alert_url = f"/api/alerts/{found[0]['alert_id']}"
    assert site["hr"].get(f"{alert_url}/fix").status_code == 200
    assert site["staff"].get(alert_url).json()["hidden"] is False
    assert "FAQ" in site.found_by_chat()

    site.recorder.requests.clear()
    kept = faq.read_bytes()
    faq.unlink()
    site.sync()
    assert site.found_by_chat() == {"P-01"}
    assert site.recorder.sent() == {"P-01"}
    assert site["hr"].get(f"{alert_url}/fix").status_code == 409
    seen = site["staff"].get(alert_url).json()
    assert (seen["hidden"], seen["target"]["quote"], seen["reason"]) == (True, None, None)
    assert site["staff"].get("/api/documents/FAQ/versions/v1").status_code == 403
    audit = site["hr"].post("/api/audits", json={"as_of": AS_OF}).json()
    assert (audit["documents"], [item["document"]["doc_id"] for item in audit["skipped"]]) == (1, ["FAQ"])
    assert "thu hồi" in audit["skipped"][0]["reason"]
    # Lịch sử còn nguyên với HR.
    assert site["hr"].get(alert_url).json()["target"]["quote"]
    assert site.documents()["FAQ"]["withdrawn"] is True

    site.write("faq.md", kept)
    site.sync()
    assert site.found_by_chat() == {"P-01", "FAQ"}
    assert site["staff"].get(alert_url).json()["hidden"] is False
    changes = site.rows("SELECT withdrawn FROM withdrawal_changes ORDER BY id")
    assert changes == [(1,), (0,)]


def test_file_removed_twice_is_blocked_twice(site: Site) -> None:
    path = site.write("a.md", markdown("P-01"))
    info = path.stat()
    away = site.folder.with_name("cat-tam.md")
    site.sync()
    for _ in range(2):
        path.rename(away)
        site.sync()
        assert site.documents()["P-01"]["withdrawn"] is True
        away.rename(path)
        os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
        site.sync()
        assert site.documents()["P-01"]["withdrawn"] is False
        assert site.file("a.md")["state"] == "imported"
    kinds = [kind for (kind,) in site.rows("SELECT kind FROM source_events")]
    assert (kinds.count("removed"), kinds.count("restored")) == (2, 2)


def test_older_version_does_not_come_back_by_itself(site: Site) -> None:
    """Xóa tệp của bản mới không làm bản cũ thành quy định đang áp dụng."""
    site.write("v1.md", markdown("P-01", 2))
    new = site.write("v2.md", markdown("P-01", 1, version="v2", effective_from="2026-06-01"))
    site.sync()
    site.classify("P-01", "v1")
    site.classify("P-01", "v2")
    assert site.found_by_chat() == {"P-01"}
    new.unlink()
    site.sync()
    assert site.found_by_chat() == set()


@pytest.mark.parametrize("is_seen_deleted", [True, False])
def test_putting_an_older_version_back_does_not_reopen_the_newer_one(
    site: Site, is_seen_deleted: bool
) -> None:
    """Kết quả như nhau dù lần xem thư mục có kịp thấy tệp bị xóa hay không."""
    path = site.write("a.md", markdown("P-01", 2))
    site.sync()
    site.classify("P-01")
    newer = markdown("P-01", 1, version="v2", effective_from="2026-06-01")
    path.write_text(newer, encoding="utf-8")
    site.sync()
    path.unlink()
    if is_seen_deleted:
        site.sync()
    site.write("a.md", markdown("P-01", 2))
    site.sync()

    assert site.file("a.md")["version"] == "v1"
    assert site.rows("SELECT * FROM withdrawals") == [("P-01", "v2")]
    opened = [site["staff"].get(f"/api/documents/P-01/versions/{v}").status_code for v in ("v1", "v2")]
    assert opened == [200, 403]
    assert site.found_by_chat() == set()  # bản cũ hơn không tự áp dụng trở lại

    path.write_text(newer, encoding="utf-8")
    site.sync()
    assert site.rows("SELECT * FROM withdrawals") == []
    assert site.found_by_chat() == {"P-01"}


def test_file_that_returns_reopens_the_history_it_carried(site: Site) -> None:
    """Bản mới có thể chưa tới ngày hiệu lực, nên bản đang áp dụng phải trở lại cùng nó."""
    path = site.write("a.md", markdown("P-01", 2))
    site.sync()
    site.classify("P-01")
    coming = markdown("P-01", 1, version="v2", effective_from="2027-06-01")
    path.write_text(coming, encoding="utf-8")
    site.sync()
    path.unlink()
    site.sync()
    assert site.found_by_chat() == set()
    site.write("a.md", coming)
    site.sync()
    assert site.rows("SELECT * FROM withdrawals") == []
    assert site.found_by_chat() == {"P-01"}


def test_returned_file_stays_blocked_until_it_is_read(site: Site) -> None:
    path = site.write("a.md", markdown("P-01"))
    site.sync()
    site.classify("P-01")
    path.unlink()
    site.sync()
    site.write("a.md", markdown("P-01", 9))  # nội dung khác nhưng vẫn ghi v1
    site.sync()
    assert site.file("a.md")["state"] == "needs_fix"
    assert site.documents()["P-01"]["withdrawn"] is True


def test_document_kept_in_another_file_is_not_withdrawn(site: Site) -> None:
    first = site.write("a.md", markdown("P-01"))
    site.write("ban-sao.md", markdown("P-01"))
    site.sync()
    first.unlink()
    site.sync()
    assert site.documents()["P-01"]["withdrawn"] is False


def test_file_that_becomes_another_document_withdraws_the_first(site: Site) -> None:
    path = site.write("a.md", markdown("P-01"))
    site.sync()
    path.write_text(markdown("P-09"), encoding="utf-8")
    site.sync()
    docs = site.documents()
    assert (docs["P-01"]["withdrawn"], docs["P-09"]["withdrawn"]) == (True, False)


# Tệp ghi dở, hỏng, bị giữ và ra ngoài thư mục


def test_file_being_written_is_left_alone_until_it_settles(site: Site) -> None:
    path = site.write("a.md", markdown("P-01"))
    just_now = site.clock.now.timestamp() - 1
    os.utime(path, (just_now, just_now))
    site.sync()
    assert site["hr"].get("/api/source").json()["files"] == []
    site.clock.now += timedelta(seconds=10)
    site.sync()
    assert list(site.documents()) == ["P-01"]


def test_broken_file_is_read_again_then_reported(site: Site) -> None:
    text = markdown("P-01")
    path = site.write("a.md", text[: len(text) // 3])
    site.sync()
    file = site.file("a.md")
    assert file["state"] == "waiting" and "đọc lại" in file["problem"]
    for _ in range(MAX_READS):
        site.clock.now += timedelta(minutes=10)
        site.sync()
    assert site.file("a.md")["state"] == "needs_fix"
    path.write_text(text, encoding="utf-8")
    site.sync()
    assert (site.file("a.md")["state"], list(site.documents())) == ("imported", ["P-01"])


def test_strange_failure_of_one_file_does_not_block_the_next(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    site.write("a.md", markdown("P-01"))
    site.write("b.md", markdown("P-02"))
    parse = SourceSync.parse

    def odd(self: SourceSync, file, content, meta):  # noqa: ANN001, ANN202
        if file.path == "a.md":
            raise TypeError("thư viện đọc hỏng")
        return parse(self, file, content, meta)

    monkeypatch.setattr(SourceSync, "parse", odd)
    site.sync()
    assert list(site.documents()) == ["P-02"]
    for _ in range(MAX_READS):
        site.clock.now += timedelta(minutes=10)
        site.sync()
    broken = site.file("a.md")
    assert broken["state"] == "needs_fix" and "TypeError" in broken["problem"]


def test_locked_file_is_read_when_it_is_released(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    site.write("a.md", markdown("P-01"))
    read, held = Path.read_bytes, [True]

    def read_bytes(path: Path) -> bytes:
        if held[0] and path.name == "a.md":
            raise PermissionError("tệp đang bị giữ")
        return read(path)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    site.sync()
    assert site.documents() == {}
    held[0] = False
    site.clock.now += timedelta(minutes=1)
    site.sync()
    assert list(site.documents()) == ["P-01"]


def test_large_file_is_refused_without_reading(make: Callable[..., Site]) -> None:
    site = make(max_upload_bytes=100)
    site.write("a.md", markdown("P-01"))
    site.sync()
    assert site.file("a.md")["state"] == "needs_fix" and "MB" in site.file("a.md")["problem"]


def link(target: Path, place: Path, is_folder: bool) -> None:
    if os.name == "nt" and is_folder:  # junction không cần quyền quản trị
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(place), str(target)], check=True, capture_output=True
        )
        return
    try:
        place.symlink_to(target, target_is_directory=is_folder)
    except OSError:
        pytest.skip("máy này không cho tạo liên kết tượng trưng")


@pytest.mark.parametrize("is_folder", [True, False], ids=["thư mục", "tệp"])
def test_links_leading_out_of_the_folder_are_refused(site: Site, tmp_path: Path, is_folder: bool) -> None:
    outside = tmp_path / "ngoai"
    outside.mkdir()
    (outside / "mat.md").write_text(markdown("MAT-01"), encoding="utf-8")
    name = "loi" if is_folder else "loi.md"
    link(outside if is_folder else outside / "mat.md", site.folder / name, is_folder)
    site.write("a.md", markdown("P-01"))
    site.sync()
    assert list(site.documents()) == ["P-01"]
    assert [item["path"] for item in site["hr"].get("/api/source").json()["status"]["rejected"]] == [name]


@pytest.mark.parametrize("way", ["../ngoai.md", "a/../../ngoai.md", "đường dẫn đầy đủ"])
def test_paths_leading_out_of_the_folder_are_never_read(site: Site, tmp_path: Path, way: str) -> None:
    outside = tmp_path / "ngoai.md"
    outside.write_text(markdown("MAT-01"), encoding="utf-8")
    source = FolderSource(site.folder, 10_000)
    path = way if ".." in way else str(outside)
    with pytest.raises(SourceRefused):
        source.read(path, source._revision(outside))


def test_the_folder_is_only_read(site: Site) -> None:
    site.write("a.md", markdown("P-01"))
    site.write("quy-che.docx", WORD)
    site.write("hong.md", "không có thông tin đầu trang")

    def picture() -> list[tuple]:
        return [
            (path.relative_to(site.folder), path.stat().st_mtime_ns, path.is_file() and path.read_bytes())
            for path in sorted(site.folder.rglob("*"))
        ]

    before = picture()
    site.sync()
    import_word(site)
    site.sync(check_content=True)
    assert picture() == before


# Đối soát


def test_reconciling_finds_an_edit_that_kept_time_and_size(site: Site) -> None:
    path = site.write("a.md", markdown("P-01", version="v1"))
    info = path.stat()
    site.sync()
    path.write_text(markdown("P-01", 3, version="v2"), encoding="utf-8", newline="\n")
    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
    site.sync()
    assert site.documents()["P-01"]["version"] == "v1"
    site.clock.now += timedelta(hours=7)
    site.sync()
    assert site.documents()["P-01"]["version"] == "v2"


# Quyền, cấu hình và lượt quét tự động


def test_who_may_see_and_sync_the_folder(site: Site) -> None:
    site.write("a.md", markdown("P-01"))
    site.sync()
    for name, status in (("hr", 200), ("chu-a", 200), ("chu-b", 200), ("ai", 403), ("staff", 403)):
        assert site[name].get("/api/source").status_code == status
    assert len(site["chu-a"].get("/api/source").json()["files"]) == 1
    assert site["chu-b"].get("/api/source").json()["files"] == []
    assert site["chu-a"].post("/api/source/sync").status_code == 403
    assert site["hr"].post("/api/source/sync").status_code == 202


def test_new_version_queues_a_scan_only_when_asked(make: Callable[..., Site]) -> None:
    site = make()
    path = site.write("a.md", markdown("P-01"))
    site.sync()
    assert site["hr"].get("/api/jobs").json() == []
    site.settings = replace(site.settings, source_autoscan=True)
    site.open()
    path.write_text(markdown("P-01", 3, version="v2"), encoding="utf-8")
    site.sync()
    site.sync(check_content=True)
    jobs = site["hr"].get("/api/jobs").json()
    assert [(job["kind"], job["doc_id"], job["requested_by"]) for job in jobs] == [
        ("scan", "P-01", "Đồng bộ thư mục")
    ]
    site.app.state.background.runner.run_next()
    assert site["hr"].get("/api/jobs").json()[0]["status"] == "done"


def test_withdrawal_during_a_job_starts_a_new_run(site: Site) -> None:
    path = site.write("a.md", markdown("P-01"))
    site.write("b.md", markdown("P-02", 3))
    site.sync()
    background = site.app.state.background
    site["hr"].post("/api/jobs", json={"kind": "audit", "as_of": AS_OF})
    save = background.runner._save

    def remove_then_save(*args: object) -> bool:
        path.unlink(missing_ok=True)
        site.app.state.folder.sync.poll()
        return save(*args)

    background.runner._save = remove_then_save
    background.runner.run_next()
    background.runner.run_next()
    new, old = site["hr"].get("/api/jobs").json()
    assert (old["status"], new["status"]) == ("outdated", "done")
    assert site["hr"].get("/api/alerts").json() == []


def test_folder_is_off_by_default_and_needs_sign_in(tmp_path: Path) -> None:
    from test_api import HR

    client = TestClient(create_app(Settings(db=str(tmp_path / "a.db"))), headers=HR)
    assert client.get("/api/source").json()["enabled"] is False
    assert client.post("/api/source/sync").status_code == 404
    with pytest.raises(SettingsError, match="KG_AUTH=password"):
        create_app(Settings(db=str(tmp_path / "a.db"), source_dir=tmp_path))
    with pytest.raises(SettingsError, match="KG_DB"):
        create_app(Settings(db=str(tmp_path / "a.db"), source_dir=tmp_path, auth="password"))


def test_settings_of_the_folder() -> None:
    folder = str(Path.cwd())
    chosen = Settings.from_env({"KG_SOURCE_DIR": folder, "KG_SOURCE_AUTOSCAN": "on"})
    assert (chosen.source_dir, chosen.source_autoscan) == (Path(folder), True)
    assert Settings.from_env({}).source_dir is None
    with pytest.raises(SettingsError, match="KG_SOURCE_DIR"):
        Settings.from_env({"KG_SOURCE_DIR": "tai-lieu"})


def test_background_thread_follows_the_folder(site: Site) -> None:
    """Luồng nền thật, chỉ chờ tới khi thấy kết quả."""
    import time

    site.write("a.md", markdown("P-01"))
    folder = site.app.state.folder
    folder.start()
    try:
        deadline = time.monotonic() + 20
        while "P-01" not in site.documents():
            assert time.monotonic() < deadline
            time.sleep(0.02)
        shutil.copy(site.folder / "a.md", site.folder / "a2.md")
        site["hr"].post("/api/source/sync")
        while len(site["hr"].get("/api/source").json()["files"]) < 2:
            assert time.monotonic() < deadline
            time.sleep(0.02)
    finally:
        folder.stop()
