import { formatDate, type IsoDate } from "./dates.ts";

/** Không có cảnh báo chưa chắc đã kiểm tra hết, nên câu tóm tắt luôn nhắc phần còn thiếu. */
export function summaryOf(
	{ doc_id, as_of, unchecked }: { doc_id: string; as_of: IsoDate; unchecked: readonly unknown[] },
	open: number,
): string {
	const date = formatDate(as_of);
	const missing = `còn ${unchecked.length} mục chưa được kiểm tra`;
	if (open > 0) {
		const found = `Vào ngày ${date}, có ${open} đoạn cần xem lại`;
		return unchecked.length > 0 ? `${found} và ${missing}.` : `${found}.`;
	}
	return unchecked.length > 0
		? `Chưa thể kết luận cho ngày ${date}, vì ${missing}. Trong phần đã kiểm tra, không có đoạn nào cần xem lại.`
		: `Vào ngày ${date}, không có đoạn nào trái với ${doc_id}.`;
}
