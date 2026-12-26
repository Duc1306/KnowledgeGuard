import type { Passage } from "@/lib/contract";
import { placeOf, statesCode } from "@/lib/wording";
import styles from "./passage-name.module.css";

/** Tên tài liệu đứng trước, mã và vị trí đứng sau. Tên đã có mã thì không nhắc lại. Đoạn bị ẩn chỉ có mã. */
export function PassageName({ passage }: { passage: Passage }) {
	if (passage.quote === null) return <span translate="no">{placeOf(passage)}</span>;
	return (
		<>
			{passage.title}
			{/* Khoảng cách nằm ngoài gạch chân của liên kết, nhưng trình đọc màn hình vẫn tách hai cụm. */}
			<span className={styles.gap}> </span>
			<span className={styles.place} translate="no">
				{statesCode(passage) ? passage.locator : placeOf(passage)}
			</span>
		</>
	);
}
