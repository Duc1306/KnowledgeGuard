import assert from "node:assert/strict";
import { test } from "node:test";
import { jobDetail, type Job } from "../lib/contract.ts";
import type { IsoDate } from "../lib/dates.ts";
import { DecodeError } from "../lib/decode.ts";
import { costOf, isMoving, jobTitle, newRunHint, progressOf, replacedNote, stopNote } from "../lib/jobs.ts";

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
	can_replace: false,
};

test("tên tác vụ nói việc và ngày", () => {
	assert.equal(jobTitle(job), "Rà soát toàn kho, ngày 04/01/2027");
	assert.equal(jobTitle({ ...job, kind: "scan", doc_id: "HR-02" }), "Quét kho theo HR-02, ngày 04/01/2027");
	assert.match(jobTitle({ ...job, kind: "rescan", doc_id: "FAQ-HN" }), /^Kiểm tra lại cảnh báo của FAQ-HN/);
	assert.match(jobTitle({ ...job, kind: "scan", doc_id: null }), /tài liệu của phòng ban khác/);
});

test("tạm dừng thì nói rõ phần chưa xét, không báo như đã xong", () => {
	assert.equal(progressOf(job), "Đã xét 4 cặp đoạn, còn 6 cặp chưa xét.");
	assert.equal(progressOf({ ...job, kind: "scan" }), "Đã xét 4 cặp đoạn, tính riêng từng ngày áp dụng, còn ít nhất 6 cặp chưa xét.");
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

test("cách đối chiếu đã đổi thì mời tạo lượt mới, chỉ mời chạy tiếp khi còn chạy được", () => {
	assert.equal(newRunHint(job), null);
	assert.match(newRunHint({ ...job, can_replace: true }) ?? "", /Tạo lượt mới.*Chỉ chạy tiếp được khi/);
	assert.doesNotMatch(newRunHint({ ...job, can_replace: true, can_resume: false }) ?? "", /chạy tiếp/);
});

test("tác vụ đã được thay nói đúng phần đã xét có được giữ không", () => {
	assert.equal(replacedNote(job), null);
	const replaced: Job = { ...job, status: "outdated", replaced_by: "b2" };
	assert.match(replacedNote({ ...replaced, stop: null }) ?? "", /không được lưu/);
	const changed = { code: "judge_changed", reason: "Cách đối chiếu đã đổi." };
	assert.match(replacedNote({ ...replaced, stop: changed }) ?? "", /được giữ riêng/);
});

test("kết quả quét lưu từ trước không có số cặp vẫn mở được", () => {
	const saved = {
		...{ doc_id: "POL", as_of: "2027-01-04", judge: "rules", duration_ms: 1, cost_usd: null },
		...{ alerts: [], compatible: [], upcoming: [], unchecked: [], unread: [] },
	};
	const open = (counts: object) =>
		jobDetail({ ...job, kind: "scan", doc_id: "POL", result: { ...saved, ...counts } }, "phản hồi").outcome;

	const old = open({ compared_pairs: null, missing_pairs: null });
	assert.equal(old?.kind === "scan" ? old.result.compared_pairs : undefined, null);
	const missing_pairs = { failed: 0, blocked: 1, unreached: 0 };
	const fresh = open({ compared_pairs: 2, missing_pairs });
	assert.deepEqual(fresh?.kind === "scan" ? fresh.result.missing_pairs : undefined, missing_pairs);
});

test("kết quả được đọc theo loại tác vụ", () => {
	const rescan = { resolved: [], remaining: [], held: [], unread: [], unchecked: [] };
	const read = jobDetail({ ...job, kind: "rescan", doc_id: "FAQ-HN", result: rescan }, "phản hồi");
	assert.equal(read.outcome?.kind, "rescan");
	assert.equal(jobDetail({ ...job, result: null }, "phản hồi").outcome, null);
	assert.throws(() => jobDetail({ ...job, result: rescan }, "phản hồi"), DecodeError);
});
