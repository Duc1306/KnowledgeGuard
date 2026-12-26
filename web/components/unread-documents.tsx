import Link from "next/link";
import type { UnreadDocument } from "@/lib/contract";
import { versionHref } from "@/lib/wording";
import styles from "./unread-documents.module.css";

/** Tài liệu còn phần chưa đọc được, kèm lối tới trang có danh sách phần thiếu và nút xác nhận. */
export function UnreadDocuments({ items }: { items: readonly UnreadDocument[] }) {
	if (items.length === 0) return null;
	return (
		<ul className={styles.unread}>
			{items.map(({ document, reason }) => (
				<li key={`${document.doc_id} ${document.version}`}>
					<b>{document.readable ? document.title : <span translate="no">{document.doc_id}</span>}</b>
					<p>{reason}</p>
					{document.readable ? (
						<Link href={versionHref(document.doc_id, document.version)}>
							Xem phần thiếu của {document.doc_id} {document.version}
						</Link>
					) : null}
				</li>
			))}
		</ul>
	);
}
