"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { useIdentity } from "@/components/identity-context";
import { toApiError } from "@/components/use-resource";
import { api, type ApiError, type ExceptionTerms } from "@/lib/api";
import type { Alert, Decision, DecisionKind, OpenAlert } from "@/lib/contract";
import { formatTime, parseTypedDate } from "@/lib/dates";
import { canDecide, otherOwnerNote, viewOnlyNote } from "@/lib/identity";
import { fixedFileName } from "@/lib/document-meta";
import { saveFile } from "@/lib/save-file";
import { DECISIONS, exceptionNote, placeOf, reopenedNote, STATUSES, termsOf } from "@/lib/wording";
import styles from "./decision-panel.module.css";
import { DraftFolder } from "./draft-folder";
import { TaskPanel } from "./task-panel";
import { TrackedChanges } from "./tracked-text";

/** Ghi chú đang viết dở, giữ lại khi người duyệt mở cảnh báo khác rồi quay về. */
const drafts = new Map<string, string>();

type DecisionPanelProps = { alert: OpenAlert; onDecided: (alert: Alert) => void; onReload: () => void };

export function DecisionPanel({ alert, onDecided, onReload }: DecisionPanelProps) {
	const identity = useIdentity();
	const task = alert.status === "approved" ? "tải bản nháp đã sửa hoặc đổi quyết định" : "quyết định";
	return (
		<div className={styles.panel}>
			<Proposal alert={alert} />
			{alert.status === "resolved" ? (
				<section className={styles.decide}>
					<h2>{STATUSES.resolved}</h2>
					<p>Không còn việc cần làm với cảnh báo này. Các lần đối chiếu nằm ở cuối trang.</p>
					{alert.can_decide ? <DraftFolder alert={alert} /> : null}
				</section>
			) : !alert.can_decide ? (
				<section className={styles.decide}>
					<h2>{STATUSES[alert.status]}</h2>
					<Exception alert={alert} />
					<p>
						{canDecide(identity)
							? otherOwnerNote([alert.source.owner, alert.target.owner], task, identity.department)
							: viewOnlyNote(identity, "HR hoặc chủ tài liệu", task)}
					</p>
				</section>
			) : alert.outdated.length > 0 ? (
				<Outdated alert={alert} />
			) : (
				<Decide alert={alert} onDecided={onDecided} onReload={onReload} />
			)}
			<TaskPanel alert={alert} onTransferred={onDecided} onReload={onReload} />
			<History decisions={alert.decisions} />
		</div>
	);
}

function Proposal({ alert }: { alert: OpenAlert }) {
	const { proposed_text: proposed, question, ask, target } = alert;
	if (proposed !== null) {
		return (
			<section className={styles.proposal}>
				<h2>Bản sửa đề xuất cho {placeOf(target)}</h2>
				<p className={styles.tracked}>
					<TrackedChanges before={target.quote} after={proposed} />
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

/** Nguồn hoặc đích đã có bản khác đang áp dụng. API cũng từ chối quyết định trong trường hợp này. */
function Outdated({ alert }: { alert: OpenAlert }) {
	return (
		<section className={styles.decide}>
			<h2>{STATUSES[alert.status]}</h2>
			<Exception alert={alert} />
			{alert.outdated.map(({ side, doc_id, version }) => {
				const old = alert[side];
				const doc = encodeURIComponent(doc_id);
				return (
					<div key={`${doc_id} ${version}`} className={styles.outdated}>
						<p>
							{doc_id} {version} đang áp dụng thay cho {old.doc_id} {old.version}. Cảnh báo này trích bản cũ, nên không
							quyết định ở đây được nữa.
						</p>
						{side === "target" ? (
							<Link href={`/kho/quet?doc=${doc}&viec=kiem-lai`}>Kiểm tra lại cảnh báo của {doc_id}</Link>
						) : (
							<Link href={`/kho/quet?doc=${doc}`}>Quét kho theo {doc_id}</Link>
						)}
					</div>
				);
			})}
			{alert.can_decide ? <DraftFolder alert={alert} /> : null}
		</section>
	);
}

function Decide({ alert, onDecided, onReload }: DecisionPanelProps) {
	const identity = useIdentity();
	const [note, setNote] = useState(() => drafts.get(alert.alert_id) ?? "");
	const [sending, setSending] = useState<DecisionKind | null>(null);
	const [error, setError] = useState<ApiError | null>(null);
	const [terms, setTerms] = useState({ scope: "", basis: "", until: "" });
	const [badDate, setBadDate] = useState(false);
	const heading = useRef<HTMLHeadingElement>(null);
	const hasFix = alert.proposed_text !== null;
	const locked = !alert.can_approve;

	const decide = async (decision: DecisionKind) => {
		const isException = decision === "exception";
		const until = terms.until.trim() === "" ? undefined : (parseTypedDate(terms.until) ?? null);
		setBadDate(isException && until === null);
		if (isException && until === null) return;
		const given: ExceptionTerms = isException
			? { scope: terms.scope.trim(), basis: terms.basis.trim(), expires_on: until ?? undefined }
			: {};
		setSending(decision);
		setError(null);
		try {
			const updated = await api.decide(identity, alert, decision, note.trim(), given);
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
			<details open={badDate || undefined}>
				<summary>Phạm vi, căn cứ và hạn của ngoại lệ</summary>
				<div className={styles.terms}>
					<p className={styles.legend}>
						Chỉ dùng khi đánh dấu ngoại lệ, không bắt buộc. Hết hạn thì việc này quay lại hàng chờ.
					</p>
					<Term label="Phạm vi" name="scope" terms={terms} onChange={setTerms} placeholder="Chi nhánh Đà Nẵng…" />
					<Term label="Căn cứ" name="basis" terms={terms} onChange={setTerms} placeholder="Số văn bản đã duyệt…" />
					<Term
						label="Còn giá trị đến hết ngày"
						name="until"
						terms={terms}
						onChange={setTerms}
						placeholder="31/03/2027…"
						problem={badDate ? "Không đọc được ngày này. Nhập ngày, tháng, năm như 31/03/2027." : undefined}
					/>
				</div>
			</details>
			<div className={styles.buttons}>
				{hasFix && alert.status !== "approved" ? button("approve", locked) : null}
				{alert.status === "verifying" ? null : button("verify")}
				{alert.status === "exception" ? null : button("exception")}
			</div>
			{error === null ? null : (
				<div role="alert">
					<p className={styles.error}>Chưa lưu được quyết định. {error.message}</p>
					{error.code === "evidence_changed" ? (
						<button
							type="button"
							onClick={() => {
								setError(null);
								onReload();
							}}
						>
							Tải lại cảnh báo
						</button>
					) : null}
				</div>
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
			<Reopened alert={alert} />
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

function Reopened({ alert }: { alert: OpenAlert }) {
	const note = reopenedNote(alert);
	return note === null ? null : <p>{note}</p>;
}

type Terms = { scope: string; basis: string; until: string };
type TermProps = {
	label: string;
	name: keyof Terms;
	terms: Terms;
	placeholder: string;
	problem?: string;
	onChange: (terms: Terms) => void;
};

function Term({ label, name, terms, placeholder, problem, onChange }: TermProps) {
	const id = `term-${name}`;
	return (
		<div className={styles.term}>
			<label htmlFor={id}>{label}</label>
			<input
				id={id}
				name={name}
				type="text"
				autoComplete="off"
				maxLength={500}
				placeholder={placeholder}
				value={terms[name]}
				aria-invalid={problem !== undefined}
				aria-describedby={problem === undefined ? undefined : `${id}-error`}
				onChange={(event) => onChange({ ...terms, [name]: event.target.value })}
			/>
			{problem === undefined ? null : (
				<p id={`${id}-error`} className={styles.error} role="alert">
					{problem}
				</p>
			)}
		</div>
	);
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
			<DraftFolder alert={alert} />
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
							{termsOf(item).map((line) => (
								<p key={line} className={styles.note}>
									{line}
								</p>
							))}
						</li>
					))}
				</ol>
			)}
		</section>
	);
}
