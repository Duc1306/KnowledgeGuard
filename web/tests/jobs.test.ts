import assert from "node:assert/strict";
import { test } from "node:test";
import { jobDetail, type Job } from "../lib/contract.ts";
import type { IsoDate } from "../lib/dates.ts";
import { DecodeError } from "../lib/decode.ts";
import { costOf, isMoving, jobTitle, progressOf, stopNote } from "../lib/jobs.ts";

const job: Job = {
	job_id: "a1",
	kind: "audit",
	doc_id: null,
	as_of: "2027-01-04" as IsoDate,
	judge: "llm",
	status: "paused",
	stop: { code: "budget", reason: "Đã dùng hết 60 lần gọi LLM." },
	requested_by: "Phòng Nhân sự",
	judged: 4,
	failed: 0,
	remaining: 6,
	cost_usd: 0,
	uncertain_usd: 0,
	next_try_at: null,
	created_at: "2027-01-05T05:00:00+00:00",
	finished_at: null,
	replaced_by: null,
	has_result: true,
	can_cancel: true,
	can_resume: true,
};

test("tên tác vụ nói việc và ngày", () => {
	assert.equal(jobTitle(job), "Rà soát toàn kho, ngày 04/01/2027");
	assert.equal(jobTitle({ ...job, kind: "scan", doc_id: "HR-02" }), "Quét kho theo HR-02, ngày 04/01/2027");
	assert.match(jobTitle({ ...job, kind: "rescan", doc_id: "FAQ-HN" }), /^Kiểm tra lại cảnh báo của FAQ-HN/);
	assert.match(jobTitle({ ...job, kind: "scan", doc_id: null }), /tài liệu của phòng ban khác/);
});

test("tạm dừng thì nói rõ phần chưa xét, không báo như đã xong", () => {
	assert.equal(progressOf(job), "Đã xét 4 cặp đoạn, còn 6 cặp chưa xét.");
	assert.equal(progressOf({ ...job, kind: "scan" }), "Đã xét 4 cặp đoạn, còn ít nhất 6 cặp chưa xét.");
	assert.equal(progressOf({ ...job, remaining: null }), "Đã xét 4 cặp đoạn.");
	assert.equal(
		progressOf({ ...job, status: "done", judged: 9, failed: 1, remaining: 0 }),
		"Đã xét 9 cặp đoạn, 1 cặp chưa có kết luận.",
	);
});

test("chi phí chưa xác định được nói riêng", () => {
	assert.equal(costOf(job), null);
	assert.doesNotMatch(costOf({ ...job, cost_usd: 0.2 }) ?? "", /mức cao nhất/);
	const doubtful: Job = { ...job, cost_usd: 0.2, uncertain_usd: 0.1 };
	assert.match(costOf(doubtful) ?? "", /chưa xác định/);
	assert.doesNotMatch(costOf({ ...doubtful, status: "running" }) ?? "", /không trả lời/);
});

test("đang chờ thử lại thì nói lúc nào", () => {
	const waiting: Job = { ...job, status: "queued", next_try_at: "2027-01-05T05:00:30+00:00" };
	assert.match(stopNote(waiting) ?? "", /Sẽ thử lại lúc/);
	assert.equal(stopNote(job), "Đã dùng hết 60 lần gọi LLM.");
	assert.deepEqual([isMoving(waiting), isMoving(job)], [true, false]);
});

test("kết quả được đọc theo loại tác vụ", () => {
	const rescan = { resolved: [], remaining: [], held: [], unread: [], unchecked: [] };
	const read = jobDetail({ ...job, kind: "rescan", doc_id: "FAQ-HN", result: rescan }, "phản hồi");
	assert.equal(read.outcome?.kind, "rescan");
	assert.equal(jobDetail({ ...job, result: null }, "phản hồi").outcome, null);
	assert.throws(() => jobDetail({ ...job, result: rescan }, "phản hồi"), DecodeError);
});
