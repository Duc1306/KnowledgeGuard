"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { IDENTITIES, ROLE_NAMES } from "@/lib/identity";
import { IdentityProvider, selectIdentity, useIdentity } from "./identity-context";
import styles from "./shell.module.css";

const PAGES = [
	{ href: "/", name: "Hàng chờ" },
	{ href: "/tong-quan", name: "Tổng quan" },
	{ href: "/kho", name: "Kho tài liệu" },
	{ href: "/chatbot", name: "Kiểm tra chatbot" },
];

export function Shell({ children }: { children: ReactNode }) {
	const pathname = usePathname();
	return (
		<IdentityProvider>
			<a href="#noi-dung" className={styles.skip}>
				Bỏ qua thanh điều hướng
			</a>
			<header className={styles.header}>
				<Link href="/" className={styles.name} translate="no">
					KnowledgeGuard
				</Link>
				<nav className={styles.nav} aria-label="Các màn hình">
					{PAGES.map(({ href, name }) => {
						const current = href === "/" ? pathname === "/" : pathname.startsWith(href);
						return (
							<Link key={href} href={href} aria-current={current ? "page" : undefined}>
								{name}
							</Link>
						);
					})}
				</nav>
				<PersonaPicker />
			</header>
			<main id="noi-dung" tabIndex={-1} className={styles.main}>
				{children}
			</main>
		</IdentityProvider>
	);
}

function PersonaPicker() {
	const identity = useIdentity();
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
