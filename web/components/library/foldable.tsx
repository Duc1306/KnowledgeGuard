import type { ReactNode } from "react";

const FOLD_FROM = 6;

/** Danh sách ngắn thì hiện hết. Danh sách dài thì gập lại sau một dòng nói rõ có gì bên trong. */
export function Foldable({ count, summary, children }: { count: number; summary: string; children: ReactNode }) {
	return count < FOLD_FROM ? (
		children
	) : (
		<details>
			<summary>{summary}</summary>
			{children}
		</details>
	);
}
