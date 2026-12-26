import assert from "node:assert/strict";
import { test } from "node:test";
import { documentInfo, type Gap, type Reading } from "../lib/contract.ts";
import { readingNote, readingSummary } from "../lib/reading.ts";

const gap: Gap = { kind: "text_box", reason: "Chữ trong hộp chữ chưa được đọc.", matters: true, place: "Mục 2", excerpt: null };
const partial: Reading = {
	status: "partial",
	needs_review: true,
	parser: "docx-2",
	outdated: false,
	pages: null,
	blocks: 13,
	gaps: [gap],
	confirmed: false,
	history: [],
};

test("danh sách kho chỉ nhắc phần thiếu có thể ảnh hưởng", () => {
	const small = { ...partial, needs_review: false, gaps: [{ ...gap, matters: false }] };
	assert.equal(readingNote(partial), "Có phần chưa đọc được");
	assert.equal(readingNote(small), null);
	assert.equal(readingNote({ ...partial, needs_review: false }), "Phần chưa đọc được đã có người tự đọc");
	assert.equal(readingNote({ status: "unknown", needs_review: true, gaps: [] }), "Chưa rõ đã đọc đủ chưa");
	assert.equal(readingNote({ status: "full", needs_review: false, gaps: [] }), null);
});

test("mức đọc nêu số trang của PDF hoặc số đoạn đọc được", () => {
	assert.equal(readingSummary(partial), "Đọc thiếu một phần, đọc được 13 đoạn");
	assert.equal(readingSummary({ status: "full", outdated: false, pages: 4, blocks: null }), "Không phát hiện phần bị bỏ qua, file có 4 trang");
	assert.equal(
		readingSummary({ status: "full", outdated: true, pages: 4, blocks: null }),
		"Không phát hiện phần bị bỏ qua, file có 4 trang. Bản này do bộ đọc cũ đọc, tải lại đúng file để đọc lại",
	);
});

test("vai không được xem thì tài liệu không có mức đọc", () => {
	const hidden = {
		doc_id: "QC",
		version: "v1",
		title: "QC",
		owner: "Hành chính Hà Nội",
		status: "published",
		effective_from: "2026-01-01",
		effective_to: null,
		supersedes: null,
		confirmed: false,
		can_confirm: false,
		authority_changes: [],
		reading: null,
		can_confirm_reading: false,
		department: null,
		can_update: false,
		withdrawn: false,
		awaiting_classification: false,
		local_only: false,
		access_changes: [],
		versions: ["v1"],
		visible_to: null,
		readable: false,
	};
	assert.equal(documentInfo(hidden, "d").reading, null);
	assert.equal(documentInfo({ ...hidden, reading: partial }, "d").reading?.gaps[0]?.place, "Mục 2");
});
