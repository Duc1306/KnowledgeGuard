import type { ChatAnswer, ChatRun, Outcome, SourceRef, SyncGap } from "./contract.ts";

export const OUTCOMES: Record<Outcome, string> = {
	correct: "Đúng",
	index_outdated: "Còn dùng nguồn cũ",
	source_missing: "Không dẫn nguồn cần có",
	wrong_answer: "Trả lời sai",
	needs_review: "Cần người xem",
	unchecked: "Chưa kiểm tra được",
	error: "Chưa có câu trả lời",
};

/** Chatbot mẫu không có LLM thì mọi câu đều chưa có câu trả lời, dù nguồn đã được tìm. */
export function outcomeText({ outcome, answer, hidden }: Pick<ChatAnswer, "outcome" | "answer" | "hidden">): string {
	return outcome === "unchecked" && answer === null && !hidden ? OUTCOMES.error : OUTCOMES[outcome];
}

/** "1 câu còn dùng nguồn cũ, 3 câu cần người xem". */
export function runSummary({ answers }: Pick<ChatRun, "answers">): string {
	const texts = answers.map(outcomeText);
	return countText(Object.values(OUTCOMES), texts, ", ");
}

/** Câu có tên biến cấu hình hoặc file hướng dẫn chỉ người quản trị dùng được, nên đứng riêng. */
const FOR_ADMIN = /\b[A-Z]+(?:_[A-Z]+)+\b|\bdocs\/|\bREADME\b/;

export function splitTechnical(text: string): { plain: string; technical: string } {
	const sentences = text.split(/(?<=\.)\s+(?=\p{Lu})/u);
	return {
		plain: sentences.filter((sentence) => !FOR_ADMIN.test(sentence)).join(" "),
		technical: sentences.filter((sentence) => FOR_ADMIN.test(sentence)).join(" "),
	};
}

/** Vì sao một câu từng lộ bản cũ vẫn giữ việc đồng bộ mở. */
export const GAPS: Record<SyncGap, string> = {
	question_unknown: "không còn lượt chạy nào cho biết nội dung câu gốc, nên cần người quyết định",
	not_asked: "chưa được hỏi lại ở lượt chạy mới nhất",
	duplicate_id: "bộ câu hỏi có nhiều câu cùng mã này, nên không rõ câu nào đã đạt",
	question_changed: "mã này nay mang nội dung khác, câu từng lộ bản cũ chưa được hỏi lại",
	too_early: "lượt chạy mới nhất hỏi cho ngày sớm hơn ngày cần kiểm tra",
	no_answer: "chatbot chưa trả lời câu này ở lượt chạy mới nhất",
	wrong_source: "chưa dẫn đúng nguồn đang áp dụng",
	not_reviewed: "chờ người xác nhận câu trả lời",
	wrong_answer: "câu trả lời đã bị xác nhận là sai",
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
	["model", "mô hình trả lời"],
	["prompt_version", "bộ hướng dẫn của chatbot"],
	["retrieval", "cách tìm tài liệu"],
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
	return countText(Object.values(CHANGES), Array.from(changes, (change) => CHANGES[change]), "; ");
}

function countText(order: readonly string[], found: readonly string[], separator: string): string {
	return order
		.map((text) => [text, found.filter((item) => item === text).length] as const)
		.filter(([, count]) => count > 0)
		.map(([text, count]) => `${count} câu ${text.charAt(0).toLowerCase()}${text.slice(1)}`)
		.join(separator);
}

export function lastReview({ reviews }: ChatAnswer) {
	return reviews.at(-1) ?? null;
}
