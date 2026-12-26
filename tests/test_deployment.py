"""Chế độ server từ chối cấu hình chưa an toàn, và bản demo không mở được từ máy khác."""

import os
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from knowledgeguard import accounts, deployment
from knowledgeguard.accounts import Accounts
from knowledgeguard.api import create_app
from knowledgeguard.ingest import Role
from knowledgeguard.settings import Settings, SettingsError
from knowledgeguard.store import Store

PASSWORD = "mật khẩu của Lan"
URL = "https://kg.example.vn"
AS_HR = {"X-KG-User": "hr", "X-KG-Role": "hr"}


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in [*os.environ]:
        if name.startswith("KG_") or name.endswith("_API_KEY") or name == "AWS_BEARER_TOKEN_BEDROCK":
            monkeypatch.delenv(name)


@pytest.fixture(scope="module")
def with_accounts(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("server") / "mau.db"
    Store(path).close()
    known = Accounts(path)
    known.add("lan", "Nguyễn Thị Lan", Role.HR, PASSWORD)
    known.add("tu", "Lê Tú", Role.STAFF, PASSWORD)
    known.close()
    return path


@pytest.fixture
def db(tmp_path: Path, with_accounts: Path) -> Path:
    return Path(shutil.copy(with_accounts, tmp_path / "kho.db"))


def server(path: Path, **changes: object) -> Settings:
    return Settings(**{"db": str(path), "auth": "password", "mode": "server", "public_url": URL, **changes})


@pytest.fixture
def client(db: Path) -> Iterator[TestClient]:
    with TestClient(create_app(server(db)), base_url=URL) as client:
        yield client


def log_in(client: TestClient, username: str = "lan", **headers: str):  # noqa: ANN201
    body = {"username": username, "password": PASSWORD}
    return client.post("/api/session", json=body, headers=headers)


def start_api(**env: str) -> subprocess.CompletedProcess[str]:
    """Tạo ứng dụng đúng như uvicorn làm, trong một tiến trình riêng."""
    kept = {k: v for k, v in os.environ.items() if not k.startswith("KG_")}
    source = str(Path(deployment.__file__).parents[1])
    return subprocess.run(
        [sys.executable, "-c", "from knowledgeguard.api import app"],
        env={**kept, "PYTHONPATH": source, "PYTHONUTF8": "1", **env},
        capture_output=True,
        encoding="utf-8",
    )


def test_every_problem_is_listed_at_once(tmp_path: Path) -> None:
    demo = tmp_path / "demo.db"
    store = Store(demo)
    store.reset_demo([])
    store.close()
    env = {"KG_MODE": "server", "KG_TODAY": "2027-01-04", "KG_DB": str(demo), "KG_JUDGE": "llm"}
    allowed = {"KG_OUTBOUND": "on", "KG_OUTBOUND_PROVIDERS": "anthropic"}
    refused = start_api(**env, **allowed, KG_MAX_USD="nhiều", KG_MAX_CALLS="0")
    assert refused.returncode != 0
    message = refused.stderr.split("SettingsError:")[-1]
    assert "Có 7 việc cần sửa" in message
    for name in ("KG_AUTH", "KG_TODAY", "KG_PUBLIC_URL", "KG_DB", "KG_LLM", "KG_MAX_USD", "KG_MAX_CALLS"):
        assert f". {name} " in message, name
    assert "kho demo" in message and "04/01/2027" in message


def test_llm_without_outbound_policy_is_listed_with_the_other_problems() -> None:
    settings, broken = deployment.salvage({"KG_JUDGE": "llm", "KG_MAX_CALLS": "0", "KG_AUTH": "password"})
    assert set(broken) == {"KG_OUTBOUND", "KG_MAX_CALLS"}
    assert settings.judge == "rules" and not settings.outbound.is_on

    allowed = {"KG_JUDGE": "llm", "KG_OUTBOUND": "on", "KG_OUTBOUND_PROVIDERS": "openai"}
    settings, broken = deployment.salvage({**allowed, "KG_MAX_CALLS": "0"})
    assert set(broken) == {"KG_MAX_CALLS"} and settings.judge == "llm"


@pytest.mark.parametrize(
    ("change", "names"),
    [
        ({"auth": "demo"}, {"KG_AUTH"}),
        ({"public_url": ""}, {"KG_PUBLIC_URL"}),
        ({"public_url": "http://kg.example.vn"}, {"KG_PUBLIC_URL"}),
        ({"public_url": "https://kg.example.vn/kho"}, {"KG_PUBLIC_URL"}),
        ({"public_url": "https://kg.example.vn:cổng"}, {"KG_PUBLIC_URL"}),
        ({"public_url": "kg.example.vn"}, {"KG_PUBLIC_URL"}),
        ({"db": "không-có.db"}, {"KG_DB"}),
        ({}, set()),
    ],
)
def test_each_unsafe_setting_is_refused(db: Path, change: dict, names: set[str]) -> None:
    settings = server(db, **change)
    assert set(deployment.problems(settings)) == names
    if names:
        with pytest.raises(SettingsError, match=next(iter(names))):
            create_app(settings)
        assert not Path("không-có.db").exists(), "kiểm tra không được tạo ra kho"


def test_a_store_without_a_usable_hr_account_is_refused(db: Path) -> None:
    with closing(sqlite3.connect(db)) as raw, raw:
        raw.execute("UPDATE accounts SET active = 0 WHERE username = 'lan'")
    with pytest.raises(SettingsError, match="chưa có tài khoản HR"):
        create_app(server(db))
    db.write_bytes(b"khong phai sqlite" * 500)
    with pytest.raises(SettingsError, match="không đọc được kho"):
        create_app(server(db))


@pytest.mark.parametrize("env", [{"KG_MODE": "sever"}, {"KG_MODE": ""}, {"KG_PUBLIC_URL": URL}])
def test_a_half_configured_server_does_not_fall_back_to_local(env: dict[str, str]) -> None:
    with pytest.raises(SettingsError, match="KG_MODE"):
        Settings.from_env(env)


@pytest.mark.parametrize(
    ("url", "origin"),
    [
        ("https://KG.example.vn/", "https://kg.example.vn"),
        ("https://kg.example.vn:443", "https://kg.example.vn"),
        ("https://kg.example.vn:8443", "https://kg.example.vn:8443"),
        ("https://nhân-sự.example.vn", "https://xn--nhn-s-4qa2894c.example.vn"),
        ("https://[::1]:8443", "https://[::1]:8443"),
    ],
)
def test_public_address_is_written_like_the_browser_does(url: str, origin: str) -> None:
    assert deployment.public_origin(url) == origin


def test_server_ignores_forwarded_headers(client: TestClient) -> None:
    plain = TestClient(client.app, base_url="http://127.0.0.1:8000")
    cookie = log_in(plain, **{"X-Forwarded-Proto": "http"}).headers["set-cookie"]
    assert "; secure" in cookie.lower(), "cookie phải có Secure kể cả khi bên gọi khai là http"
    forged = {"X-Forwarded-Host": "gia-mao.example", "Origin": "https://gia-mao.example"}
    assert log_in(client, **forged).status_code == 403
    assert log_in(client, Origin=URL, **{"X-Forwarded-Host": "127.0.0.1:3100"}).status_code == 200
    assert log_in(client, Origin="http://kg.example.vn").status_code == 403


def test_idle_session_expires_and_activity_keeps_it(db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    now = [accounts._now()]
    monkeypatch.setattr(accounts, "_now", lambda: now[0])
    with TestClient(create_app(server(db, session_idle_minutes=30)), base_url=URL) as client:
        log_in(client)
        for _ in range(3):
            now[0] += 25 * 60
            assert client.get("/api/documents").status_code == 200
        now[0] += 31 * 60
        assert client.get("/api/documents").status_code == 401
        log_in(client)
        assert len(client.get("/api/accounts/lan/sessions").json()) == 1, "phiên hết hạn không được tính"


def test_idle_limit_is_on_for_servers_only() -> None:
    assert Settings().idle_seconds is None
    assert Settings.from_env({"KG_SESSION_IDLE_MINUTES": "15"}).idle_seconds == 900
    assert Settings(mode="server").idle_seconds == 3600


def test_hr_sees_and_ends_the_sessions_of_an_account(client: TestClient) -> None:
    log_in(client)
    phone, laptop = (TestClient(client.app, base_url=URL) for _ in range(2))
    for browser in (phone, laptop):
        assert log_in(browser, "tu").status_code == 200
    listed = client.get("/api/accounts/TU/sessions").json()
    assert len(listed) == 2 and set(listed[0]) == {"started_at", "last_seen", "expires_at"}
    assert phone.get("/api/accounts/tu/sessions").status_code == 403
    assert phone.delete("/api/accounts/lan/sessions").status_code == 403
    assert client.delete("/api/accounts/tu/sessions").status_code == 204
    assert [browser.get("/api/session").status_code for browser in (phone, laptop, client)] == [401, 401, 200]
    assert log_in(phone, "tu").status_code == 200, "kết thúc phiên không khóa tài khoản"
    assert client.get("/api/accounts/khong-co/sessions").status_code == 404
    assert client.delete("/api/accounts/khong-co/sessions").status_code == 404


def test_sessions_opened_before_the_upgrade_stay_open(db: Path) -> None:
    with TestClient(create_app(server(db)), base_url=URL) as client:
        token = log_in(client).cookies["kg_session"]
    with closing(sqlite3.connect(db)) as raw, raw:
        raw.execute("ALTER TABLE sessions DROP COLUMN last_seen")
    with TestClient(create_app(server(db)), base_url=URL) as client:
        assert client.get("/api/session", headers={"Cookie": f"kg_session={token}"}).status_code == 200


@pytest.mark.parametrize(
    ("caller", "opened", "status"),
    [
        ("127.0.0.1", "localhost:3100", 200),
        ("127.0.0.1", "127.0.0.1:3100", 200),
        ("::1", "[::1]:3100", 200),
        ("::ffff:127.0.0.1", None, 200),
        ("127.0.0.1", "192.168.1.5:3100", 403),
        ("127.0.0.1", "kg.example.vn", 403),
        ("192.168.1.9", None, 403),
        ("192.168.1.9", "localhost:3100", 403),
    ],
)
def test_demo_answers_only_this_machine(tmp_path: Path, caller: str, opened: str | None, status: int) -> None:
    app = create_app(Settings(db=str(tmp_path / "demo.db")))
    headers = {**AS_HR, **({"X-Forwarded-Host": opened} if opened else {})}
    with TestClient(app, client=(caller, 50000), headers=headers) as client:
        response = client.get("/api/documents")
        assert response.status_code == status
        if status == 403:
            assert response.json()["error"]["code"] == "demo_is_local"
