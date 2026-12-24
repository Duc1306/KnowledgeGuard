import assert from "node:assert/strict";
import { test } from "node:test";
import type { Decision } from "../lib/contract.ts";
import { exceptionNote } from "../lib/wording.ts";

const by = (decided_by: string, decision: Decision["decision"], note: string): Decision => ({
	decision,
	decided_by,
	decided_at: "2027-01-05T02:00:00Z",
	note,
});

test("ngoại lệ nêu người quyết định gần nhất và lý do", () => {
	const text = exceptionNote([
		by("Phòng Nhân sự", "exception", "Lý do cũ."),
		by("Phòng Nhân sự", "verify", "Hỏi lại."),
		by("Hành chính Hà Nội", "exception", "Nhóm trực được duyệt riêng."),
	]);
	assert.match(text ?? "", /^Hành chính Hà Nội .*05\/01\/2027.*Lý do: Nhóm trực được duyệt riêng\.$/);
});

test("ngoại lệ không có ghi chú được nói rõ", () => {
	assert.match(exceptionNote([by("Phòng Nhân sự", "exception", "")]) ?? "", /không ghi lý do/);
	assert.equal(exceptionNote([by("Phòng Nhân sự", "verify", "")]), null);
});
