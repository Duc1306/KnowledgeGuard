/** So sánh hai đoạn văn theo từ. Dấu tiếng Việt dựng sẵn và tổ hợp được coi là một. */

export type Segment = { readonly text: string; readonly changed: boolean };
export type Edit = { readonly kind: "same" | "deleted" | "inserted"; readonly text: string };

export type Highlight = {
	readonly left: Segment[];
	readonly right: Segment[];
	/** `numbers` khi hai đoạn viết quá khác nhau và chỉ còn con số đáng tô. */
	readonly scope: "words" | "numbers";
};

type Token = { readonly text: string; readonly space: string };
type Pairing = { readonly left: boolean[]; readonly right: boolean[] };

const TOKEN = /([\p{L}\p{M}]+|\p{N}+(?:[.,/]\p{N}+)*|[^\s\p{L}\p{M}\p{N}])(\s*)/gu;
const NUMBER = /^\p{N}/u;
const UNIT = /^(?:giờ|phút|ngày|tuần|tháng|năm|quý|lần|đồng|nghìn|triệu|tỷ|vnd|usd|%|\/|mỗi|làm|việc)$/u;
/** Từ chỉ đi kèm đơn vị, không tự kết thúc một cụm số lượng. */
const JOINER = /^(?:\/|mỗi|làm)$/u;
const MIN_SHARED = 0.4;
/** Dấu câu và hư từ không đổi quyền lợi hay phạm vi, nên không đáng tô. */
const FILLER = /^(?:[^\p{L}\p{N}]|bị|các|cho|của|được|hưởng|khi|là|mà|nhận|những|sẽ|thì|và|với)$/u;

/** Các cụm từ khác nhau giữa hai trích dẫn, để tô bút dạ quang. */
export function highlightDifferences(left: string, right: string): Highlight {
	const a = tokenize(left);
	const b = tokenize(right);
	const { left: keptA, right: keptB } = align(a, b, fold);
	const shared = (2 * keptA.filter(Boolean).length) / Math.max(1, a.length + b.length);
	const changedA = widenQuantities(
		a,
		keptA.map((kept) => !kept),
	);
	const changedB = widenQuantities(
		b,
		keptB.map((kept) => !kept),
	);
	if (shared >= MIN_SHARED) {
		return {
			left: segments(a, meaningful(a, changedA, b)),
			right: segments(b, meaningful(b, changedB, a)),
			scope: "words",
		};
	}
	return {
		left: segments(a, onlyQuantities(a, changedA)),
		right: segments(b, onlyQuantities(b, changedB)),
		scope: "numbers",
	};
}

/** Bản sửa ở dạng theo dõi thay đổi: từ bị xóa đứng trước từ thay thế. */
export function trackedChanges(before: string, after: string): Edit[] {
	const a = tokenize(before);
	const b = tokenize(after);
	const { left: keptA, right: keptB } = align(a, b, (text) => text.normalize("NFC"));
	const edits: Edit[] = [];
	const push = (kind: Edit["kind"], token: Token) => {
		const last = edits.at(-1);
		if (last?.kind === kind) edits[edits.length - 1] = { kind, text: last.text + token.text + token.space };
		else edits.push({ kind, text: token.text + token.space });
	};
	let i = 0;
	let j = 0;
	while (i < a.length || j < b.length) {
		const removed = a[i];
		const added = b[j];
		if (removed !== undefined && !keptA[i]) {
			push("deleted", removed);
			i++;
		} else if (added !== undefined && !keptB[j]) {
			push("inserted", added);
			j++;
		} else if (added !== undefined) {
			push("same", added);
			i++;
			j++;
		} else break;
	}
	return edits;
}

function tokenize(text: string): Token[] {
	const tokens = Array.from(text.matchAll(TOKEN), ([, word = "", space = ""]) => ({ text: word, space }));
	const lead = /^\s+/.exec(text)?.[0];
	return lead === undefined ? tokens : [{ text: "", space: lead }, ...tokens];
}

function fold(text: string): string {
	return text.normalize("NFC").toLocaleLowerCase("vi");
}

/** Chuỗi con chung dài nhất. `true` nghĩa là từ có mặt ở cả hai bên. */
function align(a: Token[], b: Token[], key: (text: string) => string): Pairing {
	const x = a.map((token) => key(token.text));
	const y = b.map((token) => key(token.text));
	const width = y.length + 1;
	const lengths = new Uint32Array((x.length + 1) * width);
	const at = (i: number, j: number) => lengths[i * width + j] ?? 0;
	for (let i = x.length - 1; i >= 0; i--) {
		for (let j = y.length - 1; j >= 0; j--) {
			lengths[i * width + j] = x[i] === y[j] ? at(i + 1, j + 1) + 1 : Math.max(at(i + 1, j), at(i, j + 1));
		}
	}
	const left = x.map(() => false);
	const right = y.map(() => false);
	let i = 0;
	let j = 0;
	while (i < x.length && j < y.length) {
		if (x[i] === y[j]) {
			left[i++] = true;
			right[j++] = true;
		} else if (at(i + 1, j) >= at(i, j + 1)) i++;
		else j++;
	}
	return { left, right };
}

/** Vị trí ngay sau cụm số lượng bắt đầu ở `start`, ví dụ `2 ngày/tuần` hoặc `300 nghìn mỗi ngày`. */
function quantityEnd(tokens: Token[], start: number): number {
	let end = start + 1;
	for (let i = end; i < tokens.length; i++) {
		const word = fold(tokens[i]?.text ?? "");
		if (!UNIT.test(word)) break;
		if (!JOINER.test(word)) end = i + 1;
	}
	return end;
}

/** Khi con số khác nhau, tô luôn đơn vị đi kèm để người đọc thấy trọn cụm. */
function widenQuantities(tokens: Token[], changed: boolean[]): boolean[] {
	const wide = [...changed];
	tokens.forEach((token, start) => {
		if (changed[start] && NUMBER.test(token.text)) wide.fill(true, start, quantityEnd(tokens, start));
	});
	return wide;
}

function onlyQuantities(tokens: Token[], changed: boolean[]): boolean[] {
	const only = changed.map(() => false);
	tokens.forEach((token, start) => {
		if (changed[start] && NUMBER.test(token.text)) only.fill(true, start, quantityEnd(tokens, start));
	});
	return only;
}

/** Bỏ hư từ và dấu câu ở hai đầu mỗi cụm, rồi bỏ cả cụm nếu nó chỉ đổi chỗ trong câu. */
function meaningful(tokens: Token[], changed: boolean[], other: Token[]): boolean[] {
	const words = tokens.map((token) => fold(token.text));
	const isFiller = (index: number) => FILLER.test(words[index] ?? "");
	const otherText = ` ${other.map((token) => fold(token.text)).join(" ")} `;
	const kept = changed.map(() => false);
	for (let start = 0; start < tokens.length; start++) {
		if (!changed[start]) continue;
		let end = start;
		while (end < tokens.length && changed[end]) end++;
		const next = end;
		while (start < end && isFiller(start)) start++;
		while (start < end && isFiller(end - 1)) end--;
		const run = words.slice(start, end);
		const moved =
			run.length > 1 && !run.some((word) => NUMBER.test(word)) && otherText.includes(` ${run.join(" ")} `);
		if (!moved) kept.fill(true, start, end);
		start = next;
	}
	return kept;
}

/** Gộp các từ liền nhau. Khoảng trắng cuối cụm được tô không nằm trong nét tô. */
function segments(tokens: Token[], changed: boolean[]): Segment[] {
	const result: Segment[] = [];
	const push = (text: string, isChanged: boolean) => {
		if (text === "") return;
		const last = result.at(-1);
		if (last?.changed === isChanged) result[result.length - 1] = { text: last.text + text, changed: isChanged };
		else result.push({ text, changed: isChanged });
	};
	tokens.forEach((token, index) => {
		const isChanged = changed[index] ?? false;
		push(token.text, isChanged);
		push(token.space, isChanged && (changed[index + 1] ?? false));
	});
	return result;
}
