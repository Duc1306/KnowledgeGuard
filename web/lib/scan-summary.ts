import type { MissingPairs, Passage, ScanResult } from "./contract.ts";
import { formatDate, type IsoDate } from "./dates.ts";

type Scan = Pick<ScanResult, "doc_id" | "as_of" | "compared_pairs" | "missing_pairs"> & {
	unchecked: readonly { passage: Pick<Passage, "doc_id" | "quote"> }[];
	unread: readonly unknown[];
	upcoming?: readonly { applies_from: IsoDate | null }[];
};

const totalOf = ({ failed, blocked, unreached }: MissingPairs) => failed + blocked + unreached;

/** Lượt quét chạy xong mà không tìm được cặp đoạn nào để so. */
export function hasNothingToCompare({
	compared_pairs,
	missing_pairs,
}: Pick<Scan, "compared_pairs" | "missing_pairs">): boolean {
	return compared_pairs === 0 && (!missing_pairs || totalOf(missing_pairs) === 0);
}

/**
 * Các câu tóm tắt chỉ kết luận trong số cặp đã đối chiếu. Câu đầu là kết luận, nên lượt quét còn thiếu phần nào thì câu
 * đầu phải nói ra. `open` là số cảnh báo cần xem lại, `exceptions` là số ngoại lệ đã duyệt.
 */
export function summaryOf(scan: Scan, open: number, exceptions = 0): string[] {
	const { upcoming = [] } = scan;
	const date = formatDate(scan.as_of);
	const gaps = gapsOf(scan);
	const hasFindings = open + upcoming.length > 0;
	const gap = `Còn ${gaps.join(" và ")}${open > 0 ? "" : ", nên chưa thể kết luận"}.`;
	const sentences: string[] = [];
	if (open > 0) sentences.push(`Vào ngày ${date}, có ${open} đoạn cần xem lại.`);
	else if (upcoming.length > 0) sentences.push(upcomingSentence(upcoming));
	else if (gaps.length > 0) sentences.push(gap);
	sentences.push(reachSentence(scan, hasFindings, gaps.length > 0));
	if (exceptions > 0)
		sentences.push(`Không tính ${exceptions} ngoại lệ đã duyệt. Ngoại lệ chỉ được xét cho ngày đối chiếu này.`);
	const skipped = scan.unchecked.filter(({ passage }) => passage.doc_id === scan.doc_id).length;
	if (skipped > 0 && scan.compared_pairs !== 0)
		sentences.push(`${skipped} điều khoản của ${scan.doc_id} không nằm trong lượt quét này, lý do ở dưới.`);
	if (gaps.length > 0 && hasFindings) sentences.push(gap);
	if (open === 0) sentences.push(`Ngày đối chiếu là ${date}.`);
	return sentences.filter((sentence) => sentence !== "");
}

/** Đã đối chiếu tới đâu. Chỉ nói chưa thấy điểm trái khi có cặp đã xét, không còn cặp thiếu và không còn phần bỏ sót. */
function reachSentence({ doc_id, compared_pairs, missing_pairs, unchecked }: Scan, hasFindings: boolean, hasGaps: boolean): string {
	if (compared_pairs === null) return "Chưa có số liệu về phạm vi quét.";
	const missing = missing_pairs ? totalOf(missing_pairs) : 0;
	if (missing > 0)
		return `Đã đối chiếu ${compared_pairs} trong ${compared_pairs + missing} cặp tìm thấy. Còn ${missing} cặp cần kiểm tra.`;
	if (compared_pairs === 0) {
		if (hasFindings) return "";
		// Điều khoản không đổi hoặc chỉ nêu phạm vi thì không được quét, nên chưa biết kho có đoạn liên quan hay không.
		return unchecked.some(({ passage }) => passage.doc_id === doc_id)
			? `Lượt quét này chưa đối chiếu cặp nào với ${doc_id}.`
			: `Chưa có đoạn khác để đối chiếu với ${doc_id}.`;
	}
	if (hasFindings || hasGaps) return `Đã đối chiếu hết ${compared_pairs} cặp tìm thấy.`;
	return `Trong ${compared_pairs} cặp đã đối chiếu, chưa thấy điểm trái với ${doc_id}.`;
}

/** Phần chưa đọc hoặc chưa kiểm tra mà số cặp không nói tới. */
function gapsOf({ doc_id, unread, unchecked, missing_pairs }: Scan): string[] {
	const isCounted = missing_pairs ? totalOf(missing_pairs) > 0 : false;
	const isConcealed = !isCounted && unchecked.some(({ passage }) => passage.quote === null && passage.doc_id !== doc_id);
	return [
		...(unread.length > 0 ? [`${unread.length} tài liệu chưa đọc được hết`] : []),
		// Số cặp không tính tài liệu của phòng ban khác, nên chỉ nói là có, không nêu bao nhiêu.
		...(isConcealed ? ["phần thuộc tài liệu bạn không được xem chưa được kiểm tra"] : []),
	];
}

function upcomingSentence(upcoming: readonly { applies_from: IsoDate | null }[]): string {
	const need = `Có ${upcoming.length} đoạn cần chuẩn bị sửa`;
	const [first, ...later] = [...new Set(upcoming.map(({ applies_from }) => applies_from))]
		.filter((day) => day !== null)
		.toSorted();
	if (first === undefined) return `${need} trước khi thay đổi có hiệu lực.`;
	return `${need}, ${later.length > 0 ? "sớm nhất " : ""}từ ngày ${formatDate(first)}. Đến ngày đó hãy quét lại.`;
}

/** Vì sao còn cặp chưa đối chiếu được, và cần làm gì với từng loại. */
export function missingNotes({ failed, blocked, unreached }: MissingPairs): string[] {
	return [
		...(unreached > 0
			? [
					`${unreached} cặp chưa tới lượt, vì lượt quét tạm dừng hoặc đã chạm giới hạn. Chạy tiếp hoặc quét lại để xét phần này.`,
				]
			: []),
		...(blocked > 0
			? [`${blocked} cặp không được gửi ra ngoài cho LLM. Người phụ trách cần tự đọc hai đoạn.`]
			: []),
		...(failed > 0
			? [`${failed} cặp chưa có kết luận hợp lệ. Người phụ trách cần tự đọc hai đoạn, hoặc quét lại.`]
			: []),
	];
}
