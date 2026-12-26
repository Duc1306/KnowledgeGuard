import type { Job, JobStatus, Outbound, SourceFile } from "./contract.ts";
import { formatDate, formatTime } from "./dates.ts";

export const JOB_STATUSES: Record<JobStatus, string> = {
	queued: "Đang chờ tới lượt",
	running: "Đang chạy",
	paused: "Đang tạm dừng",
	failed: "Đã dừng vì lỗi",
	canceled: "Đã hủy",
	outdated: "Kết quả đã cũ",
	done: "Đã xong",
};

const usd = new Intl.NumberFormat("vi-VN", { style: "currency", currency: "USD", maximumFractionDigits: 4 });

/** Còn tự thay đổi mà không cần ai bấm, nên màn hình phải tải lại. */
export function isMoving({ status }: Job): boolean {
	return status === "queued" || status === "running";
}

export function jobTitle({ kind, doc_id, as_of }: Pick<Job, "kind" | "doc_id" | "as_of">): string {
	const day = `ngày ${formatDate(as_of)}`;
	if (kind === "audit") return `Rà soát toàn kho, ${day}`;
	const doc = doc_id ?? "tài liệu của phòng ban khác";
	return kind === "scan" ? `Quét kho theo ${doc}, ${day}` : `Kiểm tra lại cảnh báo của ${doc}, ${day}`;
}

export function progressOf({ kind, judged, failed, remaining, status }: Job): string {
	// Một cặp có thể được xét cho hôm nay và cho ngày thay đổi có hiệu lực. Kết quả quét chỉ tính cặp đó một lần.
	const parts = [`Đã xét ${judged} cặp đoạn${kind === "scan" ? ", tính riêng từng ngày áp dụng" : ""}`];
	if (failed > 0) parts.push(`${failed} cặp chưa có kết luận`);
	// Lượt quét đọc theo từng trang, nên chỉ biết số cặp ít nhất còn phải xét.
	if (remaining !== null && remaining > 0 && status !== "done")
		parts.push(`còn ${kind === "scan" ? "ít nhất " : ""}${remaining} cặp chưa xét`);
	return `${parts.join(", ")}.`;
}

export function costOf({ cost_usd, uncertain_usd, status }: Pick<Job, "cost_usd" | "uncertain_usd" | "status">) {
	if (cost_usd === 0) return null;
	return `Chi phí ${usd.format(cost_usd)}.${doubtOf(uncertain_usd, status === "running")}`;
}

/** Phần tiền của lần gọi LLM chưa có câu trả lời: đang chờ, hoặc đã hỏng mà không biết có bị tính tiền không. */
function doubtOf(amount: number, isWaiting: boolean): string {
	if (amount === 0) return "";
	const why = isWaiting ? "tạm tính cho lần gọi chưa có câu trả lời" : "chưa xác định, vì LLM không trả lời";
	return ` ${usd.format(amount)} trong đó ${why}, lấy theo mức cao nhất.`;
}

export function stopNote({ stop, next_try_at, status }: Job): string | null {
	if (stop === null) return null;
	return status === "queued" && next_try_at !== null
		? `${stop.reason} Sẽ thử lại lúc ${formatTime(next_try_at)}.`
		: stop.reason;
}

/** Người dùng làm gì được khi cách đối chiếu đã đổi. Lý do dừng chỉ nói chuyện đã xảy ra. */
export function newRunHint({ can_replace, can_resume }: Job): string | null {
	if (!can_replace) return null;
	const start = "Tạo lượt mới để xét lại từ đầu. Phần đã xét và chi phí của tác vụ này vẫn được giữ.";
	return can_resume ? `${start} Chỉ chạy tiếp được khi quản trị đổi cấu hình về như cũ.` : start;
}

/** Vì sao có lượt khác thay cho tác vụ này. */
export function replacedNote({ status, stop }: Job): string | null {
	if (status !== "outdated") return null;
	return stop === null
		? "Tài liệu hoặc quyền xem đã đổi trong lúc chạy, nên kết quả này không được lưu."
		: "Đã có lượt mới thay cho tác vụ này. Phần đã xét ở đây được giữ riêng.";
}

export function spendingOf({ today }: Outbound): string {
	if (today.calls === 0) return `Hôm nay chưa gọi LLM lần nào. Giới hạn mỗi ngày là ${usd.format(today.max_usd)}.`;
	return `Hôm nay cả hệ thống đã gọi LLM ${today.calls} lần, hết ${usd.format(today.cost_usd)} trên giới hạn ${usd.format(today.max_usd)}.${doubtOf(today.uncertain_usd, true)}`;
}

/** Tệp cần người xử lý đứng trước, rồi tới tệp đang đọc. Tệp đã vào kho không nằm trong hai nhóm này. */
export function filesByNeed(files: readonly SourceFile[]) {
	const of = (...states: SourceFile["state"][]) => files.filter(({ state }) => states.includes(state));
	return {
		toFill: of("needs_info", "needs_approval"),
		toFix: of("needs_fix"),
		waiting: of("waiting"),
		imported: of("imported"),
		removed: of("removed"),
	};
}
