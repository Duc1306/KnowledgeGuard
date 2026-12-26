"use client";

import Link from "next/link";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice, Loading, Notice } from "@/components/notice";
import { useResource } from "@/components/use-resource";
import { api } from "@/lib/api";
import { canFollowJobs, roleSubject, viewOnlyNote } from "@/lib/identity";
import { isMoving, jobTitle } from "@/lib/jobs";
import { JobFacts } from "./job-facts";
import styles from "./jobs.module.css";
import { OutboundPanel } from "./outbound-panel";
import { useLive } from "./use-live";

export function JobsScreen() {
	const identity = useIdentity();
	if (!canFollowJobs(identity)) {
		return (
			<div className={styles.jobs}>
				<h1>Tác vụ nền</h1>
				<Notice title={`${roleSubject(identity)} không được xem tác vụ nền`}>
					<p>{viewOnlyNote(identity, "HR, chủ tài liệu hoặc nhóm AI", "xem tác vụ nền")}</p>
				</Notice>
			</div>
		);
	}
	return (
		<div className={styles.jobs}>
			<div className={styles.top}>
				<h1>Tác vụ nền</h1>
				<p>Các lượt quét và rà soát chạy trong nền. Bạn có thể đóng trang, việc vẫn chạy tiếp.</p>
			</div>
			<JobList key={identity.id} />
			<OutboundPanel key={`gui ${identity.id}`} />
		</div>
	);
}

function JobList() {
	const identity = useIdentity();
	const jobs = useResource(`jobs ${identity.id}`, (signal) => api.jobs(identity, signal));
	const shown = jobs.data ?? jobs.last;
	useLive(shown?.some(isMoving) ?? false, jobs.reload);

	if (jobs.error !== null)
		return <ErrorNotice title="Chưa mở được danh sách tác vụ" error={jobs.error} onRetry={jobs.reload} />;
	if (shown === null) return <Loading>Đang mở danh sách tác vụ…</Loading>;
	if (shown.length === 0) {
		return (
			<Notice title="Chưa có tác vụ nào">
				<p>
					Mở <Link href="/kho/ra-soat">Rà soát toàn kho</Link> rồi bấm <b>Chạy trong nền</b>. Bạn có thể đóng trang, tác vụ
					vẫn chạy tiếp.
				</p>
			</Notice>
		);
	}
	return (
		<ul className={styles.list} aria-label="Các tác vụ, mới nhất trước">
			{shown.map((job) => (
				<li key={job.job_id}>
					<h2>
						<Link href={`/tac-vu/${encodeURIComponent(job.job_id)}`}>{jobTitle(job)}</Link>
					</h2>
					<JobFacts job={job} onChanged={jobs.reload} />
				</li>
			))}
		</ul>
	);
}
