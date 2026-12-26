"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { DateField } from "@/components/date-field";
import { useIdentity } from "@/components/identity-context";
import { BackgroundButton } from "@/components/jobs/background-button";
import { ErrorNotice, Loading, Notice } from "@/components/notice";
import { toApiError, useResource } from "@/components/use-resource";
import { api, type ApiError } from "@/lib/api";
import type { DocumentInfo, RescanResult, ScanResult, Upload } from "@/lib/contract";
import type { IsoDate } from "@/lib/dates";
import { draftFor, EMPTY_META, needsMeta, readMeta, type MetaDraft, type MetaProblems } from "@/lib/document-meta";
import { canDecide, canRun, roleSubject, viewOnlyNote } from "@/lib/identity";
import { validityOf, versionHref } from "@/lib/wording";
import { DocumentName } from "./document-name";
import { MetaFields } from "./meta-fields";
import { RescanReport, ScanReport } from "./scan-report";
import styles from "./scan-screen.module.css";

/** `scan` tìm đoạn trái với nguồn chuẩn. `rescan` xem bản đã sửa còn sai không. */
type Job = "scan" | "rescan";
/** `add` chỉ thêm tài liệu đang dùng vào kho, chưa đối chiếu gì. */
type Purpose = Job | "add";
type Report = { job: "scan"; result: ScanResult } | { job: "rescan"; result: RescanResult };

const RESCAN_PARAM = "kiem-lai";

const UPLOADED: Record<Upload["kind"], string> = {
	new: "Đã thêm tài liệu mới vào kho.",
	new_version: "Đã thêm phiên bản mới vào kho.",
	unchanged: "Kho đã có đúng phiên bản này, nên không có gì thay đổi.",
};

export function ScanScreen() {
	const identity = useIdentity();
	const router = useRouter();
	const params = useSearchParams();
	const docId = params.get("doc");
	const job: Job = params.get("viec") === RESCAN_PARAM ? "rescan" : "scan";
	const [upload, setUpload] = useState<Upload | null>(null);
	const [added, setAdded] = useState<{ upload: Upload | null; count: number; rest: Rest } | null>(null);

	const library = useResource(
		docId === null ? null : `${docId} ${upload?.document.version} ${identity.id}`,
		async (signal) => {
			const [documents, health] = await Promise.all([api.documents(identity, signal), api.health(identity, signal)]);
			return { documents, today: health.today };
		},
	);
	const document = library.data?.documents.find((item) => item.doc_id === docId);

	if (!canRun(identity)) {
		return (
			<div className={styles.scan}>
				<h1>Tải tài liệu lên và quét</h1>
				<Notice title={`${roleSubject(identity)} không được tải lên hoặc quét tài liệu`}>
					<p>{viewOnlyNote(identity, "HR, chủ tài liệu hoặc nhóm AI", "tải lên hoặc quét tài liệu")}</p>
					<Link href="/kho">Xem kho tài liệu</Link>
				</Notice>
			</div>
		);
	}

	return (
		<div className={styles.scan}>
			<h1>Tải tài liệu lên và quét</h1>
			<ol className={styles.steps}>
				<Step title="Tài liệu" state={document === undefined ? "current" : "done"}>
					{docId === null ? (
						<UploadForm
							key={added?.count ?? 0}
							added={added?.upload ?? null}
							rest={added?.rest ?? { files: [], owner: "" }}
							onNext={(uploaded, rest) => setAdded({ upload: uploaded, count: (added?.count ?? 0) + 1, rest })}
							onUploaded={(uploaded, nextJob) => {
								setAdded(null);
								setUpload(uploaded);
								const next = new URLSearchParams({ doc: uploaded.document.doc_id });
								if (nextJob === "rescan") next.set("viec", RESCAN_PARAM);
								router.push(`/kho/quet?${next}`);
							}}
						/>
					) : library.error !== null ? (
						<ErrorNotice title="Chưa mở được kho tài liệu" error={library.error} onRetry={library.reload} />
					) : library.data === null ? (
						<Loading>Đang mở {docId}…</Loading>
					) : document === undefined ? (
						<p>
							Kho không có {docId}. <Link href="/kho/quet">Tải file khác lên</Link>
						</p>
					) : (
						<ChosenDocument document={document} upload={upload} />
					)}
				</Step>
				{library.data !== null && document !== undefined ? (
					<ScanSteps
						key={`${document.doc_id} ${document.version} ${job} ${identity.id}`}
						job={job}
						document={document}
						today={library.data.today}
					/>
				) : (
					<>
						<Step title="Ngày đối chiếu" state="todo" />
						<Step title="Kết quả" state="todo" />
					</>
				)}
			</ol>
		</div>
	);
}

type StepProps = { title: string; state: "done" | "current" | "todo"; children?: ReactNode };

function Step({ title, state, children }: StepProps) {
	return (
		<li className={styles.step} data-state={state}>
			<div className={styles.body}>
				<h2>
					{title}
					{state === "done" ? <span className="visuallyHidden">, đã xong</span> : null}
				</h2>
				{children}
			</div>
		</li>
	);
}

/** Các file đã chọn mà chưa tải lên, và người phụ trách của file vừa xong. */
type Rest = { files: readonly File[]; owner: string };
type UploadFormProps = {
	added: Upload | null;
	rest: Rest;
	/** Chuyển sang file kế tiếp. `upload` là `null` khi người dùng bỏ qua file. */
	onNext: (upload: Upload | null, rest: Rest) => void;
	onUploaded: (upload: Upload, job: Job) => void;
};

function UploadForm({ added, rest, onNext, onUploaded }: UploadFormProps) {
	const identity = useIdentity();
	const form = useRef<HTMLFormElement>(null);
	const file = useRef<HTMLInputElement>(null);
	const [files, setFiles] = useState(rest.files);
	const [chosen] = files;
	const isMany = files.length > 1;
	const asksMeta = needsMeta(chosen?.name ?? "");
	const [owner, setOwner] = useState(rest.owner);
	const [edited, setEdited] = useState<MetaDraft | null>(null);
	const [problems, setProblems] = useState<MetaProblems>({});
	const documents = useResource(identity.id, (signal) => api.documents(identity, signal));
	// Tính lại khi danh sách tài liệu về, vì người dùng có thể chọn file trước lúc đó.
	const suggested = chosen === undefined ? EMPTY_META : draftFor(chosen.name, owner, documents.data ?? []);
	const draft = edited ?? suggested;
	const mayConfirm = canDecide(identity);
	const [picked, setJob] = useState<Purpose | null>(null);
	// Hai việc kia mở kết quả ngay sau khi tải, nên chỉ làm với từng file.
	const isQueued = isMany || rest.files.length > 0;
	const job = isQueued ? "add" : picked === "scan" && !mayConfirm ? null : picked;
	const [busy, setBusy] = useState(false);
	const [error, setError] = useState<string | null>(null);

	const submit = async (event: FormEvent) => {
		event.preventDefault();
		if (chosen === undefined) {
			setError("Chưa chọn file. Chọn một file Word, PDF hoặc Markdown.");
			file.current?.focus();
			return;
		}
		if (job === null) {
			setError("Chưa cho biết file này là gì. Chọn một mục ở trên.");
			return;
		}
		const read = needsMeta(chosen.name) ? readMeta(draft) : null;
		if (read !== null && "problems" in read) {
			setProblems(read.problems);
			setError("Thông tin tài liệu còn thiếu hoặc sai. Xem các ô được đánh dấu.");
			const [first] = Object.keys(EMPTY_META).filter((field) => field in read.problems);
			form.current?.querySelector<HTMLInputElement>(`[name="${first}"]`)?.focus();
			return;
		}
		setProblems({});
		setBusy(true);
		setError(null);
		try {
			const uploaded = await api.uploadDocument(identity, chosen, job === "scan", read?.meta ?? null);
			if (job === "add") onNext(uploaded, { files: files.slice(1), owner: draft.owner });
			else onUploaded(uploaded, job);
		} catch (cause) {
			setError(`Chưa tải được file lên. ${toApiError(cause).message}`);
			setBusy(false);
		}
	};

	return (
		<form ref={form} className={styles.form} onSubmit={(event) => void submit(event)} noValidate>
			{added === null ? null : <UploadedNote upload={added} />}
			{documents.data?.length === 0 ? (
				<p>Kho đang trống. Tải các tài liệu đang dùng lên trước, rồi mới tải chính sách mới.</p>
			) : null}
			<label className={styles.file}>
				<span className={styles.fileLabel}>File Word (.docx), PDF có chữ hoặc Markdown (.md)</span>
				<input
					ref={file}
					type="file"
					name="file"
					accept=".docx,.pdf,.md"
					multiple
					aria-describedby="upload-error"
					onChange={(event) => {
						const next = Array.from(event.target.files ?? []);
						setFiles(next);
						setProblems({});
						setError(null);
						setOwner(draft.owner);
						setEdited(null);
					}}
				/>
				<small className={styles.soft}>Bạn có thể chọn nhiều file, rồi điền thông tin lần lượt từng file.</small>
			</label>
			{isQueued && chosen !== undefined ? (
				<div className={styles.queue}>
					<p>
						Đang nhập <b translate="no">{chosen.name}</b>.{" "}
						{isMany ? `Còn ${files.length - 1} file nữa sau file này.` : "Đây là file cuối cùng."}
					</p>
					<button
						type="button"
						disabled={busy}
						onClick={() => onNext(null, { files: files.slice(1), owner: draft.owner })}
					>
						Bỏ qua file này
					</button>
				</div>
			) : null}
			{asksMeta ? (
				<MetaFields draft={draft} problems={problems} documents={documents.data ?? []} onChange={setEdited} />
			) : null}
			<fieldset>
				<legend>File này là gì?</legend>
				<label className={styles.choice}>
					<input
						type="radio"
						name="job"
						checked={job === "scan"}
						disabled={!mayConfirm || isQueued}
						onChange={() => setJob("scan")}
					/>
					Nguồn chuẩn đã được ban hành
					<small>
						{isQueued
							? "Chỉ dùng khi tải từng file. Bạn cũng có thể xác nhận nguồn chuẩn sau, ở trang của tài liệu."
							: mayConfirm
								? "Bạn xác nhận văn bản này có thẩm quyền. Các tài liệu khác sẽ được đối chiếu theo nó."
								: "Chỉ HR hoặc chủ tài liệu được xác nhận nguồn chuẩn."}
					</small>
				</label>
				<label className={styles.choice}>
					<input type="radio" name="job" checked={job === "add"} onChange={() => setJob("add")} />
					Tài liệu đang dùng
					<small>Chỉ thêm vào kho, ví dụ sổ tay hoặc câu hỏi thường gặp. Bạn có thể tải tiếp file khác.</small>
				</label>
				<label className={styles.choice}>
					<input type="radio" name="job" checked={job === "rescan"}
						disabled={isQueued}
						onChange={() => setJob("rescan")}
					/>
					Bản đã sửa theo cảnh báo
					<small>Các cảnh báo đang mở của tài liệu này sẽ được kiểm tra lại.</small>
				</label>
			</fieldset>
			<button type="submit" data-primary="" disabled={busy}>
				{busy ? "Đang tải lên…" : "Tải tài liệu lên"}
			</button>
			<p id="upload-error" className={styles.error} role="alert">
				{error}
			</p>
		</form>
	);
}

function UploadedNote({ upload }: { upload: Upload }) {
	const { doc_id, version } = upload.document;
	return (
		<>
			<p role="status">
				{UPLOADED[upload.kind]}{" "}
				<Link href={versionHref(doc_id, version)}>
					<DocumentName document={upload.document} />
				</Link>
			</p>
			<Waiting document={upload.document} />
			<Unread upload={upload} />
		</>
	);
}

/** Tài liệu vừa tải lên mà chưa ghi ai được xem. */
function Waiting({ document }: { document: DocumentInfo }) {
	if (!document.awaiting_classification) return null;
	return (
		<Notice title={`${document.doc_id} đang chờ phân loại ai được xem`}>
			<p>
				File không ghi ai được xem, nên chỉ HR và {document.owner} thấy nội dung.{" "}
				{document.can_update ? (
					<Link href={versionHref(document.doc_id, document.version)}>Chọn vai được xem</Link>
				) : (
					"Nhờ họ chọn vai được xem ở trang của tài liệu."
				)}
			</p>
		</Notice>
	);
}

/** Báo phần của file gốc mà hệ thống bỏ qua, để người tải lên không tưởng rằng đã đọc hết. */
function Unread({ upload }: { upload: Upload }) {
	if (upload.warnings.length === 0) return null;
	return (
		<Notice title="Có phần của file chưa được đọc">
			{upload.warnings.map((warning) => (
				<p key={warning}>{warning}</p>
			))}
			<p>
				<Link href={versionHref(upload.document.doc_id, upload.document.version)}>Xem các mục đã đọc được</Link>
			</p>
		</Notice>
	);
}

function ChosenDocument({ document, upload }: { document: DocumentInfo; upload: Upload | null }) {
	const fresh = upload?.document.doc_id === document.doc_id ? upload : null;
	return (
		<>
			<p>
				<Link href={versionHref(document.doc_id, document.version)}>
					<DocumentName document={document} />
				</Link>
				<br />
				<span className={styles.soft}>
					Hiệu lực {validityOf(document)}. Người phụ trách: {document.owner}.
				</span>
			</p>
			{fresh === null ? null : (
				<p role="status">
					{UPLOADED[fresh.kind]}
					{fresh.changed_clauses.length === 0 ? null : ` Điều khoản thay đổi: ${fresh.changed_clauses.join(", ")}.`}
				</p>
			)}
			<Waiting document={document} />
			{fresh === null ? null : <Unread upload={fresh} />}
			<p>
				<Link href="/kho/quet">Tải file khác lên</Link>
			</p>
		</>
	);
}

function ScanSteps({ job, document, today }: { job: Job; document: DocumentInfo; today: IsoDate }) {
	const identity = useIdentity();
	const [asOf, setAsOf] = useState(document.effective_from > today ? document.effective_from : today);
	const [running, setRunning] = useState(false);
	const [error, setError] = useState<ApiError | null>(null);
	const [report, setReport] = useState<Report | null>(null);
	const isStarted = running || report !== null;

	const run = async () => {
		setRunning(true);
		setError(null);
		setReport(null);
		try {
			setReport(
				job === "scan"
					? { job, result: await api.scan(identity, document.doc_id, asOf) }
					: { job, result: await api.rescan(identity, document.doc_id, asOf) },
			);
		} catch (cause) {
			setError(toApiError(cause));
		} finally {
			setRunning(false);
		}
	};

	return (
		<>
			<Step title="Ngày đối chiếu" state={isStarted ? "done" : "current"}>
				<p className={styles.soft}>
					{job === "scan"
						? "Kết luận phụ thuộc ngày này. Trước ngày chính sách mới có hiệu lực, quy định cũ vẫn đúng."
						: "Chọn ngày bản đã sửa được áp dụng."}
				</p>
				<div className={styles.run}>
					<DateField label="Đối chiếu vào ngày" value={asOf} onChange={setAsOf} />
					<button type="button" data-primary={isStarted ? undefined : ""} disabled={running} onClick={() => void run()}>
						{job === "scan" ? `Quét kho theo ${document.doc_id}` : `Kiểm tra lại cảnh báo của ${document.doc_id}`}
					</button>
					<BackgroundButton kind={job} docId={document.doc_id} asOf={asOf} disabled={running} onError={setError} />
				</div>
			</Step>
			<Step title="Kết quả" state={isStarted || error !== null ? "current" : "todo"}>
				{running ? <Elapsed /> : null}
				{error === null ? null : <ErrorNotice title="Chưa quét được" error={error} />}
				{report?.job === "scan" ? <ScanReport result={report.result} /> : null}
				{report?.job === "rescan" ? <RescanReport docId={document.doc_id} result={report.result} /> : null}
			</Step>
		</>
	);
}

export function Elapsed() {
	const [seconds, setSeconds] = useState(0);
	useEffect(() => {
		const timer = window.setInterval(() => setSeconds((value) => value + 1), 1000);
		return () => window.clearInterval(timer);
	}, []);
	return (
		<p>
			<span role="status">Đang đối chiếu các đoạn liên quan…</span> {seconds > 0 ? `${seconds} giây` : null}
		</p>
	);
}
