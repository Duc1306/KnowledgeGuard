import { formatDate, type IsoDate } from "./dates.ts";

/** Không có cảnh báo chưa chắc đã kiểm tra hết, nên câu tóm tắt luôn nhắc phần còn thiếu. */
export function summaryOf(
	{
		doc_id,
		as_of,
		unchecked,
		unread,
	}: { doc_id: string; as_of: IsoDate; unchecked: readonly unknown[]; unread: readonly unknown[] },
	open: number,
): string {
	const date = formatDate(as_of);
	const gaps = [
		...(unchecked.length > 0 ? [`còn ${unchecked.length} mục chưa được kiểm tra`] : []),
		...(unread.length > 0 ? [`còn ${unread.length} tài liệu chưa đọc được hết`] : []),
	];
	const missing = gaps.join(", ");
	if (open > 0) {
		const found = `Vào ngày ${date}, có ${open} đoạn cần xem lại`;
		return gaps.length > 0 ? `${found} và ${missing}.` : `${found}.`;
	}
	return gaps.length > 0
		? `Chưa thể kết luận cho ngày ${date}, vì ${missing}. Trong phần đã kiểm tra, không có đoạn nào cần xem lại.`
		: `Vào ngày ${date}, không có đoạn nào trái với ${doc_id}.`;
}
