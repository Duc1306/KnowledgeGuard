"use client";

import Link from "next/link";
import { useState } from "react";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice, Loading, Notice } from "@/components/notice";
import { toApiError, useResource } from "@/components/use-resource";
import { Verdict } from "@/components/verdict";
import { api, type ApiError } from "@/lib/api";
import type { AlertStatus, Overview } from "@/lib/contract";
import { formatDate } from "@/lib/dates";
import { canRun } from "@/lib/identity";
import { saveFile } from "@/lib/save-file";
import { overviewSentence, STATUSES } from "@/lib/wording";
import styles from "./overview-screen.module.css";

const LABELS = ["CONFLICT", "STALE", "NEEDS_REVIEW"] as const;
const ORDER: readonly AlertStatus[] = ["pending", "verifying", "approved", "exception", "resolved"];

export function OverviewScreen() {
	const identity = useIdentity();
	const overview = useResource(`overview ${identity.id}`, (signal) => api.overview(identity, signal));
	const shown = overview.data ?? overview.last;

	return (
		<div className={styles.overview}>
			<h1>Tổng quan</h1>
			{overview.error !== null ? (
				<ErrorNotice title="Chưa mở được phần tổng quan" error={overview.error} onRetry={overview.reload} />
			) : shown === null ? (
				<Loading>Đang tổng hợp cảnh báo…</Loading>
			) : (
				<Summary overview={shown} />
			)}
		</div>
	);
}

function Summary({ overview }: { overview: Overview }) {
	const identity = useIdentity();
	return (
		<>
			<p className={styles.sentence}>{overviewSentence(overview)}</p>
			{overview.documents === 0 ? (
				<Notice title="Kho chưa có tài liệu nào">
					<p>Thêm các tài liệu đang dùng vào kho trước, rồi mới đối chiếu được.</p>
					{canRun(identity) ? <Link href="/kho/quet">Tải tài liệu lên</Link> : null}
				</Notice>
			) : null}
			{overview.owners.length === 0 ? null : <OwnerTable owners={overview.owners} />}
			<StatusList overview={overview} />
			{canRun(identity) ? <Report today={overview.today} /> : null}
		</>
	);
}

function OwnerTable({ owners }: Pick<Overview, "owners">) {
	return (
		<section className={styles.section} aria-labelledby="owners">
			<h2 id="owners">Việc còn lại theo người phụ trách</h2>
			<table className={styles.table}>
				<thead>
					<tr>
						<th scope="col">Người phụ trách</th>
						{LABELS.map((label) => (
							<th key={label} scope="col">
								<Verdict label={label} />
							</th>
						))}
						<th scope="col">Quá hạn</th>
						<th scope="col">Hạn gần nhất</th>
					</tr>
				</thead>
				<tbody>
					{owners.map((owner) => (
						<tr key={owner.assignee}>
							<th scope="row">{owner.assignee}</th>
							{LABELS.map((label) => (
								<td key={label}>
									<span className={styles.narrowLabel}>
										<Verdict label={label} />{" "}
									</span>
									{owner.labels[label]}
								</td>
							))}
							<td data-late={owner.overdue > 0}>
								<span className={styles.narrowLabel}>Quá hạn </span>
								{owner.overdue}
							</td>
							<td>
								<span className={styles.narrowLabel}>Hạn gần nhất </span>
								{formatDate(owner.next_due)}
							</td>
						</tr>
					))}
				</tbody>
			</table>
		</section>
	);
}

function StatusList({ overview }: { overview: Overview }) {
	const used = ORDER.filter((status) => overview.statuses[status] > 0);
	if (used.length === 0) return null;
	return (
		<section className={styles.section} aria-labelledby="statuses">
			<h2 id="statuses">Mọi cảnh báo theo trạng thái</h2>
			<ul className={styles.statuses}>
				{used.map((status) => (
					<li key={status}>
						<Link href={`/?status=${status}`}>{STATUSES[status]}</Link>: {overview.statuses[status]}
					</li>
				))}
			</ul>
		</section>
	);
}

function Report({ today }: Pick<Overview, "today">) {
	const identity = useIdentity();
	const [busy, setBusy] = useState(false);
	const [error, setError] = useState<ApiError | null>(null);

	const download = async () => {
		setBusy(true);
		setError(null);
		try {
			saveFile(await api.report(identity), `bao-cao-${today}.docx`);
		} catch (cause) {
			setError(toApiError(cause));
		} finally {
			setBusy(false);
		}
	};

	return (
		<section className={styles.section} aria-labelledby="report">
			<h2 id="report">Báo cáo</h2>
			<p className={styles.soft}>
				File Word gồm bảng ở trên và từng cảnh báo chưa xử lý xong, kèm hai đoạn trích và nội dung đề xuất.
			</p>
			<div>
				<button type="button" disabled={busy} onClick={() => void download()}>
					{busy ? "Đang tạo báo cáo…" : "Tải báo cáo Word"}
				</button>
			</div>
			{error === null ? null : <ErrorNotice title="Chưa tạo được báo cáo" error={error} />}
		</section>
	);
}
