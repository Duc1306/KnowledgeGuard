import type { Label } from "@/lib/contract";
import { LABELS } from "@/lib/wording";
import styles from "./verdict.module.css";

export function Verdict({ label }: { label: Label }) {
	return <span className={`${styles.verdict} ${styles[label]}`}>{LABELS[label]}</span>;
}
