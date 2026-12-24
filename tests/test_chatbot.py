import json
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from knowledgeguard.chatbot import (
    Chatbot,
    ChatRun,
    Passage,
    Question,
    asked_date,
    list_runs,
    load_questions,
    run_questions,
)
from knowledgeguard.ingest import parse_dir, parse_file
from knowledgeguard.llm_judge import Budget, LLMReply, LLMRequest
from knowledgeguard.models import Chunk, DocStatus, DocVersion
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
    chatbot = Chatbot(client, Budget(20, 1.0, 60))
    return run_questions(
        store, lambda on: build_retriever(store, on, None), chatbot, questions, AS_OF, "before"
    )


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
    store.confirm_authority("HR-02", "v2")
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
    chatbot = Chatbot(client, Budget(1, 1.0, 60))

    run = run_questions(
        store, lambda on: build_retriever(store, on, None), chatbot, QUESTIONS, AS_OF, "after"
    )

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
