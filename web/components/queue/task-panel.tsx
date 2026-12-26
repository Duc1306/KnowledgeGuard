"use client";

import { useState, type FormEvent } from "react";
import { useIdentity } from "@/components/identity-context";
import { toApiError, useResource } from "@/components/use-resource";
import { api, type ApiError } from "@/lib/api";
import type { Alert, OpenAlert } from "@/lib/contract";
import { taskEventLine } from "@/lib/wording";
import styles from "./task-panel.module.css";

type TaskPanelProps = { alert: OpenAlert; onTransferred: (alert: Alert) => void; onReload: () => void };

/** Ai đang giữ việc, vì sao, và chuyển cho người khác. */
export function TaskPanel({ alert, onTransferred, onReload }: TaskPanelProps) {
	const { task, assignee } = alert;
	const [done, setDone] = useState<string | null>(null);
	const isOpen = alert.status !== "resolved" && alert.status !== "exception";
	if (!isOpen && task.history.length === 0) return null;
	const names = task.people?.filter((name) => name !== assignee) ?? [];
	return (
		<section className={styles.task} aria-labelledby="task">
			<h2 id="task">Người xử lý</h2>
			{isOpen ? (
				<p>
					{assignee}. {task.reason}
				</p>
			) : null}
			{isOpen && names.length > 0 ? <p className={styles.soft}>Tài khoản nhận việc: {names.join(", ")}.</p> : null}
			{task.attention === null ? null : (
				<p className={styles.attention}>
					{task.attention} {task.can_transfer ? "Chọn người khác để giao lại." : "Việc đang chờ được giao lại."}
				</p>
			)}
			<p role="status" className={styles.done}>
				{done}
			</p>
			{task.can_transfer ? (
				<Transfer
					key={task.revision}
					alert={alert}
					onDone={(name, updated) => {
						setDone(`Đã chuyển việc cho ${name}. Hạn xử lý giữ nguyên.`);
						onTransferred(updated);
					}}
					onReload={onReload}
				/>
			) : null}
			{task.history.length === 0 ? null : (
				<ol className={styles.history} aria-label="Lịch sử giao việc">
					{task.history.map((event, index) => (
						<li key={index}>{taskEventLine(event)}</li>
					))}
				</ol>
			)}
		</section>
	);
}

type TransferProps = { alert: OpenAlert; onDone: (name: string, updated: Alert) => void; onReload: () => void };

function Transfer({ alert, onDone, onReload }: TransferProps) {
	const identity = useIdentity();
	const [open, setOpen] = useState(alert.task.attention !== null);
	const people = useResource(open ? `assignees ${alert.case_id}` : null, (signal) =>
		api.assignees(identity, alert.case_id, signal),
	);
	const [to, setTo] = useState("");
	const [reason, setReason] = useState("");
	const [busy, setBusy] = useState(false);
	const [missing, setMissing] = useState(false);
	const [error, setError] = useState<ApiError | null>(null);

	const submit = async (event: FormEvent) => {
		event.preventDefault();
		const chosen = people.data?.find(({ username }) => username === to);
		setMissing(chosen === undefined || reason.trim() === "");
		if (chosen === undefined || reason.trim() === "") return;
		setBusy(true);
		setError(null);
		try {
			const moved = await api.transferCase(identity, alert.case_id, to, reason.trim(), alert.task.revision);
			onDone(chosen.name, moved.alert ?? alert);
		} catch (cause) {
			setError(toApiError(cause));
			setBusy(false);
		}
	};

	return (
		<details open={open} onToggle={(event) => setOpen(event.currentTarget.open)}>
			<summary>Chuyển cho người khác</summary>
			{people.error !== null ? (
				<p role="alert" className={styles.error}>
					Chưa mở được danh sách người nhận. {people.error.message}
				</p>
			) : people.data === null ? (
				<p role="status">Đang tìm người nhận được việc này…</p>
			) : people.data.length === 0 ? (
				<p>
					Không còn tài khoản nào khác vừa đọc được hai tài liệu vừa có quyền quyết định. Thêm tài khoản hoặc mở quyền xem
					trước.
				</p>
			) : (
				<form className={styles.form} noValidate onSubmit={(event) => void submit(event)}>
					<label htmlFor="transfer-to">Người nhận</label>
					<select id="transfer-to" value={to} onChange={(event) => setTo(event.target.value)}>
						<option value="" disabled>
							Chọn người nhận
						</option>
						{people.data.map(({ username, name }) => (
							<option key={username} value={username}>
								{name}, {username}
							</option>
						))}
					</select>
					<label htmlFor="transfer-reason">Lý do chuyển</label>
					<input
						id="transfer-reason"
						type="text"
						autoComplete="off"
						maxLength={500}
						value={reason}
						onChange={(event) => setReason(event.target.value)}
					/>
					<button type="submit" disabled={busy}>
						{busy ? "Đang chuyển…" : "Chuyển việc"}
					</button>
					{missing ? (
						<p role="alert" className={styles.error}>
							Chọn người nhận và ghi lý do. Người nhận sẽ thấy lý do này.
						</p>
					) : null}
					{error === null ? null : (
						<div role="alert">
							<p className={styles.error}>Chưa chuyển được. {error.message}</p>
							{error.code === "task_changed" ? (
								<button type="button" onClick={onReload}>
									Tải lại cảnh báo
								</button>
							) : null}
						</div>
					)}
				</form>
			)}
		</details>
	);
}
