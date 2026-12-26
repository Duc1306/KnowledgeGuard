import type { CaseItem } from "./contract.ts";

/** Quá hạn đứng trước. Trong mỗi phần giữ thứ tự của API: theo hạn, việc đã khép và việc sắp tới đứng sau. */
export function inQueueOrder(cases: readonly CaseItem[]): CaseItem[] {
	return [...cases.filter((item) => item.overdue), ...cases.filter((item) => !item.overdue)];
}

/**
 * Các việc còn chờ người đang xem quyết định, bắt đầu từ việc đứng ngay sau `caseId` rồi vòng lại đầu danh sách.
 * `before` là danh sách lúc bấm quyết định, vì sau đó việc vừa xong có thể rời khỏi bộ lọc.
 */
export function waitingAfter(caseId: string, before: readonly CaseItem[], now: readonly CaseItem[]): CaseItem[] {
	const order = inQueueOrder(before).map((item) => item.case_id);
	const at = order.indexOf(caseId);
	const turn = new Map([...order.slice(at + 1), ...order.slice(0, at + 1)].map((id, index) => [id, index]));
	const turnOf = ({ case_id }: CaseItem) => turn.get(case_id) ?? turn.size;
	return inQueueOrder(now)
		.filter(({ case_id, status, alert }) => {
			const mayDecide = alert !== null && !alert.hidden && alert.can_decide;
			return case_id !== caseId && status === "pending" && mayDecide;
		})
		.toSorted((a, b) => turnOf(a) - turnOf(b));
}
