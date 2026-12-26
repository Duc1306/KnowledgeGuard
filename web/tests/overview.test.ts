import assert from "node:assert/strict";
import { test } from "node:test";
import type { IsoDate } from "../lib/dates.ts";
import { ownersByUrgency } from "../lib/overview.ts";

test("người giữ nhiều việc quá hạn nhất đứng đầu, rồi tới hạn gần nhất", () => {
	const owner = (assignee: string, overdue: number, day: string) => ({ assignee, overdue, next_due: day as IsoDate });
	const owners = [
		owner("Còn hạn xa", 0, "2027-02-01"),
		owner("Quá hạn một", 1, "2027-01-02"),
		owner("Còn hạn gần", 0, "2027-01-20"),
		owner("Quá hạn ba", 3, "2027-01-04"),
	];
	assert.deepEqual(
		ownersByUrgency(owners).map(({ assignee }) => assignee),
		["Quá hạn ba", "Quá hạn một", "Còn hạn gần", "Còn hạn xa"],
	);
});
