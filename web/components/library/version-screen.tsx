"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef } from "react";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice, Loading } from "@/components/notice";
import { useResource } from "@/components/use-resource";
import { api } from "@/lib/api";
import type { DocumentVersion } from "@/lib/contract";
import { canRun, viewOnlyNote } from "@/lib/identity";
import { passageHref, validityOf, versionHref } from "@/lib/wording";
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
	return <OpenedVersion opened={opened.data} />;
}

function OpenedVersion({ opened: { document, chunks } }: { opened: DocumentVersion }) {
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
						<dd>{document.status === "published" ? "Đang công bố" : "Lưu trữ"}</dd>
					</div>
					<div>
						<dt>Hiệu lực</dt>
						<dd>{validityOf(document)}</dd>
					</div>
					<div>
						<dt>Người phụ trách</dt>
						<dd>{document.owner}</dd>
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
				</dl>
				{mayRun ? (
					<div className={styles.actions}>
						<Link href={`/kho/quet?doc=${doc}`}>Quét kho theo {document.doc_id}</Link>
						<Link href={`/kho/quet?doc=${doc}&viec=kiem-lai`}>Kiểm tra lại cảnh báo của {document.doc_id}</Link>
					</div>
				) : (
					<p>{viewOnlyNote(identity, "HR, chủ tài liệu hoặc nhóm AI", "quét")}</p>
				)}
			</aside>
		</div>
	);
}
