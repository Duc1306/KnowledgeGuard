"use client";

import Link from "next/link";
import { useId, useRef, useState } from "react";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice, Loading, Notice } from "@/components/notice";
import { toApiError, useResource } from "@/components/use-resource";
import { api, type ApiError } from "@/lib/api";
import type { DocumentInfo } from "@/lib/contract";
import { canDecide, canOpenSource, canRun, roleSubject, viewOnlyNote } from "@/lib/identity";
import { FILTER_FROM, filterDocuments } from "@/lib/library-filter";
import { readingNote } from "@/lib/reading";
import { validityOf, versionHref } from "@/lib/wording";
import { DocumentName } from "./document-name";
import { Foldable } from "./foldable";
import styles from "./library-screen.module.css";

export function LibraryScreen() {
	const identity = useIdentity();
	const documents = useResource(`documents ${identity.id}`, (signal) => api.documents(identity, signal));
	const shown = documents.data ?? documents.last;
	const isEmpty = shown?.length === 0;

	return (
		<div className={styles.library}>
			<div className={styles.top}>
				<h1>Kho tài liệu</h1>
				{canRun(identity) ? (
					<div className={styles.buttons}>
						{isEmpty ? null : (
							<>
								<Link href="/kho/quet" data-button="primary">
									Tải tài liệu lên và quét
								</Link>
								<Link href="/kho/ra-soat" data-button="">
									Rà soát toàn kho
								</Link>
							</>
						)}
						{!identity.demo && canOpenSource(identity) ? (
							<Link href="/kho/thu-muc" data-button="">
								Thư mục được theo dõi
							</Link>
						) : null}
					</div>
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
			) : isEmpty ? (
				<Notice title="Kho chưa có tài liệu nào">
					{canRun(identity) ? (
						<>
							<p>
								Thêm các tài liệu đang dùng trước, ví dụ sổ tay và câu hỏi thường gặp. Sau đó tải chính sách mới lên để
								tìm những đoạn trái với chính sách đó.
							</p>
							<Link href="/kho/quet" data-button="primary">
								Tải tài liệu đang dùng lên
							</Link>
							{identity.demo ? <p>Muốn chạy thử nhanh, bạn có thể nạp lại kho giả lập ở dưới.</p> : null}
						</>
					) : (
						<p>Người có quyền tải lên cần thêm tài liệu trước.</p>
					)}
				</Notice>
			) : (
				<DocumentList documents={shown} />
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
			<Foldable count={waiting.data.length} summary="Xem các phiên bản đang chờ">
				<ul className={styles.waiting}>
					{waiting.data.map((document) => (
						<li key={`${document.doc_id} ${document.version}`}>
							<Link href={versionHref(document.doc_id, document.version)}>
								<DocumentName document={document} />
							</Link>
						</li>
					))}
				</ul>
			</Foldable>
		</Notice>
	);
}

function DocumentList({ documents }: { documents: readonly DocumentInfo[] }) {
	const id = useId();
	const [query, setQuery] = useState("");
	const isLong = documents.length >= FILTER_FROM;
	const found = isLong ? filterDocuments(documents, query) : documents;
	return (
		<div className={styles.list}>
			{!isLong ? null : (
				<div className={styles.filter}>
					<label htmlFor={id}>Tìm theo tên, mã hoặc người phụ trách</label>
					<input
						id={id}
						type="text"
						name="loc"
						autoComplete="off"
						spellCheck={false}
						value={query}
						onChange={(event) => setQuery(event.target.value)}
					/>
					<p role="status">
						{query.trim() === "" ? null : `Thấy ${found.length} trong ${documents.length} tài liệu`}
					</p>
				</div>
			)}
			{found.length > 0 ? (
				<DocumentTable documents={found} />
			) : (
				<Notice title={`Không có tài liệu nào khớp “${query.trim()}”`}>
					<p>Thử gõ ít chữ hơn. Bạn không cần gõ dấu.</p>
					<button type="button" onClick={() => setQuery("")}>
						Xem lại cả kho
					</button>
				</Notice>
			)}
		</div>
	);
}

function DocumentTable({ documents }: { documents: readonly DocumentInfo[] }) {
	return (
		<table className={styles.table} aria-label="Tài liệu trong kho">
			<thead>
				<tr>
					<th scope="col">Tên tài liệu</th>
					<th scope="col">Mã</th>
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
					<th scope="row">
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
					</th>
					<td className={styles.code} translate="no">
						{document.doc_id}
					</td>
					<td>Bản {document.version}</td>
					<td>{validityOf(document)}</td>
					<td>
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
