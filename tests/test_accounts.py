import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from itertools import islice
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from knowledgeguard import accounts
from knowledgeguard.accounts import Accounts
from knowledgeguard.api import create_app
from knowledgeguard.ingest import Role
from knowledgeguard.settings import Settings, SettingsError
from knowledgeguard.store import Store

DATA = Path(__file__).parents[1] / "data"
PASSWORD = "mật khẩu của Lan"
OTHER = "một mật khẩu khác"
AS_HR = {"X-KG-User": "gia-mao", "X-KG-Role": "hr"}


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    keys = ("ANTHROPIC_API_KEY", "AWS_BEARER_TOKEN_BEDROCK", "OPENAI_API_KEY")
    for name in (*keys, "KG_LLM", "KG_LLM_MODEL", "KG_JUDGE", "KG_AUTH"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return tmp_path / "kho.db"


@pytest.fixture(scope="module")
def three_accounts(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Tạo một lần rồi chép cho từng test, vì băm mật khẩu cố ý chậm."""
    path = tmp_path_factory.mktemp("accounts") / "mau.db"
    known = Accounts(path)
    known.add("lan", "Nguyễn Thị Lan", Role.HR, PASSWORD)
    known.add("minh", "Trần Minh", Role.HR, PASSWORD)
    known.add("tu", "Lê Tú", Role.STAFF, PASSWORD)
    known.close()
    return path


@pytest.fixture
def client(db: Path, three_accounts: Path) -> Iterator[TestClient]:
    """Chế độ đăng nhập, đã có lan (HR), minh (HR) và tu (chỉ xem). Chưa ai đăng nhập."""
    shutil.copy(three_accounts, db)
    with TestClient(create_app(Settings(db=str(db), auth="password"))) as client:
        yield client


def log_in(client: TestClient, username: str = "lan", password: str = PASSWORD, **kwargs: object):  # noqa: ANN201
    body = {"username": username, "password": password}
    return client.post("/api/session", json=body, **kwargs)


def signed_in(client: TestClient, username: str, password: str = PASSWORD) -> TestClient:
    """Một trình duyệt khác, cùng nói chuyện với máy chủ của `client`."""
    browser = TestClient(client.app)
    assert log_in(browser, username, password).status_code == 200
    return browser


def error(response) -> tuple[int, str]:  # noqa: ANN001
    body = response.json()
    assert set(body) == {"error"} and body["error"]["message"]
    return response.status_code, body["error"]["code"]


UNAUTHENTICATED = (401, "unauthenticated")


def test_health_tells_the_login_screen_what_to_show(db: Path) -> None:
    with TestClient(create_app(Settings(db=str(db)))) as demo:
        health = demo.get("/api/health").json()
        assert (health["auth"], health["needs_first_account"]) == ("demo", False)
        assert demo.post("/api/session", json={"username": "a", "password": "b"}).status_code == 404
    with TestClient(create_app(Settings(db=str(db), auth="password"))) as client:
        health = client.get("/api/health").json()
        assert (health["auth"], health["needs_first_account"]) == ("password", True)
        assert error(log_in(client)) == UNAUTHENTICATED


@pytest.mark.parametrize("value", ["passwrod", "Password", "off", ""])
def test_unknown_auth_mode_stops_startup(value: str) -> None:
    with pytest.raises(SettingsError, match="KG_AUTH"):
        Settings.from_env({"KG_AUTH": value})
    with pytest.raises(SettingsError, match="KG_AUTH"):
        Settings(auth=value)


def test_auth_mode_comes_from_the_environment() -> None:
    assert Settings.from_env({}).auth == "demo"
    assert Settings.from_env({"KG_AUTH": "password"}).auth == "password"


def test_every_route_needs_a_session(client: TestClient) -> None:
    @client.app.get("/api/them-sau")
    def added_later() -> str:
        return "lộ"

    open_routes = {("get", "/api/health"), ("post", "/api/session")}
    routes = {(method, path) for path, methods in client.app.openapi()["paths"].items() for method in methods}
    assert {("post", "/api/scans"), ("get", "/api/accounts"), ("get", "/api/them-sau")} <= routes
    for method, path in sorted(routes - open_routes):
        url = re.sub(r"\{\w+\}", "x", path)
        response = client.request(method, url, headers=AS_HR)
        assert error(response) == UNAUTHENTICATED, (method, path)
    assert client.get("/api/health").status_code == 200


def test_identity_comes_only_from_the_session(client: TestClient) -> None:
    log_in(client, "tu")
    who = client.get("/api/session", headers=AS_HR).json()
    expected = {"username": "tu", "display_name": "Lê Tú", "role": "staff", "active": True, "unit": ""}
    assert who == {
        **expected,
        "must_change_password": False,
        "department": "",
        "is_admin": False,
        "email": "",
    }
    scan = client.post("/api/scans", json={"doc_id": "HR-02", "as_of": "2027-01-04"}, headers=AS_HR)
    assert error(scan) == (403, "forbidden")
    assert error(client.get("/api/accounts", headers=AS_HR)) == (403, "forbidden")


def test_decisions_by_two_people_with_one_name_are_both_kept(client: TestClient) -> None:
    client.app.state.accounts.update("minh", display_name="Nguyễn Thị Lan")
    log_in(client)
    for path in [*sorted((DATA / "docs/dev").glob("*.md")), DATA / "updates/dev/HR-02.md"]:
        files = {"file": (path.name, path.read_bytes(), "text/markdown")}
        assert client.post("/api/documents", files=files).status_code == 200
    scanned = client.post("/api/scans", json={"doc_id": "HR-02", "as_of": "2027-01-04"}).json()
    alert_id = scanned["alerts"][0]["alert_id"]
    body = {"decision": "verify", "note": ""}
    client.post(f"/api/alerts/{alert_id}/decisions", json=body, headers=AS_HR)
    log_in(client, "minh")
    decided = client.post(f"/api/alerts/{alert_id}/decisions", json=body).json()
    names = [item["decided_by"] for item in decided["decisions"]]
    assert names == ["Nguyễn Thị Lan (lan)", "Nguyễn Thị Lan (minh)"]


def test_demo_reset_is_refused_with_login(client: TestClient) -> None:
    log_in(client)
    assert error(client.post("/api/demo/reset")) == (403, "forbidden")


def test_username_ignores_case_and_accents_match_either_encoding(client: TestClient) -> None:
    decomposed = "ma\u0323\u0302t kha\u0302\u0309u cu\u0309a Lan"
    assert decomposed != PASSWORD
    assert log_in(client, " LAN ", decomposed).status_code == 200


def test_login_failures_look_the_same(client: TestClient) -> None:
    log_in(client)
    assert client.patch("/api/accounts/tu", json={"active": False}).status_code == 200
    answers = [log_in(client, "khong-co"), log_in(client, "minh", OTHER), log_in(client, "tu")]
    assert {error(answer) for answer in answers} == {UNAUTHENTICATED}
    assert len({answer.text for answer in answers}) == 1
    assert not any("set-cookie" in answer.headers for answer in answers)


def test_every_failed_login_does_the_same_hashing_work(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Đo số lần băm thay cho thời gian, vì thời gian dao động theo máy."""
    log_in(client)
    client.patch("/api/accounts/tu", json={"active": False})
    work = []
    scrypt = accounts.hashlib.scrypt

    def counted(password: bytes, **options: object) -> bytes:
        work.append({name: options[name] for name in ("n", "r", "p", "dklen")})
        return scrypt(password, **options)

    monkeypatch.setattr(accounts.hashlib, "scrypt", counted)
    for username, password in [("khong-co", OTHER), ("minh", OTHER), ("tu", PASSWORD)]:
        assert log_in(client, username, password).status_code == 401
    assert len(work) == 3 and work[0] == work[1] == work[2]


def test_repeated_failures_are_blocked_then_released(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("lan", "khong-co"):
        for _ in range(5):
            assert error(log_in(client, name, OTHER)) == UNAUTHENTICATED
        assert error(log_in(client, name.upper())) == (429, "too_many_attempts")
    assert log_in(client, "minh").status_code == 200
    later = accounts._now() + 15 * 60 + 1
    monkeypatch.setattr(accounts, "_now", lambda: later)
    assert log_in(client).status_code == 200


def test_resetting_a_password_from_another_process_releases_the_block(client: TestClient, db: Path) -> None:
    codes = [log_in(client, "lan", OTHER).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
    command_line = Accounts(db)
    command_line.update("lan", password="mật khẩu mới tinh")
    command_line.close()
    assert log_in(client, password="mật khẩu mới tinh").status_code == 200


def test_waiting_logins_are_capped_so_the_server_keeps_answering(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    release, scrypt = threading.Event(), accounts.hashlib.scrypt

    def stuck(password: bytes, **options: object) -> bytes:
        assert release.wait(20)
        return scrypt(password, **options)

    monkeypatch.setattr(accounts.hashlib, "scrypt", stuck)
    extra = 4
    with ThreadPoolExecutor(accounts.MAX_WAITING_LOGINS + extra) as pool:
        jobs = [
            pool.submit(log_in, client, f"la{n}", OTHER) for n in range(accounts.MAX_WAITING_LOGINS + extra)
        ]
        refused = [job.result() for job in islice(as_completed(jobs, timeout=20), extra)]
        release.set()
    assert [error(response) for response in refused] == [(503, "busy")] * extra
    assert [job.result().status_code for job in jobs].count(401) == accounts.MAX_WAITING_LOGINS


def test_logging_in_again_ends_the_previous_session_of_this_browser(client: TestClient) -> None:
    old = log_in(client).cookies["kg_session"]
    log_in(client, "minh")
    assert client.app.state.accounts.session(old) is None


def test_demo_mode_refuses_a_database_that_has_accounts(db: Path, three_accounts: Path) -> None:
    shutil.copy(three_accounts, db)
    with pytest.raises(SettingsError, match="KG_AUTH=password"):
        create_app(Settings.from_env({"KG_DB": str(db)}))


def test_body_of_unknown_length_is_refused(client: TestClient) -> None:
    sent = client.post("/api/session", content=iter([b"{", b"}"]))
    assert error(sent) == (411, "length_required")


def test_parallel_guesses_do_not_exceed_the_limit(client: TestClient) -> None:
    with ThreadPoolExecutor(12) as pool:
        codes = list(pool.map(lambda _: log_in(client, "lan", OTHER).status_code, range(12)))
    assert sorted(codes) == [401] * 5 + [429] * 7


def test_failure_counter_forgets_the_oldest_name_when_full(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(accounts, "_MAX_TRACKED_NAMES", 2)
    codes = [log_in(client, "lan", OTHER).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
    for name in ("a1", "a2"):
        log_in(client, name, OTHER)
    assert log_in(client).status_code == 200


@pytest.mark.parametrize(
    ("url", "headers", "secure"),
    [
        ("http://testserver", {}, False),
        ("https://testserver", {}, True),
        ("http://testserver", {"X-Forwarded-Proto": "https"}, True),
    ],
)
def test_session_cookie_flags(client: TestClient, url: str, headers: dict[str, str], secure: bool) -> None:
    cookie = log_in(TestClient(client.app, base_url=url), headers=headers).headers["set-cookie"]
    flags = {part.strip().lower() for part in cookie.split(";")[1:]}
    assert {"httponly", "samesite=strict", "path=/", "max-age=43200"} <= flags
    assert ("secure" in flags) is secure


def test_database_never_holds_a_usable_secret(client: TestClient, db: Path) -> None:
    token = log_in(client).cookies["kg_session"]
    stored = "\n".join(sqlite3.connect(db).iterdump())
    assert token not in stored and PASSWORD not in stored
    hashes = [row[0] for row in sqlite3.connect(db).execute("SELECT password_hash FROM accounts")]
    assert len(set(hashes)) == 3, "ba người cùng mật khẩu vẫn phải có ba giá trị băm khác nhau"
    shown = client.get("/api/accounts").text + client.get("/api/session").text
    assert not any(value in shown for value in (*hashes, PASSWORD, "scrypt", "password_hash"))


def test_logout_ends_only_this_session(client: TestClient) -> None:
    log_in(client)
    token = client.cookies["kg_session"]
    other = signed_in(client, "lan")
    assert client.delete("/api/session").status_code == 204
    assert "kg_session" not in client.cookies
    assert error(client.get("/api/session", headers={"Cookie": f"kg_session={token}"})) == UNAUTHENTICATED
    assert other.get("/api/session").status_code == 200


def test_session_expires_after_twelve_hours(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    log_in(client)
    token = {"Cookie": f"kg_session={client.cookies['kg_session']}"}
    start = accounts._now()
    monkeypatch.setattr(accounts, "_now", lambda: start + 12 * 3600 - 60)
    assert client.get("/api/documents", headers=token).status_code == 200
    monkeypatch.setattr(accounts, "_now", lambda: start + 12 * 3600 + 1)
    assert error(client.get("/api/documents", headers=token)) == UNAUTHENTICATED


def test_changing_own_password(client: TestClient) -> None:
    log_in(client)
    other = signed_in(client, "lan")

    def change(current: str, new: str):  # noqa: ANN202
        return client.post("/api/session/password", json={"current_password": current, "new_password": new})

    assert error(change(OTHER, OTHER)) == (400, "wrong_password")
    assert error(change(PASSWORD, "chín ký t")) == (400, "invalid_account")
    assert client.get("/api/session").status_code == 200
    assert change(PASSWORD, OTHER).status_code == 204
    assert error(client.get("/api/session")) == UNAUTHENTICATED
    assert error(other.get("/api/session")) == UNAUTHENTICATED
    assert error(log_in(client)) == UNAUTHENTICATED
    assert log_in(client, password=OTHER).status_code == 200


@pytest.mark.parametrize("how", ["created", "reset"])
def test_password_chosen_by_hr_must_be_changed_first(client: TestClient, how: str) -> None:
    log_in(client)
    if how == "created":
        new = {"username": "mai", "display_name": "Mai", "role": "hr", "password": OTHER}
        assert client.post("/api/accounts", json=new).json()["must_change_password"] is True
    else:
        assert client.patch("/api/accounts/minh", json={"password": OTHER}).status_code == 200
    name = "mai" if how == "created" else "minh"
    person = signed_in(client, name, OTHER)

    assert person.get("/api/session").json()["must_change_password"] is True
    for method, path in (("GET", "/api/documents"), ("GET", "/api/accounts"), ("POST", "/api/audits")):
        assert error(person.request(method, path)) == (403, "password_change_required")
    same = person.post("/api/session/password", json={"current_password": OTHER, "new_password": OTHER})
    assert error(same) == (400, "invalid_account")
    mine = "mật khẩu riêng của tôi"
    changed = person.post("/api/session/password", json={"current_password": OTHER, "new_password": mine})
    assert changed.status_code == 204
    assert signed_in(client, name, mine).get("/api/documents").status_code == 200


def test_guessing_the_current_password_is_throttled(client: TestClient) -> None:
    log_in(client)
    body = {"current_password": OTHER, "new_password": OTHER}
    codes = [client.post("/api/session/password", json=body).status_code for _ in range(6)]
    assert codes == [400] * 5 + [429]


def test_password_changed_while_a_login_is_being_checked(
    client: TestClient, db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Người biết mật khẩu cũ không giữ được phiên mở đúng lúc mật khẩu bị đổi."""
    admin = signed_in(client, "minh")
    scrypt, checking, changed = accounts.hashlib.scrypt, threading.Event(), threading.Event()

    def slow_first(password: bytes, **options: object) -> bytes:
        result = scrypt(password, **options)
        if not checking.is_set():
            checking.set()
            assert changed.wait(10)
        return result

    monkeypatch.setattr(accounts.hashlib, "scrypt", slow_first)
    with ThreadPoolExecutor(1) as pool:
        pending = pool.submit(log_in, client)
        assert checking.wait(10)
        assert admin.patch("/api/accounts/lan", json={"password": OTHER}).status_code == 200
        changed.set()
        assert error(pending.result()) == UNAUTHENTICATED


@pytest.mark.parametrize(
    ("change", "ends"),
    [
        ({"role": "ai_team"}, True),
        ({"active": False}, True),
        ({"password": OTHER}, True),
        ({"display_name": "Lê Văn Tú"}, False),
        ({"role": "staff", "active": True}, False),
    ],
)
def test_account_changes_that_end_sessions(client: TestClient, change: dict, ends: bool) -> None:
    log_in(client)
    affected = signed_in(client, "tu")
    assert client.patch("/api/accounts/TU", json=change).status_code == 200
    assert affected.get("/api/session").status_code == (401 if ends else 200)
    assert client.get("/api/session").status_code == 200


def test_hr_manages_accounts(client: TestClient) -> None:
    log_in(client)
    unit = {"unit": "Hành chính Hà Nội"}
    new = {"username": "Mai.HN", "display_name": "Mai", "role": "doc_owner", "password": OTHER, **unit}
    created = {"username": "mai.hn", "display_name": "Mai", "role": "doc_owner", "active": True, **unit}
    created |= {"must_change_password": True, "department": "", "is_admin": False, "email": ""}
    assert client.post("/api/accounts", json=new).json() == created
    assert error(client.post("/api/accounts", json={**new, "username": "MAI.hn"})) == (409, "account_exists")
    assert [item["username"] for item in client.get("/api/accounts").json()] == [
        "lan",
        "mai.hn",
        "minh",
        "tu",
    ]
    assert signed_in(client, "mai.hn", OTHER).get("/api/session").json() == created
    assert error(client.patch("/api/accounts/khong-co", json={"active": False})) == (404, "not_found")
    assert error(client.patch("/api/accounts/mai.hn", json={"role": "admin"})) == (422, "invalid_request")


@pytest.mark.parametrize(
    "wrong",
    [
        {"username": "có dấu"},
        {"username": "../x"},
        {"display_name": "  "},
        {"display_name": "a\nb"},
        {"role": "doc_owner"},
        {"role": "doc_owner", "unit": "  "},
        {"unit": "x" * 201},
        {"password": "123456789"},
        {"password": "1234567890"},
        {"password": "aaaaaaaaaaaa"},
        {"password": "Qwertyuiop"},
        {"username": "mai.hn", "password": "MAI.HN-2027"},
        {"username": "minh", "password": "Minh123456"},
    ],
)
def test_bad_new_account_is_refused_without_echoing_the_password(client: TestClient, wrong: dict) -> None:
    log_in(client)
    new = {"username": "mai", "display_name": "Mai", "role": "staff", "password": OTHER, **wrong}
    response = client.post("/api/accounts", json=new)
    assert error(response) == (400, "invalid_account")
    assert new["password"] not in response.text


def test_blank_password_from_hr_is_refused(client: TestClient) -> None:
    log_in(client)
    assert error(client.patch("/api/accounts/minh", json={"password": ""})) == (400, "invalid_account")


def test_reusing_the_right_password_does_not_lock_the_user_out(client: TestClient) -> None:
    log_in(client)
    same = {"current_password": PASSWORD, "new_password": PASSWORD}
    answers = [error(client.post("/api/session/password", json=same)) for _ in range(7)]
    assert answers == [(400, "invalid_account")] * 7


def test_a_long_passphrase_may_contain_the_username(client: TestClient) -> None:
    log_in(client)
    new = {"username": "trong", "display_name": "Trong", "role": "staff"}
    assert (
        client.post("/api/accounts", json={**new, "password": "ánh trăng trong vườn khuya"}).status_code
        == 200
    )


def test_only_hr_reaches_account_management(client: TestClient) -> None:
    log_in(client, "tu")
    new = {"username": "mai", "display_name": "Mai", "role": "hr", "password": OTHER}
    assert error(client.get("/api/accounts")) == (403, "forbidden")
    assert error(client.post("/api/accounts", json=new)) == (403, "forbidden")
    assert error(client.patch("/api/accounts/tu", json={"role": "hr"})) == (403, "forbidden")


@pytest.mark.parametrize("change", [{"active": False}, {"role": "staff"}])
def test_last_active_hr_account_is_kept(client: TestClient, change: dict) -> None:
    log_in(client)
    assert client.patch("/api/accounts/minh", json={"active": False}).status_code == 200
    assert error(client.patch("/api/accounts/lan", json=change)) == (409, "last_hr")
    assert client.get("/api/session").json()["role"] == "hr"
    assert client.patch("/api/accounts/minh", json={"active": True}).status_code == 200
    assert client.patch("/api/accounts/lan", json=change).status_code == 200


def test_own_password_cannot_skip_the_current_one(client: TestClient) -> None:
    log_in(client)
    assert error(client.patch("/api/accounts/LAN", json={"password": OTHER})) == (400, "invalid_account")
    assert client.get("/api/session").status_code == 200


# Đúng như Next.js 16.5 chuyển tới FastAPI: Host thành địa chỉ API, Host gốc nằm ở X-Forwarded-Host.
PROXIED = {"Host": "127.0.0.1:8000", "X-Forwarded-Host": "kg.example.vn:3100"}


@pytest.mark.parametrize(
    ("headers", "allowed"),
    [
        ({}, True),
        ({"Origin": "http://testserver"}, True),
        ({"Origin": "https://khac.example"}, False),
        ({"Origin": "null"}, False),
        ({**PROXIED, "Origin": "http://kg.example.vn:3100"}, True),
        ({**PROXIED, "Origin": "https://KG.example.vn:3100"}, True),
        ({**PROXIED, "Origin": "http://kg.example.vn"}, False),
        ({**PROXIED, "Origin": "http://127.0.0.1:8000"}, False),
        ({**PROXIED, "Origin": "http://kg.example.vn:3100.khac.example"}, False),
    ],
)
def test_changes_from_another_site_are_refused(
    client: TestClient, headers: dict[str, str], allowed: bool
) -> None:
    log_in(client)
    login = log_in(client, headers=headers)
    renamed = client.patch("/api/accounts/tu", json={"display_name": "Tú"}, headers=headers)
    if allowed:
        assert (login.status_code, renamed.status_code) == (200, 200)
    else:
        assert error(login) == error(renamed) == (403, "wrong_origin")
    assert client.get("/api/session", headers=headers).status_code == 200


def test_existing_database_gains_login_and_keeps_its_documents(tmp_path: Path) -> None:
    path = tmp_path / "cu.db"
    with TestClient(create_app(Settings(db=str(path))), headers=AS_HR) as demo:
        assert demo.post("/api/demo/reset").json() == {"documents": 15}
    Accounts(path).add("lan", "Lan", Role.HR, PASSWORD)
    with TestClient(create_app(Settings(db=str(path), auth="password"))) as client:
        log_in(client)
        assert len(client.get("/api/documents").json()) == 15
    Store(path).close()


def run_cli(db: Path, *args: str, password: str = PASSWORD) -> subprocess.CompletedProcess[str]:
    env = {"KG_DB": str(db), "PYTHONPATH": str(Path(accounts.__file__).parents[1])}
    return subprocess.run(
        [sys.executable, "-m", "knowledgeguard.accounts", *args],
        input=password + "\r\n",
        env={**os.environ, **env},
        capture_output=True,
        encoding="utf-8",
    )


def test_command_line_creates_the_first_account_and_resets_a_password(db: Path) -> None:
    added = run_cli(db, "add", "Lan", "--name", "Nguyễn Thị Lan", "--role", "hr", "--password-stdin")
    assert added.returncode == 0, added.stderr
    assert str(db) in added.stdout and PASSWORD not in added.stdout + added.stderr
    with TestClient(create_app(Settings(db=str(db), auth="password"))) as client:
        assert client.get("/api/health").json()["needs_first_account"] is False
        assert log_in(client).json()["display_name"] == "Nguyễn Thị Lan"
        again = run_cli(db, "add", "lan", "--name", "Lan", "--role", "hr", "--password-stdin")
        assert again.returncode == 1 and "lan" in again.stderr
        assert run_cli(db, "reset-password", "lan", "--password-stdin", password=OTHER).returncode == 0
        assert client.get("/api/session").status_code == 401
        assert log_in(client, password=OTHER).status_code == 200


def test_command_line_refuses_a_password_argument(db: Path) -> None:
    refused = run_cli(db, "add", "lan", "--name", "Lan", "--role", "hr", "--password", PASSWORD)
    assert refused.returncode == 2
    assert not db.exists()


def test_command_line_prompts_twice(
    db: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("KG_DB", str(db))
    command = ["add", "lan", "--name", "Lan", "--role", "hr"]
    answers = iter([PASSWORD, OTHER, PASSWORD, PASSWORD])
    monkeypatch.setattr(accounts.getpass, "getpass", lambda _: next(answers))
    assert accounts.main(command) == 1
    assert Accounts(db).is_empty()
    assert accounts.main(command) == 0
    assert Accounts(db).login("lan", PASSWORD)
    printed = capsys.readouterr()
    assert PASSWORD not in printed.out + printed.err


def test_owner_account_decides_only_for_its_unit(client: TestClient) -> None:
    log_in(client)
    for path in [*sorted((DATA / "docs/dev").glob("*.md")), DATA / "updates/dev/HR-02.md"]:
        files = {"file": (path.name, path.read_bytes(), "text/markdown")}
        document = client.post("/api/documents", files=files).json()["document"]
        access = f"/api/documents/{document['doc_id']}/versions/{document['version']}/access"
        assert client.put(access, json={"visible_to": ["hr", "doc_owner"]}).status_code == 200
    scanned = client.post("/api/scans", json={"doc_id": "HR-02", "as_of": "2027-01-04"}).json()
    [handbook] = [a["alert_id"] for a in scanned["alerts"] if a["target"]["doc_id"] == "HB-04"]
    url, body = f"/api/alerts/{handbook}/decisions", {"decision": "verify"}

    assert error(client.patch("/api/accounts/tu", json={"role": "doc_owner"})) == (400, "invalid_account")
    change = {"role": "doc_owner", "unit": "Hành chính Hà Nội"}
    assert client.patch("/api/accounts/tu", json=change).status_code == 200
    tu = signed_in(client, "tu")
    assert error(tu.post(url, json=body, headers=AS_HR)) == (403, "forbidden")

    assert client.patch("/api/accounts/tu", json={"unit": "Chủ tài liệu Handbook"}).status_code == 200
    assert tu.post(url, json=body).json()["decisions"][0]["decided_by"] == "Lê Tú (tu)"
    assert error(client.patch("/api/accounts/tu", json={"unit": ""})) == (400, "invalid_account")


def test_store_from_before_units_opens_and_waits_for_hr(db: Path, three_accounts: Path) -> None:
    shutil.copy(three_accounts, db)
    with closing(sqlite3.connect(db)) as old, old:
        old.execute("ALTER TABLE accounts DROP COLUMN unit")
        old.execute("UPDATE accounts SET role = 'doc_owner' WHERE username = 'tu'")

    for _ in range(2):
        opened = Accounts(db)
        assert {account.username: account.unit for account in opened.all()} == {
            "lan": "",
            "minh": "",
            "tu": "",
        }
        assert opened.update("tu", active=False).active is False
        opened.close()


def test_production_hashing_stays_expensive(production_scrypt: tuple[int, int, int]) -> None:
    assert production_scrypt == (2**14, 8, 5), "bộ test băm nhẹ hơn, nên mức thật phải được giữ ở đây"
