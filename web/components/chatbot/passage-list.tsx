import Link from "next/link";
import { PassageName } from "@/components/passage-name";
import type { Passage } from "@/lib/contract";
import { isExpectedSource } from "@/lib/sources";
import { passageHref } from "@/lib/wording";
import styles from "./chatbot-screen.module.css";

type PassageListProps = { passages: readonly Passage[]; expected?: string | null };

/** Các đoạn chatbot đã đọc, mỗi đoạn mở ra được nguyên văn. */
export function PassageList({ passages, expected = null }: PassageListProps) {
	return (
		<ol className={styles.retrieved}>
			{passages.map((passage, index) =>
				passage.quote === null ? (
					<li key={index} className={styles.concealed}>
						<span translate="no">{passage.doc_id}</span>, bạn không được xem nội dung
					</li>
				) : (
					<li key={index}>
						<details>
							<summary>
								<PassageName passage={passage} />
								{passage.status === "archived" ? ", bản lưu trữ" : null}
								{expected !== null && isExpectedSource(passage, expected) ? <b>, nguồn mong đợi</b> : null}
							</summary>
							<blockquote>{passage.quote}</blockquote>
							<Link href={passageHref(passage)}>Mở trong tài liệu</Link>
						</details>
					</li>
				),
			)}
		</ol>
	);
}
