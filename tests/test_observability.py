"""Trace Langfuse: đủ bước, không mang nội dung tài liệu ra ngoài và không đổi kết quả nghiệp vụ.

Không test nào gọi LLM hay Langfuse thật. Test cần gói `langfuse` tự bỏ qua khi máy chưa cài.
"""

import gzip
import json
import logging
import socket
import sqlite3
import sys
import threading
import time
import uuid
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from importlib.util import find_spec
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx2
import pytest
from fastapi.testclient import TestClient

from knowledgeguard import observability
from knowledgeguard.api import create_app
from knowledgeguard.llm_judge import API_KEY_ENV, AnthropicClient, JudgeError, LLMReply, LLMRequest, complete
from knowledgeguard.outbound import OutboundPolicy
from knowledgeguard.settings import Settings, SettingsError
from knowledgeguard.store import Store

DATA = Path(__file__).parents[1] / "data"
UPDATE = DATA / "updates/dev/HR-02.md"
USER = "Phòng Nhân sự"
HR = {"X-KG-User": quote(USER), "X-KG-Role": "hr"}
SECRET_KEY = "sk-lf-bi-mat-cua-du-an"
SENSITIVE = "lương của Nguyễn Thị Lan là 90 triệu, trích HR-02"
needs_langfuse = pytest.mark.skipif(find_spec("langfuse") is None, reason="chưa cài gói langfuse")


def keys(base_url: str = "http://127.0.0.1:9") -> dict[str, str]:
    """SDK dùng lại bộ gửi cũ khi trùng Public Key, nên mỗi lần bật trong test cần một khóa khác."""
    return {
        "LANGFUSE_PUBLIC_KEY": f"pk-lf-{uuid.uuid4()}",
        "LANGFUSE_SECRET_KEY": SECRET_KEY,
        "LANGFUSE_BASE_URL": base_url,
    }


@pytest.fixture(autouse=True)
def clean_state(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    names = (*observability.KEYS, "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "AWS_BEARER_TOKEN_BEDROCK")
    for name in (*names, "KG_LLM", "KG_LLM_MODEL", "OTEL_SDK_DISABLED", "LANGFUSE_TRACING_ENABLED"):
        monkeypatch.delenv(name, raising=False)
    yield
    observability.stop()


class ScriptedLLM:
    """LLM giả: xin thêm ngữ cảnh một lần, rồi xin xác minh. Lý do chép lại nguyên văn tài liệu."""

    model = "gpt-6.2-sol"
    max_tokens = 1_000

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls = 0

    def complete(self, request: LLMRequest) -> LLMReply:
        self.calls += 1
        if self.error:
            raise self.error
        if request.schema.__name__ == "_Reply":
            return LLMReply(json.dumps({"answer": SENSITIVE, "cited": [1]}), 900, 40)
        blocks = json.loads(request.user.split("<du_lieu>")[1].split("</du_lieu>")[0])
        quotes = {block["vai_tro"]: block["nguyen_van"] for block in blocks}
        answer = {
            "source_quote": quotes["nguon_chuan"],
            "target_quote": quotes["doan_can_kiem_tra"],
            "reason": f"{SENSITIVE}. {quotes['doan_can_kiem_tra']}",
            "label": "NEEDS_REVIEW",
            "proposed_text": None,
            "question": "Áp dụng cho ai?",
            "ask": "target_owner",
        }
        if request.schema.__name__ == "AgentAnswer":
            answer["context_query"] = None if "ngu_canh" in quotes else "phạm vi áp dụng"
        return LLMReply(json.dumps(answer), 1_200, 80)


@contextmanager
def running(db: Path, llm: ScriptedLLM | None = None, **settings: Any) -> Iterator[TestClient]:
    judge = "llm" if llm else "rules"
    limits = {"max_calls": 1_000, "max_usd": 100.0}
    outbound = OutboundPolicy(frozenset({"anthropic"})) if llm else OutboundPolicy()
    config = Settings(
        db=str(db), today=date(2027, 1, 5), judge=judge, outbound=outbound, **limits, **settings
    )
    with TestClient(create_app(config, llm), headers=HR) as client:
        assert client.post("/api/demo/reset").status_code == 200
        yield client


def upload_and_scan(client: TestClient) -> dict:
    files = {"file": (UPDATE.name, UPDATE.read_bytes(), "text/markdown")}
    assert client.post("/api/documents", files=files, data={"authoritative": "true"}).status_code == 200
    response = client.post("/api/scans", json={"doc_id": "HR-02", "as_of": "2027-01-04"})
    assert response.status_code == 200
    return {key: value for key, value in response.json().items() if key != "duration_ms"}


@pytest.fixture
def memory(caplog: pytest.LogCaptureFixture) -> Iterator[Any]:
    """Bật trace với bộ thu trong bộ nhớ. Trường nào bị từ chối trong lúc chạy cũng làm test hỏng."""
    pytest.importorskip("langfuse")
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exporter = InMemorySpanExporter()
    observability.start(keys(), exporter)
    with caplog.at_level(logging.WARNING, "knowledgeguard.observability"):
        yield exporter
    assert [record.getMessage() for record in caplog.records if record.name == observability.__name__] == []


def finished(memory: Any) -> list[Any]:
    observability.stop()  # gửi nốt phần còn trong hàng đợi
    return list(memory.get_finished_spans())


def metadata(span: Any) -> dict[str, Any]:
    prefix = "langfuse.observation.metadata."
    found = span.attributes.items()
    return {key.removeprefix(prefix): json.loads(value) for key, value in found if key.startswith(prefix)}


def paths(spans: list[Any]) -> Counter[str]:
    """Đường đi từ gốc tới từng bước, ví dụ `kg.api.scan > kg.scan > kg.search`."""
    known = {span.context.span_id: span for span in spans}

    def path(span: Any) -> str:
        if span.parent is None:
            return span.name
        return f"{path(known[span.parent.span_id])} > {span.name}"

    return Counter(map(path, spans))


def forbidden_texts() -> set[str]:
    """Mọi dòng, tên, mã và tên file của tài liệu dev, cùng người dùng, khóa và nội dung của LLM giả."""
    found = {USER, HR["X-KG-User"], SECRET_KEY, SENSITIVE, "Nguyễn Thị Lan", "90 triệu", "phạm vi áp dụng"}
    for path in [*(DATA / "docs/dev").iterdir(), UPDATE]:
        found |= {path.name, path.stem}
        for line in path.read_text(encoding="utf-8").splitlines():
            text = line.partition(":")[2] if line.partition(":")[0] in ("id", "title", "owner") else line
            text = text.strip(" #-\"'")
            found |= {text} if len(text) >= 5 else set()
            found |= {part.strip() for part in text.split(". ") if len(part.strip()) >= 12}
    return found - {"status: published", "status: archived"}


def leaks(payload: bytes) -> list[str]:
    text = payload.decode("utf-8", errors="ignore")
    return sorted(t for t in forbidden_texts() if t in text or json.dumps(t)[1:-1] in text)


def wire(spans: list[Any]) -> bytes:
    """Đúng các byte mà bộ gửi OTLP đưa lên mạng, gồm cả sự kiện, trạng thái và resource."""
    from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans

    return encode_spans(spans).SerializeToString()


def test_leak_check_can_find_document_text() -> None:
    line = "Nhân viên chính thức khối văn phòng Hà Nội"
    assert line in UPDATE.read_text(encoding="utf-8")
    sentence = next(text for text in forbidden_texts() if line in text)
    assert leaks(sentence.encode()) and leaks(json.dumps(sentence).encode()) and leaks(b"HR-02")
    assert leaks(b"kg.api.scan NEEDS_REVIEW gpt-6.2-sol") == []


@needs_langfuse
def test_scan_trace_has_every_step_in_one_tree(memory: Any, tmp_path: Path) -> None:
    db, llm = tmp_path / "kho.db", ScriptedLLM()
    with running(db, llm) as client:
        result = upload_and_scan(client)
        spans = finished(memory)
    found = paths(spans)
    investigate = "kg.api.scan > kg.scan > kg.investigate"
    assert {
        "kg.api.upload",
        "kg.api.upload > kg.parse",
        "kg.api.upload > kg.diff",
        "kg.api.scan",
        "kg.api.scan > kg.index",
        "kg.api.scan > kg.scan",
        "kg.api.scan > kg.scan > kg.diff",
        "kg.api.scan > kg.scan > kg.search",
        investigate,
        f"{investigate} > kg.context",
        f"{investigate} > kg.context > kg.search",
        f"{investigate} > kg.judge_completion",
        f"{investigate} > kg.verify",
    } <= found.keys()
    assert found["kg.api.upload"] == found["kg.api.scan"] == 1
    assert found[f"{investigate} > kg.judge_completion"] == llm.calls > 1
    roots = {span.name: span for span in spans if span.parent is None}
    assert roots.keys() == {"kg.api.upload", "kg.api.scan"}, "mỗi thao tác API có đúng một trace"

    by_name = {span.name: span for span in spans}
    scan = metadata(by_name["kg.scan"])
    assert (scan["alerts"], scan["unchecked"]) == (len(result["alerts"]), len(result["unchecked"]))
    assert (scan["judge"], scan["status"], scan["cost_usd"]) == ("llm", "ok", result["cost_usd"])
    investigated = [metadata(span) for span in spans if span.name == "kg.investigate"]
    assert {(item["label"], item["context_rounds"]) for item in investigated} == {("NEEDS_REVIEW", 1)}
    call = by_name["kg.judge_completion"].attributes
    assert call["langfuse.observation.type"] == "generation"
    assert call["langfuse.observation.model.name"] == "gpt-6.2-sol"
    assert json.loads(call["langfuse.observation.usage_details"]) == {"input": 1_200, "output": 80}
    assert json.loads(call["langfuse.observation.cost_details"])["total"] == pytest.approx(0.0032)

    with sqlite3.connect(db) as store:
        rows = store.execute("SELECT kind, trace_id FROM runs JOIN run_traces ON id = run_id").fetchall()
    store.close()
    assert rows == [("scan", f"{roots['kg.api.scan'].context.trace_id:032x}")]


@needs_langfuse
@pytest.mark.parametrize("error", [None, JudgeError(SENSITIVE), RuntimeError(SENSITIVE)])
def test_nothing_from_documents_or_errors_leaves_the_machine(
    memory: Any, tmp_path: Path, error: Exception | None
) -> None:
    if error:
        error.__cause__ = ValueError(UPDATE.read_text(encoding="utf-8"))
    with running(tmp_path / "kho.db", ScriptedLLM(error)) as client:
        if isinstance(error, RuntimeError):
            with pytest.raises(RuntimeError):  # lỗi ngoài dự kiến làm hỏng cả yêu cầu
                upload_and_scan(client)
        else:
            upload_and_scan(client)
            client.post("/api/chat/runs", json={"as_of": "2027-01-04", "stage": "before"})
            client.post("/api/audits", json={"as_of": "2027-01-04"})
        spans = finished(memory)
    assert leaks(wire(spans)) == []
    allowed = observability._ATTRIBUTES
    assert all(allowed.issuperset(span.attributes) for span in spans)
    assert not any(span.events or span.links or span.status.description for span in spans)
    failed = [span for span in spans if span.name == "kg.judge_completion" and "error_type" in metadata(span)]
    if error is None:
        assert {"kg.chat_completion", "kg.audit"} <= {span.name for span in spans} and not failed
    else:
        assert failed
        assert metadata(failed[0]) == {"error_type": type(error).__name__, "cause_type": "ValueError"}
        assert failed[0].attributes["langfuse.observation.level"] == "ERROR"


@needs_langfuse
@pytest.mark.parametrize("llm", [None, ScriptedLLM, lambda: ScriptedLLM(JudgeError(SENSITIVE))])
def test_scan_result_is_the_same_with_and_without_tracing(
    llm: Callable[[], ScriptedLLM] | None, tmp_path: Path, request: pytest.FixtureRequest
) -> None:
    results, calls = [], []
    for name in ("tắt", "bật"):
        client_llm = llm() if llm else None
        if name == "bật":
            memory = request.getfixturevalue("memory")
        with running(tmp_path / f"{name}.db", client_llm) as client:
            results.append(upload_and_scan(client))
        calls.append(client_llm.calls if client_llm else 0)
    assert memory.get_finished_spans()
    assert results[0] == results[1] and results[0]["alerts"]
    assert calls[0] == calls[1]


@needs_langfuse
def test_cached_answers_are_counted_and_make_no_new_llm_step(memory: Any, tmp_path: Path) -> None:
    llm = ScriptedLLM()
    with running(tmp_path / "kho.db", llm) as client:
        upload_and_scan(client)
        calls = llm.calls
        client.post("/api/scans", json={"doc_id": "HR-02", "as_of": "2027-01-04"})
        spans = finished(memory)
    assert llm.calls == calls
    assert sum(span.name == "kg.judge_completion" for span in spans) == calls
    assert sum(metadata(span).get("cache_hits", 0) for span in spans) == calls


@needs_langfuse
def test_reading_pages_and_reloading_the_demo_leave_no_trace(memory: Any, tmp_path: Path) -> None:
    with running(tmp_path / "kho.db") as client:
        assert client.get("/api/alerts").status_code == client.get("/api/overview").status_code == 200
        assert finished(memory) == []


@needs_langfuse
def test_fields_outside_the_list_never_reach_the_sdk(caplog: pytest.LogCaptureFixture) -> None:
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    memory = InMemorySpanExporter()
    observability.start(keys(), memory)
    with observability.span("kg.api.scan", doc_id="HR-02", alerts=2) as step:
        step.note(label=SENSITIVE, judge="HR-02", chunks="HR-02", problems=912_345_678, cost_usd=float("nan"))
        step.note(error_type=SENSITIVE, input=SENSITIVE, unchecked=True)
        with observability.generation("kg.judge_completion", model="HR-02"), observability.span(SENSITIVE):
            pass
    spans = finished(memory)
    assert [span.name for span in spans] == ["kg.judge_completion", "kg.api.scan"]
    assert metadata(spans[1]) == {"alerts": 2}
    assert leaks(wire(spans)) == [] and leaks(caplog.text.encode()) == []


@needs_langfuse
def test_spans_carrying_anything_else_are_dropped_before_sending() -> None:
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    memory = InMemorySpanExporter()
    observability.start(keys(), memory)
    client, tracer = observability._client, observability._provider.get_tracer("openai")
    with observability.span("kg.api.scan"):
        with client.start_as_current_observation(name="kg.parse", input=SENSITIVE):
            pass
        with pytest.raises(ValueError), client.start_as_current_observation(name="kg.diff"):
            raise ValueError(SENSITIVE)
        with tracer.start_as_current_span("chat", attributes={"gen_ai.prompt": SENSITIVE}):
            pass
    assert [span.name for span in finished(memory)] == ["kg.api.scan"]


@needs_langfuse
def test_llm_sdk_adds_no_step_and_no_trace_header(monkeypatch: pytest.MonkeyPatch, memory: Any) -> None:
    """Bộ nối thật với mạng giả. Mã trace không được đi theo yêu cầu tới nhà cung cấp LLM."""
    from pydantic import BaseModel

    class Empty(BaseModel):
        pass

    sent: list[httpx2.Request] = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(401, json={"error": {"type": "authentication_error", "message": SENSITIVE}})

    monkeypatch.setenv(API_KEY_ENV, "sk-ant-giả".encode().hex())
    llm = AnthropicClient(http_client=httpx2.Client(transport=httpx2.MockTransport(respond)))
    with pytest.raises(JudgeError), observability.span("kg.api.scan"):
        complete("kg.judge_completion", llm, LLMRequest(SENSITIVE, SENSITIVE, Empty, 5))
    spans = finished(memory)
    assert [span.name for span in spans] == ["kg.judge_completion", "kg.api.scan"] and leaks(
        wire(spans)
    ) == []
    assert sent and not {"traceparent", "tracestate", "baggage"} & set(sent[0].headers)


class Receiver(BaseHTTPRequestHandler):
    """Máy chủ Langfuse giả chạy trên chính máy này."""

    bodies: list[bytes]

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.bodies.append(gzip.decompress(body) if self.headers.get("Content-Encoding") == "gzip" else body)
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args: object) -> None: ...


@needs_langfuse
def test_startup_setting_sends_clean_bytes_to_the_chosen_server(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

    monkeypatch.setattr(Receiver, "bodies", [], raising=False)
    monkeypatch.setenv("OTEL_RESOURCE_ATTRIBUTES", f"owner={quote(SENSITIVE)}")
    with HTTPServer(("127.0.0.1", 0), Receiver) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        for name, value in keys(f"http://127.0.0.1:{server.server_port}").items():
            monkeypatch.setenv(name, value)
        with running(tmp_path / "kho.db", ScriptedLLM(JudgeError(SENSITIVE)), langfuse=True) as client:
            upload_and_scan(client)
        server.shutdown()
    names = {
        span.name
        for body in Receiver.bodies
        for resource in ExportTraceServiceRequest.FromString(body).resource_spans
        for scope in resource.scope_spans
        for span in scope.spans
    }
    assert {"kg.api.scan", "kg.judge_completion"} <= names
    assert leaks(b"".join(Receiver.bodies)) == []


@needs_langfuse
@pytest.mark.parametrize("is_hanging", [True, False])
def test_dead_langfuse_changes_nothing_and_does_not_hang(
    is_hanging: bool, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(observability, "STOP_SECONDS", 1.0)
    plain, traced = ScriptedLLM(), ScriptedLLM()
    with running(tmp_path / "tắt.db", plain) as client:
        expected = upload_and_scan(client)
    with socket.socket() as silent:  # nhận kết nối nhưng không bao giờ trả lời
        silent.bind(("127.0.0.1", 0))
        if is_hanging:
            silent.listen()
        for name, value in keys(f"http://127.0.0.1:{silent.getsockname()[1]}").items():
            monkeypatch.setenv(name, value)
        with running(tmp_path / "bật.db", traced, langfuse=True) as client:
            assert upload_and_scan(client) == expected
            closing = time.monotonic()
        assert time.monotonic() - closing < 3
    assert traced.calls == plain.calls


def test_broken_sdk_loses_the_trace_but_not_the_scan(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    class Broken:
        def __getattr__(self, name: str) -> Any:
            raise RuntimeError(SENSITIVE)

    class BreaksLater:
        """Mở bước được, sau đó mọi lệnh gọi đều hỏng."""

        def start_as_current_observation(self, **_: object) -> Any:
            return self

        def __enter__(self) -> Broken:
            return Broken()

        def __exit__(self, *_: object) -> None:
            raise RuntimeError(SENSITIVE)

    results = []
    for number, client_in_use in enumerate((None, Broken(), BreaksLater())):
        with running(tmp_path / f"{number}.db", llm := ScriptedLLM()) as client:
            monkeypatch.setattr(observability, "_client", client_in_use)
            results.append((upload_and_scan(client), llm.calls))
            monkeypatch.setattr(observability, "_client", None)
    assert results[0] == results[1] == results[2]


def test_tracing_is_off_by_default_and_refuses_other_values() -> None:
    assert Settings.from_env({}).langfuse is Settings.from_env({"KG_LANGFUSE": "off"}).langfuse is False
    assert Settings.from_env({"KG_LANGFUSE": "on"}).langfuse is True
    with pytest.raises(SettingsError, match="KG_LANGFUSE"):
        Settings.from_env({"KG_LANGFUSE": "true"})


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"LANGFUSE_PUBLIC_KEY": ""}, "LANGFUSE_PUBLIC_KEY"),
        ({"LANGFUSE_SECRET_KEY": " "}, "LANGFUSE_SECRET_KEY"),
        ({"LANGFUSE_BASE_URL": ""}, "LANGFUSE_BASE_URL"),
        ({"LANGFUSE_PUBLIC_KEY": SECRET_KEY}, "Đổi chỗ hai khóa"),
        ({"LANGFUSE_BASE_URL": "https://cloud.langfuse.com/project/abc"}, "địa chỉ máy chủ"),
        ({"LANGFUSE_BASE_URL": "cloud.langfuse.com"}, "địa chỉ máy chủ"),
        ({"OTEL_SDK_DISABLED": "true"}, "OTEL_SDK_DISABLED"),
    ],
)
def test_incomplete_setup_stops_startup(
    changes: dict[str, str], message: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for name, value in (keys() | changes).items():
        monkeypatch.setenv(name, value)
    with pytest.raises(SettingsError, match=message) as caught:
        create_app(Settings(db=str(tmp_path / "kho.db"), langfuse=True))
    assert SECRET_KEY not in str(caught.value)


def test_missing_package_stops_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "langfuse", None)
    with pytest.raises(SettingsError, match=r"\[tracing\]"):
        observability.start(keys())


def test_store_from_before_tracing_still_opens_and_records_runs(tmp_path: Path) -> None:
    path = tmp_path / "cũ.db"
    Store(path).close()
    with sqlite3.connect(path) as old:
        old.execute("DROP TABLE run_traces")
    old.close()
    store = Store(path)
    store.record_run("scan", "rules", 5, None, "ok")
    assert [run.kind for run in store.list_runs()] == ["scan"]
    assert store._rows("SELECT * FROM run_traces") == []
    store.close()
