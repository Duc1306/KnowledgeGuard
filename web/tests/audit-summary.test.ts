import assert from "node:assert/strict";
import { test } from "node:test";
import { auditSummaryOf as sentencesOf, reasonsByPassage } from "../lib/audit-summary.ts";
import type { Passage } from "../lib/contract.ts";
import { fromDay } from "../lib/dates.ts";

const auditSummaryOf = (...input: Parameters<typeof sentencesOf>) => sentencesOf(...input).join(" ");

const audit = (pairs: number, related_pairs: number, unread = 0) => ({
	as_of: fromDay(20_822),
	documents: 12,
	pairs,
	related_pairs,
	unread: Array.from({ length: unread }, () => null),
});

test("dừng sớm mà chưa thấy gì thì chưa kết luận", () => {
	const summary = auditSummaryOf(audit(60, 96), 0);
	assert.match(summary, /^Chưa thể kết luận/);
	assert.match(summary, /60 trong 96 cặp/);
	assert.doesNotMatch(summary, /không thấy cặp đoạn nào/);
});

test("có cặp cần xem lại vẫn nói rõ kết quả chưa đầy đủ", () => {
	const summary = auditSummaryOf(audit(60, 96), 3);
	assert.match(summary, /có 3 cặp đoạn cần xem lại/);
	assert.match(summary, /chưa đầy đủ/);
});

test("chỉ nói không thấy cặp nào trái nhau khi đã đối chiếu hết", () => {
	assert.match(auditSummaryOf(audit(96, 96), 0), /không thấy cặp đoạn nào trái nhau/);
});

test("tài liệu đọc thiếu thì không nói là không thấy gì trái nhau", () => {
	const summary = auditSummaryOf(audit(96, 96, 2), 0);
	assert.match(summary, /^Chưa thể kết luận/);
	assert.match(summary, /Có 2 tài liệu chưa đọc được hết/);
});

test("kho không có đoạn liên quan thì nói là chưa có gì để đối chiếu", () => {
	const summary = auditSummaryOf(audit(0, 0), 0);
	assert.match(summary, /không có hai đoạn nào liên quan/);
	assert.doesNotMatch(summary, /trái nhau/);
});

test("mỗi đoạn chưa kiểm tra chỉ hiện một lần và giữ đủ lý do", () => {
	const visible = (locator: string): Passage => ({
		chunk_id: `HB-04@v3#${locator}`,
		doc_id: "HB-04",
		version: "v3",
		title: "Sổ tay nhân viên",
		owner: "Chủ tài liệu Handbook",
		locator,
		heading: locator,
		quote: "Tối đa 2 ngày/tuần.",
		status: "published",
		effective_from: fromDay(20_000),
		effective_to: null,
	});
	const hidden: Passage = { doc_id: "BOD", owner: "Ban giám đốc", quote: null };

	const groups = reasonsByPassage([
		{ passage: visible("Mục 1"), reason: "Chưa đối chiếu với A." },
		{ passage: hidden, reason: "Bị ẩn." },
		{ passage: visible("Mục 2"), reason: "Chưa đối chiếu với A." },
		{ passage: visible("Mục 1"), reason: "Chưa đối chiếu với B." },
		{ passage: hidden, reason: "Bị ẩn." },
	]);

	assert.deepEqual(
		groups.map(({ passage, reason }) => [passage.quote === null ? passage.doc_id : passage.locator, reason]),
		[
			["Mục 1", "Chưa đối chiếu với A. Chưa đối chiếu với B."],
			["BOD", "Bị ẩn."],
			["Mục 2", "Chưa đối chiếu với A."],
		],
	);
});
