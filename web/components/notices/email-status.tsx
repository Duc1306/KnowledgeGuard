"use client";

import { useState } from "react";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice, Loading } from "@/components/notice";
import { toApiError, useResource } from "@/components/use-resource";
import { api, type ApiError } from "@/lib/api";
import { NOTICES } from "@/lib/wording";
import styles from "./notices.module.css";

/** Email đang chờ, đã gửi và bị lỗi, cho người quản lý tài khoản. */
export function EmailStatus() {
	const identity = useIdentity();
	const outbox = useResource("outbox", (signal) => api.outbox(identity, signal));
	const [error, setError] = useState<ApiError | null>(null);
	const shown = outbox.data ?? outbox.last;

	const retry = async (id: number) => {
		setError(null);
		try {
			await api.retryEmail(identity, id);
			outbox.reload();
		} catch (cause) {
			setError(toApiError(cause));
		}
	};

	return (
		<section className={styles.part} aria-labelledby="email">
			<h2 id="email">Email thông báo</h2>
			{outbox.error !== null ? (
				<ErrorNotice title="Chưa đọc được tình trạng email" error={outbox.error} onRetry={outbox.reload} />
			) : shown === null ? (
				<Loading>Đang đọc tình trạng email…</Loading>
			) : (
				<>
					{shown.problem === null ? (
						<p>
							Đang chờ {shown.counts.waiting}, đã gửi {shown.counts.sent}, lỗi {shown.counts.failed}, đã bỏ{" "}
							{shown.counts.dropped}.{shown.stopped ? " Việc gửi ra ngoài đang dừng, nên email nằm chờ." : null}
						</p>
					) : (
						<p>Email đang tắt, mọi thông báo chỉ hiện trong ứng dụng. {shown.problem}</p>
					)}
					{shown.problems.length === 0 ? null : (
						<ul className={styles.list} aria-label="Email chưa gửi được">
							{shown.problems.map((item) => (
								<li key={item.id}>
									<p>
										{NOTICES[item.kind]}, mã {item.case_id}, gửi cho <span translate="no">{item.username}</span>.{" "}
										{item.problem} Đã thử {item.attempts} lần.
									</p>
									{item.status === "failed" ? (
										<button type="button" aria-label={`Gửi lại cho ${item.username}`} onClick={() => void retry(item.id)}>
											Gửi lại
										</button>
									) : null}
								</li>
							))}
						</ul>
					)}
					{error === null ? null : <ErrorNotice title="Chưa gửi lại được" error={error} />}
				</>
			)}
		</section>
	);
}
