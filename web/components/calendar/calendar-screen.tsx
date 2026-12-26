"use client";

import { useState, type FormEvent } from "react";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice, Loading, Notice } from "@/components/notice";
import { toApiError, useResource } from "@/components/use-resource";
import { api } from "@/lib/api";
import type { Calendar, DayKind } from "@/lib/contract";
import { formatTime } from "@/lib/dates";
import { parseDays, runsOf, runText, type DayRun } from "@/lib/work-days";
import styles from "./calendar.module.css";

const KINDS: Record<DayKind, string> = { off: "Nghỉ", work: "Làm bù" };

export function CalendarScreen() {
	const identity = useIdentity();
	const calendar = useResource(`calendar ${identity.id}`, (signal) => api.calendar(identity, signal));
	const [message, setMessage] = useState<string | null>(null);
	const [problem, setProblem] = useState<string | null>(null);
	const shown = calendar.data ?? calendar.last;

	const change = async (run: DayRun, kind: DayKind | null, done: string) => {
		setMessage(null);
		setProblem(null);
		try {
			await api.markDays(identity, run.days, kind, kind === null ? "" : run.note);
			setMessage(done);
			calendar.reload();
			return true;
		} catch (cause) {
			setProblem(toApiError(cause).message);
			return false;
		}
	};

	return (
		<div className={styles.calendar}>
			<h1>Ngày nghỉ và ngày làm bù</h1>
			<p>
				Hạn xử lý bỏ qua thứ Bảy, Chủ nhật và các ngày nghỉ ở đây. Đổi lịch không đổi hạn của việc đã giao, chỉ hạn đặt sau
				đó tính theo lịch mới.
			</p>
			{calendar.error !== null ? (
				<ErrorNotice title="Chưa mở được lịch" error={calendar.error} onRetry={calendar.reload} />
			) : shown === null ? (
				<Loading>Đang mở lịch…</Loading>
			) : (
				<>
					{shown.can_change ? <DaysForm onSave={(run) => change(run, run.kind, `Đã khai báo ${run.days.length} ngày.`)} /> : null}
					<p role="status" className={styles.done}>
						{message}
					</p>
					{problem === null ? null : (
						<p role="alert" className={styles.error}>
							Chưa lưu được. {problem}
						</p>
					)}
					<Days
						calendar={shown}
						onRemove={(run) => void change(run, null, `Đã bỏ khai báo ${runText(run)}.`)}
					/>
				</>
			)}
		</div>
	);
}

function DaysForm({ onSave }: { onSave: (run: DayRun) => Promise<boolean> }) {
	const [text, setText] = useState("");
	const [kind, setKind] = useState<DayKind>("off");
	const [note, setNote] = useState("");
	const [busy, setBusy] = useState(false);
	const [error, setError] = useState<string | null>(null);

	const submit = async (event: FormEvent) => {
		event.preventDefault();
		const { days, unread } = parseDays(text);
		const wrong =
			unread.length > 0
				? `Không đọc được: ${unread.join("; ")}. Ghi ngày, tháng, năm như 01/02/2027, khoảng ngày thì ghi 01/02/2027 - 05/02/2027.`
				: days.length === 0
					? "Ghi ít nhất một ngày."
					: null;
		setError(wrong);
		if (wrong !== null) return;
		setBusy(true);
		if (await onSave({ days, kind, note: note.trim() })) {
			setText("");
			setNote("");
		}
		setBusy(false);
	};

	return (
		<form className={styles.form} noValidate onSubmit={(event) => void submit(event)}>
			<label htmlFor="days">Các ngày cần khai báo</label>
			<textarea
				id="days"
				rows={4}
				value={text}
				aria-invalid={error !== null}
				aria-describedby={error === null ? "days-hint" : "days-hint days-error"}
				onChange={(event) => setText(event.target.value)}
			/>
			<small id="days-hint">
				Mỗi dòng một ngày, hoặc một khoảng như 01/02/2027 - 05/02/2027. Chép theo thông báo nghỉ của công ty.
			</small>
			{error === null ? null : (
				<p id="days-error" role="alert" className={styles.error}>
					{error}
				</p>
			)}
			<fieldset>
				<legend>Các ngày này là</legend>
				{(["off", "work"] as const).map((value) => (
					<label key={value}>
						<input type="radio" name="kind" value={value} checked={kind === value} onChange={() => setKind(value)} />
						{value === "off" ? "Ngày nghỉ" : "Ngày làm bù"}
					</label>
				))}
			</fieldset>
			<label htmlFor="note">Ghi chú</label>
			<input
				id="note"
				type="text"
				autoComplete="off"
				maxLength={200}
				value={note}
				onChange={(event) => setNote(event.target.value)}
			/>
			<button type="submit" data-primary="" disabled={busy}>
				{busy ? "Đang lưu…" : "Khai báo"}
			</button>
		</form>
	);
}

function Days({ calendar, onRemove }: { calendar: Calendar; onRemove: (run: DayRun) => void }) {
	const runs = runsOf(calendar.days);
	return (
		<>
			{runs.length === 0 ? (
				<Notice title="Chưa khai báo ngày nào">
					<p>Khi chưa khai báo, hạn xử lý chỉ bỏ qua thứ Bảy và Chủ nhật.</p>
				</Notice>
			) : (
				<table className={styles.table}>
					<thead>
						<tr>
							<th scope="col">Ngày</th>
							<th scope="col">Loại</th>
							<th scope="col">Ghi chú</th>
							{calendar.can_change ? (
								<th scope="col">
									<span className="visuallyHidden">Thao tác</span>
								</th>
							) : null}
						</tr>
					</thead>
					<tbody>
						{runs.map((run) => (
							<tr key={run.days[0]}>
								<th scope="row">{runText(run)}</th>
								<td>{KINDS[run.kind]}</td>
								<td>{run.note}</td>
								{calendar.can_change ? (
									<td>
										<button type="button" aria-label={`Bỏ khai báo ${runText(run)}`} onClick={() => onRemove(run)}>
											Bỏ
										</button>
									</td>
								) : null}
							</tr>
						))}
					</tbody>
				</table>
			)}
			{calendar.changes.length === 0 ? null : (
				<details>
					<summary>Lịch sử khai báo</summary>
					<ul>
						{calendar.changes.map((item, index) => (
							<li key={index}>
								{item.changed_by} {item.kind === null ? "bỏ khai báo" : `khai báo ${KINDS[item.kind].toLowerCase()}`}{" "}
								{item.days.length === 1 ? runText(item) : `${item.days.length} ngày`} lúc {formatTime(item.changed_at)}.
							</li>
						))}
					</ul>
				</details>
			)}
		</>
	);
}
