"use client";

import { useId, useState } from "react";
import { useIdentity } from "@/components/identity-context";
import { toApiError } from "@/components/use-resource";
import { api } from "@/lib/api";
import { lastReview } from "@/lib/chat-compare";
import type { ChatAnswer } from "@/lib/contract";
import { formatTime } from "@/lib/dates";
import styles from "./chatbot-screen.module.css";

type ReviewProps = { runId: string; answer: ChatAnswer; onReviewed: () => void };

/** Người phụ trách nguồn mong đợi chốt nội dung câu trả lời. Phần nguồn do code so. */
export function Review({ runId, answer, onReviewed }: ReviewProps) {
	const last = lastReview(answer);
	return (
		<>
			{last === null ? null : (
				<p className={styles.soft}>
					{last.reviewed_by} xác nhận câu trả lời {last.correct ? "đúng" : "sai"} lúc {formatTime(last.reviewed_at)}
					{last.note === "" ? "." : `. Ghi chú: ${last.note}`}
				</p>
			)}
			{!answer.can_review ? null : last === null ? (
				<ReviewForm runId={runId} answer={answer} onReviewed={onReviewed} />
			) : (
				<details>
					<summary>Đổi xác nhận</summary>
					<ReviewForm runId={runId} answer={answer} onReviewed={onReviewed} />
				</details>
			)}
		</>
	);
}

function ReviewForm({ runId, answer, onReviewed }: ReviewProps) {
	const identity = useIdentity();
	const id = useId();
	const [note, setNote] = useState("");
	const [busy, setBusy] = useState(false);
	const [error, setError] = useState<string | null>(null);

	const save = async (correct: boolean) => {
		setBusy(true);
		setError(null);
		try {
			await api.reviewChatAnswer(identity, runId, answer.id, correct, note.trim());
			onReviewed();
		} catch (cause) {
			setError(`Chưa lưu được. ${toApiError(cause).message}`);
		} finally {
			setBusy(false);
		}
	};

	return (
		<div className={styles.review}>
			<label htmlFor={id}>Ghi chú, không bắt buộc</label>
			<input
				id={id}
				type="text"
				autoComplete="off"
				maxLength={2000}
				value={note}
				onChange={(event) => setNote(event.target.value)}
			/>
			<div className={styles.buttons}>
				<button type="button" disabled={busy} onClick={() => void save(true)}>
					Câu trả lời đúng
				</button>
				<button type="button" disabled={busy} onClick={() => void save(false)}>
					Câu trả lời sai
				</button>
			</div>
			<p className={styles.wrong} role="alert">
				{error}
			</p>
		</div>
	);
}
