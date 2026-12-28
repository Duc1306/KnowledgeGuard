"""Tác vụ nền: chạy tiếp sau khi tắt máy, không khóa người khác, và dừng đúng lúc.

Phần lớn test không mở luồng nền mà tự gọi `run_next`, nên không phải chờ. Không test nào gọi LLM thật.
"""

import ast
import json
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from test_api import (
    AFTER,
    AI_TEAM,
    DATA,
    HR,
    OWNER,
    STAFF,
    add,
    error,
    markdown,
    new_policy,
    remote,
    scan,
    upload,
    upload_text,
)
from test_outbound import ON, Recorder, passages

from knowledgeguard import api, judge_config, llm_judge, pipeline
from knowledgeguard.accounts import Accounts
from knowledgeguard.api import create_app
from knowledgeguard.ingest import Role
from knowledgeguard.jobs import MAX_ATTEMPTS, JobKind, NewJob, Requester
from knowledgeguard.llm_judge import LLMAccessError, LLMReply, LLMRequest, TransientLLMError
from knowledgeguard.settings import Settings
from knowledgeguard.store import Store, StoreError

AUDIT = {"kind": "audit", "as_of": AFTER}
DOCS = 5  # năm tài liệu cùng một điều khoản tạo thành mười cặp
PAIRS = 10
PASSWORD = "mật khẩu để thử 2027"
SOURCES = Path(judge_config.__file__).parent


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2027, 1, 5, 5, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


class Caller(Recorder):
    """LLM giả. `before` chạy trước mỗi câu trả lời, để chen việc khác vào giữa tác vụ."""

    def __init__(self, before: Callable[[int], None] | None = None) -> None:
        super().__init__()
        self.before = before

    def complete(self, request: LLMRequest) -> LLMReply:
        if self.before:
            self.before(len(self.requests) + 1)
        return super().complete(request)

    def asked(self) -> list[tuple[str, str]]:
        return [tuple(block["tai_lieu"] for block in passages(request)[:2]) for request in self.requests]


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm_judge, "RETRY_SECONDS", 0.0)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def llm() -> Caller:
    return Caller()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    questions = tmp_path / "cau-hoi.jsonl"
    row = {"id": "Q", "question": "Được làm việc từ xa mấy ngày?", "expected": "1", "citation": None}
    questions.write_text(json.dumps(row), encoding="utf-8")
    return Settings(
        db=str(tmp_path / "x.db"), today=date(2027, 1, 5), judge="llm", outbound=ON, questions=questions
    )


def open_app(settings: Settings, llm: Caller | None = None, clock: Clock | None = None) -> TestClient:
    """Ứng dụng không mở luồng nền, nên tác vụ chỉ chạy khi test gọi `work`."""
    return TestClient(create_app(settings, llm, clock or Clock()), headers=HR)


def work(client: TestClient) -> None:
    """Chạy mọi tác vụ đang đến lượt."""
    while client.app.state.background.runner.run_next():
        pass


def library(count: int = DOCS) -> list[str]:
    return [markdown(f"D-{n}", {"Mục 1. Hạn mức": remote(n)}) for n in range(1, count + 1)]


@pytest.fixture
def client(settings: Settings, llm: Caller, clock: Clock) -> TestClient:
    client = open_app(settings, llm, clock)
    add(client, *library())
    return client


def create(client: TestClient, body: dict = AUDIT, **kwargs: object) -> str:
    response = client.post("/api/jobs", json=body, **kwargs)
    assert response.status_code == 202, response.text
    return response.json()["job_id"]


def get(client: TestClient, job_id: str, **kwargs: object) -> dict:
    response = client.get(f"/api/jobs/{job_id}", **kwargs)
    assert response.status_code == 200, response.text
    return response.json()


def alerts(client: TestClient) -> list[dict]:
    return client.get("/api/alerts").json()


def without_time(result: dict) -> dict:
    return {key: value for key, value in result.items() if key not in ("duration_ms", "cost_usd")}


def visible_part(value: object) -> object:
    """Bỏ mã thay thế của đoạn bị ẩn, vì mỗi máy chủ dùng một khóa khác nhau."""
    if isinstance(value, dict):
        return {key: visible_part(item) for key, item in value.items()}
    if isinstance(value, list):
        return [visible_part(item) for item in value]
    return "ẩn" if isinstance(value, str) and value.startswith("hidden-") else value


# Kết quả giống đường đồng bộ


def test_job_gives_the_same_result_as_the_synchronous_route(tmp_path: Path) -> None:
    """Cùng dữ liệu demo và bộ luật: quét, rà soát, rồi quét lại sau khi sửa."""
    now, later = (
        open_app(Settings(db=str(tmp_path / name), today=date(2027, 1, 5))) for name in ("a.db", "b.db")
    )
    for client in (now, later):
        client.post("/api/demo/reset")
        upload(client, DATA / "updates/dev/HR-02.md", authoritative=True)

    def compare(route: str, kind: str, doc_id: str | None, **kwargs: object) -> dict:
        body = {"as_of": AFTER} | ({"doc_id": doc_id} if doc_id else {})
        expected = now.post(f"/api/{route}", json=body, **kwargs).json()
        job_id = create(later, body | {"kind": kind}, **kwargs)
        work(later)
        job = get(later, job_id, **kwargs)
        assert (job["status"], job["remaining"], job["stop"]) == ("done", 0, None)
        assert visible_part(without_time(job["result"])) == visible_part(without_time(expected))
        return expected

    assert compare("scans", "scan", "HR-02")["alerts"]
    assert compare("audits", "audit", None)["alerts"]
    for client in (now, later):
        text = (DATA / "docs/dev/FAQ-HN.md").read_text(encoding="utf-8")
        fixed = text.replace("version: v2", "version: v3").replace("3 ngày", "1 ngày")
        assert upload_text(client, fixed).status_code == 200
    assert compare("rescans", "rescan", "FAQ-HN")["resolved"]
    assert visible_part(alerts(now)) == visible_part(alerts(later))


# Chạy tiếp sau khi tắt máy

CHILD = """
import sys
sys.path[:0] = [{tests!r}, {src!r}]
from pathlib import Path
from test_jobs import Caller, open_app
from test_outbound import ON
from knowledgeguard.settings import Settings

calls = Path({calls!r})
def before(number):
    with calls.open("a") as file:
        file.write("x")
    if number > {limit}:
        import time
        time.sleep(600)  # đang chờ LLM trả lời thì bị tắt

client = open_app(Settings(db={db!r}, judge="llm", outbound=ON), Caller(before))
client.app.state.background.runner.run_next()
"""


def test_killed_process_continues_without_repeating_work(
    client: TestClient, settings: Settings, llm: Caller, tmp_path: Path
) -> None:
    job_id = create(client)
    calls = tmp_path / "calls"
    code = CHILD.format(
        tests=str(Path(__file__).parent),
        src=str(Path(llm_judge.__file__).parents[1]),
        calls=str(calls),
        db=settings.db,
        limit=PAIRS // 2,
    )
    child = subprocess.Popen([sys.executable, "-c", code])
    try:
        deadline = time.monotonic() + 60
        while not (calls.exists() and len(calls.read_text()) > PAIRS // 2):
            assert child.poll() is None and time.monotonic() < deadline
            time.sleep(0.05)
    finally:
        child.kill()
        child.wait()
    halfway = get(client, job_id)
    assert (halfway["status"], halfway["judged"], halfway["remaining"]) == ("running", 5, 5)
    # Lần gọi bị ngắt có thể đã bị tính tiền, nên được giữ ở mức cao nhất.
    assert halfway["uncertain_usd"] > 0
    assert alerts(client) == []

    client.app.state.background.service.jobs.recover()
    work(client)
    done = get(client, job_id)
    assert (done["status"], done["judged"], done["remaining"]) == ("done", PAIRS, 0)
    # 5 cặp đã xong không được hỏi lại. Phần phát sinh thêm chỉ là cuộc gọi bị ngắt giữa chừng.
    assert len(llm.requests) == PAIRS - PAIRS // 2
    assert len(calls.read_text()) + len(llm.requests) == PAIRS + 1
    assert done["uncertain_usd"] == halfway["uncertain_usd"]
    assert len(alerts(client)) == len({alert["alert_id"] for alert in alerts(client)}) == PAIRS


def test_restart_after_saving_does_not_duplicate_alerts_or_decisions(client: TestClient, llm: Caller) -> None:
    """Máy tắt sau khi cảnh báo đã vào kho nhưng trước khi tác vụ được ghi là xong."""
    background = client.app.state.background
    jobs = background.service.jobs
    finish, jobs.finish = jobs.finish, lambda _: None
    job_id = create(client)
    background.runner.run_next()
    first = alerts(client)
    client.post(f"/api/alerts/{first[0]['alert_id']}/decisions", json={"decision": "exception"})
    jobs.finish = finish
    asked = len(llm.requests)
    jobs.recover()
    work(client)
    assert get(client, job_id)["status"] == "done"
    assert len(llm.requests) == asked
    assert [alert["alert_id"] for alert in alerts(client)] == [alert["alert_id"] for alert in first]
    assert len(client.get(f"/api/alerts/{first[0]['alert_id']}").json()["decisions"]) == 1


def test_job_that_keeps_crashing_the_server_is_given_up(client: TestClient) -> None:
    """Mỗi lần nhận việc là một lần khởi động lại máy chủ mà không xong thêm cặp nào."""
    jobs = client.app.state.background.service.jobs
    job_id = create(client)
    for _ in range(MAX_ATTEMPTS):
        assert jobs.claim()
        jobs.recover()
    assert jobs.claim() is None
    stopped = get(client, job_id)
    assert (stopped["status"], stopped["stop"]["code"]) == ("failed", "internal")
    assert client.post(f"/api/jobs/{job_id}/resume").json()["status"] == "queued"
    work(client)
    assert get(client, job_id)["status"] == "done"


def test_server_shutdown_hands_the_job_back(settings: Settings) -> None:
    """Dùng luồng nền thật: tắt máy chủ giữa chừng rồi mở lại."""
    asked = threading.Event()
    slow = Caller(lambda number: (asked.set(), time.sleep(0.02)))
    with TestClient(create_app(settings, slow), headers=HR) as client:
        add(client, *library())
        job_id = create(client)
        assert asked.wait(20)
    first = len(slow.requests)
    assert 0 < first < PAIRS
    again = Caller()
    with TestClient(create_app(settings, again), headers=HR) as client:
        deadline = time.monotonic() + 20
        while (job := get(client, job_id))["status"] != "done":
            assert time.monotonic() < deadline, job
            time.sleep(0.02)
        assert len(alerts(client)) == PAIRS
    assert first + len(again.requests) == PAIRS


# Không khóa người khác, và không lưu kết luận đã cũ


def test_others_can_write_while_the_job_waits_for_the_model(settings: Settings) -> None:
    waiting, release = threading.Event(), threading.Event()

    def before(_: int) -> None:
        waiting.set()
        assert release.wait(30)

    with TestClient(create_app(settings, Caller(before)), headers=HR) as client:
        add(client, *library(2))
        job_id = create(client)
        assert waiting.wait(20)
        started = time.monotonic()
        url = "/api/documents/D-1/versions/v1/authority"
        assert client.put(url, json={"confirmed": True}).status_code == 200
        assert upload_text(client, markdown("X-1", {"Mục 1. Khác": "Nộp đơn trước."})).status_code == 200
        assert client.get("/api/alerts").status_code == 200
        assert time.monotonic() - started < 5
        assert get(client, job_id)["status"] == "running"
        release.set()


def test_new_version_during_the_job_starts_a_new_run(client: TestClient, llm: Caller) -> None:
    """Bản mới xuất hiện ở cặp thứ ba. Kết quả đang làm không được lưu, lượt mới dùng bản mới."""

    def before(number: int) -> None:
        if number == 3:
            text = markdown("D-1", {"Mục 1. Hạn mức": remote(9)}, "v2", starts="2026-06-01")
            assert upload_text(client, text).status_code == 200

    llm.before = before
    old_id = create(client)
    client.app.state.background.runner.run_next()
    old = get(client, old_id)
    assert (old["status"], old["result"]) == ("outdated", None)
    assert alerts(client) == []

    work(client)
    new = get(client, old["replaced_by"])
    assert (new["status"], new["judged"]) == ("done", PAIRS)
    versions = {
        side["version"]
        for a in alerts(client)
        for side in (a["source"], a["target"])
        if side["doc_id"] == "D-1"
    }
    assert versions == {"v2"}


def test_access_change_during_the_job_starts_a_new_run(client: TestClient, llm: Caller) -> None:
    """D-1 bị rút khỏi việc gửi ra ngoài giữa chừng: lượt mới không gửi nó đi nữa."""

    def before(number: int) -> None:
        if number == 3:
            url = "/api/documents/D-1/versions/v1/access"
            body = {"visible_to": [Role.HR], "local_only": True}
            assert client.put(url, json=body).status_code == 200
            llm.requests.clear()

    llm.before = before
    job_id = create(client)
    work(client)
    replacement = get(client, get(client, job_id)["replaced_by"])
    assert replacement["status"] == "done"
    assert (replacement["judged"], replacement["failed"]) == (6, 4)
    assert "D-1" not in {doc_id for pair in llm.asked()[1:] for doc_id in pair}
    unchecked = [
        item for item in replacement["result"]["unchecked"] if "không gửi ra ngoài" in item["reason"]
    ]
    assert len(unchecked) == 4


def test_decision_during_the_job_keeps_finished_pairs(client: TestClient, llm: Caller) -> None:
    job_id = create(client)
    work(client)
    decided = alerts(client)[0]["alert_id"]
    llm.requests.clear()

    def before(number: int) -> None:
        if number == 2:
            url = f"/api/alerts/{decided}/decisions"
            assert client.post(url, json={"decision": "exception"}).status_code == 200

    llm.before = before
    again = create(client, {"kind": "audit", "as_of": "2027-01-05"})
    work(client)
    assert again != job_id
    assert (get(client, again)["status"], get(client, again)["judged"]) == ("done", PAIRS)
    assert len(llm.requests) == PAIRS
    history = client.get(f"/api/alerts/{decided}").json()
    assert (history["status"], len(history["decisions"])) == ("exception", 1)


# Ngân sách và công tắc


def test_running_out_of_budget_pauses_and_says_what_is_left(settings: Settings, llm: Caller) -> None:
    client = open_app(replace(settings, max_calls=4), llm)
    add(client, *library())
    job_id = create(client)
    work(client)
    paused = get(client, job_id)
    assert (paused["status"], paused["stop"]["code"]) == ("paused", "budget")
    assert (paused["judged"], paused["remaining"]) == (4, 6)
    waiting = [item for item in paused["result"]["unchecked"] if "tạm dừng" in item["reason"]]
    assert len(waiting) == 6
    assert (paused["result"]["pairs"], len(alerts(client))) == (4, 4)

    for _ in range(2):
        client.post(f"/api/jobs/{job_id}/resume")
        work(client)
    done = get(client, job_id)
    assert (done["status"], done["judged"], done["remaining"]) == ("done", PAIRS, 0)
    assert len(set(llm.asked())) == len(llm.asked()) == PAIRS
    assert len(alerts(client)) == PAIRS
    runs = client.app.state.service.store.list_runs()
    assert sum(run.cost_usd for run in runs) == pytest.approx(done["cost_usd"])


def test_rescan_paused_halfway_does_not_close_unchecked_alerts(settings: Settings, llm: Caller) -> None:
    client = open_app(replace(settings, max_calls=2), llm)
    add(client, *library(3))
    create(client)
    work(client)
    for _ in range(2):
        client.post(f"/api/jobs/{client.get('/api/jobs').json()[0]['job_id']}/resume")
        work(client)
    about = [a for a in alerts(client) if "D-1" in (a["source"]["doc_id"], a["target"]["doc_id"])]
    assert len(about) == 2
    text = "Nhân viên được làm việc từ xa theo thỏa thuận với quản lý trực tiếp."
    add(client, markdown("D-1", {"Mục 1. Hạn mức": text}, "v2", starts="2026-06-01"))
    client.app.state.service.settings = replace(settings, max_calls=1)
    llm.label = "COMPATIBLE"
    job_id = create(client, {"kind": "rescan", "doc_id": "D-1", "as_of": AFTER})
    work(client)
    paused = get(client, job_id)
    assert (paused["status"], len(paused["result"]["resolved"])) == ("paused", 1)
    assert len([a for a in alerts(client) if a["status"] == "resolved"]) == 1
    client.post(f"/api/jobs/{job_id}/resume")
    work(client)
    done = get(client, job_id)
    assert (done["status"], len(done["result"]["resolved"])) == ("done", 2)


def test_daily_limit_covers_scans_chat_and_jobs(settings: Settings, llm: Caller, clock: Clock) -> None:
    """Mỗi tuyến tự đủ ngân sách của lượt, nhưng cộng lại thì vượt giới hạn của ngày."""
    client = open_app(settings, llm, clock)
    add(client, markdown("P-01", {"Mục 1. Hạn mức": remote(2)}), new_policy())
    add(client, markdown("FAQ", {"Câu 1. Remote": remote(2)}))
    client.post("/api/scans", json={"doc_id": "P-02", "as_of": AFTER})
    after_scan = client.get("/api/outbound").json()["today"]
    client.post("/api/chat/runs", json={"as_of": AFTER, "stage": "before"})
    after_chat = client.get("/api/outbound").json()["today"]
    assert 0 < after_scan["cost_usd"] < after_chat["cost_usd"]
    add(client, *library())
    job_id = create(client)
    spending = client.app.state.service.spending
    spending.max_usd_per_day = after_chat["cost_usd"]
    work(client)
    paused = get(client, job_id)
    assert (paused["status"], paused["stop"]["code"], paused["judged"]) == ("paused", "daily_budget", 0)
    answers = client.post("/api/chat/runs", json={"as_of": AFTER, "stage": "before"}).json()["answers"]
    assert "mỗi ngày" in answers[0]["error"]

    spending.max_usd_per_day = 5.0
    clock.now += timedelta(days=1)
    assert client.get("/api/outbound").json()["today"]["cost_usd"] == 0
    client.post(f"/api/jobs/{job_id}/resume")
    work(client)
    assert get(client, job_id)["status"] == "done"


def test_spending_survives_a_demo_reset(tmp_path: Path, settings: Settings, llm: Caller) -> None:
    client = open_app(settings, llm)
    client.post("/api/demo/reset")
    upload(client, DATA / "updates/dev/HR-02.md")
    client.post("/api/scans", json={"doc_id": "HR-02", "as_of": AFTER})
    create(client)
    spent = client.get("/api/outbound").json()["today"]
    assert spent["cost_usd"] > 0
    assert client.post("/api/demo/reset").status_code == 200
    assert client.get("/api/outbound").json()["today"] == spent
    assert client.get("/api/jobs").json() == []


def test_hr_stops_sending_in_the_middle_of_a_job(client: TestClient, llm: Caller) -> None:
    stop = {"stopped": True, "note": "Có sự cố, tạm dừng để kiểm tra."}

    def before(number: int) -> None:
        if number == 3:
            assert client.put("/api/outbound/stop", json=stop).status_code == 200

    llm.before = before
    job_id = create(client)
    work(client)
    paused = get(client, job_id)
    assert (paused["status"], paused["stop"]["code"]) == ("paused", "outbound_stopped")
    assert len(llm.requests) == 3  # câu hỏi đã rời máy trước khi bấm thì không gọi lại được

    # Mọi tuyến khác cũng dừng.
    result = client.post("/api/scans", json={"doc_id": "D-1", "as_of": AFTER}).json()
    assert any("HR đã dừng" in item["reason"] for item in result["unchecked"])
    chat = client.post("/api/chat/runs", json={"as_of": AFTER, "stage": "before"}).json()
    assert chat["answers"][0]["answer"] is None
    client.post(f"/api/jobs/{job_id}/resume")
    work(client)
    assert get(client, job_id)["stop"]["code"] == "outbound_stopped"
    assert len(llm.requests) == 3

    state = client.put("/api/outbound/stop", json={"stopped": False, "note": "Đã kiểm tra xong."}).json()
    assert [(item["stopped"], item["changed_by"]) for item in state["history"]] == [
        (False, "Phòng Nhân sự"),
        (True, "Phòng Nhân sự"),
    ]
    client.post(f"/api/jobs/{job_id}/resume")
    work(client)
    assert get(client, job_id)["status"] == "done"
    assert len(llm.requests) == PAIRS


def test_only_hr_may_use_the_switch(client: TestClient) -> None:
    body = {"stopped": True, "note": "Thử"}
    for headers in (OWNER, AI_TEAM, STAFF):
        assert error(client.put("/api/outbound/stop", json=body, headers=headers)) == (403, "forbidden")
    assert client.put("/api/outbound/stop", json={"stopped": True, "note": " "}).status_code == 422
    assert client.get("/api/outbound").json()["stopped"] is False


def test_switch_survives_a_restart(client: TestClient, settings: Settings, llm: Caller) -> None:
    client.put("/api/outbound/stop", json={"stopped": True, "note": "Dừng"})
    again = open_app(settings, llm)
    assert again.get("/api/outbound").json()["stopped"] is True


# Lỗi của dịch vụ


def test_temporary_failure_is_retried_later_and_counted_at_the_maximum(
    client: TestClient, llm: Caller, clock: Clock
) -> None:
    broken = {3, 4}  # lần gọi thứ ba và lần gọi lại ngay sau đó

    calls = []

    def before(_: int) -> None:
        calls.append(1)
        if len(calls) in broken:
            raise TransientLLMError("OpenAI API không trả lời trong 90 giây.")

    llm.before = before
    job_id = create(client)
    work(client)
    waiting = get(client, job_id)
    assert (waiting["status"], waiting["stop"]["code"], waiting["judged"]) == ("queued", "temporary", 2)
    worst = waiting["uncertain_usd"] / 2
    assert worst > 0 and waiting["cost_usd"] > waiting["uncertain_usd"]
    assert alerts(client) == []
    work(client)
    assert len(calls) == 4  # chưa tới giờ thử lại

    clock.now = datetime.fromisoformat(waiting["next_try_at"])
    work(client)
    done = get(client, job_id)
    assert (done["status"], done["judged"], len(llm.requests)) == ("done", PAIRS, PAIRS)
    assert done["uncertain_usd"] == pytest.approx(2 * worst)


def test_retries_are_limited(client: TestClient, llm: Caller, clock: Clock) -> None:
    calls = []

    def before(_: int) -> None:
        calls.append(1)
        raise TransientLLMError("Không kết nối được tới OpenAI API.")

    llm.before = before
    job_id = create(client)
    waits = []
    for _ in range(MAX_ATTEMPTS + 3):
        work(client)
        if next_try := get(client, job_id)["next_try_at"]:
            waits.append((datetime.fromisoformat(next_try) - clock.now).total_seconds())
        clock.now += timedelta(hours=1)
    failed = get(client, job_id)
    assert (failed["status"], failed["stop"]["code"]) == ("failed", "temporary")
    assert (waits, len(calls)) == ([30, 60, 120], 2 * MAX_ATTEMPTS)


def test_refused_key_stops_at_once(client: TestClient, llm: Caller) -> None:
    calls = []

    def before(_: int) -> None:
        calls.append(1)
        raise LLMAccessError("OpenAI API: khóa không hợp lệ hoặc thiếu quyền (HTTP 401).")

    llm.before = before
    job_id = create(client)
    work(client)
    failed = get(client, job_id)
    assert (failed["status"], failed["stop"]["code"], len(calls)) == ("failed", "llm_access", 1)
    assert alerts(client) == []


def test_invalid_document_fails_without_a_retry(client: TestClient, llm: Caller) -> None:
    add(client, markdown("P-02", {"Mục 1. Hạn mức": remote(1)}, supersedes="P-01"))
    job_id = create(client, {"kind": "scan", "doc_id": "P-02", "as_of": AFTER})
    work(client)
    failed = get(client, job_id)
    assert (failed["status"], failed["stop"]["code"]) == ("failed", "invalid_data")
    assert "P-01" in failed["stop"]["reason"]
    assert llm.requests == []


def test_job_made_for_the_model_does_not_finish_with_rules(client: TestClient, settings: Settings) -> None:
    job_id = create(client)
    rules = open_app(replace(settings, judge="rules"), Caller())
    work(rules)
    paused = get(rules, job_id)
    assert (paused["status"], paused["stop"]["code"]) == ("paused", "judge_changed")
    assert alerts(rules) == []


# Tạo, hủy và quyền


def test_canceling_stops_before_the_next_pair(client: TestClient, llm: Caller) -> None:
    job_ids = []

    def before(number: int) -> None:
        if number == 3:
            assert client.post(f"/api/jobs/{job_ids[0]}/cancel").json()["status"] == "canceled"

    llm.before = before
    job_ids.append(create(client))
    work(client)
    canceled = get(client, job_ids[0])
    assert (canceled["status"], canceled["result"], len(llm.requests)) == ("canceled", None, 3)
    assert canceled["can_resume"] is False
    assert alerts(client) == []
    assert error(client.post(f"/api/jobs/{job_ids[0]}/cancel")) == (409, "blocked")
    assert error(client.post(f"/api/jobs/{job_ids[0]}/resume")) == (409, "blocked")


def test_pressing_twice_gives_one_job(client: TestClient) -> None:
    first = create(client)
    assert create(client) == first
    assert create(client, headers=AI_TEAM) != first
    work(client)
    assert create(client) != first


def test_who_may_create_see_and_control_jobs(client: TestClient) -> None:
    assert error(client.post("/api/jobs", json=AUDIT, headers=STAFF)) == (403, "forbidden")
    job_id = create(client, headers=AI_TEAM)
    assert error(client.get("/api/jobs", headers=STAFF)) == (403, "forbidden")
    assert error(client.get(f"/api/jobs/{job_id}", headers=STAFF)) == (403, "forbidden")
    seen = get(client, job_id, headers=OWNER)
    assert (seen["can_cancel"], seen["requested_by"]) == (False, "ai")
    assert error(client.post(f"/api/jobs/{job_id}/cancel", headers=OWNER)) == (403, "forbidden")
    rescan = {"kind": "rescan", "doc_id": "D-1", "as_of": AFTER}
    assert error(client.post("/api/jobs", json=rescan, headers=AI_TEAM)) == (403, "forbidden")
    assert client.post(f"/api/jobs/{job_id}/cancel", headers=AI_TEAM).status_code == 200
    assert error(client.post("/api/jobs", json={"kind": "scan", "as_of": AFTER})) == (422, "invalid_request")
    assert error(client.get("/api/jobs/khong-co")) == (404, "not_found")


def test_result_is_masked_for_the_reader_not_the_creator(client: TestClient) -> None:
    job_id = create(client)
    work(client)
    assert not any(alert["hidden"] for alert in get(client, job_id, headers=AI_TEAM)["result"]["alerts"])
    url = "/api/documents/D-1/versions/v1/access"
    client.put(url, json={"visible_to": ["hr"], "local_only": True})
    result = get(client, job_id, headers=AI_TEAM)["result"]
    assert sum(alert["hidden"] for alert in result["alerts"]) == 4
    assert remote(1) not in json.dumps(result, ensure_ascii=False)
    assert not any(alert["hidden"] for alert in get(client, job_id)["result"]["alerts"])


@pytest.fixture
def signed_in(settings: Settings, llm: Caller) -> Iterator[dict[str, TestClient]]:
    accounts = Accounts(settings.db)
    accounts.add("lan", "Lan", Role.HR, PASSWORD)
    accounts.add("binh", "Bình", Role.AI_TEAM, PASSWORD)
    accounts.close()
    app = create_app(replace(settings, auth="password"), llm)
    people = {}
    for name in ("lan", "binh"):
        people[name] = TestClient(app)
        login = {"username": name, "password": PASSWORD}
        assert people[name].post("/api/session", json=login).status_code == 200
    for text in library():
        shared = text.replace("version: v1", "version: v1\nvisible_to: hr, doc_owner, ai_team, staff")
        assert upload_text(people["lan"], shared).status_code == 200
    yield people


@pytest.mark.parametrize(
    "change", [{"active": False}, {"role": "staff"}], ids=["khóa tài khoản", "đổi sang vai chỉ xem"]
)
def test_losing_the_right_to_run_stops_the_job(
    signed_in: dict[str, TestClient], llm: Caller, change: dict
) -> None:
    hr = signed_in["lan"]

    def before(number: int) -> None:
        if number == 3:
            assert hr.patch("/api/accounts/binh", json=change).status_code == 200

    llm.before = before
    job_id = create(signed_in["binh"])
    work(hr)
    failed = get(hr, job_id)
    assert (failed["status"], failed["stop"]["code"], len(llm.requests)) == ("failed", "forbidden", 3)
    assert alerts(hr) == []


def test_losing_the_document_stops_the_job(client: TestClient, llm: Caller) -> None:
    def before(number: int) -> None:
        if number == 2:
            url = "/api/documents/D-1/versions/v1/access"
            assert client.put(url, json={"visible_to": ["hr"], "local_only": False}).status_code == 200

    llm.before = before
    job_id = create(client, {"kind": "scan", "doc_id": "D-1", "as_of": AFTER}, headers=AI_TEAM)
    work(client)
    failed = get(client, job_id)
    assert (failed["status"], failed["stop"]["code"], len(llm.requests)) == ("failed", "forbidden", 2)


# Một tác vụ chỉ giữ kết luận của một cấu hình đối chiếu


@pytest.fixture
def paused(settings: Settings, llm: Caller) -> str:
    """Tác vụ đã xét 4 cặp rồi hết ngân sách. Ứng dụng tạo ra nó đã tắt."""
    client = open_app(replace(settings, max_calls=4), llm)
    add(client, *library())
    job_id = create(client)
    work(client)
    assert (get(client, job_id)["judged"], len(alerts(client))) == (4, 4)
    llm.requests.clear()
    return job_id


def resume(client: TestClient, job_id: str) -> dict:
    assert client.post(f"/api/jobs/{job_id}/resume").status_code == 200
    work(client)
    return get(client, job_id)


def test_changed_model_does_not_mix_results(settings: Settings, paused: str) -> None:
    second = Caller()
    second.model = "claude-haiku-5-5"
    after = open_app(settings, second)
    before = get(after, paused)
    stopped = resume(after, paused)
    assert (stopped["status"], stopped["stop"]["code"]) == ("paused", "judge_changed")
    assert "mô hình LLM từ gpt-6.2-sol sang claude-haiku-5-5" in stopped["stop"]["reason"]
    assert second.requests == []
    for job in (stopped, before):
        del job["result"]["duration_ms"]  # thời gian chạy vẫn tăng dù không có cặp nào được đối chiếu thêm
    kept = ("judged", "remaining", "cost_usd", "result")
    assert [stopped[name] for name in kept] == [before[name] for name in kept]
    assert len(alerts(after)) == 4


@pytest.mark.parametrize(
    ("module", "name", "value", "told"),
    [
        (llm_judge, "_FINAL_RULES", "\n- Luôn hỏi lại.", "chỉ dẫn gửi cho LLM"),
        (api, "RULES_VERSION", "khác", "luật đối chiếu của phần mềm"),
        (pipeline, "MAX_CANDIDATES", 20, "số đoạn tối đa cho mỗi điều khoản từ 50 sang 20"),
    ],
    ids=["chỉ dẫn", "luật", "số đoạn được đọc"],
)
def test_changed_software_does_not_mix_results(
    settings: Settings,
    llm: Caller,
    paused: str,
    monkeypatch: pytest.MonkeyPatch,
    module: ModuleType,
    name: str,
    value: object,
    told: str,
) -> None:
    with monkeypatch.context() as changed:
        changed.setattr(module, name, value)
        client = open_app(settings, llm)
        stopped = resume(client, paused)
        assert (stopped["status"], stopped["stop"]["code"]) == ("paused", "judge_changed")
        assert told in stopped["stop"]["reason"]
        assert (llm.requests, len(alerts(client))) == ([], 4)
    assert resume(client, paused)["status"] == "done"  # cấu hình trở về như cũ thì chạy tiếp được
    assert len(llm.requests) == PAIRS - 4


def test_turning_on_embeddings_does_not_mix_results(settings: Settings, llm: Caller, paused: str) -> None:
    client = open_app(settings, llm)
    client.app.state.service.embedder = SimpleNamespace(model_name="mpnet")
    stopped = resume(client, paused)
    assert (stopped["status"], stopped["stop"]["code"]) == ("paused", "judge_changed")
    assert "mô hình tìm đoạn liên quan từ tắt sang mpnet" in stopped["stop"]["reason"]
    assert llm.requests == []


@pytest.mark.parametrize("changed_at", [3, PAIRS], ids=["giữa chừng", "ngay trước khi lưu"])
def test_change_while_running_stops_before_the_next_call_and_before_saving(
    client: TestClient, llm: Caller, monkeypatch: pytest.MonkeyPatch, changed_at: int
) -> None:
    def before(number: int) -> None:
        if number == changed_at:
            monkeypatch.setattr(api, "RULES_VERSION", "khác")

    llm.before = before
    job_id = create(client)
    work(client)
    stopped = get(client, job_id)
    assert (stopped["status"], stopped["stop"]["code"]) == ("paused", "judge_changed")
    assert (stopped["judged"], len(llm.requests)) == (changed_at, changed_at)
    assert (stopped["result"], alerts(client)) == (None, [])


def test_bigger_budget_continues_with_exactly_the_remaining_pairs(
    settings: Settings, llm: Caller, paused: str
) -> None:
    """Ngân sách, giới hạn trong ngày và khởi động lại không phải là đổi cách đối chiếu."""
    client = open_app(replace(settings, max_calls=500, max_usd=3.0, max_usd_per_day=9.0), llm)
    done = resume(client, paused)
    assert (done["status"], done["judged"], len(set(llm.asked()))) == ("done", PAIRS, PAIRS - 4)
    assert len(llm.requests) == PAIRS - 4


def test_new_run_replaces_the_paused_job_once(settings: Settings, paused: str) -> None:
    second = Caller()
    second.model = "claude-haiku-5-5"
    client = open_app(settings, second)
    url = f"/api/jobs/{paused}/replace"
    assert error(client.post(url)) == (409, "blocked")  # chưa biết là cách đối chiếu đã đổi
    before = resume(client, paused)
    assert (before["can_replace"], before["can_resume"]) == (True, True)
    jobs = client.app.state.service.jobs
    steps = jobs.steps(paused)
    assert len(steps) == 4

    first = client.post(url)
    assert (first.status_code, first.headers["Location"]) == (202, f"/api/jobs/{first.json()['job_id']}")
    new_id = first.json()["job_id"]
    assert client.post(url).json()["job_id"] == new_id
    work(client)
    assert client.post(url).json()["job_id"] == new_id
    assert len(client.get("/api/jobs").json()) == 2

    old, new = get(client, paused), get(client, new_id)
    assert (new["status"], new["judged"], len(second.requests)) == ("done", PAIRS, PAIRS)
    assert [new[name] for name in ("kind", "doc_id", "as_of")] == [
        old[name] for name in ("kind", "doc_id", "as_of")
    ]
    assert (old["status"], old["replaced_by"]) == ("outdated", new_id)
    assert (old["can_replace"], old["can_resume"], old["can_cancel"]) == (False, False, False)
    kept = ("judged", "remaining", "cost_usd", "stop")
    assert [old[name] for name in kept] == [before[name] for name in kept]
    assert (old["cost_usd"] > 0, old["result"]["pairs"]) == (True, 4)
    assert jobs.steps(paused) == steps


def test_new_run_is_never_another_job_paused_under_the_old_model(settings: Settings, llm: Caller) -> None:
    """Tác vụ tự quét và tác vụ của HR cùng dở dang ở mô hình cũ. Lượt mới không được là tác vụ kia."""
    body = {"kind": "scan", "doc_id": "D-1", "as_of": AFTER}
    before = open_app(replace(settings, max_calls=1), llm)
    add(before, *library())
    service = before.app.state.service
    who = Requester("Hệ thống", Role.HR)
    new = NewJob(JobKind.SCAN, "D-1", date.fromisoformat(AFTER), service.judge_config(), who, "sự kiện")
    auto = service.jobs.add(new, 0).job_id
    mine = create(before, body)
    work(before)
    assert [get(before, job_id)["status"] for job_id in (auto, mine)] == ["paused", "paused"]

    other = Caller()
    other.model = "claude-haiku-5-5"
    after = open_app(settings, other)
    after.post(f"/api/jobs/{auto}/resume")
    work(after)
    fresh = after.post(f"/api/jobs/{auto}/replace").json()

    assert (fresh["job_id"] in (auto, mine), fresh["status"]) == (False, "queued")
    assert create(after, body) == fresh["job_id"], "bấm quét lại cũng không trả về tác vụ của mô hình cũ"
    work(after)
    assert get(after, fresh["job_id"])["status"] == "done"
    assert get(after, mine)["status"] == "paused"


def test_who_may_start_a_new_run_from_a_paused_job(settings: Settings, llm: Caller) -> None:
    client = open_app(replace(settings, max_calls=2), llm)
    add(client, *library())
    job_id = create(client, {"kind": "scan", "doc_id": "D-1", "as_of": AFTER}, headers=AI_TEAM)
    work(client)
    llm.model = "claude-haiku-5-5"
    client = open_app(settings, llm)
    resume(client, job_id)
    url = f"/api/jobs/{job_id}/replace"
    assert get(client, job_id, headers=AI_TEAM)["can_replace"] is True
    assert get(client, job_id, headers=OWNER)["can_replace"] is False
    for headers in (OWNER, STAFF):
        assert error(client.post(url, headers=headers)) == (403, "forbidden")

    access = {"visible_to": ["hr"], "local_only": False}
    assert client.put("/api/documents/D-1/versions/v1/access", json=access).status_code == 200
    assert get(client, job_id, headers=AI_TEAM)["can_replace"] is False
    assert error(client.post(url, headers=AI_TEAM)) == (403, "forbidden")
    assert client.post(url).json()["requested_by"] == "Phòng Nhân sự"


@pytest.mark.parametrize("change", ["phiên bản", "quyền xem"])
def test_documents_changed_while_paused_start_a_new_run(
    settings: Settings, llm: Caller, paused: str, change: str
) -> None:
    client = open_app(settings, llm)
    if change == "phiên bản":
        text = markdown("D-1", {"Mục 1. Hạn mức": remote(9)}, "v2", starts="2026-06-01")
        assert upload_text(client, text).status_code == 200
    else:
        access = {"visible_to": ["hr"], "local_only": False}
        assert client.put("/api/documents/D-1/versions/v1/access", json=access).status_code == 200
    old = resume(client, paused)
    assert (old["status"], old["stop"]) == ("outdated", None)
    assert get(client, old["replaced_by"])["status"] == "done"


def forget_config(settings: Settings) -> None:
    """Đưa kho về dạng trước khi có cột `config`."""
    with closing(sqlite3.connect(settings.db)) as db:
        db.execute("ALTER TABLE jobs DROP COLUMN config")


def test_old_unfinished_job_with_steps_asks_for_a_new_run(
    settings: Settings, llm: Caller, paused: str
) -> None:
    forget_config(settings)
    client = open_app(settings, llm)
    stopped = resume(client, paused)
    assert (stopped["status"], stopped["stop"]["code"]) == ("paused", "judge_unknown")
    assert (stopped["can_replace"], stopped["can_resume"], llm.requests) == (True, False, [])
    assert error(client.post(f"/api/jobs/{paused}/resume")) == (409, "blocked")
    new = client.post(f"/api/jobs/{paused}/replace").json()
    work(client)
    assert get(client, new["job_id"])["status"] == "done"
    assert len(llm.requests) == PAIRS - 4  # cùng mô hình, nên 4 câu trả lời đã lưu không bị hỏi lại
    assert get(client, paused)["result"]["pairs"] == 4


def test_old_jobs_without_steps_run_and_finished_ones_open(
    client: TestClient, settings: Settings, llm: Caller
) -> None:
    finished = create(client)
    work(client)
    waiting = create(client, {"kind": "scan", "doc_id": "D-1", "as_of": AFTER})
    before = get(client, finished)
    forget_config(settings)

    again = open_app(settings, llm)
    assert visible_part(get(again, finished)) == visible_part(before)
    work(again)
    assert get(again, waiting)["status"] == "done"
    # Từ đây tác vụ đã có cấu hình, nên đổi mô hình thì dừng như tác vụ mới.
    assert again.app.state.service.jobs.get(waiting).config == again.app.state.service.judge_config()


def test_saved_config_holds_no_secret_and_no_document_text(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("KG_LLM", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "khoa-bi-mat")
    client = TestClient(create_app(settings, None, Clock()), headers=HR)
    add(client, *library())
    job_id = create(client)
    (row,) = client.app.state.service.store.rows("SELECT * FROM jobs")
    config = json.loads(row["config"])
    assert (config["judge"], config["provider"], config["model"]) == ("llm", "OpenAI API", "gpt-6.2-sol")
    shown = json.dumps([dict(row), get(client, job_id)], ensure_ascii=False)
    assert "khoa-bi-mat" not in shown and remote(1) not in shown


def imported_by(name: str) -> set[str]:
    """Các module khác của KnowledgeGuard mà `name` nạp, kể cả nạp trong hàm."""
    found = set()
    for node in ast.walk(ast.parse((SOURCES / f"{name}.py").read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module == "knowledgeguard":
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and (node.module or "").startswith("knowledgeguard."):
            found.add(node.module.split(".")[1])
        elif isinstance(node, ast.Import):
            found |= {alias.name.split(".")[1] for alias in node.names if "knowledgeguard." in alias.name}
    return found


def test_rules_version_covers_every_module_that_judges() -> None:
    """Module mới được luồng đối chiếu dùng tới thì phải được xếp vào `JUDGING` hoặc `NOT_JUDGING`."""
    reached, waiting = set(), ["audit", "pipeline", "rules_judge", "llm_judge"]
    while waiting:
        name = waiting.pop()
        if name not in reached:
            reached.add(name)
            waiting += () if name in judge_config.NOT_JUDGING else imported_by(name)
    assert reached - set(judge_config.NOT_JUDGING) == set(judge_config.JUDGING)


def test_rules_version_follows_the_code_but_not_line_endings(tmp_path: Path) -> None:
    for name in judge_config.JUDGING:
        text = (SOURCES / f"{name}.py").read_text(encoding="utf-8")
        for folder, newline in (("lf", "\n"), ("crlf", "\r\n")):
            (tmp_path / folder).mkdir(exist_ok=True)
            (tmp_path / folder / f"{name}.py").write_text(text, encoding="utf-8", newline=newline)
    assert judge_config.hash_sources(tmp_path / "lf") == judge_config.RULES_VERSION
    assert judge_config.hash_sources(tmp_path / "crlf") == judge_config.RULES_VERSION
    with (tmp_path / "lf" / "units.py").open("a", encoding="utf-8") as file:
        file.write("X = 1\n")
    assert judge_config.hash_sources(tmp_path / "lf") != judge_config.RULES_VERSION


# Kho


def test_old_store_gains_the_new_tables(tmp_path: Path) -> None:
    store = Store(tmp_path / "cu.db")
    store.rows("DROP TABLE jobs")
    store.rows("DROP TABLE llm_spend")
    store.close()
    client = open_app(Settings(db=str(tmp_path / "cu.db"), today=date(2027, 1, 5)))
    client.post("/api/demo/reset")
    assert scan(client)["alerts"]
    assert client.get("/api/jobs").json() == []


def test_nested_transaction_is_saved_or_dropped_as_a_whole() -> None:
    store = Store(":memory:")
    with pytest.raises(StoreError), store.transaction() as db:
        db.execute("INSERT INTO chat_runs (payload) VALUES ('ngoài')")
        store.save_chat_run("trong")
        raise StoreError("hỏng giữa chừng")
    assert store.list_chat_runs() == []
