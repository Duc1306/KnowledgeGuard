"""Đưa bản nháp đã duyệt ra một thư mục: xem trước, xác nhận, hoàn tác, và những gì không được phép xảy ra."""

import ast
import os
import re
import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from io import BytesIO
from pathlib import Path

import docx
import pytest
from fastapi.testclient import TestClient
from test_access import (
    AS_OF,
    PEOPLE,
    Site,
    markdown,
    on_alert,
    prepared,  # noqa: F401  pytest tìm fixture theo tên
    upload,
    upload_word,
)

from knowledgeguard import drafts as drafts_module
from knowledgeguard.api import create_app
from knowledgeguard.drafts import DraftError, FileState, FolderChannel, NameTaken, digest, safe_stem
from knowledgeguard.settings import Settings, SettingsError

SRC = Path(drafts_module.__file__).parent


class DraftSite(Site):
    """Như `Site`, có thêm thư mục nhận bản nháp."""

    def __init__(self, db: Path, cookies: dict[str, dict[str, str]], folder: Path | None) -> None:
        self.db, self.folder = db, folder
        self.app = create_app(Settings(db=str(db), auth="password", draft_dir=folder))
        self.server = TestClient(self.app)
        self.people = {name: TestClient(self.app, cookies=jar) for name, jar in cookies.items()}

    def files(self) -> dict[str, bytes]:
        return {path.name: path.read_bytes() for path in self.folder.iterdir()}

    def preview(self, who: str):  # noqa: ANN201
        return self[who].get(f"{on_alert(self[who])}/draft-preview")

    def publish(self, who: str, fingerprint: str, **more: bool):  # noqa: ANN201
        body = {"fingerprint": fingerprint, **more}
        return self[who].post(f"{on_alert(self[who])}/drafts", json=body)

    def publish_now(self, who: str) -> dict:
        response = self.publish(who, self.preview(who).json()["fingerprint"])
        assert response.status_code == 200, response.text
        return response.json()

    def undo(self, who: str, draft_id: int):  # noqa: ANN201
        return self[who].post(f"{on_alert(self[who])}/drafts/{draft_id}/undo")

    def drafts(self, who: str) -> list[dict]:
        return self[who].get(f"{on_alert(self[who])}/drafts").json()


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "Bản nháp"
    path.mkdir()
    (path / "cua-nguoi-khac.txt").write_text("không được đụng vào", encoding="utf-8")
    return path


Prepared = tuple[Path, dict[str, dict[str, str]]]


@pytest.fixture
def site(prepared: Prepared, tmp_path: Path, folder: Path) -> Iterator[DraftSite]:  # noqa: F811
    """Cảnh báo về A-FAQ đã được đồng ý sửa."""
    db, cookies = prepared
    shutil.copy(db, tmp_path / "kho.db")
    site = DraftSite(tmp_path / "kho.db", cookies, folder)
    with site.server:
        approve(site)
        yield site


def approve(site: DraftSite) -> None:
    url = f"{on_alert(site['hr'])}/decisions"
    assert site["hr"].post(url, json={"decision": "approve"}).status_code == 200


def error(response) -> tuple[int, str]:  # noqa: ANN001
    return response.status_code, response.json()["error"]["code"]


# Luồng chính


def test_preview_shows_the_change_and_the_place_without_writing(site: DraftSite) -> None:
    before = site.files()

    shown = site.preview("chu-a").json()

    assert (shown["doc_id"], shown["base_version"], shown["locator"]) == ("A-FAQ", "v1", "Mục 1")
    assert "2 ngày/tuần" in shown["before"] and "1 ngày/tuần" in shown["after"]
    changed = {item["field"]: (item["before"], item["after"]) for item in shown["meta_changes"]}
    assert changed["version"] == ("v1", "v2")
    assert Path(shown["destination"]).parent == site.folder.resolve()
    assert shown["restricted"] == []
    assert site.files() == before


def test_confirming_writes_exactly_the_previewed_draft(site: DraftSite) -> None:
    before, kept = site.files(), site.stored()
    shown = site.preview("chu-a").json()

    written = site.publish("chu-a", shown["fingerprint"]).json()

    [name] = site.files().keys() - before.keys()
    assert name == shown["file_name"] == written["file_name"]
    content = site.files()[name]
    assert content.decode() == site["chu-a"].get(f"{on_alert(site['chu-a'])}/fix").text
    assert (written["published_by"], written["sha256"]) == ("CHU-A (chu-a)", digest(content))
    assert site.stored() == kept, "đưa bản nháp ra không đổi tài liệu, quyết định hay trạng thái cảnh báo"
    assert site["hr"].get(on_alert(site["hr"])).json()["status"] == "approved"


def test_clicking_twice_leaves_one_file(site: DraftSite) -> None:
    fingerprint = site.preview("hr").json()["fingerprint"]
    first, second = site.publish("hr", fingerprint), site.publish("hr", fingerprint)

    assert first.json() == second.json()
    assert len(site.files()) == 2

    again = site.publish("hr", site.preview("hr").json()["fingerprint"])
    assert error(again) == (409, "draft_exists")
    assert len(site.files()) == 2


def test_undo_removes_only_the_file_that_was_written(site: DraftSite) -> None:
    before = site.files()
    draft = site.publish_now("chu-a")

    undone = site.undo("hr", draft["id"]).json()

    assert site.files() == before
    assert (undone["undone_by"], undone["file"], undone["can_undo"]) == ("HR (hr)", None, False)
    assert site.undo("hr", draft["id"]).json() == undone, "bấm hoàn tác hai lần vẫn yên"
    [listed] = site.drafts("hr")
    assert (listed["published_by"], listed["undone_by"]) == ("CHU-A (chu-a)", "HR (hr)")

    assert error(site.publish("hr", draft["sha256"])) == (409, "preview_outdated")
    site.publish_now("hr")
    assert len(site.files()) == 2, "hoàn tác xong thì đưa ra lại được"


def test_undo_keeps_a_file_someone_else_edited(site: DraftSite) -> None:
    draft = site.publish_now("hr")
    path = site.folder / draft["file_name"]
    path.write_text("bản nháp đã được người khác sửa tiếp", encoding="utf-8")
    before = site.files()

    refused = site.undo("hr", draft["id"])

    assert error(refused) == (409, "draft_not_removed")
    assert "đã bị sửa" in refused.json()["error"]["message"]
    assert site.files() == before
    [listed] = site.drafts("hr")
    assert (listed["file"], listed["undone_by"]) == ("changed", None)


def test_file_that_is_gone_is_reported_not_marked_as_undone(site: DraftSite) -> None:
    draft = site.publish_now("hr")
    (site.folder / draft["file_name"]).unlink()

    refused = site.undo("hr", draft["id"])
    assert error(refused) == (409, "draft_not_removed")
    assert "Không còn" in refused.json()["error"]["message"]
    assert site.drafts("hr")[0]["file"] == "missing"
    site.publish_now("hr")


# Từ chối khi có gì đó đã đổi


def edit_faq(site: DraftSite) -> None:
    text = markdown("A-FAQ", version="v2", effective_from="2026-06-01") + "\n## Mục 2. Khác\n\nThêm.\n"
    assert upload(site["hr"], text).status_code == 200


def change_decision(site: DraftSite) -> None:
    url = f"{on_alert(site['hr'])}/decisions"
    for body in ({"decision": "verify"}, {"decision": "approve", "note": "đổi ý"}):
        assert site["hr"].post(url, json=body).status_code == 200


def narrow_readers(site: DraftSite) -> None:
    body = {"visible_to": ["hr", "doc_owner"]}
    assert site["hr"].put("/api/documents/A-02/versions/v1/access", json=body).status_code == 200


def add_newer_policy(site: DraftSite) -> None:
    text = markdown("A-02", 1, version="v2", effective_from="2027-02-01", title="Tên mới")
    assert upload(site["hr"], text).status_code == 200


def take_the_name(site: DraftSite) -> None:
    (site.folder / site.preview("hr").json()["file_name"]).write_text("của người khác", encoding="utf-8")


@pytest.mark.parametrize(
    "change", [edit_faq, change_decision, narrow_readers, add_newer_policy, take_the_name]
)
def test_anything_changed_after_the_preview_needs_a_new_preview(site: DraftSite, change) -> None:  # noqa: ANN001
    fingerprint = site.preview("hr").json()["fingerprint"]
    change(site)
    before = site.files()

    refused = site.publish("hr", fingerprint, acknowledge_restricted=True)

    assert refused.status_code == 409
    assert refused.json()["error"]["code"] in {"preview_outdated", "evidence_changed"}
    assert site.files() == before
    assert site.drafts("hr") == []


def test_nothing_leaves_before_someone_agrees(site: DraftSite) -> None:
    fingerprint = site.preview("hr").json()["fingerprint"]
    url = f"{on_alert(site['hr'])}/decisions"
    site["hr"].post(url, json={"decision": "exception"})

    assert error(site.preview("hr")) == (409, "blocked")
    assert error(site.publish("hr", fingerprint)) == (409, "blocked")
    assert len(site.files()) == 1


def test_file_of_someone_else_with_the_same_name_is_left_alone(site: DraftSite) -> None:
    take_the_name(site)
    before = site.files()

    draft = site.publish_now("hr")

    assert draft["file_name"].endswith(" (2).md")
    assert {name: site.files()[name] for name in before} == before


# Quyền


@pytest.mark.parametrize("who", PEOPLE)
def test_only_people_who_may_decide_can_send_or_undo(site: DraftSite, who: str) -> None:
    fingerprint, draft = site.preview("hr").json()["fingerprint"], None
    may = who in {"hr", "chu-a"}
    before = site.files()

    assert site.preview(who).status_code == (200 if may else 403)
    response = site.publish(who, fingerprint)
    if may:
        draft = response.json()
        assert site.undo(who, draft["id"]).status_code == 200
        return
    assert error(response) == (403, "forbidden")
    assert (site.files(), site.drafts("hr")) == (before, [])
    draft = site.publish("hr", fingerprint).json()
    assert error(site.undo(who, draft["id"])) == (403, "forbidden")
    assert len(site.files()) == 2
    [seen] = site.drafts(who)
    assert (seen["destination"], seen["can_undo"]) == (None, False), "người chỉ xem không cần biết đường dẫn"


def test_restricted_document_is_refused_until_acknowledged(site: DraftSite) -> None:
    body = {"visible_to": ["hr", "doc_owner"]}
    site["hr"].put("/api/documents/A-FAQ/versions/v1/access", json=body)
    shown = site.preview("chu-a").json()
    assert shown["restricted"] == [{"doc_id": "A-FAQ", "owner": "Đơn vị A"}]
    assert shown["can_acknowledge"] is True

    assert error(site.publish("chu-a", shown["fingerprint"])) == (409, "acknowledgement_required")
    assert len(site.files()) == 1
    accepted = site.publish("chu-a", shown["fingerprint"], acknowledge_restricted=True)
    assert accepted.status_code == 200
    with closing(sqlite3.connect(site.db)) as db:
        assert db.execute("SELECT acknowledged FROM drafts").fetchall() == [(1,)]


def test_acknowledging_needs_charge_of_every_restricted_source(site: DraftSite) -> None:
    """Nội dung đề xuất lấy từ chính sách, nên chủ của FAQ không tự mở được chính sách của đơn vị khác."""
    text = markdown("A-02", 1, version="v2", owner="Đơn vị B", supersedes="A-01", effective_from="2027-02-01")
    assert upload(site["hr"], text, authoritative="true").status_code == 200
    body = {"visible_to": ["hr", "doc_owner"]}
    site["hr"].put("/api/documents/A-02/versions/v2/access", json=body)
    shown = site.preview("chu-a").json()

    assert shown["can_acknowledge"] is False
    refused = site.publish("chu-a", shown["fingerprint"], acknowledge_restricted=True)
    assert error(refused) == (403, "forbidden")
    assert len(site.files()) == 1


def test_document_kept_on_this_machine_counts_as_restricted(site: DraftSite) -> None:
    everyone = {"visible_to": ["hr", "doc_owner", "ai_team", "staff"], "local_only": True}
    site["hr"].put("/api/documents/A-FAQ/versions/v1/access", json=everyone)

    assert [item["doc_id"] for item in site.preview("hr").json()["restricted"]] == ["A-FAQ"]


# File Word


def test_word_document_gets_its_own_file_back_with_tracked_changes(site: DraftSite) -> None:
    word = docx.Document()
    word.add_heading("Mục 1. Hạn mức", 2)
    word.add_paragraph("Nhân viên chính thức khối văn phòng Hà Nội được làm việc từ xa tối đa 2 ngày/tuần.")
    buffer = BytesIO()
    word.save(buffer)
    meta = {"doc_id": "W-FAQ", "title": "Sổ tay"}
    assert upload_word(site["hr"], buffer.getvalue(), **meta).status_code == 200
    scanned = site["hr"].post("/api/scans", json={"doc_id": "A-02", "as_of": AS_OF}).json()
    [url] = [f"/api/alerts/{a['alert_id']}" for a in scanned["alerts"] if a["target"]["doc_id"] == "W-FAQ"]
    site["hr"].post(f"{url}/decisions", json={"decision": "approve"})

    shown = site["hr"].get(f"{url}/draft-preview").json()
    assert (shown["is_word"], shown["meta_changes"]) == (True, [])
    draft = site["hr"].post(f"{url}/drafts", json={"fingerprint": shown["fingerprint"]}).json()

    content = (site.folder / draft["file_name"]).read_bytes()
    assert draft["file_name"].endswith(".docx") and digest(content) == draft["sha256"]
    xml = docx.Document(BytesIO(content)).element.xml
    assert "w:ins " in xml and "w:del " in xml
    assert site["hr"].post(f"{url}/drafts/{draft['id']}/undo").status_code == 200


# Sự cố giữa chừng


class Crash(Exception):
    """Máy dừng đúng chỗ này. Không phải lỗi mà code biết cách xử lý."""


def test_crash_after_writing_is_recognised_on_the_next_try(
    site: DraftSite, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = site.app.state.service.store
    fingerprint = site.preview("hr").json()["fingerprint"]

    def stop(*_: object, **__: object) -> None:
        raise Crash

    with monkeypatch.context() as patch:
        patch.setattr(store, "finish_draft", stop)
        with pytest.raises(Crash):
            site.publish("hr", fingerprint)
    assert len(site.files()) == 2, "file đã ghi trước khi máy dừng"

    draft = site.publish("hr", fingerprint).json()

    assert len(site.files()) == 2
    assert site.undo("hr", draft["id"]).status_code == 200
    assert len(site.files()) == 1
    assert [item["undone_by"] for item in site.drafts("hr")] == ["HR (hr)"], "lịch sử vẫn đủ"


def test_crash_before_writing_leaves_no_trace(site: DraftSite, monkeypatch: pytest.MonkeyPatch) -> None:
    fingerprint = site.preview("hr").json()["fingerprint"]

    def stop(*_: object) -> None:
        raise Crash

    with monkeypatch.context() as patch:
        patch.setattr(drafts_module, "_move", stop)
        with pytest.raises(Crash):
            site.publish("hr", fingerprint)

    assert (len(site.files()), site.drafts("hr")) == (1, []), "không có file dở"
    assert site.publish("hr", fingerprint).status_code == 200


def test_disk_failure_is_reported_and_leaves_no_trace(
    site: DraftSite, monkeypatch: pytest.MonkeyPatch
) -> None:
    fingerprint = site.preview("hr").json()["fingerprint"]

    def fail(*_: object) -> None:
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(os, "fsync", fail)
        assert error(site.publish("hr", fingerprint)) == (503, "draft_folder_unavailable")
    assert (len(site.files()), site.drafts("hr")) == (1, [])


def test_folder_that_disappeared_is_not_created_again(site: DraftSite, tmp_path: Path) -> None:
    draft = site.publish_now("hr")
    site.folder.rename(tmp_path / "ổ đĩa bị ngắt")

    assert error(site.preview("hr")) == (503, "draft_folder_unavailable")
    assert error(site.undo("hr", draft["id"])) == (409, "draft_not_removed")
    assert site.drafts("hr")[0]["file"] == "unavailable"
    assert not site.folder.exists()


def test_changing_the_configured_folder_never_touches_old_drafts(site: DraftSite, tmp_path: Path) -> None:
    draft = site.publish_now("hr")
    other = tmp_path / "Thư mục mới"
    other.mkdir()
    shutil.copy(site.folder / draft["file_name"], other)
    cookies = {name: dict(browser.cookies) for name, browser in site.people.items()}
    moved = DraftSite(site.db, cookies, other)
    with moved.server:
        assert error(moved.undo("hr", draft["id"])) == (409, "draft_not_removed")
        assert str(site.folder.resolve()) in moved.drafts("hr")[0]["destination"]
    assert len(site.files()) == 2 and len(moved.files()) == 1


# Kênh thư mục và tên file


@pytest.mark.parametrize(
    "text",
    [
        *("../../x", "..\\..\\x", "C:\\Windows\\x", "/etc/passwd", "a/b", "HR:02", "ẩn\u202exslx"),
        *("CON", "nul.txt", "com1", "LPT¹.a", "...", "", " .x. ", "a\x00b", "dòng\nmới", "ế" * 200),
        *("a" * 300, "~$HR-02", "HR-02."),
    ],
)
def test_any_document_code_becomes_a_safe_file_name(tmp_path: Path, text: str) -> None:
    channel = FolderChannel(tmp_path)

    name = channel.free_name(text, ".md")
    channel.write(name, b"x")

    [written] = tmp_path.iterdir()
    assert written.name == name and written.read_bytes() == b"x"
    assert not re.search(r'[<>:"/\\|?*\x00-\x1f\u202e]', name)
    assert not re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt.)", name.split(".")[0])
    assert len(name.encode()) < 255
    assert safe_stem(safe_stem(text)) == safe_stem(text)


@pytest.mark.parametrize("name", ["../x.md", "a/b.md", "x", ".md", "CON.md", "x.md ", "a:b.md"])
def test_channel_refuses_unsafe_names_from_the_store(tmp_path: Path, name: str) -> None:
    channel = FolderChannel(tmp_path)
    for act in (
        lambda: channel.write(name, b"x"),
        lambda: channel.remove(name, digest(b"x")),
        lambda: channel.state(name, digest(b"x")),
    ):
        with pytest.raises(ValueError, match="không an toàn"):
            act()
    assert list(tmp_path.iterdir()) == []


def test_channel_never_overwrites(tmp_path: Path) -> None:
    (tmp_path / "x.md").write_bytes(b"cu")
    with pytest.raises(NameTaken):
        FolderChannel(tmp_path).write("x.md", b"moi")
    assert [path.read_bytes() for path in tmp_path.iterdir()] == [b"cu"]


def test_edit_that_lands_while_undoing_is_kept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Người khác lưu đè đúng lúc giữa lần kiểm tra và lần xóa."""
    channel, path = FolderChannel(tmp_path), tmp_path / "x.md"
    channel.write("x.md", b"nhap")
    move = drafts_module._move

    def edit_then_move(source: Path, target: Path) -> None:
        if source == path:
            path.write_bytes(b"nguoi khac sua")
        move(source, target)

    monkeypatch.setattr(drafts_module, "_move", edit_then_move)
    with pytest.raises(DraftError, match="đã bị sửa"):
        channel.remove("x.md", digest(b"nhap"))
    assert [(file.name, file.read_bytes()) for file in tmp_path.iterdir()] == [("x.md", b"nguoi khac sua")]
    assert channel.state("x.md", digest(b"nhap")) is FileState.CHANGED


# Cấu hình


def test_off_by_default(prepared: Prepared, tmp_path: Path) -> None:  # noqa: F811
    db, cookies = prepared
    shutil.copy(db, tmp_path / "kho.db")
    site = DraftSite(tmp_path / "kho.db", cookies, None)
    with site.server:
        approve(site)
        assert site.server.get("/api/health").json()["draft_folder"] is False
        assert error(site.preview("hr")) == (404, "not_found")
        assert error(site.publish("hr", "x")) == (404, "not_found")
        assert site.drafts("hr") == []


def test_bad_folder_stops_the_server(tmp_path: Path) -> None:
    source = tmp_path / "nguon"
    (source / "con").mkdir(parents=True)
    base = Settings(db=str(tmp_path / "x.db"), auth="password", demo_dir=source, draft_dir=tmp_path / "nhap")
    with pytest.raises(SettingsError, match="KG_DRAFT_DIR"):
        create_app(base)
    for folder in (source, source / "con", tmp_path):
        with pytest.raises(SettingsError, match="thư mục nguồn"):
            create_app(replace(base, draft_dir=folder))
    (tmp_path / "nhap").mkdir()
    with pytest.raises(SettingsError, match="KG_AUTH=password"):
        create_app(replace(base, auth="demo"))
    create_app(base)
    assert Settings.from_env({"KG_DRAFT_DIR": str(source)}).draft_dir == source


def test_no_automatic_code_reaches_the_channel() -> None:
    """Chỉ đường HTTP do người bấm mới ghi được. Bộ đối chiếu, LLM và chatbot không được nạp module này."""
    users = set()
    for path in SRC.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = (
                [alias.name for alias in node.names] if isinstance(node, ast.Import | ast.ImportFrom) else []
            )
            module = getattr(node, "module", "") or ""
            if any(name.rpartition(".")[2] in ("drafts", "drafts_api") for name in (*names, module)):
                users.add(path.name)
    assert users == {"api.py", "deployment.py", "drafts_api.py"}
    calls = re.findall(r"channel\.(?:write|remove)\(", (SRC / "drafts_api.py").read_text(encoding="utf-8"))
    others = [path.name for path in SRC.glob("*.py") if "draft_channel." in path.read_text(encoding="utf-8")]
    assert (len(calls), others) == (2, [])
