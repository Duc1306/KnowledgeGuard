"""Hành vi chỉ có khi các phần chạy cùng nhau: vụ việc, tác vụ nền, thư mục nguồn, bản nháp, phòng ban."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_access import AS_OF, markdown, upload
from test_departments import (
    NS,
    SECRETS,
    TC,
    Echo,
    Prepared,
    open_copy,
    prepared,  # noqa: F401  pytest tìm fixture theo tên
    prepared_with_llm,  # noqa: F401
)
from test_departments import Site as DividedSite
from test_drafts import error
from test_source_sync import Site as FolderSite

from knowledgeguard.job_runner import versions_key

DAYS = ("2027-01-04", "2027-01-05", "2027-01-06")


def run_jobs(browser: TestClient) -> None:
    """Chạy mọi tác vụ đang đến lượt, không mở luồng nền."""
    while browser.app.state.background.runner.run_next():
        pass


def start(browser: TestClient, kind: str, doc_id: str | None, as_of: str = AS_OF) -> str:
    created = browser.post("/api/jobs", json={"kind": kind, "doc_id": doc_id, "as_of": as_of})
    assert created.status_code == 202, created.text
    return created.json()["job_id"]


def only(items: list[dict], target: str) -> dict:
    [found] = [item for item in items if item["target"]["doc_id"] == target]
    return found


# Kho không chia phòng ban, có thư mục nguồn và thư mục bản nháp


@pytest.fixture
def shared(tmp_path: Path) -> Iterator[FolderSite]:
    """Chính sách và FAQ đều đến từ thư mục nguồn, và đã có cảnh báo về FAQ."""
    drafts = tmp_path / "nhap"
    drafts.mkdir()
    site = FolderSite(tmp_path, draft_dir=drafts)
    site.write("cu.md", markdown("P-01"))
    site.write("faq.md", markdown("FAQ"))
    site.sync()
    for doc_id in ("P-01", "FAQ"):
        site.classify(doc_id)
    new = markdown("P-02", 1, supersedes="P-01", effective_from="2027-01-01")
    assert upload(site["hr"], new, authoritative="true").status_code == 200
    yield site


def scan(site: FolderSite) -> str:
    assert site["hr"].post("/api/scans", json={"doc_id": "P-02", "as_of": AS_OF}).status_code == 200
    return f"/api/alerts/{only(site['hr'].get('/api/alerts').json(), 'FAQ')['alert_id']}"


def decide(site: FolderSite, url: str, decision: str):  # noqa: ANN201
    evidence = site["hr"].get(url).json()["evidence"]
    return site["hr"].post(f"{url}/decisions", json={"decision": decision, "evidence": evidence})


def test_background_scans_on_three_days_leave_one_open_case(shared: FolderSite) -> None:
    for day in DAYS:
        start(shared["hr"], "scan", "P-02", day)
        run_jobs(shared["hr"])

    case = only(shared["hr"].get("/api/cases").json(), "FAQ")
    assert (case["status"], case["observations"]) == ("pending", 3)
    history = shared["hr"].get(f"/api/cases/{case['case_id']}").json()["history"]["observations"]
    assert [seen["as_of"] for seen in history] == list(DAYS)
    assert len({seen["run_id"] for seen in history}) == 3
    assert len([a for a in shared["hr"].get("/api/alerts").json() if a["target"]["doc_id"] == "FAQ"]) == 1


def test_withdrawn_document_keeps_its_case_open_but_gets_no_approval_or_draft(shared: FolderSite) -> None:
    url = scan(shared)
    assert decide(shared, url, "approve").status_code == 200
    preview = shared["hr"].get(f"{url}/draft-preview").json()
    (shared.folder / "faq.md").unlink()
    shared.sync()

    for route in ("rescans", "jobs"):
        body = {"doc_id": "FAQ", "as_of": AS_OF, "kind": "rescan"}
        assert shared["hr"].post(f"/api/{route}", json=body).is_success
        run_jobs(shared["hr"])
        assert only(shared["hr"].get("/api/cases").json(), "FAQ")["status"] == "approved"

    refused = [
        shared["hr"].get(f"{url}/fix"),
        shared["hr"].get(f"{url}/draft-preview"),
        shared["hr"].post(f"{url}/drafts", json={"fingerprint": preview["fingerprint"]}),
    ]
    assert [error(response) for response in refused] == [(409, "blocked")] * 3
    assert list(shared.settings.draft_dir.iterdir()) == []

    assert decide(shared, url, "verify").status_code == 200
    assert error(decide(shared, url, "approve")) == (409, "blocked")
    assert shared["hr"].get(url).json()["can_approve"] is False


def test_fix_that_disappeared_does_not_settle_the_case(shared: FolderSite) -> None:
    """Bản đã sửa từng vào kho rồi bị xóa trước khi kiểm tra lại. Không còn gì chứng minh đoạn đã đúng."""
    url = scan(shared)
    shared.write("faq.md", markdown("FAQ", 1, version="v2", effective_from="2027-01-02"))
    shared.sync()
    (shared.folder / "faq.md").unlink()
    shared.sync()

    checked = shared["hr"].post("/api/rescans", json={"doc_id": "FAQ", "as_of": "2027-01-05"}).json()

    assert (len(checked["resolved"]), len(checked["remaining"])) == (0, 1)
    assert shared["hr"].get(url).json()["status"] == "pending"
    assert error(decide(shared, url, "approve")) == (409, "blocked")


def test_policy_that_disappeared_does_not_settle_the_case(shared: FolderSite) -> None:
    """Chính sách làm căn cứ bị xóa thì FAQ sửa rồi cũng chưa biết đúng hay sai."""
    shared.write("moi.md", markdown("P-03", 3, effective_from="2027-01-01", title="Quy định từ xa"))
    shared.sync()
    shared.classify("P-03")
    access = "/api/documents/P-03/versions/v1/authority"
    assert shared["hr"].put(access, json={"confirmed": True}).status_code == 200
    assert shared["hr"].post("/api/scans", json={"doc_id": "P-03", "as_of": AS_OF}).status_code == 200
    alerts = shared["hr"].get("/api/alerts").json()
    [alert] = [a for a in alerts if (a["source"]["doc_id"], a["target"]["doc_id"]) == ("P-03", "FAQ")]
    (shared.folder / "moi.md").unlink()
    fixed = markdown("FAQ", 3, version="v2", effective_from="2027-01-02")
    shared.write("faq.md", fixed)
    shared.sync()

    assert shared["hr"].post("/api/rescans", json={"doc_id": "FAQ", "as_of": "2027-01-05"}).status_code == 200

    assert shared["hr"].get(f"/api/alerts/{alert['alert_id']}").json()["status"] == "pending"


def test_draft_is_refused_when_the_alert_rests_on_a_replaced_version(shared: FolderSite) -> None:
    """FAQ v2 giữ nguyên đoạn sai, nên chỉ phép kiểm tra bằng chứng của vụ việc mới bắt được."""
    url = scan(shared)
    assert decide(shared, url, "approve").status_code == 200
    preview = shared["hr"].get(f"{url}/draft-preview").json()
    text = markdown("FAQ", 2, version="v2", effective_from="2027-01-02")
    assert upload(shared["hr"], text + "\n## Mục 2. Khác\n\nThêm một mục.\n").status_code == 200

    body = {"fingerprint": preview["fingerprint"]}
    assert error(shared["hr"].get(f"{url}/draft-preview")) == (409, "evidence_changed")
    assert error(shared["hr"].post(f"{url}/drafts", json=body)) == (409, "evidence_changed")
    assert list(shared.settings.draft_dir.iterdir()) == []


# Kho chia phòng ban


@pytest.fixture
def divided(prepared: Prepared, tmp_path: Path) -> Iterator[DividedSite]:  # noqa: F811
    yield from open_copy(prepared, tmp_path, None)


@pytest.fixture
def with_llm(prepared_with_llm: Prepared, tmp_path: Path) -> Iterator[DividedSite]:  # noqa: F811
    yield from open_copy(prepared_with_llm, tmp_path, Echo())


def test_job_result_is_masked_for_whoever_opens_it(divided: DividedSite) -> None:
    job = start(divided["tc-ai"], "audit", None)
    run_jobs(divided["tc-ai"])

    for who, theirs in (("ns-hr", TC), ("tc-hr", NS)):
        opened = divided[who].get(f"/api/jobs/{job}")
        assert opened.json()["result"]["alerts"], "phải có gì đó để che"
        assert SECRETS[theirs] not in opened.text
    now = divided["tc-hr"].post("/api/audits", json={"as_of": AS_OF}).json()["alerts"]
    later = divided["tc-hr"].get(f"/api/jobs/{job}").json()["result"]["alerts"]
    assert {alert["alert_id"] for alert in now} == {alert["alert_id"] for alert in later}


def test_background_scan_does_not_read_an_appendix_of_another_department(
    prepared_with_llm: Prepared,  # noqa: F811
    tmp_path: Path,
) -> None:
    """Tác vụ đối chiếu trên bản chép của kho, nên bản chép cũng phải biết kho đang chia phòng ban."""
    curious = Echo()
    for site in open_copy(prepared_with_llm, tmp_path, curious):
        faq = markdown("NS-SO", 2) + "\n## Mục 2. Ngoại lệ\n\nTheo Phụ lục TC-FAQ và NS-FAQ.\n"
        assert upload(site["ns-hr"], faq).status_code == 200
        curious.context_query = "hạn mức làm việc từ xa"
        job = start(site["ns-hr"], "scan", "NS-02")
        run_jobs(site["ns-hr"])

        assert site["ns-hr"].get(f"/api/jobs/{job}").json()["status"] == "done"
        seen = site["ns-hr"].get(site.alert("NS-02", "NS-SO")).json()
        assert seen["hidden"] is False
        assert SECRETS[NS] in seen["reason"] and SECRETS[TC] not in seen["reason"]


def test_job_about_another_department_is_unknown_and_masked_for_the_admin(divided: DividedSite) -> None:
    job = start(divided["tc-ai"], "scan", "TC-02")
    url = f"/api/jobs/{job}"

    for who in ("ns-hr", "ns-ai"):
        assert job not in divided[who].get("/api/jobs").text
        assert "TC-02" not in divided[who].get("/api/jobs").text
        for response in (divided[who].get(url), divided[who].post(f"{url}/cancel")):
            assert error(response) == (404, "not_found")
    [listed] = divided["quan-tri"].get("/api/jobs").json()
    assert (listed["job_id"], listed["doc_id"], listed["can_cancel"]) == (job, None, True)

    run_jobs(divided["tc-ai"])
    opened = divided["quan-tri"].get(url)
    assert opened.json()["result"] is None and "TC-0" not in opened.text


@pytest.mark.parametrize(
    ("who", "cancels"),
    [("tc-ai", 200), ("tc-hr", 200), ("quan-tri", 200), ("tc-chu", 403), ("ns-hr", 404), ("ns-chu", 404)],
)
def test_who_cancels_a_job(divided: DividedSite, who: str, cancels: int) -> None:
    job = start(divided["tc-ai"], "scan", "TC-02")
    assert divided[who].post(f"/api/jobs/{job}/cancel").status_code == cancels


@pytest.mark.parametrize(("who", "resumes"), [("ns-hr", 200), ("ns-chu", 403), ("quan-tri", 403)])
def test_resuming_needs_the_same_rights_as_starting(with_llm: DividedSite, who: str, resumes: int) -> None:
    """Quản trị hủy được nhưng không khởi chạy được việc mà vai của họ không được làm."""
    note = {"stopped": True, "note": "thử"}
    assert with_llm["ns-hr"].put("/api/outbound/stop", json=note).status_code == 200
    job = start(with_llm["ns-hr"], "rescan", "NS-FAQ")
    run_jobs(with_llm["ns-hr"])
    assert with_llm["ns-hr"].get(f"/api/jobs/{job}").json()["status"] == "paused"

    shown = with_llm[who].get(f"/api/jobs/{job}").json()
    assert shown["can_resume"] is (resumes == 200)
    assert with_llm[who].post(f"/api/jobs/{job}/resume").status_code == resumes


def test_any_arbiter_stops_sending_but_only_the_admin_reopens(divided: DividedSite) -> None:
    stop, reopen = {"stopped": True, "note": "nghi lộ"}, {"stopped": False, "note": "đã kiểm tra"}
    for who in ("tc-chu", "tc-ai", "tc-staff"):
        assert error(divided[who].put("/api/outbound/stop", json=stop)) == (403, "forbidden")

    stopped = divided["tc-hr"].put("/api/outbound/stop", json=stop).json()
    assert (stopped["stopped"], stopped["can_change"]) == (True, False)
    for who in ("tc-hr", "ns-hr"):
        assert error(divided[who].put("/api/outbound/stop", json=reopen)) == (403, "forbidden")

    assert divided["quan-tri"].put("/api/outbound/stop", json=reopen).json()["stopped"] is False
    history = divided["ns-hr"].get("/api/outbound").json()["history"]
    assert [change["changed_by"] for change in history] == ["QUAN-TRI (quan-tri)", "TC-HR (tc-hr)"]


def test_folder_of_a_divided_store(prepared: Prepared, tmp_path: Path) -> None:  # noqa: F811
    folder = tmp_path / "nguon"
    folder.mkdir()
    settings = replace(prepared[0], source_dir=folder)
    for site in open_copy((settings, prepared[1]), tmp_path, None):
        (folder / "moi.md").write_text(markdown("MOI", owner="Đơn vị A"), encoding="utf-8")
        (folder / "tc.md").write_text(markdown("TC-FAQ", 1, version="v2-BIMATTC"), encoding="utf-8")
        (folder / "thay.md").write_text(markdown("THAY", supersedes="TC-01"), encoding="utf-8")
        sync = site.app.state.folder.sync
        sync._clock = lambda: datetime(2100, 1, 1, tzinfo=UTC)  # tệp vừa ghi không còn bị coi là đang ghi dở
        assert sync.poll() and sync.handle() == 3

        new = site["ns-hr"].get("/api/documents/MOI/versions/v1").json()["document"]
        assert (new["department"]["name"], new["awaiting_classification"]) == (NS, True)
        assert site["tc-hr"].get("/api/documents/MOI/versions/v1").status_code == 403

        def paths(who: str, site: DividedSite = site) -> set[str]:
            return {file["path"] for file in site[who].get("/api/source").json()["files"]}

        assert paths("ns-hr") == {"moi.md", "thay.md"}
        assert paths("tc-hr") == {"tc.md"}
        assert paths("quan-tri") == set()
        may_sync = {who: site[who].post("/api/source/sync").status_code for who in ("quan-tri", "ns-hr")}
        assert may_sync == {"quan-tri": 202, "ns-hr": 403}

        [waiting] = [f for f in site["ns-hr"].get("/api/source").json()["files"] if f["path"] == "thay.md"]
        url, body = f"/api/source/files/{waiting['file_key']}/import", {"checksum": waiting["checksum"]}
        assert error(site["ns-hr"].post(url, json=body)) == (403, "forbidden"), "TC-01 thuộc phòng Tài chính"
        assert error(site["tc-hr"].post(url, json=body)) == (403, "forbidden")


def test_scan_queued_by_the_folder_runs_with_the_rights_of_the_documents_department(
    prepared: Prepared,  # noqa: F811
    tmp_path: Path,
) -> None:
    folder = tmp_path / "nguon"
    folder.mkdir()
    settings = replace(prepared[0], source_dir=folder, source_autoscan=True)
    for site in open_copy((settings, prepared[1]), tmp_path, None):
        store = site.app.state.service.store
        site.app.state.folder._queue_scan(store.current_version("TC-02"), "su-kien-1")
        run_jobs(site["tc-hr"])
        [job] = site["tc-hr"].get("/api/jobs").json()
        assert (job["status"], job["requested_by"], job["doc_id"]) == ("done", "Đồng bộ thư mục", "TC-02")
        assert site["ns-hr"].get("/api/jobs").json() == []


def test_reason_a_library_review_stopped_is_only_for_its_author(with_llm: DividedSite) -> None:
    """Rà soát đọc cả hai phòng ban, nên lý do dừng có thể nêu mã tài liệu của phòng ban kia."""
    with_llm["ns-hr"].put("/api/outbound/stop", json={"stopped": True, "note": "thử"})
    job = start(with_llm["ns-hr"], "audit", None)
    run_jobs(with_llm["ns-hr"])

    told = {who: with_llm[who].get(f"/api/jobs/{job}").json()["stop"]["reason"] for who in ("ns-hr", "tc-hr")}
    assert "dừng việc gửi" in told["ns-hr"]
    assert "chỉ hiện cho" in told["tc-hr"]


def test_newer_version_of_another_department_is_named_without_its_number(divided: DividedSite) -> None:
    text = markdown("TC-FAQ", 1, version=f"v2-{SECRETS[TC]}", effective_from="2027-01-02")
    assert upload(divided["tc-hr"], text).status_code == 200

    seen = divided["ns-hr"].get(divided.alert("NS-02", "TC-FAQ"))

    assert seen.json()["outdated"] == [{"side": "target", "doc_id": "TC-FAQ", "version": "bản mới"}]
    assert SECRETS[TC] not in seen.text


def test_case_history_leaves_out_pairs_the_viewer_may_not_know(divided: DividedSite) -> None:
    """Chính sách nối tiếp giữ nguyên câu, nên cùng vụ việc. Phòng Tài chính chỉ được chia sẻ bản nối tiếp."""
    heir = markdown("NS-03", 1, supersedes="NS-02", effective_from="2027-01-05", owner="Ban hành")
    heir = heir.replace("Mục 1. Hạn mức", f"Mục 1. Hạn mức {SECRETS[NS]}")
    assert upload(divided["ns-hr"], heir, authoritative="true").status_code == 200
    assert (
        divided["ns-hr"].post("/api/scans", json={"doc_id": "NS-03", "as_of": "2027-01-05"}).status_code
        == 200
    )
    assert divided.share("ns-hr", "NS-03", NS, TC).status_code == 204

    def sources(who: str) -> set[str]:
        case = only(
            [c for c in divided[who].get("/api/cases").json() if c["source"]["doc_id"] == "NS-03"], "NS-FAQ"
        )
        opened = divided[who].get(f"/api/cases/{case['case_id']}").json()
        return {seen["source"]["doc_id"] for seen in opened["history"]["observations"]}

    assert sources("ns-hr") == {"NS-02", "NS-03"}
    assert sources("tc-hr") == {"NS-03"}


def test_sharing_during_a_job_restarts_it(divided: DividedSite) -> None:
    """Chia sẻ đổi người đọc được, nên kết quả đang làm có thể đã cũ."""
    store = divided.app.state.service.store
    before = versions_key(store)
    divided.share("tc-hr", "TC-FAQ", TC, NS)
    assert versions_key(store) != before


def test_case_between_departments_tells_only_codes_and_owners(divided: DividedSite) -> None:
    case = only(
        [c for c in divided["ns-hr"].get("/api/cases").json() if c["source"]["doc_id"] == "NS-02"], "TC-FAQ"
    )
    assert (case["hidden"], case["reason"], case["scope"]) == (True, None, None)
    cases = divided["tc-hr"].get("/api/cases").json()
    [seen] = [c for c in cases if (c["source"]["doc_id"], c["target"]["doc_id"]) == ("NS-02", "TC-FAQ")]
    assert (seen["period_from"], seen["period_to"]) == (None, None), "ngày hiệu lực thuộc phòng ban kia"
    inside = [c for c in cases if c["source"]["doc_id"][:2] == c["target"]["doc_id"][:2] == "NS"]
    assert inside == []

    mine = [c for c in divided["ns-hr"].get("/api/cases").json() if c["source"]["doc_id"] == "NS-02"]
    private = only(mine, "NS-FAQ")
    assert error(divided["tc-hr"].get(f"/api/cases/{private['case_id']}")) == (404, "not_found")
