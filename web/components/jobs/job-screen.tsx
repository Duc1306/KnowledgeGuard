"use client";

import Link from "next/link";
import { useIdentity } from "@/components/identity-context";
import { AuditReport, RescanReport, ScanReport } from "@/components/library/scan-report";
import { ErrorNotice, Loading } from "@/components/notice";
import { useResource } from "@/components/use-resource";
import { api } from "@/lib/api";
import type { JobResult } from "@/lib/contract";
import { isMoving, jobTitle } from "@/lib/jobs";
import { JobFacts } from "./job-facts";
import styles from "./jobs.module.css";
import { useLive } from "./use-live";

export function JobScreen({ jobId }: { jobId: string }) {
	const identity = useIdentity();
	const opened = useResource(`job ${jobId} ${identity.id}`, (signal) => api.job(identity, jobId, signal));
	useLive(opened.data !== null && isMoving(opened.data.job), opened.reload);

	if (opened.error !== null)
		return <ErrorNotice title="Chưa mở được tác vụ này" error={opened.error} onRetry={opened.reload} />;
	if (opened.data === null) return <Loading>Đang mở tác vụ…</Loading>;
	const { job, outcome } = opened.data;
	return (
		<div className={styles.jobs}>
			<header className={styles.top}>
				<Link href="/tac-vu">Về danh sách tác vụ</Link>
				<h1>{jobTitle(job)}</h1>
			</header>
			<JobFacts job={job} onChanged={opened.reload} />
			{job.status === "outdated" ? (
				<p>
					Tài liệu hoặc quyền xem đã đổi trong lúc chạy, nên kết quả này không được lưu.{" "}
					{job.replaced_by === null ? null : (
						<Link href={`/tac-vu/${encodeURIComponent(job.replaced_by)}`}>Mở lượt mới</Link>
					)}
				</p>
			) : null}
			{outcome === null ? (
				isMoving(job) ? (
					<p className={styles.soft}>Kết quả hiện ở đây khi tác vụ xong. Bạn có thể đóng trang này.</p>
				) : null
			) : (
				<section className={styles.result}>
					<h2>{job.status === "done" ? "Kết quả" : "Kết quả của phần đã xét"}</h2>
					<Outcome outcome={outcome} docId={job.doc_id ?? ""} />
				</section>
			)}
		</div>
	);
}

function Outcome({ outcome, docId }: { outcome: JobResult; docId: string }) {
	switch (outcome.kind) {
		case "scan":
			return <ScanReport result={outcome.result} scanHref={`/kho/quet?doc=${encodeURIComponent(outcome.result.doc_id)}`} />;
		case "audit":
			return <AuditReport result={outcome.result} />;
		case "rescan":
			return <RescanReport docId={docId} result={outcome.result} />;
	}
}
