import type { DocumentInfo } from "./contract.ts";

/** Kho ngắn thì nhìn là thấy, nên chưa cần ô lọc. */
export const FILTER_FROM = 10;

/** Bỏ dấu, chữ hoa và dấu câu, để gõ "so tay da nang" vẫn thấy "Sổ tay Đà Nẵng". */
function wordsOf(text: string): string[] {
	const plain = text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().replaceAll("đ", "d");
	return plain.split(/[^\p{L}\p{N}]+/u).filter(Boolean);
}

/** Giữ tài liệu có đủ mọi từ đã gõ trong tên, mã hoặc người phụ trách. Từ đang gõ dở chỉ cần khớp phần đầu. */
export function filterDocuments<T extends Pick<DocumentInfo, "doc_id" | "title" | "owner">>(
	documents: readonly T[],
	query: string,
): readonly T[] {
	const typed = wordsOf(query);
	return documents.filter(({ doc_id, title, owner }) => {
		const words = wordsOf(`${title} ${doc_id} ${owner}`);
		return typed.every((part) => words.some((word) => word.startsWith(part)));
	});
}
