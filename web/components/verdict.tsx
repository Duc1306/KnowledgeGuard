import type { Label } from "@/lib/contract";
import { LABELS } from "@/lib/wording";
import styles from "./verdict.module.css";

/** `stamp` là con dấu ở phần kết luận. Mỗi màn hình chỉ có một con dấu. */
export function Verdict({ label, stamp = false }: { label: Label; stamp?: boolean }) {
	return <span className={`${styles.verdict} ${styles[label]} ${stamp ? styles.stamp : ""}`}>{LABELS[label]}</span>;
}
