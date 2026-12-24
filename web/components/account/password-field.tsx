"use client";

import { useId, useState, type Ref } from "react";
import styles from "./account.module.css";

type PasswordFieldProps = {
	label: string;
	name: string;
	autoComplete: "current-password" | "new-password";
	hint?: string;
	ref?: Ref<HTMLInputElement>;
};

export function PasswordField({ label, name, autoComplete, hint, ref }: PasswordFieldProps) {
	const id = useId();
	const [shown, setShown] = useState(false);
	return (
		<div className={styles.field}>
			<label htmlFor={id}>{label}</label>
			<input
				ref={ref}
				id={id}
				name={name}
				type={shown ? "text" : "password"}
				autoComplete={autoComplete}
				autoCapitalize="none"
				spellCheck={false}
				required
				aria-describedby={hint === undefined ? undefined : `${id}-hint`}
			/>
			{hint === undefined ? null : <small id={`${id}-hint`}>{hint}</small>}
			<label className={styles.show}>
				<input type="checkbox" checked={shown} onChange={(event) => setShown(event.target.checked)} />
				<span>
					Hiện mật khẩu<span className="visuallyHidden"> trong ô {label}</span>
				</span>
			</label>
		</div>
	);
}

export const PASSWORD_HINT = "Ít nhất 10 ký tự.";

/** Nội dung một ô của form. Mật khẩu giữ nguyên khoảng trắng. */
export function textOf(form: FormData, name: string): string {
	const value = form.get(name);
	return typeof value === "string" ? value : "";
}
