"""Script bấm đúp để chạy: môi trường của từng chế độ, sao lưu kho và lúc nào cần build lại."""

import importlib.util
import os
import socket
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from knowledgeguard.accounts import Accounts
from knowledgeguard.ingest import Role
from knowledgeguard.settings import Settings

ROOT = Path(__file__).parents[1]
_spec = importlib.util.spec_from_file_location("start", ROOT / "scripts/start.py")
start = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(start)

DOTENV = "OPENAI_API_KEY=sk-test\nKG_LLM=openai\nKG_JUDGE=llm\nKG_AUTH=demo\nKG_TODAY=2027-01-04\n"


@pytest.fixture
def dotenv(tmp_path: Path) -> Path:
    path = tmp_path / ".env"
    path.write_text(DOTENV, encoding="utf-8")
    return path


def test_real_mode_uses_login_a_separate_store_and_the_real_date(dotenv: Path) -> None:
    inherited = {"KG_TODAY": "2020-01-01", "KG_AUTH": "demo", "OPENAI_API_KEY": "sk-máy", "PATH": "x"}
    env = start.app_env("that", inherited, llm=None)
    assert env["KG_AUTH"] == "password" and env["PATH"] == "x"
    assert Path(env["KG_DB"]).name == "kho-that.db" != Path(start.app_env("demo", {}, None)["KG_DB"]).name
    assert "KG_TODAY" not in env
    assert "OPENAI_API_KEY" not in env, "chưa đồng ý dùng LLM thì API không được có khóa"


def test_llm_settings_never_bring_the_demo_date_or_login_mode(dotenv: Path) -> None:
    env = start.app_env("that", {}, llm=dotenv)
    assert (env["OPENAI_API_KEY"], env["KG_JUDGE"]) == ("sk-test", "llm")
    assert env["KG_AUTH"] == "password" and "KG_TODAY" not in env


TRACING = "LANGFUSE_PUBLIC_KEY=pk-lf-a\nLANGFUSE_SECRET_KEY=sk-lf-b\nLANGFUSE_BASE_URL=http://noi-bo\n"


def test_tracing_keys_reach_the_api_only_when_turned_on(dotenv: Path) -> None:
    inherited = {"LANGFUSE_SECRET_KEY": "sk-lf-dự-án-khác", "PATH": "x"}
    for switch in ("", "KG_LANGFUSE=\n", "KG_LANGFUSE=off\n"):
        dotenv.write_text(DOTENV + TRACING + switch, encoding="utf-8")
        assert start.tracing_file(dotenv) is None
    assert start.tracing_file(dotenv.with_name("không-có")) is None
    env = start.app_env("demo", inherited, None, None)
    assert not [name for name in env if "LANGFUSE" in name], "khóa có sẵn trên máy có thể thuộc dự án khác"

    dotenv.write_text(DOTENV + TRACING + "KG_LANGFUSE=on\n", encoding="utf-8")
    env = start.app_env("demo", inherited, None, start.tracing_file(dotenv))
    assert (env["KG_LANGFUSE"], env["LANGFUSE_SECRET_KEY"]) == ("on", "sk-lf-b")
    assert (env["LANGFUSE_PUBLIC_KEY"], env["LANGFUSE_BASE_URL"]) == ("pk-lf-a", "http://noi-bo")
    assert "OPENAI_API_KEY" not in env and env["KG_JUDGE"] == "rules", (
        "bật trace không phải là đồng ý dùng LLM"
    )


def test_web_never_receives_any_key(dotenv: Path) -> None:
    dotenv.write_text(DOTENV + TRACING + "KG_LANGFUSE=on\n", encoding="utf-8")
    env = start.web_env(start.app_env("that", {"PATH": "x"}, dotenv, dotenv), 8123)
    assert (env["PATH"], env["KG_API_URL"]) == ("x", "http://127.0.0.1:8123")
    assert not {"sk-test", "sk-lf-b", "pk-lf-a"} & set(env.values())


def test_outbound_is_on_only_after_the_user_agrees(dotenv: Path) -> None:
    dotenv.write_text(DOTENV + "KG_OUTBOUND=on\n", encoding="utf-8")
    refused = start.app_env("that", {"KG_OUTBOUND": "on", "KG_OUTBOUND_PROVIDERS": "openai"}, llm=None)
    assert refused["KG_OUTBOUND"] == "off" and "KG_OUTBOUND_PROVIDERS" not in refused

    agreed = start.app_env("that", {}, llm=dotenv)
    assert (agreed["KG_OUTBOUND"], agreed["KG_OUTBOUND_PROVIDERS"]) == ("on", "openai")
    assert Settings.from_env(agreed).judge == "llm"


def test_demo_mode_uses_the_demo_date() -> None:
    env = start.app_env("demo", {}, None)
    assert (env["KG_AUTH"], env["KG_TODAY"], env["KG_JUDGE"]) == ("demo", "2027-01-04", "rules")


def test_llm_is_offered_only_when_a_key_is_filled_in(dotenv: Path) -> None:
    assert start.has_llm_key(dotenv)
    dotenv.write_text("OPENAI_API_KEY=\nKG_LLM=openai\n", encoding="utf-8")
    assert not start.has_llm_key(dotenv)
    assert not start.has_llm_key(dotenv.with_name("không-có"))


def test_first_account_is_needed_until_someone_can_log_in(tmp_path: Path) -> None:
    db = tmp_path / "kho.db"
    assert start.needs_first_account(db)
    accounts = Accounts(db)
    assert start.needs_first_account(db)
    accounts.add("lan", "Lan", Role.HR, "trời xanh mây trắng")
    accounts.close()
    assert not start.needs_first_account(db)


def test_backup_is_a_readable_copy_and_keeps_only_the_newest(tmp_path: Path) -> None:
    db, folder = tmp_path / "kho-that.db", tmp_path / "sao-luu"
    assert start.back_up(db, folder, "20270104-080000") is None
    writer = sqlite3.connect(db)
    writer.execute("PRAGMA journal_mode=WAL")
    writer.execute("CREATE TABLE t (x)")
    writer.execute("INSERT INTO t VALUES (7)")
    writer.commit()  # dữ liệu còn nằm trong file -wal, chép file thường sẽ mất
    folder.mkdir()
    (folder / "ghi-chu.txt").write_text("của người dùng", encoding="utf-8")
    yesterday = start.back_up(db, folder, "20270103-170000", keep=3)
    copies = [start.back_up(db, folder, f"20270104-0800{n:02}", keep=3) for n in range(5)]
    writer.close()
    assert sorted(folder.glob("*.db")) == [yesterday, *copies[2:]], "giữ thêm bản cuối của mỗi ngày"
    assert sqlite3.connect(copies[-1]).execute("SELECT x FROM t").fetchall() == [(7,)]
    assert (folder / "ghi-chu.txt").exists()


def test_damaged_store_is_reported_and_leaves_no_empty_backup(tmp_path: Path) -> None:
    db = tmp_path / "kho-that.db"
    db.write_bytes(b"khong phai sqlite" * 500)
    with pytest.raises(start.StartError, match="sao-luu"):
        start.back_up(db, tmp_path / "sao-luu", "20270104-080000")
    assert list((tmp_path / "sao-luu").iterdir()) == []


def test_company_proxy_does_not_hide_the_local_server(monkeypatch: pytest.MonkeyPatch) -> None:
    class Health(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args: object) -> None: ...

    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setattr(start, "READY_SECONDS", 3)
    with HTTPServer(("127.0.0.1", 0), Health) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        start._wait_until_ready(f"http://127.0.0.1:{server.server_port}/", {})
        server.shutdown()


def test_web_is_rebuilt_only_after_its_source_changes(tmp_path: Path) -> None:
    page, stamp = tmp_path / "app/page.tsx", tmp_path / ".next/BUILD_ID"
    for path in (page, stamp):
        path.parent.mkdir()
    page.write_text("x", encoding="utf-8")
    assert start.needs_build(tmp_path)
    stamp.write_text("1", encoding="utf-8")
    os.utime(page, (1000, 1000))
    assert not start.needs_build(tmp_path)
    os.utime(stamp, (500, 500))
    assert start.needs_build(tmp_path)


def test_busy_port_is_noticed() -> None:
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        assert not start.is_free(port)
    assert start.is_free(port)


def test_watched_folder_is_only_passed_on_with_login() -> None:
    base = {"KG_SOURCE_DIR": "D:/tai-lieu", "KG_SOURCE_AUTOSCAN": "on"}
    assert start.app_env("that", base, llm=None)["KG_SOURCE_DIR"] == "D:/tai-lieu"
    assert not {"KG_SOURCE_DIR", "KG_SOURCE_AUTOSCAN"} & start.app_env("demo", base, llm=None).keys()
