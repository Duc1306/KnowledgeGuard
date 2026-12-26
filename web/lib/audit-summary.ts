import type { AuditResult, Passage, UncheckedPassage } from "./contract.ts";
import { formatDate } from "./dates.ts";

/** Câu đầu là kết luận. Lượt rà soát dừng sớm thì không được nói là không có gì trái nhau. */
export function auditSummaryOf(
	{
		as_of,
		documents,
		pairs,
		related_pairs,
		unread,
	}: Pick<AuditResult, "as_of" | "documents" | "pairs" | "related_pairs"> & { unread: readonly unknown[] },
	open: number,
): string[] {
	const date = formatDate(as_of);
	const partly = unread.length > 0 ? [`Có ${unread.length} tài liệu chưa đọc được hết.`] : [];
	if (related_pairs === 0) {
		const nothing = `Vào ngày ${date}, kho có ${documents} tài liệu đang áp dụng nhưng không có hai đoạn nào liên quan để đối chiếu.`;
		return [nothing, ...partly];
	}
	const isComplete = pairs === related_pairs;
	const done = isComplete
		? `Đã đối chiếu ${pairs} cặp đoạn liên quan trong ${documents} tài liệu đang áp dụng.`
		: `Mới đối chiếu được ${pairs} trong ${related_pairs} cặp đoạn liên quan, nên kết quả chưa đầy đủ.`;
	const lead =
		open > 0
			? `Vào ngày ${date}, có ${open} cặp đoạn cần xem lại.`
			: isComplete && unread.length === 0
				? `Vào ngày ${date}, không thấy cặp đoạn nào trái nhau.`
				: `Chưa thể kết luận cho ngày ${date}.`;
	return [lead, done, ...partly];
}

/** Một đoạn có thể chưa được đối chiếu với nhiều đoạn khác. Gộp lại để mỗi đoạn chỉ hiện một lần. */
export function reasonsByPassage(items: readonly UncheckedPassage[]): UncheckedPassage[] {
	const groups = new Map<string, { passage: Passage; reasons: Set<string> }>();
	for (const { passage, reason } of items) {
		const key = passage.quote === null ? passage.doc_id : passage.chunk_id;
		const group = groups.get(key) ?? { passage, reasons: new Set() };
		group.reasons.add(reason);
		groups.set(key, group);
	}
	return Array.from(groups.values(), ({ passage, reasons }) => ({ passage, reason: [...reasons].join(" ") }));
}
