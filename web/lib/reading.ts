import type { Reading } from "./contract.ts";

/** Dòng nhắc trong danh sách kho. `null` khi không có phần thiếu nào đáng nhắc. */
export function readingNote(reading: Pick<Reading, "status" | "needs_review" | "gaps">): string | null {
	const matters = reading.gaps.some((gap) => gap.matters);
	if (reading.needs_review) return matters ? "Có phần chưa đọc được" : "Chưa rõ đã đọc đủ chưa";
	return matters || reading.status === "unknown" ? "Phần chưa đọc được đã có người tự đọc" : null;
}

/** Mức đọc và số trang hoặc số khối, để người xem biết hệ thống đã đọc được bao nhiêu. */
export function readingSummary(reading: Pick<Reading, "status" | "outdated" | "pages" | "blocks">): string {
	const { status, outdated, pages, blocks } = reading;
	if (status === "unknown") return "Chưa rõ, vì tài liệu có từ trước khi hệ thống ghi mức đọc";
	// Bộ đọc chỉ nhận ra các loại nội dung nó biết, nên không khẳng định đã đọc hết.
	const level = status === "full" ? "Không phát hiện phần bị bỏ qua" : "Đọc thiếu một phần";
	const size = pages !== null ? `, file có ${pages} trang` : blocks !== null ? `, đọc được ${blocks} đoạn` : "";
	const advice = outdated ? ". Bản này do bộ đọc cũ đọc, tải lại đúng file để đọc lại" : "";
	return `${level}${size}${advice}`;
}
