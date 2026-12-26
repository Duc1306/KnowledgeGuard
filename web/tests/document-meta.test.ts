import assert from "node:assert/strict";
import { test } from "node:test";
import { documentInfo } from "../lib/contract.ts";
import { ALL_ROLES, draftFor, EMPTY_META, fixedFileName, needsMeta, nextVersion, readMeta, withDocument } from "../lib/document-meta.ts";

const handbook = documentInfo(
	{
		doc_id: "HB-04",
		version: "v3",
		title: "Sổ tay nhân viên",
		owner: "Chủ tài liệu Handbook",
		status: "published",
		effective_from: "2025-01-01",
		effective_to: null,
		supersedes: null,
		confirmed: false,
		can_confirm: true,
		can_update: true,
		withdrawn: false,
		awaiting_classification: false,
		local_only: false,
		access_changes: [],
		authority_changes: [],
		reading: null,
		can_confirm_reading: false,
		department: null,
		versions: ["v3", "v4"],
		visible_to: ["hr"],
		readable: true,
	},
	"d",
);
const filled = { ...EMPTY_META, docId: "HR-05", title: "Quy chế", owner: "Phòng Nhân sự", from: "1/2/2027", visibleTo: ALL_ROLES };

test("chỉ file Word và PDF cần nhập thông tin", () => {
	assert.deepEqual(["a.docx", "A.PDF", "a.md", "a.doc"].map(needsMeta), [true, true, false, false]);
});

test("mã đã có thì điền sẵn và giữ nguyên giới hạn người xem", () => {
	const draft = withDocument(EMPTY_META, "HB-04", [handbook]);
	assert.equal(draft.version, "v5");
	assert.equal(draft.owner, "Chủ tài liệu Handbook");
	assert.deepEqual(draft.visibleTo, ["hr"]);
	assert.deepEqual(withDocument(EMPTY_META, "HB-9", [handbook]), { ...EMPTY_META, docId: "HB-9" });
});

test("tài liệu chờ phân loại không gợi ý sẵn vai nào được xem", () => {
	const waiting = { ...handbook, awaiting_classification: true, visible_to: [] };
	assert.deepEqual(withDocument(EMPTY_META, "HB-04", [waiting]).visibleTo, []);
});

test("tải lại bản sửa thì thông tin của tài liệu được điền sẵn", () => {
	const draft = draftFor(fixedFileName("HB-04", ".docx").replace(".docx", " (1).docx"), "", [handbook]);
	assert.deepEqual([draft.docId, draft.version, draft.title, draft.visibleTo], ["HB-04", "v5", "Sổ tay nhân viên", ["hr"]]);
	assert.equal(draft.from, "", "ngày hiệu lực của bản mới phải do người dùng nhập");
	assert.equal(draftFor("HB-04.docx", "", [handbook]).version, "v1");
});

test("tên file gợi ý tên và mã, nhưng không gợi ý ai được xem", () => {
	const draft = draftFor("HR-05_Quy chế  làm thêm giờ.DOCX", "Phòng Nhân sự");
	assert.deepEqual([draft.docId, draft.title, draft.owner], ["HR-05", "Quy chế làm thêm giờ", "Phòng Nhân sự"]);
	assert.deepEqual(draft.visibleTo, []);
	assert.deepEqual([draftFor("so-tay.pdf", "").docId, draftFor("so-tay.pdf", "").title], ["", "so tay"]);
	assert.equal(draftFor("HR-05.docx", "").title, "HR-05");
});

test("phiên bản kế tiếp bỏ qua số đã dùng", () => {
	assert.equal(nextVersion("v1.9", ["v1.9", "v1.10"]), "v1.11");
	assert.equal(nextVersion("cuối", ["cuối"]), "cuối-2");
});

test("đọc đủ thông tin và đổi ngày sang dạng của API", () => {
	const read = readMeta({ ...filled, to: "31/12/2027" });
	assert.ok("meta" in read);
	assert.equal(read.meta.effective_from, "2027-02-01");
	assert.equal(read.meta.effective_to, "2027-12-31");
});

test("báo đúng ô còn thiếu hoặc sai", () => {
	const read = readMeta({ ...filled, title: " ", to: "1/1/2027", supersedes: "HR-05", visibleTo: [] });
	assert.ok("problems" in read);
	assert.deepEqual(Object.keys(read.problems).sort(), ["supersedes", "title", "to", "visibleTo"]);
});
