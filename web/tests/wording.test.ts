import assert from "node:assert/strict";
import { test } from "node:test";
import type { Decision } from "../lib/contract.ts";
import { exceptionNote, observationLine, overviewSentence, reopenedNote, statesCode } from "../lib/wording.ts";
import type { IsoDate } from "../lib/dates.ts";

const by = (decided_by: string, decision: Decision["decision"], note: string): Decision => ({
	decision,
	decided_by,
	decided_at: "2027-01-05T02:00:00Z",
	note,
	scope: "",
	basis: "",
	expires_on: null,
});

test("câu tóm tắt nêu số quá hạn, kể cả khi bằng 0", () => {
	assert.match(overviewSentence({ documents: 3, unfinished: 2, overdue: 0 }), /Còn 2 .* chưa có cảnh báo nào quá hạn\.$/);
	assert.match(overviewSentence({ documents: 3, unfinished: 2, overdue: 1 }), /1 cảnh báo đã quá hạn\.$/);
	assert.match(overviewSentence({ documents: 3, unfinished: 0, overdue: 0 }), /Không còn cảnh báo nào/);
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

test("ngoại lệ có hạn nêu đủ phạm vi, căn cứ và ngày cuối còn giá trị", () => {
	const limited = {
		...by("Phòng Nhân sự", "exception", "Đã ký."),
		scope: "Chi nhánh Đà Nẵng",
		basis: "CV-12",
		expires_on: "2027-03-31" as IsoDate,
	};
	const text = exceptionNote([limited]) ?? "";
	for (const part of ["Chi nhánh Đà Nẵng", "CV-12", "31/03/2027"]) assert.ok(text.includes(part), part);

	const again = (outdated: readonly unknown[]) => reopenedNote({ status: "pending", decisions: [limited], outdated });
	assert.match(again([]) ?? "", /hết hạn/);
	assert.match(again([{}]) ?? "", /tài liệu đã đổi/);
	assert.equal(reopenedNote({ status: "exception", decisions: [limited], outdated: [] }), null);
});

test("việc sắp tới không được viết như đang trái chính sách", () => {
	const day = "2026-12-28" as IsoDate;
	const coming = observationLine({ as_of: day, applies_from: "2027-01-01" as IsoDate, label: "STALE" });
	assert.match(coming, /28\/12\/2026: chưa trái, sẽ .* 01\/01\/2027/);
	assert.match(observationLine({ as_of: day, applies_from: null, label: "STALE" }), /28\/12\/2026: lỗi thời$/);
});

test("tên đã nêu mã thì nhận ra, mã chỉ là một phần của mã khác thì không", () => {
	assert.equal(statesCode({ title: "Chính sách làm việc từ xa HR-02", doc_id: "HR-02" }), true);
	assert.equal(statesCode({ title: "Phụ lục LV-02-A: Nhân viên theo ca", doc_id: "LV-02" }), false);
	assert.equal(statesCode({ title: "Sổ tay nhân viên", doc_id: "HB-04" }), false);
});
