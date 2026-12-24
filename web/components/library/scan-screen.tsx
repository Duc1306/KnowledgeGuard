"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { DateField } from "@/components/date-field";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice, Loading, Notice } from "@/components/notice";
import { toApiError, useResource } from "@/components/use-resource";
import { api, type ApiError } from "@/lib/api";
import type { DocumentInfo, RescanResult, ScanResult, Upload } from "@/lib/contract";
import type { IsoDate } from "@/lib/dates";
import { EMPTY_META, needsMeta, readMeta, type MetaProblems } from "@/lib/document-meta";
import { canDecide, canRun, roleSubject, viewOnlyNote } from "@/lib/identity";
import { validityOf, versionHref } from "@/lib/wording";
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
	const [added, setAdded] = useState<{ upload: Upload; count: number } | null>(null);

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
				<Step title="Tài liệu" ready>
					{docId === null ? (
						<UploadForm
							key={added?.count ?? 0}
							added={added?.upload ?? null}
							onUploaded={(uploaded, nextJob) => {
								if (nextJob === "add") {
									setAdded({ upload: uploaded, count: (added?.count ?? 0) + 1 });
									return;
								}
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
						<Step title="Ngày đối chiếu" ready={false} />
						<Step title="Kết quả" ready={false} />
					</>
				)}
			</ol>
		</div>
	);
}

function Step({ title, ready, children }: { title: string; ready: boolean; children?: ReactNode }) {
	return (
		<li className={styles.step} data-ready={ready}>
			<div className={styles.body}>
				<h2>{title}</h2>
				{children}
			</div>
		</li>
	);
}

type UploadFormProps = { added: Upload | null; onUploaded: (upload: Upload, purpose: Purpose) => void };

function UploadForm({ added, onUploaded }: UploadFormProps) {
	const identity = useIdentity();
	const form = useRef<HTMLFormElement>(null);
	const file = useRef<HTMLInputElement>(null);
	const [asksMeta, setAsksMeta] = useState(false);
	const [draft, setDraft] = useState(EMPTY_META);
	const [problems, setProblems] = useState<MetaProblems>({});
	const documents = useResource(identity.id, (signal) => api.documents(identity, signal));
	const mayConfirm = canDecide(identity);
	const [picked, setJob] = useState<Purpose | null>(null);
	const job = picked === "scan" && !mayConfirm ? null : picked;
	const [busy, setBusy] = useState(false);
	const [error, setError] = useState<string | null>(null);

	const submit = async (event: FormEvent) => {
		event.preventDefault();
		const chosen = file.current?.files?.[0];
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
			onUploaded(await api.uploadDocument(identity, chosen, job === "scan", read?.meta ?? null), job);
		} catch (cause) {
			setError(`Chưa tải được file lên. ${toApiError(cause).message}`);
			setBusy(false);
		}
	};

	return (
		<form ref={form} className={styles.form} onSubmit={(event) => void submit(event)} noValidate>
			{added === null ? null : <UploadedNote upload={added} />}
			<label className={styles.file}>
				<span className={styles.fileLabel}>File Word (.docx), PDF có chữ hoặc Markdown (.md)</span>
				<input
					ref={file}
					type="file"
					name="file"
					accept=".docx,.pdf,.md"
					aria-describedby="upload-error"
					onChange={(event) => setAsksMeta(needsMeta(event.target.files?.[0]?.name ?? ""))}
				/>
			</label>
			{asksMeta ? (
				<MetaFields draft={draft} problems={problems} documents={documents.data ?? []} onChange={setDraft} />
			) : null}
			<fieldset>
				<legend>File này là gì?</legend>
				<label className={styles.choice}>
					<input
						type="radio"
						name="job"
						checked={job === "scan"}
						disabled={!mayConfirm}
						onChange={() => setJob("scan")}
					/>
					Nguồn chuẩn đã được ban hành
					<small>
						{mayConfirm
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
					<input type="radio" name="job" checked={job === "rescan"} onChange={() => setJob("rescan")} />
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
	const { doc_id, version, title } = upload.document;
	return (
		<>
			<p role="status">
				{UPLOADED[upload.kind]}{" "}
				<Link href={versionHref(doc_id, version)}>
					{doc_id} {version}, {title}
				</Link>
			</p>
			<Unread upload={upload} />
		</>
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
					{document.doc_id} {document.version}, {document.title}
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
			<Step title="Ngày đối chiếu" ready>
				<p className={styles.soft}>
					{job === "scan"
						? "Kết luận phụ thuộc ngày này. Trước ngày chính sách mới có hiệu lực, quy định cũ vẫn đúng."
						: "Chọn ngày bản đã sửa được áp dụng."}
				</p>
				<div className={styles.run}>
					<DateField label="Đối chiếu vào ngày" value={asOf} onChange={setAsOf} />
					<button type="button" data-primary="" disabled={running} onClick={() => void run()}>
						{job === "scan" ? `Quét kho theo ${document.doc_id}` : `Kiểm tra lại cảnh báo của ${document.doc_id}`}
					</button>
				</div>
			</Step>
			<Step title="Kết quả" ready={report !== null || running || error !== null}>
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
