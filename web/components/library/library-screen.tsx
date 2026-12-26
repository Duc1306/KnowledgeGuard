"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice, Loading, Notice } from "@/components/notice";
import { toApiError, useResource } from "@/components/use-resource";
import { api, type ApiError } from "@/lib/api";
import type { DocumentInfo } from "@/lib/contract";
import { canDecide, canOpenSource, canRun, roleSubject, viewOnlyNote } from "@/lib/identity";
import { readingNote } from "@/lib/reading";
import { validityOf, versionHref } from "@/lib/wording";
import styles from "./library-screen.module.css";

export function LibraryScreen() {
	const identity = useIdentity();
	const documents = useResource(`documents ${identity.id}`, (signal) => api.documents(identity, signal));
	const shown = documents.data ?? documents.last;

	return (
		<div className={styles.library}>
			<div className={styles.top}>
				<h1>Kho tài liệu</h1>
				{canRun(identity) ? (
					<>
						<Link href="/kho/quet">Tải tài liệu lên và quét</Link>
						<Link href="/kho/ra-soat">Rà soát toàn kho</Link>
						{!identity.demo && canOpenSource(identity) ? <Link href="/kho/thu-muc">Thư mục được theo dõi</Link> : null}
					</>
				) : (
					<p className={styles.soft}>
						{viewOnlyNote(
							identity,
							"HR, chủ tài liệu hoặc nhóm AI",
							identity.demo ? "tải lên, quét hoặc nạp lại kho" : "tải lên hoặc quét",
						)}
					</p>
				)}
			</div>
			{!identity.demo && canDecide(identity) ? <Unclassified /> : null}
			{documents.error !== null ? (
				<ErrorNotice title="Chưa mở được kho tài liệu" error={documents.error} onRetry={documents.reload} />
			) : shown === null ? (
				<Loading>Đang mở kho tài liệu…</Loading>
			) : shown.length === 0 ? (
				<Notice title="Kho chưa có tài liệu nào">
					<p>
						{!canRun(identity)
							? "Người có quyền tải lên cần thêm tài liệu trước."
							: identity.demo
								? "Tải tài liệu lên, hoặc nạp lại kho giả lập ở dưới để chạy thử."
								: "Tải tài liệu đầu tiên lên để bắt đầu."}
					</p>
				</Notice>
			) : (
				<DocumentTable documents={shown} />
			)}
			{identity.demo && canRun(identity) ? <ResetDemo onReset={documents.reload} /> : null}
		</div>
	);
}

/** Gồm cả phiên bản cũ và tài liệu có từ trước khi hệ thống yêu cầu phân loại. */
function Unclassified() {
	const identity = useIdentity();
	const waiting = useResource(`unclassified ${identity.id}`, (signal) => api.unclassified(identity, signal));
	if (waiting.error !== null) {
		return (
			<ErrorNotice title="Chưa mở được danh sách chờ phân loại" error={waiting.error} onRetry={waiting.reload} />
		);
	}
	if (waiting.data === null || waiting.data.length === 0) return null;
	return (
		<Notice title={`${waiting.data.length} phiên bản đang chờ phân loại ai được xem`}>
			<p>Chỉ HR và người phụ trách thấy nội dung. Mở từng tài liệu và chọn vai được xem.</p>
			<ul>
				{waiting.data.map((document) => (
					<li key={`${document.doc_id} ${document.version}`}>
						<Link href={versionHref(document.doc_id, document.version)}>
							{document.doc_id} {document.version}, {document.title}
						</Link>
					</li>
				))}
			</ul>
		</Notice>
	);
}

function DocumentTable({ documents }: { documents: readonly DocumentInfo[] }) {
	return (
		<table className={styles.table} aria-label="Tài liệu trong kho">
			<thead>
				<tr>
					<th scope="col">Mã</th>
					<th scope="col">Tên tài liệu</th>
					<th scope="col">Phiên bản</th>
					<th scope="col">Hiệu lực</th>
					<th scope="col">Người phụ trách</th>
				</tr>
			</thead>
			<DocumentGroup name="Đang công bố" documents={documents.filter((item) => item.status === "published")} />
			<DocumentGroup name="Lưu trữ" documents={documents.filter((item) => item.status === "archived")} />
		</table>
	);
}

function DocumentGroup({ name, documents }: { name: string; documents: readonly DocumentInfo[] }) {
	const identity = useIdentity();
	if (documents.length === 0) return null;
	return (
		<tbody>
			<tr className={styles.groupName}>
				<th scope="rowgroup" colSpan={5}>
					{name}
				</th>
			</tr>
			{documents.map((document) => (
				<tr key={document.doc_id}>
					<th scope="row" translate="no">
						{document.doc_id}
					</th>
					<td>
						{document.readable ? (
							<>
								<Link href={versionHref(document.doc_id, document.version)}>{document.title}</Link>
								{document.withdrawn ? <span className={styles.soft}> (đã bị thu hồi khỏi kho nguồn)</span> : null}
								<ReadingLine document={document} />
							</>
						) : (
							<span className={styles.soft}>
								{document.withdrawn
									? "Đã bị thu hồi khỏi kho nguồn"
									: document.awaiting_classification
									? "Đang chờ HR hoặc người phụ trách phân loại ai được xem"
									: `${roleSubject(identity)} không được xem tài liệu này`}
							</span>
						)}
					</td>
					<td className={styles.wide}>Bản {document.version}</td>
					<td className={styles.wide}>{validityOf(document)}</td>
					<td className={styles.wide}>
						{document.owner}
						{document.department === null || document.department.name === identity.department
							? null
							: `, ${document.department.name} chia sẻ`}
					</td>
				</tr>
			))}
		</tbody>
	);
}

function ReadingLine({ document }: { document: DocumentInfo }) {
	const note = document.reading === null ? null : readingNote(document.reading);
	return note === null ? null : (
		<>
			<br />
			<span className={styles.soft}>{note}</span>
		</>
	);
}

function ResetDemo({ onReset }: { onReset: () => void }) {
	const identity = useIdentity();
	const dialog = useRef<HTMLDialogElement>(null);
	const [busy, setBusy] = useState(false);
	const [done, setDone] = useState(false);
	const [error, setError] = useState<ApiError | null>(null);

	const reset = async () => {
		setBusy(true);
		setDone(false);
		setError(null);
		try {
			await api.resetDemo(identity);
			setDone(true);
			onReset();
		} catch (cause) {
			setError(toApiError(cause));
		} finally {
			setBusy(false);
			dialog.current?.close();
		}
	};

	return (
		<section className={styles.reset}>
			<h2>Chạy lại từ đầu</h2>
			<p className={styles.soft}>
				Mọi tài liệu trong kho này là giả lập. Bạn có thể nạp lại kho để chạy thử lần nữa.
			</p>
			<button type="button" onClick={() => dialog.current?.showModal()}>
				Nạp lại kho giả lập
			</button>
			<div role="status">
				{done ? <p>Đã nạp lại kho giả lập.</p> : null}
				{error === null ? null : <p>Chưa nạp lại được kho. {error.message}</p>}
			</div>
			<dialog ref={dialog} className={styles.dialog} aria-labelledby="reset-title">
				<form method="dialog">
					<h2 id="reset-title">Nạp lại kho giả lập?</h2>
					<p>Các cảnh báo, quyết định và file đã tải lên kho demo sẽ bị xóa. Không khôi phục lại được.</p>
					<div className={styles.buttons}>
						<button type="button" data-primary="" disabled={busy} onClick={() => void reset()}>
							{busy ? "Đang nạp lại…" : "Nạp lại kho giả lập"}
						</button>
						<button type="submit">Giữ kho hiện tại</button>
					</div>
				</form>
			</dialog>
		</section>
	);
}
