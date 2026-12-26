import assert from "node:assert/strict";
import { test } from "node:test";
import {
	changeOf,
	changesBetween,
	changeSummary,
	differentSetup,
	libraryChanges,
	outcomeText,
	runSummary,
	sourceText,
	splitTechnical,
	unknownSetup,
} from "../lib/chat-compare.ts";
import type { ChatAnswer, ChatRun, Outcome } from "../lib/contract.ts";
import { chatRun } from "../lib/contract.ts";

const answer = (id: string, outcome: Outcome): ChatAnswer => ({
	id,
	question: "",
	expected: "",
	expected_source: null,
	retrieved: [],
	answer: "",
	cited: [],
	source_correct: null,
	error: null,
	hidden: false,
	withheld: [],
	outcome,
	reason: "",
	sources: [],
	reviews: [],
	can_review: false,
});

const run = (fields: Partial<ChatRun> = {}): ChatRun => ({
	...chatRun(
		{
			run_id: "r",
			stage: "before",
			as_of: "2027-01-04",
			model: "m1",
			created_at: "2027-01-04T00:00:00Z",
			target: "http",
			target_name: "bot.example/hoi",
			prompt_version: "p1",
			retrieval: "top_k=5",
			index_version: null,
			run_number: 1,
			library: [{ doc_id: "HR-01", version: "v1" }],
			answers: [],
		},
		"run",
	),
	...fields,
});

test("câu đang đúng mà hỏng đi thì được báo là giảm chất lượng", () => {
	for (const after of ["index_outdated", "source_missing", "wrong_answer", "error"] as const)
		assert.equal(changeOf("correct", after), "worse", after);
	assert.equal(changeOf("needs_review", "index_outdated"), "worse");
});

test("chưa có người xác nhận thì không báo là tốt lên hay không đổi", () => {
	assert.equal(changeOf("index_outdated", "needs_review"), "source_fixed");
	for (const before of ["needs_review", "correct", "wrong_answer"] as const)
		assert.equal(changeOf(before, "needs_review"), "unknown", before);
	assert.equal(changeOf("needs_review", "correct"), "unknown");
});

test("chỉ báo tốt lên khi câu sau đã được xác nhận đúng", () => {
	assert.equal(changeOf("index_outdated", "correct"), "better");
	assert.equal(changeOf("correct", "correct"), "same");
	assert.equal(changeOf("index_outdated", "wrong_answer"), "still_failing");
	assert.equal(changeOf("error", "correct"), "unknown");
	assert.equal(changeOf("unchecked", "correct"), "unknown");
});

test("chỉ so những câu có ở cả hai lượt và đếm cả câu giảm", () => {
	const before = run({ answers: [answer("Q1", "index_outdated"), answer("Q2", "correct"), answer("Q3", "correct")] });
	const after = run({ answers: [answer("Q1", "correct"), answer("Q2", "source_missing"), answer("Q9", "correct")] });
	const changes = changesBetween(before, after);
	assert.deepEqual([...changes], [["Q1", "better"], ["Q2", "worse"]]);
	assert.equal(changeSummary(changes.values()), "1 câu tốt lên; 1 câu giảm chất lượng");
});

test("nêu thiết lập khác nhau và thiết lập chatbot không cho biết", () => {
	assert.deepEqual(differentSetup(run(), run()), []);
	assert.deepEqual(differentSetup(run(), run({ prompt_version: "p2", target_name: "khac" })), [
		"chatbot",
		"bộ hướng dẫn của chatbot",
	]);
	assert.deepEqual(differentSetup(run(), run({ model: null })), ["mô hình trả lời"]);
	assert.deepEqual(unknownSetup(run({ retrieval: null }), run({ retrieval: null })), ["cách tìm tài liệu"]);
});

test("nêu tài liệu đã đổi trong kho giữa hai lượt", () => {
	const after = run({
		library: [
			{ doc_id: "HR-02", version: "v2" },
			{ doc_id: "FAQ", version: "v2" },
		],
	});
	const before = run({
		library: [
			{ doc_id: "HR-01", version: "v1" },
			{ doc_id: "FAQ", version: "v1" },
		],
	});
	assert.deepEqual(libraryChanges(before, after), ["FAQ từ v1 sang v2", "HR-01 v1 không còn áp dụng", "thêm HR-02 v2"]);
	assert.equal(libraryChanges(run({ library: [] }), after), null);
});

test("mỗi lượt đếm câu theo trạng thái, việc cần sửa đứng trước việc chờ người xem", () => {
	const answers = [answer("Q1", "needs_review"), answer("Q2", "index_outdated"), answer("Q3", "needs_review")];
	assert.equal(runSummary({ answers }), "1 câu còn dùng nguồn cũ, 2 câu cần người xem");
});

test("câu chưa được hỏi thì nói là chưa có câu trả lời, câu có trả lời mà chưa xét thì không", () => {
	assert.equal(outcomeText({ ...answer("Q1", "unchecked"), answer: null }), "Chưa có câu trả lời");
	assert.equal(outcomeText(answer("Q1", "unchecked")), "Chưa kiểm tra được");
	assert.equal(outcomeText({ ...answer("Q1", "unchecked"), answer: null, hidden: true }), "Chưa kiểm tra được");
});

test("tên biến cấu hình được tách khỏi phần dành cho HR mà không mất câu nào", () => {
	assert.deepEqual(splitTechnical("Chatbot đích từ chối (mã 403). Kiểm tra KG_CHAT_TARGET_KEY."), {
		plain: "Chatbot đích từ chối (mã 403).",
		technical: "Kiểm tra KG_CHAT_TARGET_KEY.",
	});
	assert.deepEqual(splitTechnical("Không kết nối được. Kiểm tra mạng nội bộ."), {
		plain: "Không kết nối được. Kiểm tra mạng nội bộ.",
		technical: "",
	});
});

test("nguồn không ghi đoạn chỉ hiện mã tài liệu và phiên bản", () => {
	assert.equal(sourceText({ doc_id: "HR-02", version: "v2", locator: null }), "HR-02 v2");
	assert.equal(sourceText({ doc_id: "HR-02", version: "v2", locator: "Mục 2.1" }), "HR-02 v2, Mục 2.1");
});
