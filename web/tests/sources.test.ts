import assert from "node:assert/strict";
import { test } from "node:test";
import type { ChatAnswer, Passage } from "../lib/contract.ts";
import { passage } from "../lib/contract.ts";
import { citedSources, isExpectedSource, readableSource, retrievalOf } from "../lib/sources.ts";

const at = (doc_id: string, locator: string): Passage =>
	passage(
		{
			chunk_id: `${doc_id}@v2#${locator}`,
			doc_id,
			version: "v2",
			title: "",
			owner: "",
			locator,
			heading: locator,
			quote: "Tối đa 1 ngày/tuần.",
			status: "published",
			effective_from: "2027-01-01",
			effective_to: null,
		},
		"passage",
	);

test("nhận ra nguồn mong đợi theo mã tài liệu và vị trí", () => {
	assert.equal(isExpectedSource(at("HR-02", "Mục 2.1"), "HR-02, Mục 2.1"), true);
});

test("không nhận nhầm đoạn hoặc tài liệu có tên gần giống", () => {
	assert.equal(isExpectedSource(at("HR-02", "Mục 2"), "HR-02, Mục 2.1"), false);
	assert.equal(isExpectedSource(at("LV-02-A", "Mục 1"), "LV-02, Mục 1"), false);
	assert.equal(isExpectedSource(at("HR-01", "Mục 2.1"), "HR-02, Mục 2.1"), false);
});

test("đoạn bị ẩn không được nhận là nguồn mong đợi", () => {
	assert.equal(isExpectedSource({ doc_id: "HR-02", owner: "Phòng Nhân sự", quote: null }, "HR-02"), false);
});

test("mã đoạn hiển thị thành mã tài liệu và vị trí", () => {
	assert.equal(readableSource("HR-02@v2#Mục 2.1"), "HR-02, Mục 2.1");
	assert.equal(readableSource("HR-02, Mục 2.1"), "HR-02, Mục 2.1");
});

const hidden = (doc_id: string): Passage => ({ doc_id, owner: "Phòng Nhân sự", quote: null });
const answered = (retrieved: Passage[], cited: string[]): ChatAnswer => ({
	id: "Q1",
	question: "",
	expected: "",
	expected_source: null,
	retrieved,
	answer: null,
	cited,
	source_correct: null,
	error: null,
	hidden: false, withheld: [],
	outcome: "needs_review",
	reason: "",
	sources: [],
	reviews: [],
	can_review: false,
});

test("nguồn được dẫn mà bị ẩn không lộ mã đoạn", () => {
	const answer = answered([at("HR-02", "Mục 2.1"), hidden("HB-04")], ["HR-02@v2#Mục 2.1", "hidden-7f3a91c2"]);
	assert.deepEqual(citedSources(answer), ["HR-02, Mục 2.1", "nguồn bạn không được xem"]);
});

test("không kết luận thiếu nguồn mong đợi khi đoạn của tài liệu đó bị ẩn", () => {
	assert.equal(retrievalOf(answered([hidden("HR-02")], []), "HR-02"), "unknown");
	assert.equal(retrievalOf(answered([hidden("HB-04")], []), "HR-02, Mục 2.1"), "missing");
	assert.equal(retrievalOf(answered([hidden("HR-02"), at("HR-02", "Mục 2.1")], []), "HR-02, Mục 2.1"), "found");
});
