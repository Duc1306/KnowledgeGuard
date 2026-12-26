"use client";

import Link from "next/link";
import { useRef, useState, type FormEvent } from "react";
import { useIdentity } from "@/components/identity-context";
import { useLive } from "@/components/jobs/use-live";
import { MetaFields } from "@/components/library/meta-fields";
import { ErrorNotice, Loading, Notice } from "@/components/notice";
import { toApiError, useResource } from "@/components/use-resource";
import { api } from "@/lib/api";
import type { DocumentInfo, Source, SourceFile } from "@/lib/contract";
import { formatTime } from "@/lib/dates";
import { draftFor, EMPTY_META, readMeta, withDocument, type MetaDraft, type MetaProblems } from "@/lib/document-meta";
import { canOpenSource, roleSubject, viewOnlyNote } from "@/lib/identity";
import { filesByNeed } from "@/lib/jobs";
import { versionHref } from "@/lib/wording";
import styles from "./source-screen.module.css";

export function SourceScreen() {
	const identity = useIdentity();
	return (
		<div className={styles.source}>
			<header className={styles.top}>
				<Link href="/kho">Về kho tài liệu</Link>
				<h1>Thư mục được theo dõi</h1>
			</header>
			{canOpenSource(identity) ? (
				<Watched key={identity.id} />
			) : (
				<Notice title={`${roleSubject(identity)} không được xem thư mục này`}>
					<p>{viewOnlyNote(identity, "HR hoặc chủ tài liệu", "xử lý tệp trong thư mục")}</p>
				</Notice>
			)}
		</div>
	);
}

function Watched() {
	const identity = useIdentity();
	const opened = useResource(`source ${identity.id}`, async (signal) => {
		const [source, documents] = await Promise.all([api.source(identity, signal), api.documents(identity, signal)]);
		return { source, documents };
	});
	useLive(opened.data?.source.files.some(({ state }) => state === "waiting") ?? false, opened.reload, 5000);

	if (opened.error !== null)
		return <ErrorNotice title="Chưa mở được danh sách tệp" error={opened.error} onRetry={opened.reload} />;
	const shown = opened.data ?? opened.last;
	if (shown === null) return <Loading>Đang mở danh sách tệp…</Loading>;
	const { source, documents } = shown;
	if (!source.enabled) {
		return (
			<Notice title="Máy chủ chưa theo dõi thư mục nào">
				<p>
					Người cài đặt máy chủ đặt biến KG_SOURCE_DIR theo README. Khi đó tệp mới và tệp đã sửa trong thư mục sẽ tự vào kho.
				</p>
			</Notice>
		);
	}
	const { toFill, toFix, waiting, imported, removed } = filesByNeed(source.files);
	return (
		<>
			<Connection source={source} onChanged={opened.reload} />
			{toFill.length === 0 ? null : (
				<section>
					<h2>Chờ bạn xử lý</h2>
					<ul className={styles.files}>
						{toFill.map((file) => (
							<PendingFile
								key={`${file.file_key} ${file.checksum}`}
								file={file}
								documents={documents}
								onImported={opened.reload}
							/>
						))}
					</ul>
				</section>
			)}
			<FileList title="Cần sửa chính tệp đó trong thư mục" files={toFix} />
			<FileList title="Đang đọc" files={waiting} />
			{source.files.length === 0 ? <p>Chưa có tệp Word, PDF hoặc Markdown nào do bạn phụ trách.</p> : null}
			<FileList title="Đã vào kho" files={imported} />
			<FileList title="Không còn trong thư mục, nên đã bị thu hồi" files={removed} />
		</>
	);
}

function Connection({ source, onChanged }: { source: Source; onChanged: () => void }) {
	const identity = useIdentity();
	const [busy, setBusy] = useState(false);
	const [message, setMessage] = useState<string | null>(null);
	const { status } = source;

	const sync = async () => {
		setBusy(true);
		setMessage(null);
		try {
			await api.syncSource(identity);
			setMessage("Đang đọc lại toàn bộ thư mục. Danh sách sẽ cập nhật sau ít giây.");
			window.setTimeout(onChanged, 2000);
		} catch (cause) {
			setMessage(`Chưa đồng bộ được. ${toApiError(cause).message}`);
		} finally {
			setBusy(false);
		}
	};

	return (
		<section className={styles.connection}>
			{status?.lost_since ? (
				<p className={styles.error}>
					Mất kết nối với thư mục từ {formatTime(status.lost_since)}. {status.problem} Kho vẫn dùng nội dung của lần đồng bộ
					trước.
				</p>
			) : (
				<p>
					{status?.synced_at ? `Đồng bộ lần cuối lúc ${formatTime(status.synced_at)}.` : "Chưa đồng bộ lần nào."} Hệ thống chỉ
					đọc thư mục, không sửa gì trong đó.
				</p>
			)}
			<p className={styles.soft}>
				{source.autoscan
					? "Phiên bản mới được tự xếp lượt quét."
					: "Phiên bản mới chỉ được thêm vào kho. Bạn tự chạy lượt quét khi cần."}
			</p>
			{status?.rejected.map(({ path, reason }) => (
				<p key={path} className={styles.soft}>
					<b translate="no">{path}</b> không được đọc. {reason}
				</p>
			))}
			{source.can_sync ? (
				<button type="button" disabled={busy} onClick={() => void sync()}>
					Đồng bộ ngay
				</button>
			) : null}
			<p role="status">{message}</p>
		</section>
	);
}

type PendingFileProps = { file: SourceFile; documents: readonly DocumentInfo[]; onImported: () => void };

function PendingFile({ file, documents, onImported }: PendingFileProps) {
	const identity = useIdentity();
	const form = useRef<HTMLFormElement>(null);
	const name = file.path.split("/").at(-1) ?? file.path;
	const [draft, setDraft] = useState<MetaDraft>(() => {
		const suggested = draftFor(name, "", documents);
		return file.doc_id === null ? suggested : withDocument(suggested, file.doc_id, documents);
	});
	const [problems, setProblems] = useState<MetaProblems>({});
	const [busy, setBusy] = useState(false);
	const [error, setError] = useState<string | null>(null);

	const submit = async (event: FormEvent) => {
		event.preventDefault();
		const read = file.needs_meta ? readMeta(draft) : null;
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
			await api.importFile(identity, file, read?.meta ?? null);
			onImported();
		} catch (cause) {
			setError(`Chưa nhập được. ${toApiError(cause).message}`);
			setBusy(false);
		}
	};

	return (
		<li>
			<h3 translate="no">{file.path}</h3>
			<p>{file.problem}</p>
			<p className={styles.soft}>
				Tệp sửa lúc {formatTime(file.modified_at)}. Giờ này không phải ngày hiệu lực của quy định.
			</p>
			{file.can_import ? (
				<details>
					<summary>{file.needs_meta ? "Điền thông tin và nhập" : "Cho phép thay thế"}</summary>
					<form ref={form} className={styles.form} onSubmit={(event) => void submit(event)} noValidate>
						{file.needs_meta ? (
							<MetaFields draft={draft} problems={problems} documents={documents} onChange={setDraft} />
						) : (
							<p>Mở tệp trong thư mục và đọc trước khi đồng ý. Tài liệu cũ sẽ thôi áp dụng từ ngày hiệu lực ghi trong tệp.</p>
						)}
						<button type="submit" data-primary="" disabled={busy}>
							{busy ? "Đang nhập…" : file.needs_meta ? "Nhập vào kho" : "Đồng ý thay thế và nhập vào kho"}
						</button>
						{error === null ? null : (
							<p role="alert" className={styles.error}>
								{error}
							</p>
						)}
					</form>
				</details>
			) : null}
		</li>
	);
}

function FileList({ title, files }: { title: string; files: readonly SourceFile[] }) {
	if (files.length === 0) return null;
	return (
		<section>
			<h2>{title}</h2>
			<ul className={styles.files}>
				{files.map((file) => (
					<li key={file.file_key}>
						<p>
							<b translate="no">{file.path}</b>
							{file.doc_id === null || file.version === null ? null : (
								<>
									, <Link href={versionHref(file.doc_id, file.version)}>{`${file.doc_id} ${file.version}`}</Link>
								</>
							)}
						</p>
						{file.problem === null ? null : <p>{file.problem}</p>}
					</li>
				))}
			</ul>
		</section>
	);
}
