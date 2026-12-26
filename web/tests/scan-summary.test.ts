import assert from "node:assert/strict";
import { test } from "node:test";
import { fromDay } from "../lib/dates.ts";
import { summaryOf } from "../lib/scan-summary.ts";

const scan = (unchecked: number, unread = 0) => ({
	doc_id: "HR-02",
	as_of: fromDay(20_822),
	unchecked: Array.from({ length: unchecked }, () => null),
	unread: Array.from({ length: unread }, () => null),
});

test("không có cảnh báo nhưng còn mục chưa kiểm tra thì chưa kết luận", () => {
	const summary = summaryOf(scan(2), 0);
	assert.match(summary, /^Chưa thể kết luận/);
	assert.match(summary, /còn 2 mục chưa được kiểm tra/);
});

test("có cảnh báo vẫn nhắc các mục chưa kiểm tra", () => {
	assert.match(summaryOf(scan(1), 3), /3 đoạn cần xem lại và còn 1 mục chưa được kiểm tra/);
});

test("tài liệu đọc thiếu thì chưa kết luận, dù mọi đoạn đọc được đã đối chiếu", () => {
	const summary = summaryOf(scan(0, 1), 0);
	assert.match(summary, /^Chưa thể kết luận/);
	assert.match(summary, /còn 1 tài liệu chưa đọc được hết/);
	assert.match(summaryOf(scan(0, 1), 3), /3 đoạn cần xem lại và còn 1 tài liệu chưa đọc được hết/);
});

test("chỉ nói không có đoạn nào trái khi đã kiểm tra hết", () => {
	assert.match(summaryOf(scan(0), 0), /không có đoạn nào trái với HR-02/);
});
