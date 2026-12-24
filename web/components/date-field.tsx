"use client";

import { useId, useState } from "react";
import { formatDate, parseTypedDate, type IsoDate } from "@/lib/dates";
import styles from "./date-field.module.css";

type DateFieldProps = { label: string; value: IsoDate; onChange: (date: IsoDate) => void };

/** Ô nhập ngày theo thứ tự ngày, tháng, năm. Ô ngày có sẵn của trình duyệt đổi thứ tự theo ngôn ngữ máy. */
export function DateField({ label, value, onChange }: DateFieldProps) {
	const id = useId();
	const [draft, setDraft] = useState<string | null>(null);
	const parsed = draft === null ? value : parseTypedDate(draft);
	const [showError, setShowError] = useState(false);
	const invalid = showError && parsed === null;

	const commit = () => {
		setShowError(parsed === null);
		if (parsed === null) return;
		setDraft(null);
		if (parsed !== value) onChange(parsed);
	};

	return (
		<div className={styles.field}>
			<label htmlFor={id}>{label}</label>
			<input
				id={id}
				name="as_of"
				type="text"
				inputMode="numeric"
				autoComplete="off"
				placeholder="04/01/2027…"
				value={draft ?? formatDate(value)}
				aria-invalid={invalid}
				aria-describedby={invalid ? `${id}-error` : undefined}
				onChange={(event) => setDraft(event.target.value)}
				onBlur={commit}
				onKeyDown={(event) => {
					if (event.key === "Enter") commit();
				}}
			/>
			{invalid ? (
				<p id={`${id}-error`} className={styles.error} role="alert">
					Không đọc được ngày này. Nhập ngày, tháng, năm như 04/01/2027.
				</p>
			) : null}
		</div>
	);
}
