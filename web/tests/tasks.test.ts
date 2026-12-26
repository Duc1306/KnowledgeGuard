import assert from "node:assert/strict";
import { test } from "node:test";
import type { IsoDate } from "../lib/dates.ts";
import { daysText, taskEventLine } from "../lib/wording.ts";
import { parseDays, runsOf, runText } from "../lib/work-days.ts";

const day = (text: string) => text as IsoDate;
const iso = (...days: string[]) => days.map(day);

test("đọc nhiều ngày và khoảng ngày trong một lần gõ", () => {
	assert.deepEqual(parseDays("01/02/2027, 03/02/2027\n30/04/2027 - 02/05/2027\n\n01/02/2027"), {
		days: iso("2027-02-01", "2027-02-03", "2027-04-30", "2027-05-01", "2027-05-02"),
		unread: [],
	});
	assert.deepEqual(parseDays("30/04/2027 đến 01/05/2027").days, iso("2027-04-30", "2027-05-01"));
	assert.deepEqual(parseDays("30-04-2027").days, iso("2027-04-30"));
});

test("ngày không đọc được thì báo lại đúng phần đó, không đoán", () => {
	const { days, unread } = parseDays("Tết, 31/02/2027, 05/02/2027 - 01/02/2027, 01/01/2027 - 01/12/2027, 02/02/2027");
	assert.deepEqual(days, iso("2027-02-02"));
	assert.deepEqual(unread, ["Tết", "31/02/2027", "05/02/2027 - 01/02/2027", "01/01/2027 - 01/12/2027"]);
});

test("các ngày liền nhau cùng loại nằm trên một dòng", () => {
	const marked = [
		{ day: day("2027-02-01"), kind: "off", note: "Nghỉ" },
		{ day: day("2027-02-02"), kind: "off", note: "Nghỉ" },
		{ day: day("2027-02-03"), kind: "off", note: "Khác" },
		{ day: day("2027-02-06"), kind: "work", note: "" },
	] as const;
	assert.deepEqual(runsOf(marked).map(runText), ["01/02/2027 đến 02/02/2027", "03/02/2027", "06/02/2027"]);
});

test("chưa có vụ việc nào để tính thì không ghi 0 ngày", () => {
	assert.equal(daysText({ median: null, cases: 0 }), "chưa tính được");
	assert.equal(daysText({ median: 2.5, cases: 4 }), "2,5 ngày, tính trên 4 vụ việc");
});

test("lịch sử giao việc nêu ai chuyển, cho ai và vì sao", () => {
	const event = { day: day("2027-01-04"), at: "2027-01-04T05:00:00Z", actor: "An (an)", recipient_name: "Bình", reason: "Bình viết câu này" };
	assert.match(taskEventLine({ ...event, kind: "transferred" }), /^An \(an\) chuyển cho Bình lúc .*\. Lý do: Bình viết câu này$/);
	assert.equal(taskEventLine({ ...event, kind: "escalated" }), "Quá hạn, chuyển cho Bình ngày 04/01/2027.");
	assert.equal(taskEventLine({ ...event, kind: "reopened" }), "Việc được mở lại ngày 04/01/2027.");
});
