import assert from "node:assert/strict";
import { test } from "node:test";
import { alert, passage, syncTask } from "../lib/contract.ts";
import { DecodeError } from "../lib/decode.ts";

const visible = {
	chunk_id: "HB-04@v3#Mục 4.2",
	doc_id: "HB-04",
	version: "v3",
	title: "Sổ tay nhân viên",
	owner: "Chủ tài liệu Handbook",
	locator: "Mục 4.2",
	heading: "Mục 4.2. Làm việc từ xa tại Hà Nội",
	quote: "Tối đa 2 ngày/tuần.",
	status: "published",
	effective_from: "2025-01-01",
	effective_to: null,
};
const concealed = {
	chunk_id: "hidden-7f3a91c2",
	doc_id: "HB-04",
	owner: "Chủ tài liệu Handbook",
	quote: null,
	title: "",
	locator: "",
};

const raw = {
	alert_id: "KG-001",
	case_id: "VV-001",
	evidence: "3f2a",
	outdated: [],
	label: "STALE",
	as_of: "2027-01-04",
	status: "pending",
	assignee: "Chủ tài liệu Handbook",
	task: { people: null, reason: "Phụ trách HB-04.", attention: null, mine: false, can_transfer: false, revision: 0, history: [] },
	due_on: "2027-01-11",
	overdue: false,
	judge: "rules",
	hidden: false,
	reason: "Mức cũ.",
	question: null,
	ask: null,
	proposed_text: null,
	problems: [],
	can_decide: true,
	can_approve: true,
	source: visible,
	target: visible,
	source_official: true,
	superseded: null,
	unread: [],
	decisions: [],
};

test("đoạn bị ẩn chỉ giữ mã tài liệu và người phụ trách", () => {
	assert.deepEqual(
		passage({ doc_id: "HB-04", owner: "Chủ tài liệu Handbook", quote: null }, "p"),
		passage(concealed, "p"),
	);
	assert.deepEqual(passage(concealed, "p"), { doc_id: "HB-04", owner: "Chủ tài liệu Handbook", quote: null });
});

test("cảnh báo bị ẩn đọc được dù không có lý do và trích dẫn", () => {
	const read = alert({ ...raw, hidden: true, reason: null, source: concealed, target: concealed }, "a");
	assert.equal(read.hidden, true);
});

test("cảnh báo mở mà thiếu trích dẫn hoặc sai kiểu bị từ chối, kèm tên trường", () => {
	const field = (name: string) => (error: unknown) => error instanceof DecodeError && error.message.includes(name);
	assert.throws(() => alert({ ...raw, target: concealed }, "a"), field("a.target.quote"));
	assert.throws(() => alert({ ...raw, due_on: "11/01/2027" }, "a"), field("a.due_on"));
	assert.throws(() => alert({ ...raw, label: "OK" }, "a"), field("a.label"));
});

test("việc đồng bộ chatbot nêu câu còn thiếu, và lý do lạ bị từ chối", () => {
	const missing = { key: 2, id: "B", question: null, reason: "not_asked", can_waive: true, closes_task: false };
	const task = {
		id: 1,
		target: "bot.example/hoi",
		doc_id: "HR-01",
		as_of: "2027-01-04",
		questions: ["A", "B"],
		opened_at: "2027-01-04T00:00:00Z",
		closed_at: null,
		closed_by: null,
		missing: [missing],
		missing_elsewhere: 0,
		waivers: [{ id: "C", question: null, waived_by: "Lan", waived_at: "2027-01-05T00:00:00Z", note: "Trùng câu A" }],
		closed_unconfirmed: false,
	};
	assert.deepEqual(syncTask(task, "task").missing, [missing]);
	assert.throws(() => syncTask({ ...task, missing: [{ ...missing, reason: "khac" }] }, "task"), DecodeError);
});
