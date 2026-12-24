import type { DocumentInfo } from "./contract.ts";
import { parseTypedDate, type IsoDate } from "./dates.ts";
import type { Role } from "./identity.ts";

/** Thông tin phải nhập tay cho file Word và PDF, vì file `.md` tự ghi ở đầu trang. */
export type MetaDraft = {
	docId: string;
	version: string;
	title: string;
	owner: string;
	from: string;
	to: string;
	supersedes: string;
	visibleTo: readonly Role[];
};
export type MetaField = keyof MetaDraft;
export type MetaProblems = Partial<Record<MetaField, string>>;

/** Phần gửi lên API, theo `docs/delivery-plan/api.md`. */
export type DocumentMeta = {
	doc_id: string;
	version: string;
	title: string;
	owner: string;
	effective_from: IsoDate;
	effective_to: IsoDate | null;
	supersedes: string;
	visible_to: readonly Role[];
};

export const ALL_ROLES: readonly Role[] = ["hr", "doc_owner", "ai_team", "staff"];

export const EMPTY_META: MetaDraft = {
	docId: "",
	version: "v1",
	title: "",
	owner: "",
	from: "",
	to: "",
	supersedes: "",
	// Để trống để người tải lên phải chọn. Tích sẵn cả bốn vai dễ làm lộ tài liệu hạn chế.
	visibleTo: [],
};

export function needsMeta(fileName: string): boolean {
	return /\.(docx|pdf)$/i.test(fileName);
}

const FIXED = "-ban-sua";

/** Tên của bản sửa giữ mã tài liệu, để lúc tải lên lại không phải nhập thông tin lần nữa. */
export function fixedFileName(docId: string, suffix: string): string {
	return `${docId}${FIXED}${suffix}`;
}

/** Gợi ý từ tên file. Chỉ bản sửa của tài liệu đã có trong kho mới được điền sẵn ai được xem. */
export function draftFor(fileName: string, owner: string, documents: readonly DocumentInfo[] = []): MetaDraft {
	const known = documents.find((item) => fileName.startsWith(`${item.doc_id}${FIXED}`));
	if (known !== undefined) return withDocument({ ...EMPTY_META, owner }, known.doc_id, documents);
	const name = fileName
		.replace(/\.[^.]*$/, "")
		.normalize("NFC")
		.trim();
	const [code = ""] = /^[A-Z]{2,}-\d+(?![\p{L}\d])/u.exec(name) ?? [];
	const words = (text: string) => text.split(/[\s_-]+/).filter(Boolean).join(" ");
	return { ...EMPTY_META, docId: code, title: words(name.slice(code.length)) || name, owner };
}

/** Tăng số cuối của phiên bản, bỏ qua các số đã dùng. */
export function nextVersion(current: string, used: readonly string[]): string {
	const match = /^(.*?)(\d+)(\D*)$/.exec(current);
	const name = (n: number) => (match === null ? `${current}-${n}` : `${match[1]}${n}${match[3]}`);
	let number = match === null ? 2 : Number(match[2]) + 1;
	while (used.includes(name(number))) number += 1;
	return name(number);
}

/** Tài liệu đã có trong kho thì điền sẵn những gì không đổi giữa hai phiên bản, kể cả ai được xem. */
export function withDocument(draft: MetaDraft, docId: string, documents: readonly DocumentInfo[]): MetaDraft {
	const known = documents.find((item) => item.doc_id === docId.trim() && item.readable);
	if (known === undefined) return { ...draft, docId };
	return {
		...draft,
		docId,
		version: nextVersion(known.version, known.versions),
		title: known.title,
		owner: known.owner,
		visibleTo: known.visible_to ?? draft.visibleTo,
	};
}

export function readMeta(draft: MetaDraft): { meta: DocumentMeta } | { problems: MetaProblems } {
	const problems: MetaProblems = {};
	const text = (field: "docId" | "version" | "title" | "owner", message: string) => {
		const value = draft[field].trim();
		if (value === "") problems[field] = message;
		return value;
	};
	const docId = text("docId", "Nhập mã tài liệu, ví dụ HR-05.");
	const version = text("version", "Nhập phiên bản, ví dụ v1.");
	if (/[@#]/.test(docId)) problems.docId = "Mã tài liệu không được chứa @ hoặc #.";
	if (/[@#]/.test(version)) problems.version = "Phiên bản không được chứa @ hoặc #.";
	const title = text("title", "Nhập tên tài liệu.");
	const owner = text("owner", "Nhập người hoặc phòng phụ trách.");
	const from = parseTypedDate(draft.from);
	if (from === null) problems.from = "Nhập ngày, tháng, năm như 04/01/2027.";
	const to = draft.to.trim() === "" ? null : parseTypedDate(draft.to);
	if (draft.to.trim() !== "" && to === null) problems.to = "Nhập ngày, tháng, năm như 04/01/2027, hoặc để trống.";
	if (from !== null && to !== null && to < from) problems.to = "Ngày hết hiệu lực phải sau ngày bắt đầu.";
	const supersedes = draft.supersedes.trim();
	if (supersedes !== "" && supersedes === docId)
		problems.supersedes = "Chỉ điền khi thay thế một tài liệu có mã khác. Bản mới của cùng tài liệu thì để trống.";
	if (draft.visibleTo.length === 0) problems.visibleTo = "Chọn ít nhất một vai được xem.";
	if (from === null || Object.keys(problems).length > 0) return { problems };
	return {
		meta: {
			doc_id: docId,
			version,
			title,
			owner,
			effective_from: from,
			effective_to: to,
			supersedes,
			visible_to: draft.visibleTo,
		},
	};
}
