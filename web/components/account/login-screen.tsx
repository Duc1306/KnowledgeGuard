"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Fragment, useRef, useState, type FormEvent } from "react";
import { ErrorNotice, Loading, Notice } from "@/components/notice";
import { toApiError, useResource } from "@/components/use-resource";
import { api, type ApiError } from "@/lib/api";
import { CHANGED_PARAM, openFresh, RETURN_PARAM, safeReturnPath } from "@/lib/return-path";
import styles from "./account.module.css";
import { PasswordField, textOf } from "./password-field";

const FIRST_ACCOUNT =
	'.venv\\Scripts\\python -m knowledgeguard.accounts add ten-dang-nhap --name "Họ và tên" --role hr';

export function LoginScreen() {
	const health = useResource("health", (signal) => api.health(null, signal));
	return (
		<div className={styles.page}>
			<h1>Đăng nhập</h1>
			{health.error !== null ? (
				<ErrorNotice title="Chưa mở được KnowledgeGuard" error={health.error} onRetry={health.reload} />
			) : health.data === null ? (
				<Loading>Đang mở trang đăng nhập…</Loading>
			) : health.data.auth === "demo" ? (
				<Notice title="Bản chạy thử không cần đăng nhập">
					<p>Bạn chọn vai xem thử ở đầu trang.</p>
					<Link href="/">Mở hàng chờ</Link>
				</Notice>
			) : health.data.needs_first_account ? (
				<Notice title="Chưa có tài khoản nào">
					<p>Người cài đặt cần tạo tài khoản HR đầu tiên. Mở PowerShell tại thư mục gốc của dự án và chạy lệnh:</p>
					<code className={styles.command} translate="no">
						{FIRST_ACCOUNT.split(" ").map((word, index) => (
							<Fragment key={index}>
								<span>{word}</span>{" "}
							</Fragment>
						))}
					</code>
					<p>Lệnh sẽ hỏi mật khẩu. Tạo xong thì tải lại trang này.</p>
					<button type="button" onClick={health.reload}>
						Tải lại
					</button>
				</Notice>
			) : (
				<LoginForm />
			)}
		</div>
	);
}

function LoginForm() {
	const params = useSearchParams();
	const password = useRef<HTMLInputElement>(null);
	const [busy, setBusy] = useState(false);
	const [error, setError] = useState<ApiError | null>(null);

	const logIn = async (event: FormEvent<HTMLFormElement>) => {
		event.preventDefault();
		const form = new FormData(event.currentTarget);
		setBusy(true);
		setError(null);
		try {
			await api.logIn(textOf(form, "username"), textOf(form, "password"));
			openFresh(safeReturnPath(params.get(RETURN_PARAM)));
		} catch (cause) {
			setError(toApiError(cause));
			setBusy(false);
			password.current?.select();
		}
	};

	// method="post" để mật khẩu không nằm trong địa chỉ trang nếu trình duyệt tự gửi form.
	return (
		<form method="post" className={styles.form} noValidate onSubmit={(event) => void logIn(event)}>
			{params.has(CHANGED_PARAM) ? (
				<p role="status">Đã đổi mật khẩu. Đăng nhập lại bằng mật khẩu mới.</p>
			) : null}
			<div className={styles.field}>
				<label htmlFor="username">Tên đăng nhập</label>
				<input
					id="username"
					name="username"
					type="text"
					autoComplete="username"
					autoCapitalize="none"
					spellCheck={false}
					required
				/>
			</div>
			<PasswordField ref={password} label="Mật khẩu" name="password" autoComplete="current-password" />
			<button type="submit" data-primary="" disabled={busy}>
				{busy ? "Đang đăng nhập…" : "Đăng nhập"}
			</button>
			{error === null ? null : (
				<p className={styles.error} role="alert">
					Chưa đăng nhập được. {error.message}
				</p>
			)}
			<p className={styles.soft}>Quên mật khẩu thì nhờ HR đặt lại.</p>
		</form>
	);
}
