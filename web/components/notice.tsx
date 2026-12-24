import type { ReactNode } from "react";
import type { ApiError } from "@/lib/api";
import styles from "./notice.module.css";

export function Notice({ title, children }: { title: string; children: ReactNode }) {
	return (
		<div className={styles.notice}>
			<h2>{title}</h2>
			{children}
		</div>
	);
}

type ErrorNoticeProps = { title: string; error: ApiError; onRetry?: () => void };

export function ErrorNotice({ title, error, onRetry }: ErrorNoticeProps) {
	return (
		<div className={`${styles.notice} ${styles.error}`} role="alert">
			<h2>{title}</h2>
			<p>{error.message}</p>
			{onRetry === undefined ? null : (
				<button type="button" onClick={onRetry}>
					Tải lại
				</button>
			)}
		</div>
	);
}

export function Loading({ children }: { children: ReactNode }) {
	return (
		<p className={styles.loading} role="status">
			{children}
		</p>
	);
}
