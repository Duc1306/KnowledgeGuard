import json
import time
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import date
from itertools import product
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from knowledgeguard.api import create_app
from knowledgeguard.llm_judge import LLMReply, LLMRequest
from knowledgeguard.outbound import OutboundPolicy
from knowledgeguard.settings import Settings, SettingsError

DATA = Path(__file__).parents[1] / "data"
AFTER = "2027-01-04"
HR = {"X-KG-User": quote("Phòng Nhân sự"), "X-KG-Role": "hr"}
OWNER = {"X-KG-User": quote("Chủ tài liệu Handbook"), "X-KG-Role": "doc_owner"}
EVERYONE = "hr, doc_owner, ai_team, staff"
STAFF = {"X-KG-User": quote("Nhân viên"), "X-KG-Role": "staff"}
AI_TEAM = {"X-KG-User": "ai", "X-KG-Role": "ai_team"}
SECRET = "được làm tại nhà tối đa 3 ngày/tuần"
ALLOWED = OutboundPolicy(frozenset({"anthropic"}))


@pytest.fixture(autouse=True)
def no_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    keys = ("ANTHROPIC_API_KEY", "AWS_BEARER_TOKEN_BEDROCK", "OPENAI_API_KEY")
    for name in (*keys, "KG_LLM", "KG_LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(db=str(tmp_path / "demo.db"), today=date(2027, 1, 5))


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings), headers=HR) as client:
        assert client.post("/api/demo/reset").json() == {"documents": 15}
        yield client


def upload(client: TestClient, path: Path, authoritative: bool = False, **kwargs: object):  # noqa: ANN201
    files = {"file": (path.name, path.read_bytes(), "text/markdown")}
    data = {"authoritative": str(authoritative).lower()}
    return client.post("/api/documents", files=files, data=data, **kwargs)


def upload_text(client: TestClient, text: str, name: str = "x.md", **kwargs: object):  # noqa: ANN201
    return client.post("/api/documents", files={"file": (name, text.encode(), "text/markdown")}, **kwargs)


def scan(client: TestClient, as_of: str = AFTER) -> dict:
    upload(client, DATA / "updates/dev/HR-02.md", authoritative=True)
    response = client.post("/api/scans", json={"doc_id": "HR-02", "as_of": as_of})
    assert response.status_code == 200
    return response.json()


def by_target(alerts: list[dict]) -> dict[str, dict]:
    return {alert["target"]["doc_id"]: alert for alert in alerts}


def restrict_faq(client: TestClient) -> None:
    """Thêm bản FAQ-HN chỉ HR được xem, trước khi quét."""
    text = (DATA / "docs/dev/FAQ-HN.md").read_text(encoding="utf-8")
    text = text.replace("version: v2", "version: v2b\nvisible_to: hr")
    assert upload_text(client, text).status_code == 200


def markdown(
    doc_id: str, clauses: dict[str, str], version: str = "v1", starts: str = "2026-01-01", **fields: str
) -> str:
    """File tải lên. Khóa của `clauses` là tiêu đề mục."""
    meta = {
        "id": doc_id,
        "version": version,
        "title": f"Tài liệu {doc_id}",
        "owner": f"Chủ {doc_id}",
        "status": "published",
        "effective_from": starts,
        "effective_to": "",
        "supersedes": "",
        **fields,
    }
    head = "\n".join(f"{key}: {value}" for key, value in meta.items())
    body = "\n\n".join(f"## {heading}\n\n{quote}" for heading, quote in clauses.items())
    return f"---\n{head}\n---\n\n{body}\n"


def remote(days: int) -> str:
    return f"Nhân viên chính thức khối văn phòng Hà Nội được làm việc từ xa tối đa {days} ngày/tuần."


def add(client: TestClient, *texts: str) -> None:
    for text in texts:
        assert upload_text(client, text).status_code == 200


def scan_policy(client: TestClient, doc_id: str = "P-02", **kwargs: object) -> dict:
    response = client.post("/api/scans", json={"doc_id": doc_id, "as_of": AFTER}, **kwargs)
    assert response.status_code == 200, response.text
    return response.json()


def new_policy(**fields: str) -> str:
    return markdown("P-02", {"Mục 1. Hạn mức": remote(1)}, starts="2027-01-01", supersedes="P-01", **fields)


@pytest.fixture
def empty(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings), headers=HR) as client:
        yield client


def error(response) -> tuple[int, str]:  # noqa: ANN001
    body = response.json()
    assert set(body) == {"error"} and body["error"]["message"]
    return response.status_code, body["error"]["code"]


def test_health_names_the_active_modes(client: TestClient) -> None:
    assert client.get("/api/health").json() == {
        "status": "ok",
        "auth": "demo",
        "needs_first_account": False,
        "judge": "rules",
        "retrieval": "keyword",
        "llm_configured": False,
        "outbound": False,
        "draft_folder": False,
        "today": "2027-01-05",
    }


def test_choosing_llm_without_a_key_stops_startup(tmp_path: Path) -> None:
    with pytest.raises(SettingsError, match="ANTHROPIC_API_KEY"):
        create_app(Settings(db=str(tmp_path / "x.db"), judge="llm", outbound=ALLOWED))


@pytest.mark.parametrize(
    "env", [{"KG_JUDGE": "gpt"}, {"KG_EMBEDDINGS": "yes"}, {"KG_TODAY": "04/01/2027"}, {"KG_MAX_USD": "-1"}]
)
def test_invalid_environment_is_refused(env: dict[str, str]) -> None:
    with pytest.raises(SettingsError):
        Settings.from_env(env)


def test_full_story_from_upload_to_resolved(client: TestClient) -> None:
    uploaded = upload(client, DATA / "updates/dev/HR-02.md", authoritative=True).json()
    assert (uploaded["kind"], uploaded["changed_clauses"]) == ("new", ["Mục 1", "Mục 2.1"])
    result = scan(client)
    alert = by_target(result["alerts"])["HB-04"]
    assert (alert["label"], alert["due_on"], alert["can_approve"]) == ("STALE", "2027-01-11", True)
    assert alert["superseded"]["chunk_id"] == "HR-01@v1#Mục 2"
    url = f"/api/alerts/{alert['alert_id']}"

    evaluation = client.post(f"{url}/evaluate", json={"as_of": "2026-12-23"}).json()
    assert (evaluation["label"], evaluation["source"]["doc_id"]) == ("COMPATIBLE", "HR-01")
    assert evaluation["upcoming"]

    original = client.get("/api/documents/HB-04/versions/v3").json()
    decided = client.post(
        f"{url}/decisions", json={"decision": "approve", "note": "ổn"}, headers=OWNER
    ).json()
    assert decided["status"] == "approved"
    assert [(d["decision"], d["decided_by"]) for d in decided["decisions"]] == [
        ("approve", "Chủ tài liệu Handbook")
    ]
    assert client.get("/api/documents/HB-04/versions/v3").json() == original

    assert upload(client, DATA / "fixes/dev/HB-04.md").json()["kind"] == "new_version"
    rescanned = client.post("/api/rescans", json={"doc_id": "HB-04", "as_of": AFTER}).json()
    assert [a["alert_id"] for a in rescanned["resolved"]] == [alert["alert_id"]]
    assert rescanned["remaining"] == []
    assert client.get(url).json()["status"] == "resolved"
    waiting = by_target(client.get("/api/alerts", params={"status": "pending"}).json())
    assert set(waiting) == {"FAQ-HN", "OB-REMOTE"}


def test_uploading_twice_is_unchanged_and_same_version_with_new_text_conflicts(client: TestClient) -> None:
    path = DATA / "fixes/dev/HB-04.md"
    upload(client, path)

    again = upload(client, path).json()
    assert (again["kind"], again["changed_clauses"]) == ("unchanged", [])
    edited = path.read_text(encoding="utf-8").replace("1 ngày/tuần", "5 ngày/tuần")
    assert error(upload_text(client, edited)) == (409, "version_conflict")


def test_deciding_twice_records_one_decision(client: TestClient) -> None:
    alert = scan(client)["alerts"][0]
    url = f"/api/alerts/{alert['alert_id']}/decisions"
    for _ in range(2):
        decided = client.post(url, json={"decision": "verify", "note": ""}).json()

    assert (decided["status"], len(decided["decisions"])) == ("verifying", 1)


def test_fix_changes_only_the_quoted_passage(client: TestClient) -> None:
    alert = by_target(scan(client)["alerts"])["HB-04"]

    response = client.get(f"/api/alerts/{alert['alert_id']}/fix")

    original = (DATA / "docs/dev/HB-04.md").read_text(encoding="utf-8")
    expected = original.replace("tối đa 2 ngày/tuần", "tối đa 1 ngày/tuần")
    expected = expected.replace("version: v3", "version: v4")
    assert response.text == expected.replace("effective_from: 2025-01-01", "effective_from: 2027-01-01")
    assert "HB-04.md" in response.headers["content-disposition"]


def test_downloaded_fix_uploads_as_is_and_resolves_the_alert(client: TestClient) -> None:
    alert = by_target(scan(client)["alerts"])["HB-04"]
    url = f"/api/alerts/{alert['alert_id']}/fix"

    assert upload_text(client, client.get(url).text).json()["kind"] == "new_version"

    rescanned = client.post("/api/rescans", json={"doc_id": "HB-04", "as_of": AFTER}).json()
    assert [a["alert_id"] for a in rescanned["resolved"]] == [alert["alert_id"]]
    assert error(client.get(url)) == (409, "version_conflict")


def test_alert_without_a_proposal_has_no_fix(client: TestClient) -> None:
    alert = by_target(scan(client)["alerts"])["OB-REMOTE"]

    assert error(client.get(f"/api/alerts/{alert['alert_id']}/fix")) == (404, "not_found")


def test_hidden_document_never_leaks(client: TestClient) -> None:
    restrict_faq(client)
    alert = by_target(scan(client)["alerts"])["FAQ-HN"]
    assert SECRET in alert["target"]["quote"]
    url = f"/api/alerts/{alert['alert_id']}"

    seen = client.get(url, headers=OWNER)
    assert seen.json()["hidden"] is True
    assert seen.json()["target"]["owner"] == "Hành chính Hà Nội"
    assert (seen.json()["source"]["quote"], seen.json()["reason"]) == (None, None)
    client.post("/api/chat/runs", json={"as_of": AFTER, "stage": "before"})
    scanned = client.post("/api/scans", json={"doc_id": "HR-02", "as_of": AFTER}, headers=OWNER)
    responses = [
        seen,
        scanned,
        client.get("/api/alerts", headers=OWNER),
        client.get("/api/documents", headers=OWNER),
        client.get("/api/chat/runs", headers=OWNER),
    ]
    for response in responses:
        assert response.status_code == 200
        assert "3 ngày/tuần" not in response.text
        assert "Tôi được làm tại nhà mấy ngày?" not in response.text
    for refused in (
        client.get("/api/documents/FAQ-HN/versions/v2b", headers=OWNER),
        client.get(f"{url}/fix", headers=OWNER),
        client.post(f"{url}/evaluate", json={"as_of": AFTER}, headers=OWNER),
        client.post(f"{url}/decisions", json={"decision": "approve"}, headers=OWNER),
        client.post("/api/scans", json={"doc_id": "FAQ-HN", "as_of": AFTER}, headers=OWNER),
        client.post("/api/rescans", json={"doc_id": "FAQ-HN", "as_of": AFTER}, headers=OWNER),
        upload(client, DATA / "fixes/dev/FAQ-HN.md", headers=OWNER),
    ):
        assert error(refused) == (403, "forbidden")


@pytest.mark.parametrize("headers", [STAFF, AI_TEAM, {**OWNER, "X-KG-User": ""}])
def test_only_named_owners_and_hr_decide(client: TestClient, headers: dict[str, str]) -> None:
    alert = scan(client)["alerts"][0]

    response = client.post(
        f"/api/alerts/{alert['alert_id']}/decisions", json={"decision": "approve"}, headers=headers
    )

    assert error(response) == (403, "forbidden")
    assert client.get(f"/api/alerts/{alert['alert_id']}").json()["status"] == "pending"


def test_staff_cannot_upload_and_ai_team_cannot_confirm_a_standard(client: TestClient) -> None:
    path = DATA / "updates/dev/HR-02.md"

    assert error(upload(client, path, headers=STAFF)) == (403, "forbidden")
    assert error(upload(client, path, authoritative=True, headers=AI_TEAM)) == (403, "forbidden")


def test_unknown_role_is_refused(client: TestClient) -> None:
    assert error(client.get("/api/documents", headers={"X-KG-Role": "admin"})) == (403, "forbidden")


@pytest.mark.parametrize(
    ("name", "text"),
    [("a.pdf", "%PDF"), ("a.exe", "x"), ("a.md", "không có frontmatter"), ("a.md", "x" * 2_000_000)],
)
def test_bad_upload_is_refused_without_leaking_paths(client: TestClient, name: str, text: str) -> None:
    response = upload_text(client, text, name)

    assert error(response) == (400, "invalid_document")
    assert "Temp" not in response.text and "upload.md" not in response.text


def test_client_file_name_is_never_used_as_a_path(client: TestClient, tmp_path: Path) -> None:
    text = (DATA / "fixes/dev/HB-04.md").read_text(encoding="utf-8")

    assert upload_text(client, text, f"{tmp_path}/../../evil.md").status_code == 200
    assert not list(tmp_path.parent.rglob("evil.md"))


def test_errors_follow_the_contract(client: TestClient) -> None:
    assert error(client.get("/api/alerts/KG-X")) == (404, "not_found")
    assert error(client.get("/api/nothing")) == (404, "not_found")
    assert error(client.post("/api/scans", json={"doc_id": "X", "as_of": AFTER})) == (404, "not_found")
    assert error(client.post("/api/scans", json={"doc_id": "HR-01", "as_of": AFTER})) == (
        400,
        "invalid_document",
    )
    assert error(client.post("/api/scans", json={"doc_id": "HR-01", "as_of": "mai"})) == (
        422,
        "invalid_request",
    )


def test_chat_without_a_key_returns_passages_and_a_clear_error(client: TestClient) -> None:
    run = client.post("/api/chat/runs", json={"as_of": AFTER, "stage": "before"}).json()

    assert (run["stage"], run["model"], len(run["answers"])) == ("before", None, 4)
    assert all(a["answer"] is None and a["error"] and a["retrieved"] for a in run["answers"])
    assert client.get("/api/chat/runs").json() == [run]


def test_overdue_alert_moves_to_the_policy_owner(settings: Settings) -> None:
    late = Settings(db=settings.db, today=date(2027, 1, 12))
    with TestClient(create_app(late), headers=HR) as client:
        client.post("/api/demo/reset")
        alert = by_target(scan(client)["alerts"])["HB-04"]

    assert (alert["overdue"], alert["assignee"]) == (True, "Phòng Nhân sự")


def test_reset_refuses_a_store_that_is_not_the_demo(settings: Settings) -> None:
    with TestClient(create_app(settings), headers=HR) as client:
        upload(client, DATA / "docs/dev/HB-04.md")

        assert error(client.post("/api/demo/reset")) == (403, "forbidden")
        assert [doc["doc_id"] for doc in client.get("/api/documents").json()] == ["HB-04"]


def test_other_sites_get_no_cors_permission(client: TestClient) -> None:
    response = client.get("/api/health", headers={"Origin": "https://evil.example"})

    assert "access-control-allow-origin" not in response.headers


def test_fix_never_shows_a_newer_version_the_viewer_cannot_read(empty: TestClient) -> None:
    handbook = "Chủ tài liệu Handbook"
    faq = markdown("FAQ", {"Câu 1. Remote": remote(2)}, owner=handbook)
    add(empty, markdown("P-01", {"Mục 1. Hạn mức": remote(2)}), faq)
    upload_text(empty, new_policy(), data={"authoritative": "true"})
    [alert] = scan_policy(empty)["alerts"]
    url = f"/api/alerts/{alert['alert_id']}/fix"
    assert empty.get(url, headers=OWNER).status_code == 200
    restricted = {"Câu 1. Remote": remote(2), "Câu 2. Lương": "Lương giám đốc 900 triệu."}
    add(empty, markdown("FAQ", restricted, "v2", visible_to="hr", owner=handbook))

    refused = empty.get(url, headers=OWNER)

    assert error(refused) == (403, "forbidden")
    assert "900 triệu" not in refused.text
    assert "900 triệu" in empty.get(url).text


@pytest.mark.parametrize("headers", [STAFF, AI_TEAM])
def test_only_owners_and_hr_download_a_fix(client: TestClient, headers: dict[str, str]) -> None:
    alert = by_target(scan(client)["alerts"])["HB-04"]

    response = client.get(f"/api/alerts/{alert['alert_id']}/fix", headers=headers)

    assert error(response) == (403, "forbidden")


def test_hidden_passage_shows_only_the_document_and_its_owner(empty: TestClient) -> None:
    secret = "Giám đốc được thưởng 900 triệu"
    add(
        empty,
        markdown("P-01", {"Mục 1. Hạn mức": remote(2)}),
        new_policy(),
        markdown("BOD", {secret: remote(3)}, visible_to="hr"),
    )
    [alert] = scan_policy(empty)["alerts"]
    assert secret in alert["target"]["chunk_id"]

    listed = empty.get("/api/alerts", headers=STAFF)
    scanned = empty.post("/api/scans", json={"doc_id": "P-02", "as_of": AFTER}, headers=AI_TEAM)

    [seen] = listed.json()
    shown = {key: value for key, value in seen["target"].items() if value is not None}
    assert set(shown) == {"chunk_id", "doc_id", "owner"}
    assert (shown["doc_id"], shown["owner"]) == ("BOD", "Chủ BOD")
    assert empty.get("/api/alerts", headers=STAFF).json() == [seen]
    for response in (listed, scanned):
        assert response.status_code == 200
        assert secret not in response.text


def test_reason_quoting_a_hidden_superseded_clause_is_hidden(empty: TestClient) -> None:
    add(
        empty,
        markdown("P-01", {"Mục 1. Hạn mức": remote(2)}, visible_to="hr"),
        new_policy(visible_to=EVERYONE),
        markdown("FAQ", {"Câu 1. Remote": remote(1)}),
        markdown("HB", {"Câu 1. Remote": remote(3)}),
    )
    result = scan_policy(empty)
    [alert] = result["alerts"]
    [kept] = [item for item in result["compatible"] if item["target"]["doc_id"] == "FAQ"]
    assert "ẩn" not in kept["reason"]

    seen = scan_policy(empty, headers=AI_TEAM)
    [kept] = [item for item in seen["compatible"] if item["target"]["doc_id"] == "FAQ"]
    assert "ẩn" in kept["reason"]
    assert kept["target"]["quote"] is None
    evaluated = empty.post(
        f"/api/alerts/{alert['alert_id']}/evaluate", json={"as_of": AFTER}, headers=AI_TEAM
    )
    assert error(evaluated) == (403, "forbidden")


def test_evaluating_a_date_whose_old_clause_is_hidden_is_refused(empty: TestClient) -> None:
    """Chính sách P-03 thay P-02 sau đó, lý do ở ngày mới nhắc tới P-02 mà vai trò này không được xem."""
    add(empty, markdown("P-01", {"Mục 1. Hạn mức": remote(2)}), markdown("HB", {"Câu 1. Remote": remote(4)}))
    [alert] = scan_policy(empty, "P-01")["alerts"]
    add(empty, new_policy(visible_to="hr"))
    clauses = {"Mục 1. Hạn mức": remote(3)}
    add(empty, markdown("P-03", clauses, starts="2027-02-01", supersedes="P-02", visible_to=EVERYONE))
    url = f"/api/alerts/{alert['alert_id']}/evaluate"

    assert empty.post(url, json={"as_of": "2027-03-01"}).json()["source"]["doc_id"] == "P-03"
    refused = empty.post(url, json={"as_of": "2027-03-01"}, headers=AI_TEAM)

    assert error(refused) == (403, "forbidden")


def test_chat_run_hides_ids_and_expected_text_of_hidden_documents(client: TestClient) -> None:
    upload(client, DATA / "updates/dev/HR-02.md", authoritative=True)
    text = (DATA / "updates/dev/HR-02.md").read_text(encoding="utf-8")
    add(client, text.replace("version: v2", "version: v3\nvisible_to: hr"))
    client.post("/api/chat/runs", json={"as_of": AFTER, "stage": "before"})
    assert "HR-02@v3#Mục 2.1" in client.get("/api/chat/runs").text

    seen = client.get("/api/chat/runs", headers=STAFF)

    assert "HR-02@v3" not in seen.text
    first = seen.json()[0]["answers"][0]
    assert first["expected_source"] == "HR-02"
    assert "ẩn" in first["expected"]


def test_hidden_chat_answer_is_told_apart_from_a_failed_one(settings: Settings) -> None:
    class Client:
        model = "claude-haiku-5-5"
        max_tokens = 1000

        def complete(self, _: LLMRequest) -> LLMReply:
            return LLMReply(json.dumps({"answer": "3 ngày/tuần", "cited": [1]}), 100, 10)

    with TestClient(create_app(replace(settings, outbound=ALLOWED), client=Client()), headers=HR) as client:
        add(client, markdown("FAQ", {"Câu 1. Remote": remote(3)}, visible_to="hr"))
        allowed = {"visible_to": ["hr"], "local_only": False}
        assert client.put("/api/documents/FAQ/versions/v1/access", json=allowed).status_code == 200
        body = {"as_of": AFTER, "stage": "before"}
        open_answer = client.post("/api/chat/runs", json=body).json()["answers"][0]
        response = client.get("/api/chat/runs", headers=STAFF)

    assert (open_answer["hidden"], open_answer["answer"]) == (False, "3 ngày/tuần")
    hidden = response.json()[0]["answers"][0]
    assert (hidden["hidden"], hidden["answer"], hidden["error"]) == (True, None, None)
    assert hidden["cited"] == [hidden["retrieved"][0]["chunk_id"]]
    assert "3 ngày/tuần" not in response.text and "Câu 1" not in response.text


class Reader:
    """LLM giả: trả lời bằng đoạn đầu tiên của `doc_id`, và nhớ mọi thứ nó được đọc."""

    model = "claude-haiku-5-5"
    max_tokens = 1000

    def __init__(self, doc_id: str) -> None:
        self.doc_id = doc_id
        self.seen: list[str] = []

    def complete(self, request: LLMRequest) -> LLMReply:
        self.seen.append(request.user)
        blocks = json.loads(request.user.split("<du_lieu>\n")[1].split("\n</du_lieu>")[0])
        cited = [block for block in blocks if block["tai_lieu"] == self.doc_id][:1]
        answer = cited[0]["nguyen_van"] if cited else "Không tìm thấy trong tài liệu."
        return LLMReply(json.dumps({"answer": answer, "cited": [block["so"] for block in cited]}), 100, 10)


HANOI = "Nhân viên chính thức khối văn phòng Hà Nội được làm tại nhà mấy ngày mỗi tuần?"


@pytest.fixture
def reader() -> Reader:
    return Reader("FAQ-HN")


@pytest.fixture
def asking(settings: Settings, reader: Reader) -> Iterator[TestClient]:
    with TestClient(create_app(replace(settings, outbound=ALLOWED), client=reader), headers=HR) as client:
        client.post("/api/demo/reset")
        yield client


def ask(client: TestClient, question: str = HANOI, **kwargs: object) -> dict:
    response = client.post("/api/chat/ask", json={"question": question}, **kwargs)
    assert response.status_code == 200, response.text
    return response.json()


def test_anyone_can_ask_a_question_and_nothing_is_saved(asking: TestClient) -> None:
    reply = ask(asking, headers=STAFF)

    assert SECRET in reply["answer"]
    assert reply["cited"] == ["FAQ-HN@v2#Câu 8"]
    assert reply["as_of"] == "2027-01-05"
    assert reply["error"] is None
    assert asking.get("/api/chat/runs").json() == []


def test_asking_never_reads_a_document_the_person_cannot_open(asking: TestClient, reader: Reader) -> None:
    restrict_faq(asking)
    # Cho phép gửi, để chỉ còn quyền xem của người hỏi giữ nội dung lại.
    allowed = {"visible_to": ["hr"], "local_only": False}
    assert asking.put("/api/documents/FAQ-HN/versions/v2b/access", json=allowed).status_code == 200
    assert SECRET in ask(asking)["answer"]
    reader.seen.clear()

    response = asking.post("/api/chat/ask", json={"question": HANOI}, headers=STAFF)

    assert response.json()["answer"] == "Không tìm thấy trong tài liệu."
    assert "FAQ-HN" not in response.text
    assert len(reader.seen) == 1
    assert SECRET not in reader.seen[0] and "FAQ-HN" not in reader.seen[0]


def test_a_source_with_an_open_alert_is_flagged_from_the_alert_date(asking: TestClient) -> None:
    assert ask(asking)["doubted"] == []
    scan(asking)

    assert ask(asking)["doubted"] == ["FAQ-HN@v2#Câu 8"]
    earlier = ask(asking, f"Tháng 12/2026: {HANOI}")
    assert (earlier["as_of"], earlier["cited"], earlier["doubted"]) == (
        "2026-12-01",
        ["FAQ-HN@v2#Câu 8"],
        [],
    )


def test_asking_without_an_llm_shows_the_passages_and_the_reason(client: TestClient) -> None:
    reply = ask(client)

    assert reply["answer"] is None
    assert reply["error"]
    assert "FAQ-HN" in {passage["doc_id"] for passage in reply["retrieved"]}


@pytest.mark.parametrize("question", ["", "   ", "a" * 501])
def test_an_empty_or_overlong_question_is_refused(client: TestClient, question: str) -> None:
    assert error(client.post("/api/chat/ask", json={"question": question})) == (422, "invalid_request")


def test_an_impossible_date_in_the_question_is_explained(client: TestClient) -> None:
    response = client.post("/api/chat/ask", json={"question": "Ngày 31/02/2027 được remote mấy ngày?"})

    assert error(response) == (400, "invalid_request")


def test_scan_lists_what_was_not_checked(client: TestClient) -> None:
    result = scan(client)

    skipped = {item["passage"]["chunk_id"]: item["reason"] for item in result["unchecked"]}
    assert set(skipped) == {"HR-02@v2#Mục 1"}
    assert "phạm vi" in skipped["HR-02@v2#Mục 1"]


def test_unchecked_passage_of_a_hidden_document_is_masked(empty: TestClient) -> None:
    names = [f"F-{number:02}" for number in range(55)]
    add(empty, markdown("P-01", {"Mục 1. Hạn mức": remote(2)}), new_policy())
    add(empty, *[markdown(name, {"Câu bí mật. Remote": remote(2)}, visible_to="hr") for name in names])

    seen = scan_policy(empty, headers=AI_TEAM)

    assert len(seen["unchecked"]) == 5
    assert {item["passage"]["quote"] for item in seen["unchecked"]} == {None}
    assert "bí mật" not in str(seen)


def test_staff_cannot_start_a_chat_run(client: TestClient) -> None:
    body = {"as_of": AFTER, "stage": "before"}

    assert error(client.post("/api/chat/runs", json=body, headers=STAFF)) == (403, "forbidden")
    assert client.get("/api/chat/runs", headers=STAFF).json() == []


def test_document_id_and_version_with_a_slash_open(empty: TestClient) -> None:
    add(empty, markdown("QĐ-12/2026", {"Mục 1. Hạn mức": remote(2)}, "1/2026"))

    path = f"/api/documents/{quote('QĐ-12/2026', safe='')}/versions/{quote('1/2026', safe='')}"
    opened = empty.get(path)

    assert opened.status_code == 200
    assert opened.json()["document"]["doc_id"] == "QĐ-12/2026"


def test_unknown_role_in_visible_to_is_refused_with_the_valid_names(empty: TestClient) -> None:
    response = upload_text(empty, markdown("R", {"Mục 1. Hạn mức": remote(2)}, visible_to="[hr, ai_team]"))

    assert error(response) == (400, "invalid_document")
    assert "hr, doc_owner, ai_team, staff" in response.json()["error"]["message"]


def test_upload_that_only_links_the_replaced_policy_reports_the_change(empty: TestClient) -> None:
    clauses = {"Mục 1. Hạn mức": remote(1)}
    add(
        empty, markdown("P-01", {"Mục 1. Hạn mức": remote(2)}), markdown("P-02", clauses, starts="2027-01-01")
    )

    linked = upload_text(
        empty, markdown("P-02", clauses, "v2", starts="2027-01-01", supersedes="P-01")
    ).json()

    assert (linked["kind"], linked["changed_clauses"]) == ("new_version", ["Mục 1"])


def test_decision_made_during_a_rescan_survives(settings: Settings) -> None:
    class SlowClient:
        model = "claude-opus-5-6"
        max_tokens = 8000
        on_call: Callable[[], None] | None = None

        def complete(self, request: LLMRequest) -> LLMReply:
            source, target, *_ = json.loads(request.user.split("<du_lieu>")[1].split("</du_lieu>")[0])
            quotes = {"source_quote": source["nguyen_van"], "target_quote": target["nguyen_van"]}
            label = "COMPATIBLE" if self.on_call else "CONFLICT"
            if self.on_call:
                self.on_call()
            fields = ("proposed_text", "question", "ask", "context_query")
            answer = {"reason": "r", "label": label, **quotes} | dict.fromkeys(fields)
            return LLMReply(json.dumps(answer), 100, 100)

    llm = SlowClient()
    settings = replace(settings, judge="llm", outbound=ALLOWED)
    with TestClient(create_app(settings, client=llm), headers=HR) as client:
        add(client, markdown("P-01", {"Mục 1. Hạn mức": remote(2)}), new_policy())
        add(client, markdown("FAQ", {"Câu 1. Remote": remote(2)}))
        [alert] = scan_policy(client)["alerts"]
        # Bản v2 chưa áp dụng vào hôm nay, nên quyết định về bản v1 vẫn hợp lệ.
        add(client, markdown("FAQ", {"Câu 1. Remote": remote(1)}, "v2", starts="2027-02-01"))
        url = f"/api/alerts/{alert['alert_id']}"
        llm.on_call = lambda: client.post(f"{url}/decisions", json={"decision": "exception", "note": "giữ"})

        result = client.post("/api/rescans", json={"doc_id": "FAQ", "as_of": "2027-02-01"}).json()

        assert result["resolved"] == []
        kept = client.get(url).json()
    assert (kept["status"], kept["decisions"][-1]["note"]) == ("exception", "giữ")


def test_date_far_in_the_future_is_refused(client: TestClient) -> None:
    body = {"doc_id": "HB-04", "as_of": "9999-12-31"}

    assert error(client.post("/api/scans", json=body)) == (422, "invalid_request")


def test_listing_many_alerts_of_a_long_policy_is_fast(empty: TestClient) -> None:
    text = "{0}a {0}b {0}c {0}d {0}e {0}f {0}g {0}h {0}i {0}k {0}l trong vòng {1} ngày."
    names = [f"{first}{second}" for first, second in product("bcdghklmnp", repeat=2)]
    clauses = [{f"Mục {n}. A": text.format(name, days) for n, name in enumerate(names)} for days in (3, 5)]
    add(empty, markdown("P", clauses[0]), markdown("P", clauses[1], "v2", starts="2027-01-01"))
    add(empty, markdown("F", {f"Câu {n}. A": quote for n, quote in enumerate(clauses[0].values())}))
    scan_policy(empty, "P")

    started = time.perf_counter()
    alerts = empty.get("/api/alerts").json()

    assert len(alerts) >= 100
    assert time.perf_counter() - started < 0.02 * len(alerts)


def test_new_version_keeps_the_stored_readers_unless_the_file_says_otherwise(empty: TestClient) -> None:
    clauses = {"Mục 1. Hạn mức": remote(2)}
    add(empty, markdown("BOD", clauses, visible_to="hr"))

    silent = upload_text(empty, markdown("BOD", clauses, "v2", starts="2027-01-01")).json()
    assert (silent["kind"], silent["document"]["visible_to"]) == ("new_version", ["hr"])
    assert empty.get("/api/documents/BOD/versions/v2", headers=STAFF).status_code == 403

    add(empty, markdown("BOD", clauses, "v3", starts="2027-01-02", visible_to=EVERYONE))
    assert empty.get("/api/documents/BOD/versions/v3", headers=STAFF).status_code == 200
    assert empty.get("/api/documents/BOD/versions/v2", headers=STAFF).status_code == 403


def test_document_replacing_a_restricted_one_keeps_its_readers(empty: TestClient) -> None:
    clauses = {"Mục 1. Hạn mức": remote(2)}
    add(empty, markdown("BOD-01", clauses, visible_to="hr"))

    add(empty, markdown("BOD-02", clauses, starts="2027-01-01", supersedes="BOD-01"))

    assert empty.get("/api/documents/BOD-02/versions/v1", headers=STAFF).status_code == 403


def test_readers_of_two_unrelated_groups_must_be_stated(empty: TestClient) -> None:
    clauses = {"Mục 1. Hạn mức": remote(2)}
    add(empty, markdown("X", clauses, visible_to="hr"), markdown("Y", clauses, visible_to="staff, ai_team"))

    response = upload_text(empty, markdown("Y", clauses, "v2", starts="2027-01-01", supersedes="X"))

    assert error(response) == (403, "forbidden")  # HR không đọc được Y nên không thêm phiên bản được
    add(
        empty,
        markdown("Z", clauses, visible_to="hr, staff"),
        markdown("W", clauses, visible_to="hr, ai_team"),
    )
    merged = upload_text(empty, markdown("W", clauses, "v2", starts="2027-01-01", supersedes="Z")).json()
    assert merged["document"]["visible_to"] == ["hr"]


def test_restricted_version_counts_even_when_a_later_one_is_public(empty: TestClient) -> None:
    clauses = {"Mục 1. Hạn mức": remote(2)}
    add(empty, markdown("BOD", clauses, starts="2027-06-01"))
    add(empty, markdown("BOD", clauses, "v2", starts="2026-06-01", visible_to="hr"))

    add(empty, markdown("BOD", clauses, "v3", starts="2026-07-01"))

    assert empty.get("/api/documents/BOD/versions/v3", headers=STAFF).status_code == 403


def test_clause_dropped_by_a_restricted_version_is_not_announced(empty: TestClient) -> None:
    kept, dropped = {"Mục 2. Giờ làm": "Nhân viên làm việc 8 giờ/ngày."}, {"Mục 3. Từ xa": remote(2)}
    add(
        empty,
        markdown("CS", {**kept, **dropped}),
        markdown("CS", kept, "v2", starts="2027-01-01", visible_to="hr"),
        markdown("FAQ", {"Câu 1. Từ xa": remote(2)}),
    )
    [alert] = scan_policy(empty, "CS")["alerts"]
    assert "đã bỏ" in alert["reason"]

    [seen] = empty.get("/api/alerts", headers=STAFF).json()
    assert (seen["hidden"], seen["reason"], seen["question"]) == (True, None, None)
    for day in (AFTER, "2026-12-23"):
        url = f"/api/alerts/{alert['alert_id']}/evaluate"
        assert empty.post(url, json={"as_of": day}, headers=STAFF).status_code == 403


def test_unchanged_clause_does_not_reveal_a_restricted_older_document(empty: TestClient) -> None:
    clauses = {"Mục 1. Hạn mức": remote(2), "Mục 2. Giờ làm": "Nhân viên làm việc 8 giờ/ngày."}
    changed = {**clauses, "Mục 1. Hạn mức": remote(1)}
    add(
        empty,
        markdown("OLD", clauses, visible_to="hr"),
        markdown("NEW", changed, starts="2027-01-01", supersedes="OLD", visible_to=EVERYONE),
    )

    response = empty.post("/api/scans", json={"doc_id": "NEW", "as_of": AFTER}, headers=AI_TEAM)

    assert response.status_code == 200
    assert "Không đổi" not in response.text


def test_two_documents_replacing_each_other_are_refused(empty: TestClient) -> None:
    add(empty, markdown("A", {"Mục 1. Hạn mức": remote(2)}, supersedes="B"))

    response = upload_text(empty, markdown("B", {"Mục 1. Hạn mức": remote(1)}, supersedes="A"))

    assert (response.status_code, response.json()["error"]["code"]) == (400, "invalid_document")
    assert [doc["doc_id"] for doc in empty.get("/api/documents").json()] == ["A"]


def owner_of(unit: str) -> dict[str, str]:
    return {"X-KG-User": quote(unit), "X-KG-Role": "doc_owner"}


def test_owner_of_another_document_may_read_but_not_decide(client: TestClient) -> None:
    alert = by_target(scan(client)["alerts"])["HB-04"]
    url, other = f"/api/alerts/{alert['alert_id']}", owner_of("Nhóm Onboarding")

    seen = client.get(url, headers=other).json()
    assert (seen["hidden"], seen["can_decide"], seen["can_approve"]) == (False, False, False)
    for decision in ("approve", "exception", "verify"):
        refused = client.post(f"{url}/decisions", json={"decision": decision}, headers=other)
        assert error(refused) == (403, "forbidden")
        assert "Chủ tài liệu Handbook" in refused.json()["error"]["message"]
    assert error(client.get(f"{url}/fix", headers=other)) == (403, "forbidden")
    assert client.get(url).json()["status"] == "pending"


@pytest.mark.parametrize("unit", ["Chủ tài liệu Handbook", "  chủ tài liệu   HANDBOOK ", "Phòng Nhân sự"])
def test_owner_of_either_side_decides(client: TestClient, unit: str) -> None:
    alert = by_target(scan(client)["alerts"])["HB-04"]
    url, owner = f"/api/alerts/{alert['alert_id']}", owner_of(unit)

    assert client.get(url, headers=owner).json()["can_decide"] is True
    decided = client.post(f"{url}/decisions", json={"decision": "approve"}, headers=owner)
    assert decided.json()["status"] == "approved"


@pytest.mark.parametrize("headers", [owner_of("Nhóm Onboarding"), AI_TEAM])
def test_only_hr_or_the_current_owner_hands_a_document_over(
    client: TestClient, headers: dict[str, str]
) -> None:
    alert = by_target(scan(client)["alerts"])["HB-04"]
    url = f"/api/alerts/{alert['alert_id']}"
    text = (DATA / "docs/dev/HB-04.md").read_text(encoding="utf-8").replace("version: v3", "version: v3b")
    moved = text.replace("owner: Chủ tài liệu Handbook", "owner: Nhóm Onboarding")

    assert error(upload_text(client, moved, headers=headers)) == (403, "forbidden")
    assert client.get(url, headers=owner_of("Nhóm Onboarding")).json()["can_decide"] is False

    assert upload_text(client, moved).status_code == 200
    assert client.get(url, headers=owner_of("Nhóm Onboarding")).json()["can_decide"] is True
    assert client.get(url, headers=OWNER).json()["can_decide"] is False


def test_owner_confirms_only_what_replaces_their_own_documents(empty: TestClient) -> None:
    mine = owner_of("Chủ P-02")
    add(empty, markdown("P-01", {"Mục 1. Hạn mức": remote(2)}))
    confirmed = {"data": {"authoritative": "true"}, "headers": mine}

    assert error(upload_text(empty, new_policy(), **confirmed)) == (403, "forbidden")
    assert [doc["doc_id"] for doc in empty.get("/api/documents").json()] == ["P-01"]

    alone = markdown("P-02", {"Mục 1. Hạn mức": remote(1)})
    document = upload_text(empty, alone, **confirmed).json()["document"]
    assert (document["confirmed"], document["can_confirm"]) == (True, True)
    others = empty.get("/api/documents", headers=owner_of("Chủ P-01")).json()
    assert {doc["doc_id"]: doc["can_confirm"] for doc in others} == {"P-01": True, "P-02": False}
