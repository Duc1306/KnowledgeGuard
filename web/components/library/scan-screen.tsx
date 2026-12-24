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
import { canDecide, canRun } from "@/lib/identity";
import { validityOf, versionHref } from "@/lib/wording";
import { RescanReport, ScanReport } from "./scan-report";
import styles from "./scan-screen.module.css";

/** `scan` tìm đoạn trái với nguồn chuẩn. `rescan` xem bản đã sửa còn sai không. */
type Job = "scan" | "rescan";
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
				<Notice title="Vai đang chọn không được tải lên hoặc quét tài liệu">
					<p>Chọn vai HR, chủ tài liệu hoặc nhóm AI ở đầu trang để tiếp tục.</p>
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
							onUploaded={(uploaded, nextJob) => {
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

function UploadForm({ onUploaded }: { onUploaded: (upload: Upload, job: Job) => void }) {
	const identity = useIdentity();
	const file = useRef<HTMLInputElement>(null);
	const mayConfirm = canDecide(identity);
	const [picked, setJob] = useState<Job | null>(null);
	const job = picked === "scan" && !mayConfirm ? null : picked;
	const [busy, setBusy] = useState(false);
	const [error, setError] = useState<string | null>(null);

	const submit = async (event: FormEvent) => {
		event.preventDefault();
		const chosen = file.current?.files?.[0];
		if (chosen === undefined) {
			setError("Chưa chọn file. Chọn một file .md.");
			file.current?.focus();
			return;
		}
		if (job === null) {
			setError("Chưa cho biết file này là gì. Chọn một trong hai mục ở trên.");
			return;
		}
		setBusy(true);
		setError(null);
		try {
			onUploaded(await api.uploadDocument(identity, chosen, job === "scan"), job);
		} catch (cause) {
			setError(`Chưa tải được file lên. ${toApiError(cause).message}`);
			setBusy(false);
		}
	};

	return (
		<form className={styles.form} onSubmit={(event) => void submit(event)} noValidate>
			<label className={styles.file}>
				<span className={styles.fileLabel}>File Markdown (.md) có phần thông tin đầu trang</span>
				<input ref={file} type="file" name="file" accept=".md" aria-describedby="upload-error" />
			</label>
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
							: "Chỉ HR hoặc chủ tài liệu được xác nhận nguồn chuẩn. Đổi vai ở đầu trang để chọn mục này."}
					</small>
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
