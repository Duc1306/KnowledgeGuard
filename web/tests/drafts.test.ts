import assert from "node:assert/strict";
import { test } from "node:test";
import { draftFileNote, metaChangeText } from "../lib/drafts.ts";
import { canManageAccounts, otherOwnerNote, roleName, type Identity } from "../lib/identity.ts";

test("dòng thông tin đã đổi được viết bằng tiếng Việt", () => {
	assert.equal(metaChangeText({ field: "version", before: "v1", after: "v2" }), "Phiên bản: v1 đổi thành v2.");
	assert.equal(
		metaChangeText({ field: "effective_from", before: "2026-01-01", after: "2027-01-04" }),
		"Ngày có hiệu lực: 01/01/2026 đổi thành 04/01/2027.",
	);
	assert.equal(
		metaChangeText({ field: "visible_to", before: "hr", after: "" }),
		"Ai được xem: bỏ khỏi file, kho giữ thông tin này.",
	);
});

test("file không gỡ được luôn có lý do", () => {
	assert.equal(draftFileNote("intact"), "");
	assert.equal(draftFileNote(null), "");
	for (const file of ["changed", "missing", "unavailable"] as const) assert.notEqual(draftFileNote(file), "");
});

const lan: Identity = { id: "lan", user: "Lan", role: "hr", demo: false };

test("khi chia phòng ban, vai hr là người phân xử và chỉ quản trị quản lý tài khoản", () => {
	const finance = { ...lan, department: "Tài chính", isAdmin: false };
	assert.equal(canManageAccounts(lan), true);
	assert.equal(canManageAccounts(finance), false);
	assert.equal(canManageAccounts({ ...finance, role: "staff", isAdmin: true }), true);
	assert.equal(canManageAccounts({ ...lan, demo: true }), false);
	assert.equal(roleName("hr"), "HR");
	assert.equal(roleName("hr", "Tài chính"), "người phân xử");
	assert.match(otherOwnerNote(["A"], "quyết định", "Tài chính"), /người phân xử quyết định/);
});
