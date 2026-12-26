import json
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from knowledgeguard.chatbot import (
    MAX_LINKED,
    Chatbot,
    ChatRun,
    Passage,
    Question,
    SampleTarget,
    asked_date,
    list_runs,
    load_questions,
    run_questions,
)
from knowledgeguard.ingest import parse_dir, parse_file
from knowledgeguard.llm_judge import Budget, LLMReply, LLMRequest
from knowledgeguard.models import TOP_K, Chunk, DocStatus, DocVersion
from knowledgeguard.pipeline import build_retriever
from knowledgeguard.store import Store

ROOT = Path(__file__).parents[1]
QUESTIONS = load_questions(ROOT / "eval" / "chatbot_questions.jsonl")
AS_OF = date(2027, 1, 4)


class FakeClient:
    model = "claude-haiku-5-5"
    max_tokens = 1000

    def __init__(self, answer: Callable[[LLMRequest], str]) -> None:
        self.answer = answer
        self.requests: list[LLMRequest] = []

    def complete(self, request: LLMRequest) -> LLMReply:
        self.requests.append(request)
        return LLMReply(self.answer(request), 100, 10)


def blocks(request: LLMRequest) -> list[dict]:
    return json.loads(request.user.split("<du_lieu>\n")[1].split("\n</du_lieu>")[0])


def cite(doc_id: str) -> Callable[[LLMRequest], str]:
    """Trả lời và dẫn đoạn đầu tiên của `doc_id`, hoặc không dẫn gì khi không thấy."""

    def answer(request: LLMRequest) -> str:
        numbers = [block["so"] for block in blocks(request) if block["tai_lieu"] == doc_id]
        return json.dumps({"answer": "1 ngày", "cited": numbers[:1]})

    return answer


@pytest.fixture
def store() -> Store:
    store = Store(":memory:")
    for doc in parse_dir(ROOT / "data" / "docs" / "dev"):
        store.add_document(doc)
    store.add_document(parse_file(ROOT / "data" / "updates" / "dev" / "HR-02.md"))
    return store


def ask(store: Store, client: FakeClient | None, questions: list[Question] = QUESTIONS) -> ChatRun:
    return run_questions(store, sample(store, client, Budget(20, 1.0, 60)), questions, AS_OF, "before")


def sample(store: Store, client: FakeClient | None, budget: Budget) -> SampleTarget:
    return SampleTarget(store, lambda on: build_retriever(store, on, None), Chatbot(client, budget))


def test_without_a_key_passages_are_saved_and_no_answer_is_invented(store: Store) -> None:
    run = ask(store, None)

    assert run.model is None
    for answer in run.answers:
        assert answer.answer is None
        assert answer.source_correct is None
        assert answer.error
        assert answer.retrieved
    assert list_runs(store) == [run]


def test_each_question_only_sees_documents_valid_on_its_date(store: Store) -> None:
    first, second, *_ = ask(store, None).answers

    assert "HR-02@v2#Mục 2.1" in first.retrieved
    assert not any(chunk_id.startswith("HR-01") for chunk_id in first.retrieved)
    assert "HR-01@v1#Mục 2" in second.retrieved
    assert not any(chunk_id.startswith("HR-02") for chunk_id in second.retrieved)


def test_older_version_uploaded_later_is_not_used_to_answer(store: Store) -> None:
    policy = parse_file(ROOT / "data" / "updates" / "dev" / "HR-02.md")
    chunks = tuple(replace(c, version="v1", quote=c.quote.replace("1 ngày", "4 ngày")) for c in policy.chunks)
    info = replace(policy.version, version="v1", effective_from=date(2026, 12, 25))
    store.add_document(replace(policy, version=info, chunks=chunks))

    first = ask(store, None).answers[0]

    assert "HR-02@v2#Mục 2.1" in first.retrieved
    assert not any(chunk_id.startswith("HR-02@v1") for chunk_id in first.retrieved)


def test_model_receives_the_question_but_not_the_expected_answer(store: Store) -> None:
    client = FakeClient(cite("HR-02"))
    question = Question("Q", "Tôi được remote mấy ngày?", "ĐÁP-ÁN-MẬT", ("NGUỒN-MẬT", "Mục 9"))

    ask(store, client, [question])

    [request] = client.requests
    assert question.question in request.user
    assert "MẬT" not in request.system + request.user


def test_model_knows_the_asked_date_and_when_each_passage_applies(store: Store) -> None:
    client = FakeClient(cite("HR-02"))

    ask(store, client)

    january, december, *_ = client.requests
    assert january.user.startswith("Ngày được hỏi: 2027-01-04\n")
    assert december.user.startswith("Ngày được hỏi: 2026-12-01\n")
    dates = {b["tai_lieu"]: (b["hieu_luc_tu"], b["hieu_luc_den"]) for b in blocks(january) + blocks(december)}
    assert dates["HR-02"] == ("2027-01-01", "không ghi")
    assert dates["HR-01"][1] == "2026-12-31"


def test_model_sees_document_titles_with_personal_data_masked(store: Store) -> None:
    client = FakeClient(cite("HR-02"))
    passage = Chunk("PL-01", "v1", "Mục 1", "Mục 1. Mức", "Tối đa 5 ngày.")
    title = "Phụ lục cho nhân viên theo ca, hỏi lan@vsf.vn"
    doc = DocVersion("PL-01", "v1", title, "Phòng Nhân sự", DocStatus.PUBLISHED, date(2026, 1, 1))

    Chatbot(client, Budget(1, 1.0, 60)).reply("Tôi được mấy ngày?", AS_OF, [Passage(passage, doc, False)])

    [request] = client.requests
    assert blocks(request)[0]["ten_tai_lieu"].startswith("Phụ lục cho nhân viên theo ca")
    assert "lan@" not in request.user


def test_model_knows_which_passages_come_from_a_confirmed_policy(store: Store) -> None:
    unconfirmed, confirmed = FakeClient(cite("HR-02")), FakeClient(cite("HR-02"))

    ask(store, unconfirmed)
    store.set_authority("HR-02", "v2", True, "HR")
    ask(store, confirmed)

    def official(request: LLMRequest) -> set[str]:
        return {block["tai_lieu"] for block in blocks(request) if block["nguon_chuan"]}

    assert [official(request) for request in unconfirmed.requests] == [set()] * 4
    january, december, *_ = confirmed.requests
    assert official(january) == {"HR-02"}
    assert official(december) == {"HR-01"}


def test_source_is_correct_only_when_the_expected_clause_is_cited(store: Store) -> None:
    right, *_, clarifying = ask(store, FakeClient(cite("HR-02"))).answers
    wrong = ask(store, FakeClient(cite("HB-04"))).answers[0]

    assert (right.source_correct, right.cited) == (True, ("HR-02@v2#Mục 2.1",))
    assert right.expected_source == "HR-02, Mục 2.1"
    assert wrong.source_correct is False
    assert (clarifying.expected_source, clarifying.source_correct) == (None, None)


@pytest.mark.parametrize("reply", ['{"answer": "1", "cited": [99]}', "không phải JSON"])
def test_invalid_reply_is_an_error_not_an_answer(store: Store, reply: str) -> None:
    answer = ask(store, FakeClient(lambda _: reply)).answers[0]

    assert (answer.answer, answer.source_correct) == (None, None)
    assert answer.error


def test_budget_stops_further_calls(store: Store) -> None:
    client = FakeClient(cite("HR-02"))

    run = run_questions(store, sample(store, client, Budget(1, 1.0, 60)), QUESTIONS, AS_OF, "after")

    assert len(client.requests) == 1
    assert [answer.answer is None for answer in run.answers] == [False, True, True, True]


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Ngày 05/02/2027 áp dụng mức nào?", date(2027, 2, 5)),
        ("Tháng 12/2026 áp dụng mức nào?", date(2026, 12, 1)),
        ("Tháng 01/2027 được mấy ngày?", AS_OF),
        ("Tôi được mấy ngày?", AS_OF),
    ],
)
def test_date_comes_from_the_question(question: str, expected: date) -> None:
    assert asked_date(question, AS_OF) == expected


def test_thong_tin_ca_nhan_dau_dong_khong_toi_mo_hinh() -> None:
    quote = "Mẫu khai:\nc1234567\nB7654321\tanh Nam\nEmail:\nlan@vsf.vn\n0912345678\nHộ chiếu:\nd7654321"
    passage = Chunk("HB-01", "v1", "Mục 1", "Mục 1. Hộ chiếu và liên hệ", quote)
    client = FakeClient(lambda request: json.dumps({"answer": f"Số {request.user[-11:]}", "cited": [1]}))
    doc = DocVersion("HB-01", "v1", "Sổ tay", "Phòng Nhân sự", DocStatus.PUBLISHED, date(2026, 1, 1))
    chatbot = Chatbot(client, Budget(1, 1.0, 60))
    answer, cited = chatbot.reply(
        "Hộ chiếu của tôi là B7654321", AS_OF, [Passage(passage, doc, official=False)]
    )
    [request] = client.requests
    for secret in ("7654321", "lan@", "vsf.vn", "0912345678"):
        assert secret not in request.user
    assert blocks(request)[0]["nguyen_van"].startswith("Mẫu khai:\n")
    assert (answer, cited) == ("Số B7654321", (passage.chunk_id,))


def write(store: Store, folder: Path, doc_id: str, clauses: dict[str, str], ends: str = "") -> None:
    body = "\n\n".join(f"## {heading}\n\n{quote}" for heading, quote in clauses.items())
    head = f"id: {doc_id}\nversion: v1\ntitle: Tài liệu {doc_id}\nowner: Phòng Hành chính\nstatus: published"
    path = folder / f"{doc_id}.md"
    path.write_text(
        f"---\n{head}\neffective_from: 2026-01-01\neffective_to: {ends}\nsupersedes:\n---\n\n{body}\n",
        encoding="utf-8",
    )
    store.add_document(parse_file(path))


def uniform_rules(folder: Path, appendix_ends: str = "") -> Store:
    """Quy định chung, phụ lục cho kho hàng, và các đoạn nhiễu chỉ chừa lại một chỗ khi tìm."""
    store = Store(":memory:")
    general = {
        "Mục 4. Cấp phát": "Nhân viên được cấp tối đa 2 bộ đồng phục mỗi năm.",
        "Mục 5. Ngoại lệ": "Nhân viên kho hàng theo mức riêng tại Phụ lục DP-07-K.",
    }
    write(store, folder, "DP-07", general)
    appendix = {
        "Mục K.1. Đối tượng": "Phụ lục này áp dụng cho nhân viên kho hàng theo Mục 5 của DP-07.",
        "Mục K.2. Mức cấp": "Số lượng tối đa là 4 bộ.",
    }
    write(store, folder, "DP-07-K", appendix, appendix_ends)
    write(
        store, folder, "DP-07-K2", {"Mục 1. Đối tượng": "Dành cho đội bảo vệ.", "Mục 2. Mức": "Tối đa 9 đôi."}
    )
    for n in range(4):
        write(store, folder, f"TIN-{n}", {"Tin": f"Làm ở kho hàng thì hỏi quầy {n} mấy giờ nhận đồng phục."})
    return store


def seen_for(store: Store, question: str) -> tuple[list[str], tuple[str, ...]]:
    client = FakeClient(lambda _: json.dumps({"answer": "4 bộ", "cited": []}))
    run = ask(store, client, [Question("X", question, "4 bộ", ("DP-07-K", "Mục K.2"))])
    return [f"{b['tai_lieu']} {b['muc']}" for b in blocks(client.requests[0])], run.answers[0].retrieved


WAREHOUSE = "Tôi làm ở kho hàng thì được nhận mấy đồng phục?"


def test_limit_in_an_appendix_is_read_with_the_group_it_applies_to(tmp_path: Path) -> None:
    seen, retrieved = seen_for(uniform_rules(tmp_path), WAREHOUSE)

    assert {"DP-07-K Mục K.1. Đối tượng", "DP-07-K Mục K.2. Mức cấp"} <= set(seen)
    assert "DP-07-K@v1#Mục K.2" in retrieved, "quyền xem câu trả lời dựa trên mọi đoạn đã đọc"
    assert not [name for name in seen if name.startswith("DP-07-K2 ")]
    assert len(seen) == len(set(seen)) <= TOP_K + MAX_LINKED


def test_expired_appendix_is_not_followed(tmp_path: Path) -> None:
    seen, _ = seen_for(uniform_rules(tmp_path, appendix_ends="2026-12-31"), WAREHOUSE)

    assert not [name for name in seen if name.startswith("DP-07-K")]
