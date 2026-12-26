import styles from "@/components/passage-name.module.css";
import type { DocumentInfo } from "@/lib/contract";
import { statesCode } from "@/lib/wording";

/** Tên tài liệu đứng trước, mã và phiên bản đứng sau. Tên đã có mã thì không nhắc lại. */
export function DocumentName({ document }: { document: Pick<DocumentInfo, "doc_id" | "version" | "title"> }) {
	return (
		<>
			{document.title}
			<span className={styles.gap}> </span>
			<span className={styles.place} translate="no">
				{statesCode(document) ? "" : `${document.doc_id}, `}bản {document.version}
			</span>
		</>
	);
}
