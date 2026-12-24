"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { useIdentity } from "@/components/identity-context";
import { Notice } from "@/components/notice";
import { toApiError } from "@/components/use-resource";
import { api } from "@/lib/api";
import { CHANGED_PARAM, LOGIN_PATH, openFresh } from "@/lib/return-path";
import styles from "./account.module.css";
import { PASSWORD_HINT, PasswordField, textOf } from "./password-field";

export function PasswordScreen() {
	const identity = useIdentity();
	const [busy, setBusy] = useState(false);
	const [problem, setProblem] = useState<string | null>(null);

	const change = async (event: FormEvent<HTMLFormElement>) => {
		event.preventDefault();
		const form = new FormData(event.currentTarget);
		const next = textOf(form, "new-password");
		if (next !== textOf(form, "repeated-password")) {
			setProblem("Hai lần nhập mật khẩu mới không giống nhau. Nhập lại cả hai ô.");
			return;
		}
		setBusy(true);
		setProblem(null);
		try {
			await api.changePassword(textOf(form, "current-password"), next);
			openFresh(`${LOGIN_PATH}?${CHANGED_PARAM}`);
		} catch (cause) {
			setProblem(toApiError(cause).message);
			setBusy(false);
		}
	};

	return (
		<div className={styles.page}>
			<h1>Đổi mật khẩu</h1>
			{identity.demo ? (
				<Notice title="Bản chạy thử không có mật khẩu">
					<Link href="/">Mở hàng chờ</Link>
				</Notice>
			) : (
				<form method="post" className={styles.form} noValidate onSubmit={(event) => void change(event)}>
					{identity.mustChangePassword ? (
						<p>Mật khẩu bạn vừa dùng do HR đặt. Hãy đổi sang mật khẩu chỉ mình bạn biết rồi mới dùng tiếp.</p>
					) : null}
					<p>Sau khi đổi, bạn cần đăng nhập lại trên mọi thiết bị.</p>
					{/* Trình quản lý mật khẩu cần ô này để biết lưu cho tài khoản nào. */}
					<input type="text" name="username" autoComplete="username" value={identity.id} readOnly hidden />
					<PasswordField label="Mật khẩu hiện tại" name="current-password" autoComplete="current-password" />
					<PasswordField
						label="Mật khẩu mới"
						name="new-password"
						autoComplete="new-password"
						hint={PASSWORD_HINT}
					/>
					<PasswordField label="Nhập lại mật khẩu mới" name="repeated-password" autoComplete="new-password" />
					<button type="submit" data-primary="" disabled={busy}>
						{busy ? "Đang đổi mật khẩu…" : "Đổi mật khẩu"}
					</button>
					{problem === null ? null : (
						<p className={styles.error} role="alert">
							Chưa đổi được mật khẩu. {problem}
						</p>
					)}
				</form>
			)}
		</div>
	);
}
