import Link from "next/link";
import type { ReactNode } from "react";
import type { VisiblePassage } from "@/lib/contract";
import type { Segment } from "@/lib/diff";
import { passageHref, placeOf, validityOf } from "@/lib/wording";
import styles from "./passage-sheet.module.css";

type PassageSheetProps = {
	role: string;
	passage: VisiblePassage;
	segments: readonly Segment[];
	children?: ReactNode;
};

/** Cụm ngắn như `1 ngày/tuần` không bị ngắt giữa chừng khi xuống dòng. */
const SHORT = 24;

/** Một tờ giấy chứa đoạn gốc, cụm khác nhau được tô bút dạ quang. */
export function PassageSheet({ role, passage, segments, children }: PassageSheetProps) {
	return (
		<article className={styles.sheet}>
			<div className={styles.content}>
				<header>
					<h2>
						{role}: <span translate="no">{placeOf(passage)}</span>
					</h2>
					<p>
						{passage.title}, bản {passage.version}, {validityOf(passage)}
					</p>
				</header>
				<blockquote className={styles.quote}>
					<p>{passage.heading}</p>
					<p>
						<Marked segments={segments} />
					</p>
				</blockquote>
				<footer className={styles.foot}>
					<Link href={passageHref(passage)}>
						Mở {passage.doc_id} tại {passage.locator}
					</Link>
					{children}
				</footer>
			</div>
		</article>
	);
}

function Marked({ segments }: { segments: readonly Segment[] }) {
	return segments.map((segment, index) =>
		segment.changed ? (
			<mark key={index} className={segment.text.length <= SHORT ? styles.short : undefined}>
				{segment.text}
			</mark>
		) : (
			segment.text
		),
	);
}
