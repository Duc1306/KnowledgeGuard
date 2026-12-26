"""Các lỗi do lượt soát độc lập ngày 26/12/2026 tái hiện được."""

import threading
import time
from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_api import AFTER, AI_TEAM, HR, STAFF, add, error, markdown, new_policy, remote, scan, upload_text

from knowledgeguard import ingest, store
from knowledgeguard.api import create_app
from knowledgeguard.cases import CaseBook
from knowledgeguard.ingest import IngestError, parse_file
from knowledgeguard.outbound import OutboundPolicy
from knowledgeguard.pipeline import Lineage
from knowledgeguard.settings import Settings
from knowledgeguard.sources import FolderSource

META = """id: A
version: v1
title: T
owner: O
status: published
effective_from: 2026-01-01
effective_to:
supersedes:"""
HEAD = f"---\n{META}\n---\n\n## Mục 1. A\n\n"


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(db=str(tmp_path / "a.db"), today=date(2027, 1, 5))
    with TestClient(create_app(settings), headers=HR) as client:
        client.post("/api/demo/reset").raise_for_status()
        yield client


def test_queue_is_read_at_one_moment_while_a_scan_is_writing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    kho = client.app.state.service.store
    read_cases, writer = kho.cases, threading.Thread(target=scan, args=(client,))

    def cases_then_let_the_scan_in():  # noqa: ANN202
        if not writer.is_alive() and writer.ident is None:
            writer.start()
            time.sleep(0.5)  # đủ để lượt quét ghi xong nếu không có gì chặn nó
        return read_cases()

    monkeypatch.setattr(kho, "cases", cases_then_let_the_scan_in)
    CaseBook(kho, Lineage(kho))
    writer.join()
    assert len(client.get("/api/cases").json()) == 3


@pytest.mark.parametrize("name", ["read_docx", "read_pdf"])
def test_any_failure_of_a_reader_is_a_bad_file_not_a_crash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    def broken(*_: object) -> None:
        raise LookupError("nội dung bí mật trong file")

    monkeypatch.setattr(ingest, name, broken)
    path = tmp_path / ("a.docx" if name == "read_docx" else "a.pdf")
    path.write_bytes(b"x")
    path.with_suffix(".meta").write_text(META, encoding="utf-8")
    with pytest.raises(IngestError, match="hỏng hoặc sai cấu trúc") as caught:
        parse_file(path)
    assert "bí mật" not in str(caught.value)


def test_file_name_that_cannot_be_stored_is_listed_not_fatal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "tot.md").write_text("x", encoding="utf-8")
    odd = tmp_path / "a\ud800.md"
    monkeypatch.setattr(Path, "iterdir", lambda _: iter([odd, tmp_path / "tot.md"]))
    listing = FolderSource(tmp_path, 1000).list_files()
    assert [file.path for file in listing.files] == ["tot.md"]
    assert "Đổi tên" in listing.rejected[0][1]


def test_opening_one_version_never_opens_another(client: TestClient) -> None:
    clause = {"Mục 1. Hạn mức": remote(2)}
    add(client, markdown("KIN", clause, visible_to="hr, doc_owner"))
    add(
        client,
        markdown("KIN", {"Mục 1. Hạn mức": remote(1)}, "v2", starts="2027-01-01", visible_to="hr, doc_owner"),
    )
    kho = client.app.state.service.store
    with kho.transaction() as db:
        db.execute("UPDATE documents SET visible_to = '[\"doc_owner\"]' WHERE doc_id = 'KIN'")

    opened = client.put("/api/documents/KIN/versions/v2/access", json={"visible_to": ["hr", "staff"]})

    assert opened.status_code == 200
    assert client.get("/api/documents/KIN/versions/v2", headers=STAFF).status_code == 200
    assert client.get("/api/documents/KIN/versions/v1", headers=STAFF).status_code == 403
    assert kho.get_version("KIN", "v1").visible_to == {"hr"}


HOSTILE = [("{{", " " * 4000), ("{%", " " * 4000), ("", "{{/" * 9000), ("", "<s>" * 9000)]
HOSTILE += [("", "![" * 14000), ("", "<img " * 6000), ("", "<!--" * 7000)]


@pytest.mark.parametrize("piece", [start + rest for start, rest in HOSTILE], ids=range(len(HOSTILE)))
def test_hostile_markdown_is_read_quickly(tmp_path: Path, piece: str) -> None:
    path = tmp_path / "a.md"
    path.write_text(f"{HEAD}{piece}\n", encoding="utf-8")
    started = time.perf_counter()
    parse_file(path)
    assert time.perf_counter() - started < 5


@pytest.mark.parametrize("change", [("id: A", "id: " + "A" * 81), ("title: T", "title: a\x00b")])
def test_markdown_header_has_the_limits_of_the_upload_form(tmp_path: Path, change: tuple[str, str]) -> None:
    path = tmp_path / "a.md"
    path.write_text(f"{HEAD.replace(*change)}Nội dung.\n", encoding="utf-8")
    with pytest.raises(IngestError, match="ký tự điều khiển"):
        parse_file(path)


def test_upload_that_stops_midway_leaves_nothing_behind(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    add(client, markdown("P-01", {"Mục 1. Hạn mức": remote(2)}))
    marked = {"visible_to": ["hr", "doc_owner", "ai_team", "staff"], "local_only": True}
    client.put("/api/documents/P-01/versions/v1/access", json=marked).raise_for_status()

    def crash(*_: object) -> None:
        raise RuntimeError

    with monkeypatch.context() as patch:
        patch.setattr(store.Store, "copy_local_only", crash)
        with pytest.raises(RuntimeError):
            upload_text(client, new_policy())
    assert client.app.state.service.store.current_version("P-02") is None
    assert upload_text(client, new_policy()).json()["document"]["local_only"] is True


def test_only_editors_spend_llm_money_by_changing_the_date(client: TestClient) -> None:
    alert = scan(client)["alerts"][0]
    url, body = f"/api/alerts/{alert['alert_id']}/evaluate", {"as_of": AFTER}
    assert client.post(url, json=body, headers=STAFF).status_code == 200, "bộ luật không tốn gì"

    service = client.app.state.service
    outbound = OutboundPolicy(frozenset({"openai"}))
    service.settings = replace(service.settings, judge="llm", outbound=outbound)
    assert error(client.post(url, json=body, headers=STAFF)) == (403, "forbidden")
    assert client.post(url, json=body, headers=AI_TEAM).status_code == 200
