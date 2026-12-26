"use client";

import { useId, useState, type FormEvent } from "react";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice, Loading } from "@/components/notice";
import { toApiError, useResource } from "@/components/use-resource";
import { api } from "@/lib/api";
import type { Outbound } from "@/lib/contract";
import { formatTime } from "@/lib/dates";
import { switchNote } from "@/lib/identity";
import { spendingOf } from "@/lib/jobs";
import styles from "./jobs.module.css";
import { useLive } from "./use-live";

export function OutboundPanel() {
	const identity = useIdentity();
	const outbound = useResource(`outbound ${identity.id}`, (signal) => api.outbound(identity, signal));
	useLive(true, outbound.reload, 10_000);
	return (
		<section className={styles.outbound}>
			<h2>Gửi nội dung ra ngoài</h2>
			{outbound.error !== null ? (
				<ErrorNotice title="Chưa đọc được trạng thái" error={outbound.error} onRetry={outbound.reload} />
			) : outbound.data === null ? (
				<Loading>Đang đọc trạng thái…</Loading>
			) : (
				<Switch key={outbound.data.history.length} outbound={outbound.data} onChanged={outbound.reload} />
			)}
		</section>
	);
}

function Switch({ outbound, onChanged }: { outbound: Outbound; onChanged: () => void }) {
	const identity = useIdentity();
	const id = useId();
	const [note, setNote] = useState("");
	const [busy, setBusy] = useState(false);
	const [error, setError] = useState<string | null>(null);
	const { allowed, stopped, can_change, history } = outbound;
	const button = stopped ? "Mở lại việc gửi ra ngoài" : "Dừng gửi ra ngoài";

	const submit = async (event: FormEvent) => {
		event.preventDefault();
		if (note.trim() === "") {
			setError("Ghi lý do trước khi bấm. Người khác sẽ thấy lý do này trong lịch sử.");
			return;
		}
		setBusy(true);
		setError(null);
		try {
			await api.stopOutbound(identity, !stopped, note);
			onChanged();
		} catch (cause) {
			setError(`Chưa đổi được. ${toApiError(cause).message}`);
			setBusy(false);
		}
	};

	return (
		<>
			<p role="status">
				{!allowed
					? "Máy chủ này không gửi nội dung tài liệu ra ngoài. Mọi lượt đối chiếu dùng bộ luật chạy tại chỗ."
					: stopped
						? "Đang dừng. Không gì được gửi tới LLM, chatbot hay máy chủ thư. Tác vụ cần LLM tạm dừng, email nằm chờ."
						: "Đang mở. Nội dung tài liệu được phép gửi sẽ tới LLM khi quét hoặc khi chatbot trả lời. Email thông báo chỉ có mã việc."}
			</p>
			{allowed ? <p className={styles.soft}>{spendingOf(outbound)}</p> : null}
			{allowed && can_change ? (
				<form className={styles.switch} onSubmit={(event) => void submit(event)} noValidate>
					<label htmlFor={id}>Lý do</label>
					<textarea
						id={id}
						rows={2}
						value={note}
						maxLength={2000}
						aria-invalid={error !== null}
						aria-describedby={error === null ? undefined : `${id}-error`}
						onChange={(event) => setNote(event.target.value)}
					/>
					<button type="submit" disabled={busy}>
						{button}
					</button>
					{error === null ? null : (
						<p id={`${id}-error`} role="alert" className={styles.error}>
							{error}
						</p>
					)}
				</form>
			) : null}
			{allowed && !can_change ? <p className={styles.soft}>{switchNote(identity, stopped)}</p> : null}
			{history.length === 0 ? null : (
				<details>
					<summary>Lịch sử dừng và mở lại</summary>
					<ul className={styles.history}>
						{history.map((change, index) => (
							<li key={index}>
								{change.changed_by} {change.stopped ? "dừng" : "mở lại"} lúc {formatTime(change.changed_at)}. Lý do:{" "}
								{change.note}
							</li>
						))}
					</ul>
				</details>
			)}
		</>
	);
}
