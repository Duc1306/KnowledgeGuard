import type { ChatAnswer, ChatRun, Outcome, SourceRef } from "./contract.ts";

export const OUTCOMES: Record<Outcome, string> = {
	correct: "Đúng nguồn và đúng câu trả lời",
	needs_review: "Chờ người xác nhận câu trả lời",
	index_outdated: "Chỉ mục chatbot chưa đồng bộ",
	source_missing: "Không dẫn nguồn cần có",
	wrong_answer: "Đúng nguồn nhưng trả lời sai",
	unchecked: "Chưa kiểm tra",
	error: "Không lấy được câu trả lời",
};

export type Change = "better" | "worse" | "same" | "source_fixed" | "still_failing" | "unknown";

export const CHANGES: Record<Change, string> = {
	better: "Tốt lên",
	worse: "Giảm chất lượng",
	same: "Không đổi",
	source_fixed: "Nguồn đã đúng, câu trả lời chờ xác nhận",
	still_failing: "Vẫn chưa đạt, khác loại lỗi",
	unknown: "Chưa so được",
};

const SOURCE_FAILED: readonly Outcome[] = ["index_outdated", "source_missing"];

/** Câu chưa có người xác nhận không được tính là tốt lên hay không đổi, dù nguồn đã đúng. */
export function changeOf(before: Outcome, after: Outcome): Change {
	if (before === "unchecked" || after === "unchecked" || before === "error") return "unknown";
	if (before === "needs_review") {
		// Trước đó nguồn không sai. Giờ sai nguồn hoặc không trả lời được là tệ đi, dù chưa ai chốt câu trả lời cũ.
		return SOURCE_FAILED.includes(after) || after === "error" ? "worse" : "unknown";
	}
	if (after === "needs_review") return SOURCE_FAILED.includes(before) ? "source_fixed" : "unknown";
	if (before === after) return "same";
	if (after === "correct") return "better";
	return before === "correct" ? "worse" : "still_failing";
}

export function changesBetween(before: ChatRun, after: ChatRun): Map<string, Change> {
	const earlier = new Map(before.answers.map((answer) => [answer.id, answer]));
	return new Map(
		after.answers.flatMap((answer) => {
			const old = earlier.get(answer.id);
			return old === undefined ? [] : [[answer.id, changeOf(old.outcome, answer.outcome)] as const];
		}),
	);
}

const SETUP = [
	["model", "model"],
	["prompt_version", "phiên bản prompt"],
	["retrieval", "cấu hình truy xuất"],
] as const;

/** PRD mục 7: giữ nguyên model, prompt và truy xuất, chỉ thay kho tài liệu và chỉ mục. */
export function differentSetup(before: ChatRun, after: ChatRun): string[] {
	return [
		...(before.target_name === after.target_name ? [] : ["chatbot"]),
		...(before.as_of === after.as_of ? [] : ["ngày hỏi"]),
		...SETUP.filter(([key]) => before[key] !== after[key]).map(([, name]) => name),
	];
}

/** Thiết lập mà chatbot không cho biết, nên không chắc hai lượt giống nhau. Chatbot mẫu luôn cho biết. */
export function unknownSetup(before: ChatRun, after: ChatRun): string[] {
	if (after.target === "sample") return [];
	return SETUP.filter(([key]) => before[key] === null && after[key] === null).map(([, name]) => name);
}

/** Tài liệu trong kho đã đổi giữa hai lượt. Lượt cũ không lưu ảnh chụp kho thì trả `null`. */
export function libraryChanges(before: ChatRun, after: ChatRun): string[] | null {
	if (before.library.length === 0 || after.library.length === 0) return null;
	const versions = (run: ChatRun) => new Map(run.library.map(({ doc_id, version }) => [doc_id, version]));
	const [old, now] = [versions(before), versions(after)];
	return [...new Set([...old.keys(), ...now.keys()])].sort().flatMap((docId) => {
		const [from, to] = [old.get(docId), now.get(docId)];
		if (from === to) return [];
		if (from === undefined) return [`thêm ${docId} ${to}`];
		return [to === undefined ? `${docId} ${from} không còn áp dụng` : `${docId} từ ${from} sang ${to}`];
	});
}

export function sourceText({ doc_id, version, locator }: SourceRef): string {
	return `${doc_id} ${version}${locator === null ? "" : `, ${locator}`}`;
}

/** "1 câu tốt lên, 2 câu chưa so được". */
export function changeSummary(changes: Iterable<Change>): string {
	const found = [...changes];
	return (Object.keys(CHANGES) as Change[])
		.map((change) => [change, found.filter((item) => item === change).length] as const)
		.filter(([, count]) => count > 0)
		.map(([change, count]) => `${count} câu ${CHANGES[change].charAt(0).toLowerCase()}${CHANGES[change].slice(1)}`)
		.join("; ");
}

export function lastReview({ reviews }: ChatAnswer) {
	return reviews.at(-1) ?? null;
}
