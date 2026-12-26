import type {
	AlertStatus,
	CaseStatus,
	Days,
	Decision,
	DecisionKind,
	Label,
	NoticeKind,
	Observation,
	Overview,
	TaskEvent,
	VisiblePassage,
} from "./contract.ts";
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

export const CASE_STATUSES: Record<CaseStatus, string> = { ...STATUSES, upcoming: "Sắp có hiệu lực" };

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
	return [`${last.decided_by} đánh dấu ngoại lệ lúc ${formatTime(last.decided_at)}. ${reason}`, ...termsOf(last)].join(
		"\n",
	);
}

/** Phạm vi, căn cứ và hạn của ngoại lệ, bỏ qua phần không ghi. */
export function termsOf({ scope, basis, expires_on }: Pick<Decision, "scope" | "basis" | "expires_on">): string[] {
	return [
		...(scope === "" ? [] : [`Phạm vi: ${scope}`]),
		...(basis === "" ? [] : [`Căn cứ: ${basis}`]),
		...(expires_on === null ? [] : [`Còn giá trị đến hết ngày ${formatDate(expires_on)}.`]),
	];
}

/** Vì sao một ngoại lệ lại nằm trong hàng chờ. `null` khi quyết định gần nhất không phải ngoại lệ. */
export function reopenedNote(alert: {
	status: AlertStatus;
	decisions: readonly Decision[];
	outdated: readonly unknown[];
}): string | null {
	const last = alert.decisions.at(-1);
	if (alert.status !== "pending" || last?.decision !== "exception") return null;
	const why = alert.outdated.length > 0 || last.expires_on === null ? "vì tài liệu đã đổi" : "vì đã hết hạn";
	return `Ngoại lệ trước đó không còn giá trị ${why}, nên cần quyết định lại.`;
}

/** Một dòng trong lịch sử đối chiếu. Việc sắp tới không được viết như đang xảy ra. */
export function observationLine({ as_of, applies_from, label }: Pick<Observation, "as_of" | "applies_from" | "label">) {
	const found = LABELS[label].toLowerCase();
	return applies_from === null
		? `Ngày ${formatDate(as_of)}: ${found}`
		: `Ngày ${formatDate(as_of)}: chưa trái, sẽ ${label === "NEEDS_REVIEW" ? found : `thành ${found}`} từ ngày ${formatDate(applies_from)}`;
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

/** Đứng ngay dưới câu tóm tắt, để không ai hiểu rằng cả kho đã được kiểm tra. */
export const OVERVIEW_SCOPE =
	"Số này chỉ tính các đoạn đã được đối chiếu, không phải kết quả của cả kho. Đoạn không có cảnh báo có thể chưa được quét.";

export const NOTICES: Record<NoticeKind, string> = {
	opened: "Việc mới",
	reopened: "Việc được mở lại",
	transferred: "Việc được chuyển cho bạn",
	escalated: "Việc quá hạn, chuyển tới bạn",
	unattended: "Việc chưa có người nhận, cần giao lại",
};

/** Một dòng trong lịch sử giao việc. */
export function taskEventLine({ kind, day, at, actor, recipient_name, reason }: TaskEvent): string {
	const when = at === null ? "" : ` lúc ${formatTime(at)}`;
	if (kind === "transferred") return `${actor} chuyển cho ${recipient_name}${when}. Lý do: ${reason}`;
	const on = day === null ? "" : ` ngày ${formatDate(day)}`;
	return kind === "escalated" ? `Quá hạn, chuyển cho ${recipient_name}${on}.` : `Việc được mở lại${on}.`;
}

/** Mẫu số bằng 0 thì nói là chưa tính được, không ghi 0 ngày. */
export function daysText({ median, cases }: Days): string {
	if (median === null) return "chưa tính được";
	return `${median.toLocaleString("vi-VN")} ngày, tính trên ${cases} vụ việc`;
}

/** Mã tài liệu và vị trí. Đoạn bị ẩn không có vị trí nên chỉ còn mã tài liệu. */
export function placeOf(passage: { doc_id: string; locator?: string }): string {
	return passage.locator ? `${passage.doc_id}, ${passage.locator}` : passage.doc_id;
}

/** Tên như "Chính sách làm việc từ xa HR-02" đã nêu mã tài liệu. */
export function statesCode({ title, doc_id }: { title: string; doc_id: string }): boolean {
	return title.split(/[\s,:()]+/).includes(doc_id);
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
