"use client";

import { useState } from "react";
import { useIdentity } from "@/components/identity-context";
import { toApiError } from "@/components/use-resource";
import { api } from "@/lib/api";
import type { Job } from "@/lib/contract";
import { formatTime } from "@/lib/dates";
import { costOf, JOB_STATUSES, progressOf, stopNote } from "@/lib/jobs";
import styles from "./jobs.module.css";

/** Trạng thái, tiến độ, chi phí và hai nút điều khiển của một tác vụ. */
export function JobFacts({ job, onChanged }: { job: Job; onChanged: () => void }) {
	const identity = useIdentity();
	const [busy, setBusy] = useState(false);
	const [problem, setProblem] = useState<string | null>(null);

	const send = async (action: (typeof api)["cancelJob"], failure: string) => {
		setBusy(true);
		setProblem(null);
		try {
			await action(identity, job.job_id);
			onChanged();
		} catch (cause) {
			setProblem(`${failure} ${toApiError(cause).message}`);
		} finally {
			setBusy(false);
		}
	};

	const stop = stopNote(job);
	const cost = costOf(job);
	const total = job.judged + job.failed + (job.remaining ?? 0);
	return (
		<div className={styles.facts}>
			<p>
				<strong data-status={job.status}>{JOB_STATUSES[job.status]}.</strong> {progressOf(job)}
			</p>
			{job.status === "running" && job.remaining !== null && total > 0 ? (
				<progress max={total} value={total - job.remaining} aria-label="Phần đã xét" />
			) : null}
			{stop === null ? null : <p className={job.status === "failed" ? styles.error : undefined}>{stop}</p>}
			<p className={styles.soft}>
				{job.requested_by} tạo lúc {formatTime(job.created_at)}
				{job.finished_at === null ? "." : `, dừng lúc ${formatTime(job.finished_at)}.`} {cost}
			</p>
			{job.can_cancel || job.can_resume ? (
				<div className={styles.buttons}>
					{job.can_resume ? (
						<button
							type="button"
							data-primary=""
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
		</div>
	);
}
