"use client";

import Link from "next/link";
import { useMemo, useRef, useState } from "react";
import { useIdentity } from "@/components/identity-context";
import { toApiError } from "@/components/use-resource";
import { api, type ApiError } from "@/lib/api";
import type { Alert, Decision, DecisionKind, OpenAlert } from "@/lib/contract";
import { formatTime } from "@/lib/dates";
import { trackedChanges, type Edit } from "@/lib/diff";
import { canDecide, otherOwnerNote, viewOnlyNote } from "@/lib/identity";
import { fixedFileName } from "@/lib/document-meta";
import { saveFile } from "@/lib/save-file";
import { DECISIONS, exceptionNote, placeOf, STATUSES } from "@/lib/wording";
import styles from "./decision-panel.module.css";

/** Ghi chú đang viết dở, giữ lại khi người duyệt mở cảnh báo khác rồi quay về. */
const drafts = new Map<string, string>();

type DecisionPanelProps = { alert: OpenAlert; onDecided: (alert: Alert) => void };

export function DecisionPanel({ alert, onDecided }: DecisionPanelProps) {
	const identity = useIdentity();
	const task = alert.status === "approved" ? "tải bản nháp đã sửa hoặc đổi quyết định" : "quyết định";
	return (
		<div className={styles.panel}>
			<Proposal alert={alert} />
			{alert.status === "resolved" ? (
				<section className={styles.decide}>
					<h2>{STATUSES.resolved}</h2>
					<p>Bản mới của {alert.target.doc_id} không còn trái với nguồn chuẩn.</p>
				</section>
			) : !alert.can_decide ? (
				<section className={styles.decide}>
					<h2>{STATUSES[alert.status]}</h2>
					<Exception alert={alert} />
					<p>
						{canDecide(identity)
							? otherOwnerNote([alert.source.owner, alert.target.owner], task)
							: viewOnlyNote(identity, "HR hoặc chủ tài liệu", task)}
					</p>
				</section>
			) : (
				<Decide alert={alert} onDecided={onDecided} />
			)}
			<History decisions={alert.decisions} />
		</div>
	);
}

function Proposal({ alert }: { alert: OpenAlert }) {
	const { proposed_text: proposed, question, ask, target } = alert;
	const edits = useMemo(
		() => (proposed === null ? [] : trackedChanges(target.quote, proposed)),
		[proposed, target.quote],
	);
	if (proposed !== null) {
		return (
			<section className={styles.proposal}>
				<h2>Bản sửa đề xuất cho {placeOf(target)}</h2>
				<p className={styles.tracked}>
					{edits.map((edit, index) => (
						<TrackedText key={index} edit={edit} />
					))}
				</p>
				<p className={styles.legend}>
					<del>Gạch ngang</del> là chữ bị xóa, <ins>gạch chân</ins> là chữ thêm vào.
				</p>
			</section>
		);
	}
	if (question !== null) {
		return (
			<section className={styles.proposal}>
				<h2>Cần hỏi {ask ?? alert.assignee}</h2>
				<p className={styles.question}>{question}</p>
				<p className={styles.legend}>Chưa có bản sửa đề xuất cho tới khi câu hỏi này được trả lời.</p>
			</section>
		);
	}
	return (
		<section className={styles.proposal}>
			<h2>Chưa có bản sửa đề xuất</h2>
			<p>
				Chưa xác định được câu thay thế. Hãy yêu cầu xác minh để {alert.source.owner} và {target.owner} phân xử nguồn
				nào đúng.
			</p>
		</section>
	);
}

/** Khoảng trắng cuối cụm đứng ngoài nét gạch. */
function TrackedText({ edit }: { edit: Edit }) {
	if (edit.kind === "same") return edit.text;
	const text = edit.text.trimEnd();
	const Tag = edit.kind === "deleted" ? "del" : "ins";
	return (
		<>
			<Tag>{text}</Tag>
			{edit.text.slice(text.length)}
		</>
	);
}

function Decide({ alert, onDecided }: DecisionPanelProps) {
	const identity = useIdentity();
	const [note, setNote] = useState(() => drafts.get(alert.alert_id) ?? "");
	const [sending, setSending] = useState<DecisionKind | null>(null);
	const [error, setError] = useState<ApiError | null>(null);
	const heading = useRef<HTMLHeadingElement>(null);
	const hasFix = alert.proposed_text !== null;
	const locked = !alert.can_approve;

	const decide = async (decision: DecisionKind) => {
		setSending(decision);
		setError(null);
		try {
			const updated = await api.decide(identity, alert.alert_id, decision, note.trim());
			drafts.delete(alert.alert_id);
			setNote("");
			onDecided(updated);
			// Nút vừa bấm sẽ biến mất, nên tiêu điểm chuyển lên kết quả.
			heading.current?.focus();
		} catch (cause) {
			setError(toApiError(cause));
		} finally {
			setSending(null);
		}
	};

	const button = (decision: DecisionKind, disabled = false) => (
		<button
			type="button"
			data-primary={decision === (hasFix ? "approve" : "verify") ? "" : undefined}
			disabled={disabled || sending !== null}
			aria-describedby={disabled ? "blocked" : undefined}
			onClick={() => void decide(decision)}
		>
			{sending === decision ? "Đang lưu…" : DECISIONS[decision]}
		</button>
	);

	const form = (
		<div className={styles.form}>
			{alert.problems.length > 0 ? <Blocked alert={alert} /> : null}
			<label htmlFor="note">Ghi chú cho người sửa</label>
			<textarea
				id="note"
				name="note"
				autoComplete="off"
				rows={2}
				value={note}
				placeholder="Nêu căn cứ hoặc nhóm được áp dụng ngoại lệ…"
				onChange={(event) => {
					setNote(event.target.value);
					drafts.set(alert.alert_id, event.target.value);
				}}
			/>
			<div className={styles.buttons}>
				{hasFix && alert.status !== "approved" ? button("approve", locked) : null}
				{alert.status === "verifying" ? null : button("verify")}
				{alert.status === "exception" ? null : button("exception")}
			</div>
			{error === null ? null : (
				<p className={styles.error} role="alert">
					Chưa lưu được quyết định. {error.message}
				</p>
			)}
		</div>
	);
	const settled = alert.status === "approved" || alert.status === "exception";

	return (
		<section className={styles.decide}>
			<h2 ref={heading} tabIndex={-1}>
				{alert.status === "pending" ? "Quyết định" : STATUSES[alert.status]}
			</h2>
			<Exception alert={alert} />
			{alert.status === "approved" && hasFix ? <NextSteps alert={alert} /> : null}
			{settled ? (
				<details>
					<summary>Đổi quyết định</summary>
					{form}
				</details>
			) : (
				form
			)}
		</section>
	);
}

function Exception({ alert }: { alert: OpenAlert }) {
	const note = alert.status === "exception" ? exceptionNote(alert.decisions) : null;
	return note === null ? null : <p className={styles.note}>{note}</p>;
}

function Blocked({ alert }: { alert: OpenAlert }) {
	return (
		<div className={styles.blocked} id="blocked">
			<h3>Cảnh báo bị khóa duyệt</h3>
			<ul>
				{alert.problems.map((problem) => (
					<li key={problem}>{problem}</li>
				))}
			</ul>
			<Link href={`/kho/quet?doc=${encodeURIComponent(alert.source.doc_id)}`}>Quét lại {alert.source.doc_id}</Link>
		</div>
	);
}

function NextSteps({ alert }: { alert: OpenAlert }) {
	const identity = useIdentity();
	const [error, setError] = useState<ApiError | null>(null);
	const [isWord, setIsWord] = useState<boolean | null>(null);

	const download = async () => {
		setError(null);
		try {
			const draft = await api.fixDraft(identity, alert.alert_id);
			saveFile(draft.content, fixedFileName(alert.target.doc_id, draft.isWord ? ".docx" : ".md"));
			setIsWord(draft.isWord);
		} catch (cause) {
			setError(toApiError(cause));
		}
	};

	return (
		<>
			<ol className={styles.next}>
				<li>
					<button type="button" onClick={() => void download()}>
						Tải bản nháp đã sửa
					</button>
				</li>
				<li>
					{isWord === null
						? "Đọc lại file trước khi dùng."
						: isWord
							? "Mở file bằng Word. Chỗ sửa được đánh dấu bằng Track Changes. Chấp nhận các thay đổi rồi lưu lại."
							: "Đọc lại file. Số phiên bản và ngày hiệu lực đã được đặt sẵn."}
				</li>
				<li>
					<Link href="/kho/quet">Tải bản đã sửa lên kho</Link>
					{isWord ? ", điền ngày bản mới có hiệu lực," : null} để kiểm tra lại cảnh báo.
				</li>
			</ol>
			{error === null ? null : (
				<p className={styles.error} role="alert">
					Chưa tải được bản nháp. {error.message}
				</p>
			)}
		</>
	);
}

function History({ decisions }: { decisions: readonly Decision[] }) {
	return (
		<section className={styles.history}>
			<h2>Lịch sử quyết định</h2>
			{decisions.length === 0 ? (
				<p className={styles.legend}>Chưa có ai quyết định cảnh báo này.</p>
			) : (
				<ol>
					{decisions.map((item, index) => (
						<li key={index}>
							<p>
								{item.decided_by}, {formatTime(item.decided_at)}: {DECISIONS[item.decision]}
							</p>
							{item.note === "" ? null : <p className={styles.note}>{item.note}</p>}
						</li>
					))}
				</ol>
			)}
		</section>
	);
}
