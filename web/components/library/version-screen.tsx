"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice, Loading } from "@/components/notice";
import { toApiError, useResource } from "@/components/use-resource";
import { api, type ApiError } from "@/lib/api";
import type { DocumentInfo, DocumentVersion } from "@/lib/contract";
import { canDecide, canRun, otherOwnerNote, viewOnlyNote } from "@/lib/identity";
import { formatTime } from "@/lib/dates";
import { readingSummary } from "@/lib/reading";
import { passageHref, validityOf, versionHref } from "@/lib/wording";
import { AccessForm, readersText } from "./access-form";
import { DepartmentForm, departmentText } from "./department-form";
import { ReadingPanel } from "./reading-panel";
import styles from "./version-screen.module.css";

export function VersionScreen({ docId, version }: { docId: string; version: string }) {
	const identity = useIdentity();
	const opened = useResource(`${docId} ${version} ${identity.id}`, (signal) =>
		api.documentVersion(identity, docId, version, signal),
	);
	if (opened.error !== null) {
		return (
			<ErrorNotice title={`Chưa mở được ${docId}, bản ${version}`} error={opened.error} onRetry={opened.reload} />
		);
	}
	if (opened.data === null) return <Loading>Đang mở tài liệu…</Loading>;
	return <OpenedVersion key={identity.id} opened={opened.data} onHidden={opened.reload} />;
}

/** `onHidden` chạy khi người phụ trách vừa bỏ quyền xem của chính vai mình. */
function OpenedVersion({ opened, onHidden }: { opened: DocumentVersion; onHidden: () => void }) {
	const { chunks } = opened;
	const [document, setDocument] = useState(opened.document);
	const identity = useIdentity();
	const mayRun = canRun(identity);
	const wanted = useSearchParams().get("doan");
	const current = useRef<HTMLElement>(null);
	useEffect(() => {
		current.current?.scrollIntoView({ block: "center" });
	}, [wanted]);
	const missing = wanted !== null && chunks.every((chunk) => chunk.locator !== wanted);
	const doc = encodeURIComponent(document.doc_id);

	return (
		<div className={styles.version}>
			<header className={styles.top}>
				<Link href="/kho">Về kho tài liệu</Link>
				<h1>{document.title}</h1>
				{missing ? <p>Bản này không có {wanted}. Chọn bản khác để tìm đoạn đó.</p> : null}
			</header>
			<ReadingPanel document={document} onChanged={setDocument} />
			<article className={styles.paper}>
				{chunks.map((chunk) => (
					<section
						key={chunk.chunk_id}
						ref={chunk.locator === wanted ? current : undefined}
						className={styles.section}
						aria-current={chunk.locator === wanted ? "true" : undefined}
					>
						<h2>
							<Link href={passageHref(chunk)} scroll={false}>
								{chunk.heading}
							</Link>
						</h2>
						<p>{chunk.quote}</p>
					</section>
				))}
			</article>
			<aside className={styles.about} aria-label="Thông tin tài liệu">
				<dl>
					<div>
						<dt>Mã và phiên bản</dt>
						<dd translate="no">
							{document.doc_id} {document.version}
						</dd>
					</div>
					<div>
						<dt>Trạng thái</dt>
						<dd>
							{document.withdrawn
								? "Đã bị thu hồi khỏi kho nguồn. Bản này không còn được dùng để đối chiếu hay trả lời."
								: document.status === "published"
									? "Đang công bố"
									: "Lưu trữ"}
						</dd>
					</div>
					<div>
						<dt>Hiệu lực</dt>
						<dd>{validityOf(document)}</dd>
					</div>
					<div>
						<dt>Người phụ trách</dt>
						<dd>{document.owner}</dd>
					</div>
					{document.department === null ? null : (
						<div>
							<dt>Phòng ban</dt>
							<dd>{departmentText(document.department)}</dd>
							{document.department.changes.map((change, index) => (
								<dd key={index} className={styles.change}>
									{change.changed_by} đổi phòng ban hoặc chia sẻ lúc {formatTime(change.changed_at)}
								</dd>
							))}
						</div>
					)}
					<div>
						<dt>Ai được xem</dt>
						<dd>{readersText(document)}</dd>
						{document.local_only ? <dd>Không gửi ra dịch vụ bên ngoài</dd> : null}
						{document.access_changes.map((change, index) => (
							<dd key={index} className={styles.change}>
								{change.changed_by} đổi quyền xem lúc {formatTime(change.changed_at)}
							</dd>
						))}
					</div>
					{document.supersedes === null ? null : (
						<div>
							<dt>Thay thế</dt>
							<dd translate="no">{document.supersedes}</dd>
						</div>
					)}
					{document.versions.length > 1 ? (
						<div>
							<dt>Phiên bản khác</dt>
							{document.versions
								.filter((other) => other !== document.version)
								.map((other) => (
									<dd key={other}>
										<Link href={versionHref(document.doc_id, other)}>Bản {other}</Link>
									</dd>
								))}
						</div>
					) : null}
					{document.reading === null ? null : (
						<div>
							<dt>Mức đọc file gốc</dt>
							<dd>{readingSummary(document.reading)}</dd>
						</div>
					)}
					<div>
						<dt>Nguồn chuẩn</dt>
						<dd>{document.confirmed ? "Đã được xác nhận" : "Chưa được xác nhận"}</dd>
						{document.authority_changes.map((change, index) => (
							<dd key={index} className={styles.change}>
								{change.changed_by} {change.confirmed ? "xác nhận" : "bỏ xác nhận"} lúc {formatTime(change.changed_at)}
							</dd>
						))}
					</div>
				</dl>
				{document.can_update ? (
					<AccessForm
						key={document.access_changes.length}
						document={document}
						onChanged={(changed) => {
							if (changed.readable) setDocument(changed);
							else onHidden();
						}}
					/>
				) : null}
				{document.department?.can_share ? (
					<DepartmentForm
						key={`phong-ban-${document.department.changes.length}`}
						document={document}
						department={document.department}
						onChanged={setDocument}
					/>
				) : null}
				{document.can_confirm ? (
					<SourceConfirmation document={document} onChanged={setDocument} />
				) : canDecide(identity) ? (
					<p>{otherOwnerNote([document.owner], "xác nhận nguồn chuẩn", identity.department)}</p>
				) : null}
				{mayRun ? (
					<div className={styles.actions}>
						<Link href={`/kho/quet?doc=${doc}`}>Quét kho theo {document.doc_id}</Link>
						{document.can_update ? (
							<Link href={`/kho/quet?doc=${doc}&viec=kiem-lai`}>Kiểm tra lại cảnh báo của {document.doc_id}</Link>
						) : null}
					</div>
				) : (
					<p>{viewOnlyNote(identity, "HR, chủ tài liệu hoặc nhóm AI", "quét")}</p>
				)}
			</aside>
		</div>
	);
}

type SourceConfirmationProps = { document: DocumentInfo; onChanged: (document: DocumentInfo) => void };

function SourceConfirmation({ document, onChanged }: SourceConfirmationProps) {
	const identity = useIdentity();
	const [busy, setBusy] = useState(false);
	const [error, setError] = useState<ApiError | null>(null);

	const change = async () => {
		setBusy(true);
		setError(null);
		try {
			onChanged(await api.confirmSource(identity, document, !document.confirmed));
		} catch (cause) {
			setError(toApiError(cause));
		} finally {
			setBusy(false);
		}
	};

	return (
		<div className={styles.actions}>
			<p>
				{document.confirmed
					? "Khi hai tài liệu trái nhau, bản này được coi là đúng. Quét hoặc rà soát lại để cập nhật cảnh báo."
					: "Xác nhận khi văn bản này đã được ban hành và có thẩm quyền. Tài liệu khác sẽ được sửa theo nó."}
			</p>
			<div>
				<button type="button" disabled={busy} onClick={() => void change()}>
					{document.confirmed ? "Bỏ xác nhận nguồn chuẩn" : "Xác nhận là nguồn chuẩn"}
				</button>
			</div>
			{error === null ? null : <ErrorNotice title="Chưa lưu được" error={error} />}
		</div>
	);
}
