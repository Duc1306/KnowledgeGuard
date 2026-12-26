"use client";

import Link from "next/link";
import { useState } from "react";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice, Loading, Notice } from "@/components/notice";
import { toApiError, useResource } from "@/components/use-resource";
import { api, type ApiError } from "@/lib/api";
import type { NoticeItem } from "@/lib/contract";
import { formatDate, formatTime } from "@/lib/dates";
import { canManageAccounts } from "@/lib/identity";
import { NOTICES } from "@/lib/wording";
import { announceNoticesChanged } from "./changed";
import { EmailStatus } from "./email-status";
import styles from "./notices.module.css";

export function NoticesScreen() {
	const identity = useIdentity();
	return (
		<div className={styles.screen}>
			<h1>Thông báo</h1>
			{identity.demo ? (
				<Notice title="Bản chạy thử không có thông báo">
					<p>Thông báo gửi cho từng tài khoản, nên chỉ có khi đăng nhập.</p>
					<Link href="/?mine=1">Mở việc của vai đang chọn</Link>
				</Notice>
			) : (
				<Notices />
			)}
			{canManageAccounts(identity) ? <EmailStatus /> : null}
		</div>
	);
}

function Notices() {
	const identity = useIdentity();
	const notices = useResource("notices", (signal) => api.notifications(identity, signal));
	const [error, setError] = useState<ApiError | null>(null);
	const shown = notices.data ?? notices.last;

	const markRead = async (items: readonly NoticeItem[]) => {
		setError(null);
		try {
			await api.readNotifications(
				identity,
				items.filter(({ read }) => !read).map(({ id }) => id),
			);
			notices.reload();
			announceNoticesChanged();
		} catch (cause) {
			setError(toApiError(cause));
		}
	};

	if (notices.error !== null)
		return <ErrorNotice title="Chưa mở được thông báo" error={notices.error} onRetry={notices.reload} />;
	if (shown === null) return <Loading>Đang mở thông báo…</Loading>;
	if (shown.items.length === 0)
		return (
			<Notice title="Chưa có thông báo nào">
				<p>Khi có việc giao cho bạn, thông báo sẽ nằm ở đây.</p>
				<Link href="/?mine=1&status=all">Mở việc của tôi</Link>
			</Notice>
		);
	return (
		<section className={styles.part} aria-labelledby="notices">
			<h2 id="notices">{shown.unread === 0 ? "Không có thông báo nào chưa xem" : `${shown.unread} thông báo chưa xem`}</h2>
			{shown.items.some(({ read }) => !read) ? (
				<div>
					<button type="button" onClick={() => void markRead(shown.items)}>
						Đánh dấu tất cả là đã xem
					</button>
				</div>
			) : null}
			{error === null ? null : <ErrorNotice title="Chưa lưu được" error={error} />}
			<ul className={styles.list}>
				{shown.items.map((item) => (
					<li key={item.id} data-unread={item.current && !item.read}>
						<Link
							href={`/?case=${encodeURIComponent(item.case_id)}`}
							onClick={() => void markRead(shown.items.filter(({ case_id }) => case_id === item.case_id))}
						>
							{NOTICES[item.kind]}
						</Link>
						<p>
							{item.current && item.due_on !== null
								? `Hạn xử lý ${formatDate(item.due_on)}. `
								: "Việc này đã xong hoặc không còn là việc của bạn. "}
							Báo lúc {formatTime(item.created_at)}. Mã {item.case_id}.
						</p>
					</li>
				))}
			</ul>
		</section>
	);
}
