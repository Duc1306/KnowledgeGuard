import assert from "node:assert/strict";
import { test } from "node:test";
import { filterDocuments } from "../lib/library-filter.ts";

const DOCUMENTS = [
	{ doc_id: "HB-04", title: "Sổ tay nhân viên, chương 4", owner: "Chủ tài liệu Handbook" },
	{ doc_id: "FAQ-DN", title: "Câu hỏi thường gặp, chi nhánh Đà Nẵng", owner: "Hành chính Đà Nẵng" },
	{ doc_id: "FAQ-HN", title: "Câu hỏi thường gặp, văn phòng Hà Nội", owner: "Hành chính Hà Nội" },
];
const found = (query: string) => filterDocuments(DOCUMENTS, query).map(({ doc_id }) => doc_id);

test("gõ không dấu vẫn tìm được tên, mã và người phụ trách có dấu", () => {
	assert.deepEqual(found("so tay"), ["HB-04"]);
	assert.deepEqual(found("da nang"), ["FAQ-DN"]);
	assert.deepEqual(found("faq-hn"), ["FAQ-HN"]);
	assert.deepEqual(found("handbook"), ["HB-04"]);
});

test("gõ có dấu theo cả hai kiểu mã hóa đều tìm được", () => {
	assert.deepEqual(found("Đà Nẵng"), ["FAQ-DN"]);
	assert.deepEqual(found("Đà Nẵng".normalize("NFD")), ["FAQ-DN"]);
});

test("phải có đủ mọi từ, không cần đúng thứ tự", () => {
	assert.deepEqual(found("ha noi cau hoi"), ["FAQ-HN"]);
	assert.deepEqual(found("ha noi so tay"), []);
});

test("từ gõ dở khớp phần đầu của một từ, không khớp giữa từ", () => {
	assert.deepEqual(found("hand"), ["HB-04"]);
	assert.deepEqual(found("ho"), ["FAQ-DN", "FAQ-HN"]);
	assert.deepEqual(found("oi"), []);
});

test("ô lọc trống thì giữ cả danh sách", () => {
	assert.equal(found("   ").length, DOCUMENTS.length);
});
