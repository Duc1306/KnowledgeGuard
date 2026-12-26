import type { Draft, DraftPreview } from "./contract.ts";
import { formatDate, isIsoDate } from "./dates.ts";

const FIELDS: Record<string, string> = {
	version: "Phiên bản",
	effective_from: "Ngày có hiệu lực",
	visible_to: "Ai được xem",
};

/** Dòng thông tin đầu file đã đổi. `visible_to` luôn bị bỏ, vì kho mới là nơi giữ quyền xem. */
export function metaChangeText({ field, before, after }: DraftPreview["meta_changes"][number]): string {
	const name = FIELDS[field] ?? field;
	const shown = (value: string) => (isIsoDate(value) ? formatDate(value) : value);
	if (after === "") return `${name}: bỏ khỏi file, kho giữ thông tin này.`;
	return before === "" ? `${name}: ${shown(after)}.` : `${name}: ${shown(before)} đổi thành ${shown(after)}.`;
}

/** Vì sao không hoàn tác được. Trống khi file còn nguyên hoặc đã được gỡ. */
export function draftFileNote(file: Draft["file"]): string {
	switch (file) {
		case "changed":
			return " File đã bị sửa sau đó, nên hệ thống không gỡ. Hỏi người đang dùng rồi tự xóa nếu không cần.";
		case "missing":
			return " File không còn ở đó. Có thể ai đó đã xóa, đổi tên hoặc chuyển đi.";
		case "unavailable":
			return " Chưa mở được thư mục nên không rõ file ra sao.";
		case "intact":
		case null:
			return "";
	}
}
