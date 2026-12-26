import assert from "node:assert/strict";
import { test } from "node:test";
import type { MissingPairs } from "../lib/contract.ts";
import { fromDay, type IsoDate } from "../lib/dates.ts";
import { missingNotes, summaryOf as sentencesOf } from "../lib/scan-summary.ts";

const summaryOf = (...input: Parameters<typeof sentencesOf>) => sentencesOf(...input).join(" ");

const NONE: MissingPairs = { failed: 0, blocked: 0, unreached: 0 };
const shown = { passage: { doc_id: "POL", quote: "Nguyên văn." } };
const concealed = { passage: { doc_id: "TC-01", quote: null } };
const list = <T>(count: number, item: T) => Array.from({ length: count }, () => item);
const coming = (...dates: (string | null)[]) => dates.map((day) => ({ applies_from: day as IsoDate | null }));

const scan = (compared_pairs: number | null, missing: Partial<MissingPairs> = {}) => ({
	doc_id: "POL",
	as_of: fromDay(20_822),
	compared_pairs,
	missing_pairs: compared_pairs === null ? null : { ...NONE, ...missing },
	unchecked: list(0, shown),
	unread: list(0, null),
	upcoming: coming(),
});

const ALL_CLEAR = /chưa thấy điểm trái|không có đoạn nào trái/;

test("không có cặp nào để so thì không nói là không có điểm trái", () => {
	const summary = summaryOf(scan(0), 0);
	assert.match(summary, /^Chưa có đoạn khác để đối chiếu với POL\./);
	assert.match(summary, /04\/01\/2027/);
	assert.doesNotMatch(summary, ALL_CLEAR);
});

test("0 cặp vì điều khoản được bỏ qua thì không nói là kho chưa có đoạn khác", () => {
	const summary = summaryOf({ ...scan(0), unchecked: list(2, shown) }, 0);
	assert.match(summary, /^Lượt quét này chưa đối chiếu cặp nào với POL\./);
	assert.doesNotMatch(summary, ALL_CLEAR);
});

test("còn cặp chưa xét thì nêu số đã xét, tổng số tìm thấy và số còn lại", () => {
	const summary = summaryOf(scan(8, { failed: 1, blocked: 2, unreached: 1 }), 0);
	assert.match(summary, /^Đã đối chiếu 8 trong 12 cặp tìm thấy\. Còn 4 cặp cần kiểm tra\./);
	assert.doesNotMatch(summary, ALL_CLEAR);
	assert.match(summaryOf(scan(8, { failed: 4 }), 3), /có 3 đoạn cần xem lại\. Đã đối chiếu 8 trong 12 cặp/);
});

test("mỗi lý do còn thiếu có một dòng kèm cách xử lý", () => {
	assert.deepEqual(missingNotes(NONE), []);
	const notes = missingNotes({ failed: 1, blocked: 2, unreached: 3 });
	assert.equal(notes.length, 3);
	for (const [index, start] of ["3 cặp chưa tới lượt", "2 cặp không được gửi", "1 cặp chưa có kết luận"].entries())
		assert.ok(notes[index]?.startsWith(start), notes[index]);
});

test("đã xét hết và không có cảnh báo thì chỉ kết luận trong số cặp đã xét", () => {
	assert.match(summaryOf(scan(8), 0), /^Trong 8 cặp đã đối chiếu, chưa thấy điểm trái với POL\./);
});

test("ngoại lệ đã duyệt được nêu riêng", () => {
	const summary = summaryOf(scan(8), 0, 2);
	assert.match(summary, /chưa thấy điểm trái với POL\. Không tính 2 ngoại lệ đã duyệt\./);
	assert.match(summary, /Ngoại lệ chỉ được xét cho ngày đối chiếu này\./);
	assert.doesNotMatch(summaryOf(scan(8), 0), /ngoại lệ/);
});

test("điều khoản bỏ qua theo thiết kế không phải cặp còn thiếu", () => {
	const summary = summaryOf({ ...scan(3), unchecked: list(5, shown) }, 0);
	assert.match(summary, /^Trong 3 cặp đã đối chiếu, chưa thấy điểm trái/);
	assert.match(summary, /5 điều khoản của POL không nằm trong lượt quét này/);
	assert.doesNotMatch(summary, /cần kiểm tra/);
});

test("tài liệu đọc thiếu thì chưa kết luận, dù mọi cặp tìm thấy đã đối chiếu", () => {
	const summary = summaryOf({ ...scan(3), unread: list(1, null) }, 0);
	assert.match(summary, /Còn 1 tài liệu chưa đọc được hết, nên chưa thể kết luận\./);
	assert.doesNotMatch(summary, ALL_CLEAR);
	assert.match(summaryOf({ ...scan(3), unread: list(1, null) }, 3), /3 đoạn cần xem lại.*Còn 1 tài liệu/);
});

test("phần người xem không được đọc mà chưa kiểm tra cũng chặn kết luận, không kèm con số", () => {
	const summary = summaryOf({ ...scan(3), unchecked: [concealed] }, 0);
	assert.match(summary, /tài liệu bạn không được xem chưa được kiểm tra, nên chưa thể kết luận\./);
	assert.doesNotMatch(summary, ALL_CLEAR);
	const ownClause = { passage: { doc_id: "POL", quote: null } };
	assert.match(summaryOf({ ...scan(3), unchecked: [ownClause] }, 0), ALL_CLEAR);
});

test("còn phần chưa đọc hoặc chưa kiểm tra thì câu đầu đã nói chưa thể kết luận", () => {
	for (const gap of [{ unread: list(1, null) }, { unchecked: [concealed] }])
		assert.match(sentencesOf({ ...scan(3), ...gap }, 0)[0] ?? "", /^Còn .*nên chưa thể kết luận\.$/);
});

test("chỉ có thay đổi tương lai thì nêu ngày áp dụng", () => {
	const summary = summaryOf({ ...scan(3), upcoming: coming("2027-03-01", "2027-02-01") }, 0);
	assert.match(summary, /^Có 2 đoạn cần chuẩn bị sửa, sớm nhất từ ngày 01\/02\/2027\. Đến ngày đó hãy quét lại\./);
	assert.match(summary, /Đã đối chiếu hết 3 cặp tìm thấy\./);
	assert.doesNotMatch(summary, ALL_CLEAR);
	const single = summaryOf({ ...scan(1), upcoming: coming("2027-02-01") }, 0);
	assert.match(single, /^Có 1 đoạn cần chuẩn bị sửa, từ ngày 01\/02\/2027\./);
	const unknown = summaryOf({ ...scan(1), upcoming: coming(null) }, 0);
	assert.match(unknown, /^Có 1 đoạn cần chuẩn bị sửa trước khi thay đổi có hiệu lực\./);
});

test("kết quả cũ không có số liệu thì nói là chưa có", () => {
	const summary = summaryOf(scan(null), 0);
	assert.match(summary, /^Chưa có số liệu về phạm vi quét\./);
	assert.doesNotMatch(summary, ALL_CLEAR);
	assert.match(summaryOf(scan(null), 2), /có 2 đoạn cần xem lại\. Chưa có số liệu về phạm vi quét\./);
});
