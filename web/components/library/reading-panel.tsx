"use client";

import { useState, type FormEvent } from "react";
import { useIdentity } from "@/components/identity-context";
import { Notice } from "@/components/notice";
import { toApiError } from "@/components/use-resource";
import { api } from "@/lib/api";
import type { DocumentInfo, Gap, Reading, ReadingChange } from "@/lib/contract";
import { formatTime } from "@/lib/dates";
import { canDecide, otherOwnerNote, viewOnlyNote } from "@/lib/identity";
import styles from "./version-screen.module.css";

type ReadingPanelProps = { document: DocumentInfo; onChanged: (document: DocumentInfo) => void };

/** Phần của file gốc chưa đọc được, và ai đã tự đọc phần đó. */
export function ReadingPanel({ document, onChanged }: ReadingPanelProps) {
	const { reading } = document;
	if (reading === null || reading.status === "full") return null;
	return (
		<div className={styles.reading}>
			<Notice title={titleOf(reading)}>
				{reading.status === "unknown" ? (
					<p>
						Tài liệu này có trong kho từ trước khi hệ thống ghi mức đọc. Tải lại đúng file đó để hệ thống ghi, hoặc tự đọc
						file gốc rồi xác nhận.
					</p>
				) : (
					<ul className={styles.gaps}>
						{reading.gaps.map((gap, index) => (
							<GapLine key={index} gap={gap} />
						))}
					</ul>
				)}
				{reading.history.map((change) => (
					<HistoryLine key={change.changed_at} change={change} />
				))}
				{reading.needs_review ? <Review document={document} onChanged={onChanged} /> : null}
				{reading.confirmed && document.can_confirm_reading ? (
					<details className={styles.withdraw}>
						<summary>Rút lại xác nhận</summary>
						<p>Các cảnh báo đã đóng nhờ xác nhận này sẽ được mở lại.</p>
						<ReadingForm document={document} confirmed={false} onChanged={onChanged} />
					</details>
				) : null}
			</Notice>
		</div>
	);
}

function titleOf({ status, needs_review, confirmed }: Reading): string {
	if (confirmed) return "Phần chưa đọc được đã có người tự đọc";
	if (status === "unknown") return "Chưa rõ hệ thống đã đọc đủ tài liệu này chưa";
	return needs_review ? "Có phần của file chưa được đọc" : "Hệ thống bỏ qua vài phần ít ảnh hưởng";
}

function HistoryLine({ change }: { change: ReadingChange }) {
	return (
		<p className={styles.change}>
			{change.changed_by} {change.confirmed ? "xác nhận đã tự đọc phần thiếu" : "rút lại xác nhận"} lúc{" "}
			{formatTime(change.changed_at)}. Ghi chú: {change.note}
			{change.is_current ? null : " Danh sách phần thiếu đã đổi sau lần này."}
		</p>
	);
}

function GapLine({ gap }: { gap: Gap }) {
	return (
		<li>
			<p>
				{gap.place === null ? null : <b>{gap.place}. </b>}
				{gap.reason}
			</p>
			{gap.excerpt === null ? null : <blockquote>“{gap.excerpt}”</blockquote>}
		</li>
	);
}

function Review({ document, onChanged }: ReadingPanelProps) {
	const identity = useIdentity();
	const task = "tự đọc phần thiếu rồi xác nhận";
	return (
		<>
			<p>Cảnh báo của tài liệu này không tự đóng khi kiểm tra lại, vì phần thiếu có thể chứa quy định.</p>
			{document.can_confirm_reading ? (
				<ReadingForm key="confirm" document={document} confirmed onChanged={onChanged} />
			) : (
				<p>
					{canDecide(identity)
						? otherOwnerNote([document.owner], task, identity.department)
						: viewOnlyNote(identity, "HR hoặc chủ tài liệu", task)}
				</p>
			)}
		</>
	);
}

const FORM = {
	confirm: {
		label: "Phần thiếu nói về việc gì, và vì sao không ảnh hưởng",
		empty: "Chưa có ghi chú. Nêu phần thiếu nói về việc gì.",
		button: "Xác nhận đã tự đọc, không ảnh hưởng",
	},
	withdraw: {
		label: "Vì sao rút lại",
		empty: "Chưa có ghi chú. Nêu lý do rút lại.",
		button: "Rút lại xác nhận",
	},
};

/** `confirmed` là việc sẽ ghi: xác nhận, hoặc rút lại xác nhận trước đó. */
function ReadingForm({ document, confirmed, onChanged }: ReadingPanelProps & { confirmed: boolean }) {
	const words = FORM[confirmed ? "confirm" : "withdraw"];
	const identity = useIdentity();
	const [note, setNote] = useState("");
	const [busy, setBusy] = useState(false);
	const [error, setError] = useState<string | null>(null);

	const save = async (event: FormEvent) => {
		event.preventDefault();
		if (note.trim() === "") {
			setError(words.empty);
			return;
		}
		setBusy(true);
		setError(null);
		try {
			onChanged(await api.confirmReading(identity, document, confirmed, note.trim()));
		} catch (cause) {
			setError(`Chưa lưu được. ${toApiError(cause).message}`);
			setBusy(false);
		}
	};

	return (
		<form className={styles.confirm} onSubmit={(event) => void save(event)} noValidate>
			<label htmlFor="reading-note">{words.label}</label>
			<textarea
				id="reading-note"
				name="note"
				autoComplete="off"
				rows={2}
				maxLength={2000}
				value={note}
				aria-describedby="reading-error"
				onChange={(event) => setNote(event.target.value)}
			/>
			<button type="submit" disabled={busy}>
				{busy ? "Đang lưu…" : words.button}
			</button>
			<p id="reading-error" className={styles.error} role="alert">
				{error}
			</p>
		</form>
	);
}
