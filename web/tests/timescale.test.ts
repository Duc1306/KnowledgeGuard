import assert from "node:assert/strict";
import { test } from "node:test";
import { addMonths, formatDate, fromDay, isIsoDate, parseTypedDate, toDay, type IsoDate } from "../lib/dates.ts";
import {
	dayAt,
	dayCount,
	domainAround,
	domainIncluding,
	inForce,
	monthTicks,
	positionOf,
	spanOf,
} from "../lib/timescale.ts";

function iso(value: string): IsoDate {
	assert.ok(isIsoDate(value), value);
	return value;
}

const domain = domainAround(iso("2027-01-04"), iso("2027-01-01"));

test("thước mở trọn tháng quanh ngày đối chiếu và ngày chuyển giao", () => {
	assert.equal(fromDay(domain.first), "2026-11-01");
	assert.equal(fromDay(domain.last), "2027-02-28");
	assert.equal(dayCount(domain), 120);
});

test("thước đứng yên khi ngày nằm trong, chỉ nới ra khi nhập ngày ở ngoài", () => {
	for (let day = domain.first; day <= domain.last; day++) assert.deepEqual(domainIncluding(domain, day), domain);
	const wide = domainIncluding(domain, toDay(iso("2025-06-15")));
	assert.ok(wide.first <= toDay(iso("2025-06-15")));
	assert.equal(wide.last, domain.last);
});

test("ngày chuyển giao quá xa không kéo dài thước", () => {
	assert.equal(fromDay(domainAround(iso("2027-01-04"), iso("2020-01-01")).first), "2026-11-01");
});

test("đổi ngày ra vị trí rồi đổi ngược lại trả về đúng ngày đó", () => {
	for (let day = domain.first; day <= domain.last; day++) {
		assert.equal(dayAt(positionOf(day, domain) / 100, domain), day);
	}
});

test("kéo ra ngoài mép thước dừng ở ngày đầu hoặc ngày cuối", () => {
	assert.equal(fromDay(dayAt(-0.3, domain)), "2026-11-01");
	assert.equal(fromDay(dayAt(1, domain)), "2027-02-28");
	assert.equal(fromDay(dayAt(4, domain)), "2027-02-28");
});

test("bản cũ kết thúc đúng chỗ bản mới bắt đầu", () => {
	const old = spanOf({ effective_from: iso("2025-01-01"), effective_to: iso("2026-12-31") }, domain);
	const next = spanOf({ effective_from: iso("2027-01-01"), effective_to: null }, domain);
	assert.ok(old && next);
	assert.equal(old.left, 0);
	assert.equal(old.startsInside, false);
	assert.ok(Math.abs(old.left + old.width - next.left) < 1e-9);
	assert.ok(Math.abs(next.left + next.width - 100) < 1e-9);
	assert.equal(next.startsInside, true);
	assert.ok(positionOf(toDay(iso("2026-12-31")), domain) < next.left);
	assert.ok(positionOf(toDay(iso("2027-01-01")), domain) > next.left);
});

test("văn bản nằm ngoài thước không có đoạn thẳng", () => {
	assert.equal(spanOf({ effective_from: iso("2027-03-01"), effective_to: null }, domain), null);
	assert.equal(spanOf({ effective_from: iso("2024-01-01"), effective_to: iso("2026-10-31") }, domain), null);
});

test("ngày hết hiệu lực vẫn còn hiệu lực", () => {
	const validity = { effective_from: iso("2025-01-01"), effective_to: iso("2026-12-31") };
	assert.equal(inForce(validity, iso("2026-12-31")), true);
	assert.equal(inForce(validity, iso("2027-01-01")), false);
});

test("mốc tháng nằm ở đầu tháng và thưa dần khi thước dài", () => {
	assert.deepEqual(
		monthTicks(domain, 8).map((t) => t.label),
		["11/2026", "12/2026", "01/2027", "02/2027"],
	);
	const years = { first: toDay(iso("2020-01-01")), last: toDay(iso("2027-12-31")) };
	assert.ok(monthTicks(years, 8).length <= 8);
});

test("ngày gõ tay đọc theo ngày, tháng, năm và từ chối ngày không có thật", () => {
	assert.equal(parseTypedDate("4/1/2027"), "2027-01-04");
	assert.equal(parseTypedDate(" 04-01-2027 "), "2027-01-04");
	assert.equal(parseTypedDate("31/02/2027"), null);
	assert.equal(parseTypedDate("2027-01-04"), null);
	assert.equal(formatDate(iso("2027-01-04")), "04/01/2027");
});

test("cộng tháng giữ ở ngày cuối tháng ngắn hơn", () => {
	assert.equal(fromDay(addMonths(toDay(iso("2027-01-31")), 1)), "2027-02-28");
	assert.equal(fromDay(addMonths(toDay(iso("2027-01-04")), -1)), "2026-12-04");
});
