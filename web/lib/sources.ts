import type { ChatAnswer, Passage } from "./contract.ts";
import { placeOf } from "./wording.ts";

/** `expected` có dạng `HR-02, Mục 2.1`. Khi vai không được xem tài liệu, API chỉ trả mã tài liệu. */
export function isExpectedSource(passage: Passage, expected: string): boolean {
	return passage.quote !== null && placeOf(passage) === expected;
}

function docIdOf(expected: string): string {
	return expected.split(", ", 1)[0] ?? "";
}

export function readableSource(source: string): string {
	return source.replace(/^([^@#]+)(?:@[^#]*)?#/, "$1, ");
}

/** `unknown` khi có đoạn bị ẩn của đúng tài liệu đó, vì vai đang chọn không biết vị trí của đoạn. */
export function retrievalOf({ retrieved }: ChatAnswer, expected: string): "found" | "missing" | "unknown" {
	if (retrieved.some((passage) => isExpectedSource(passage, expected))) return "found";
	const docId = docIdOf(expected);
	return retrieved.some((passage) => passage.quote === null && passage.doc_id === docId) ? "unknown" : "missing";
}

/** Nguồn được dẫn, đọc được bằng mắt. Mã của đoạn bị ẩn không nói lên điều gì nên không hiện ra. */
export function citedSources({ cited, retrieved }: ChatAnswer): string[] {
	const places = new Map(
		retrieved.flatMap((passage) => (passage.quote === null ? [] : [[passage.chunk_id, placeOf(passage)]])),
	);
	const anyHidden = retrieved.some((passage) => passage.quote === null);
	const names = cited.map(
		(id) => places.get(id) ?? (anyHidden ? "nguồn bị ẩn với vai đang chọn" : readableSource(id)),
	);
	return [...new Set(names)];
}
