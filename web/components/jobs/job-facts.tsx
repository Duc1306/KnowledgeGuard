"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useIdentity } from "@/components/identity-context";
import { toApiError } from "@/components/use-resource";
import { api } from "@/lib/api";
import type { Job } from "@/lib/contract";
import { formatTime } from "@/lib/dates";
import { costOf, JOB_STATUSES, newRunHint, progressOf, replacedNote, stopNote } from "@/lib/jobs";
import styles from "./jobs.module.css";

/** Trạng thái, tiến độ, lý do dừng rồi tới nút xử lý. Người tạo và chi phí đứng cuối. */
export function JobFacts({ job, onChanged }: { job: Job; onChanged: () => void }) {
	const identity = useIdentity();
	const router = useRouter();
	const [busy, setBusy] = useState(false);
	const [problem, setProblem] = useState<string | null>(null);

	const send = async (action: (typeof api)["cancelJob"], failure: string, onDone: (changed: Job) => void = onChanged) => {
		setBusy(true);
		setProblem(null);
		try {
			onDone(await action(identity, job.job_id));
		} catch (cause) {
			setProblem(`${failure} ${toApiError(cause).message}`);
		} finally {
			setBusy(false);
		}
	};

	const stop = stopNote(job);
	const cost = costOf(job);
	const hint = newRunHint(job);
	const replaced = replacedNote(job);
	const total = job.judged + job.failed + (job.remaining ?? 0);
	return (
		<div className={styles.facts}>
			<p className={styles.status} data-status={job.status}>
				{JOB_STATUSES[job.status]}
			</p>
			<p>{progressOf(job)}</p>
			{job.status === "running" && job.remaining !== null && total > 0 ? (
				<progress max={total} value={total - job.remaining} aria-label="Phần đã xét" />
			) : null}
			{stop === null ? null : <p className={job.status === "failed" ? styles.error : undefined}>{stop}</p>}
			{hint === null ? null : <p>{hint}</p>}
			{replaced === null ? null : (
				<p>
					{replaced} {job.replaced_by === null ? null : <Link href={hrefOf(job.replaced_by)}>Mở lượt mới</Link>}
				</p>
			)}
			{job.can_cancel || job.can_resume || job.can_replace ? (
				<div className={styles.buttons}>
					{job.can_replace ? (
						<button
							type="button"
							data-primary=""
							disabled={busy}
							onClick={() =>
								void send(api.replaceJob, "Chưa tạo được lượt mới.", ({ job_id }) => router.push(hrefOf(job_id)))
							}
						>
							Tạo lượt mới
						</button>
					) : null}
					{job.can_resume ? (
						<button
							type="button"
							data-primary={job.can_replace ? undefined : ""}
							disabled={busy}
							onClick={() => void send(api.resumeJob, "Chưa chạy tiếp được.")}
						>
							Chạy tiếp
						</button>
					) : null}
					{job.can_cancel ? (
						<button type="button" disabled={busy} onClick={() => void send(api.cancelJob, "Chưa hủy được.")}>
							Hủy tác vụ
						</button>
					) : null}
				</div>
			) : null}
			{problem === null ? null : (
				<p role="alert" className={styles.error}>
					{problem}
				</p>
			)}
			<p className={styles.soft}>
				{job.requested_by} tạo lúc {formatTime(job.created_at)}
				{job.finished_at === null ? "." : `, dừng lúc ${formatTime(job.finished_at)}.`} {cost}
			</p>
		</div>
	);
}

function hrefOf(jobId: string): string {
	return `/tac-vu/${encodeURIComponent(jobId)}`;
}
