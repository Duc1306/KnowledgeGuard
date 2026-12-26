"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import { canFollowJobs, canManageAccounts, canRun, IDENTITIES, ROLE_NAMES, roleName, type Identity } from "@/lib/identity";
import { LOGIN_PATH, openFresh } from "@/lib/return-path";
import { PasswordScreen } from "./account/password-screen";
import { IdentityProvider, selectIdentity, useAccess } from "./identity-context";
import { ErrorNotice, Loading } from "./notice";
import { NoticesLink } from "./notices/notices-link";
import { toApiError } from "./use-resource";
import styles from "./shell.module.css";

const PAGES = [
	{ href: "/", name: "Hàng chờ" },
	{ href: "/tong-quan", name: "Tổng quan" },
	{ href: "/kho", name: "Kho tài liệu" },
	{ href: "/chatbot", name: "Kiểm tra chatbot" },
];
const UPLOAD = "/kho/quet";
/** Hai trang này đã có nút tải lên của riêng mình. */
const HAS_UPLOAD = ["/kho", UPLOAD];
const JOBS = { href: "/tac-vu", name: "Tác vụ nền" };

export function Shell({ children }: { children: ReactNode }) {
	const pathname = usePathname();
	const isLogin = pathname === LOGIN_PATH;
	const { identity, error, reload } = useAccess(!isLogin);
	return (
		<IdentityProvider value={identity}>
			<a href="#noi-dung" className={styles.skip}>
				Bỏ qua thanh điều hướng
			</a>
			<header className={styles.header}>
				<Link href="/" className={styles.name} translate="no">
					KnowledgeGuard
				</Link>
				{identity === null ? null : (
					<>
						<nav className={styles.nav} aria-label="Các màn hình">
							{pagesFor(identity).map(({ href, name }) => {
								const current = href === "/" ? pathname === "/" : pathname.startsWith(href);
								return (
									<Link key={href} href={href} aria-current={current ? "page" : undefined}>
										{name}
									</Link>
								);
							})}
							{identity.demo || identity.mustChangePassword ? null : <NoticesLink />}
						</nav>
						{canRun(identity) && !identity.mustChangePassword && !HAS_UPLOAD.includes(pathname) ? (
							<Link href={UPLOAD} data-button="" className={styles.upload}>
								Tải tài liệu lên
							</Link>
						) : null}
						{identity.demo ? <PersonaPicker identity={identity} /> : <SignedIn identity={identity} />}
					</>
				)}
			</header>
			<main id="noi-dung" tabIndex={-1} className={styles.main}>
				{identity?.mustChangePassword ? (
					<PasswordScreen />
				) : isLogin || identity !== null ? (
					children
				) : error === null ? (
					<Loading>Đang mở KnowledgeGuard…</Loading>
				) : error.code === "unauthenticated" ? (
					<Loading>Đang chuyển sang trang đăng nhập…</Loading>
				) : (
					<ErrorNotice title="Chưa mở được KnowledgeGuard" error={error} onRetry={reload} />
				)}
			</main>
		</IdentityProvider>
	);
}

function pagesFor(identity: Identity) {
	if (identity.mustChangePassword) return [];
	return [
		...PAGES,
		...(canFollowJobs(identity) ? [JOBS] : []),
		...(canManageAccounts(identity) ? [{ href: "/tai-khoan", name: "Tài khoản" }] : []),
	];
}

function SignedIn({ identity }: { identity: Identity }) {
	const [problem, setProblem] = useState<string | null>(null);

	useEffect(() => {
		// Sau khi đăng xuất, nút Quay lại có thể mở lại nguyên trang cũ từ bộ nhớ của trình duyệt.
		const refresh = (event: PageTransitionEvent) => {
			if (event.persisted) window.location.reload();
		};
		window.addEventListener("pageshow", refresh);
		return () => window.removeEventListener("pageshow", refresh);
	}, []);

	const logOut = async () => {
		setProblem(null);
		try {
			await api.logOut();
			openFresh(LOGIN_PATH);
		} catch (cause) {
			setProblem(toApiError(cause).message);
		}
	};

	return (
		<div className={styles.account}>
			<p>
				<strong>{identity.user}</strong> ({roleName(identity.role, identity.department)}
				{identity.department === undefined ? null : `, ${identity.department}`})
			</p>
			{identity.mustChangePassword ? null : <Link href="/doi-mat-khau">Đổi mật khẩu</Link>}
			<button type="button" onClick={() => void logOut()}>
				Đăng xuất
			</button>
			{problem === null ? null : <p role="alert">Chưa đăng xuất được. {problem}</p>}
		</div>
	);
}

function PersonaPicker({ identity }: { identity: Identity }) {
	return (
		<div className={styles.persona}>
			<label htmlFor="persona">Xem thử với vai</label>
			<select
				id="persona"
				value={identity.id}
				aria-describedby="persona-note"
				onChange={(event) => selectIdentity(event.target.value)}
			>
				{IDENTITIES.map((option) => (
					<option key={option.id} value={option.id}>
						{`${option.user} (${ROLE_NAMES[option.role]})`}
					</option>
				))}
			</select>
			<small id="persona-note">Minh họa quyền xem, không phải đăng nhập</small>
		</div>
	);
}
