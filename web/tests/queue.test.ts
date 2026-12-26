import assert from "node:assert/strict";
import { test } from "node:test";
import type { CaseItem } from "../lib/contract.ts";
import { inQueueOrder, waitingAfter } from "../lib/queue.ts";

type Given = { status?: CaseItem["status"]; overdue?: boolean; can_decide?: boolean; hidden?: boolean };

const item = (case_id: string, { status = "pending", overdue = false, can_decide = true, hidden = false }: Given = {}) =>
	({ case_id, status, overdue, alert: status === "upcoming" ? null : { can_decide, hidden } }) as CaseItem;
const ids = (cases: readonly CaseItem[]) => cases.map(({ case_id }) => case_id);

test("việc quá hạn đứng trước, phần còn lại giữ thứ tự của API", () => {
	assert.deepEqual(ids(inQueueOrder([item("A"), item("B", { overdue: true }), item("C")])), ["B", "A", "C"]);
});

test("việc tiếp theo là việc đứng sau việc vừa quyết định, rồi mới vòng lại đầu", () => {
	const before = [item("A"), item("B"), item("C"), item("D")];
	assert.deepEqual(ids(waitingAfter("B", before, [item("A"), item("C"), item("D")])), ["C", "D", "A"]);
	assert.deepEqual(ids(waitingAfter("D", before, before)), ["A", "B", "C"]);
});

test("thứ tự theo danh sách người dùng nhìn thấy, với việc quá hạn ở trên", () => {
	const cases = [item("A"), item("B", { overdue: true }), item("C")];
	assert.deepEqual(ids(waitingAfter("B", cases, cases)), ["A", "C"]);
});

test("chỉ tính việc còn chờ mà người đang xem được quyết định", () => {
	const cases = [
		item("A"),
		item("B", { status: "approved" }),
		item("C", { can_decide: false }),
		item("D", { status: "upcoming" }),
		item("H", { hidden: true }),
		item("E"),
	];
	assert.deepEqual(ids(waitingAfter("A", cases, cases)), ["E"]);
	assert.deepEqual(waitingAfter("A", cases, [item("A", { status: "approved" })]), []);
});

test("mở từ liên kết ngoài danh sách thì bắt đầu từ đầu, việc mới xuất hiện đứng cuối", () => {
	const before = [item("A"), item("B")];
	assert.deepEqual(ids(waitingAfter("X", before, before)), ["A", "B"]);
	assert.deepEqual(ids(waitingAfter("A", before, [item("N"), item("B")])), ["B", "N"]);
});
