import type { AlertStatus, Decision, DecisionKind, Label, Overview, VisiblePassage } from "./contract.ts";
import { formatDate, formatTime, type IsoDate } from "./dates.ts";

export const LABELS: Record<Label, string> = {
	CONFLICT: "Mâu thuẫn",
	STALE: "Lỗi thời",
	COMPATIBLE: "Không mâu thuẫn",
	NEEDS_REVIEW: "Cần xác minh",
};

export const STATUSES: Record<AlertStatus, string> = {
	pending: "Chờ duyệt",
	approved: "Đã đồng ý sửa",
	exception: "Đã đánh dấu ngoại lệ",
	verifying: "Đã yêu cầu xác minh",
	resolved: "Đã xử lý",
};

export const DECISIONS: Record<DecisionKind, string> = {
	approve: "Đồng ý sửa",
	exception: "Đánh dấu ngoại lệ",
	verify: "Yêu cầu xác minh",
};

/** Ai chấp nhận ngoại lệ, lúc nào và vì sao. Lượt quét sau chép lại quyết định này. */
export function exceptionNote(decisions: readonly Decision[]): string | null {
	const last = decisions.findLast(({ decision }) => decision === "exception");
	if (last === undefined) return null;
	const reason = last.note === "" ? "Người quyết định không ghi lý do." : `Lý do: ${last.note}`;
	return `${last.decided_by} đánh dấu ngoại lệ lúc ${formatTime(last.decided_at)}. ${reason}`;
}

/** Câu tóm tắt đầu màn hình Tổng quan. */
export function overviewSentence({
	documents,
	unfinished,
	overdue,
}: Pick<Overview, "documents" | "unfinished" | "overdue">): string {
	const store = `Kho có ${documents} tài liệu.`;
	if (unfinished === 0) return `${store} Không còn cảnh báo nào chưa xử lý xong.`;
	const late = overdue === 0 ? "chưa có cảnh báo nào quá hạn" : `${overdue} cảnh báo đã quá hạn`;
	return `${store} Còn ${unfinished} cảnh báo chưa xử lý xong, ${late}.`;
}

/** Mã tài liệu và vị trí. Đoạn bị ẩn không có vị trí nên chỉ còn mã tài liệu. */
export function placeOf(passage: { doc_id: string; locator?: string }): string {
	return passage.locator ? `${passage.doc_id}, ${passage.locator}` : passage.doc_id;
}

export function validityOf(range: { effective_from: IsoDate; effective_to: IsoDate | null }): string {
	const from = `từ ${formatDate(range.effective_from)}`;
	return range.effective_to === null ? from : `${from} đến hết ${formatDate(range.effective_to)}`;
}

export function passageHref(passage: Pick<VisiblePassage, "doc_id" | "version" | "locator">): string {
	return `${versionHref(passage.doc_id, passage.version)}?doan=${encodeURIComponent(passage.locator)}`;
}

export function versionHref(docId: string, version: string): string {
	return `/kho/${encodeURIComponent(docId)}/${encodeURIComponent(version)}`;
}
