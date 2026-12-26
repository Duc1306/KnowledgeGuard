"use client";

import Link from "next/link";
import { useState } from "react";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice, Loading, Notice } from "@/components/notice";
import { PassageName } from "@/components/passage-name";
import { toApiError, useResource } from "@/components/use-resource";
import { Verdict } from "@/components/verdict";
import { api, type ApiError } from "@/lib/api";
import type { AlertStatus, Overview } from "@/lib/contract";
import { formatDate } from "@/lib/dates";
import { canRun } from "@/lib/identity";
import { saveFile } from "@/lib/save-file";
import { ownersByUrgency } from "@/lib/overview";
import { CASE_STATUSES, daysText, OVERVIEW_SCOPE, overviewSentence, STATUSES } from "@/lib/wording";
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
			<div>
				<p className={styles.sentence}>{overviewSentence(overview)}</p>
				{overview.documents === 0 ? null : <p className={styles.soft}>{OVERVIEW_SCOPE}</p>}
			</div>
			{overview.documents === 0 ? (
				<Notice title="Kho chưa có tài liệu nào">
					<p>Thêm các tài liệu đang dùng vào kho trước, rồi mới đối chiếu được.</p>
					{canRun(identity) ? <Link href="/kho/quet" data-button="primary">Tải tài liệu lên</Link> : null}
				</Notice>
			) : null}
			{overview.owners.length === 0 ? null : <OwnerTable owners={overview.owners} />}
			<StatusList overview={overview} />
			<Expiring items={overview.expiring} />
			{overview.documents === 0 ? null : <FollowUp overview={overview} />}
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
						<th scope="col">Quá hạn</th>
						<th scope="col">Hạn gần nhất</th>
						{LABELS.map((label) => (
							<th key={label} scope="col">
								<Verdict label={label} />
							</th>
						))}
					</tr>
				</thead>
				<tbody>
					{ownersByUrgency(owners).map((owner) => (
						<tr key={owner.assignee}>
							<th scope="row">{owner.assignee}</th>
							<td data-late={owner.overdue > 0} data-none={owner.overdue === 0}>
								<span className={styles.narrowLabel}>Quá hạn </span>
								{owner.overdue}
							</td>
							<td>
								<span className={styles.narrowLabel}>Hạn gần nhất </span>
								{formatDate(owner.next_due)}
							</td>
							{LABELS.map((label) => (
								<td key={label} data-none={owner.labels[label] === 0}>
									<span className={styles.narrowLabel}>
										<Verdict label={label} />{" "}
									</span>
									{owner.labels[label]}
								</td>
							))}
						</tr>
					))}
				</tbody>
			</table>
		</section>
	);
}

function StatusList({ overview }: { overview: Overview }) {
	const used = ORDER.filter((status) => overview.statuses[status] > 0);
	if (used.length === 0 && overview.upcoming === 0) return null;
	return (
		<section className={styles.section} aria-labelledby="statuses">
			<h2 id="statuses">Mọi cảnh báo theo trạng thái</h2>
			<ul className={styles.statuses}>
				{used.map((status) => (
					<li key={status}>
						<Link href={`/?status=${status}`}>{STATUSES[status]}</Link>: {overview.statuses[status]}
					</li>
				))}
				{overview.upcoming === 0 ? null : (
					<li>
						<Link href="/?status=upcoming">{CASE_STATUSES.upcoming}</Link>: {overview.upcoming}
					</li>
				)}
			</ul>
		</section>
	);
}

/** Ngoại lệ hết hạn thì việc tự quay lại hàng chờ, nên cần gia hạn hoặc sửa trước ngày đó. */
function Expiring({ items }: { items: Overview["expiring"] }) {
	if (items.length === 0) return null;
	return (
		<section className={styles.section} aria-labelledby="expiring">
			<h2 id="expiring">Ngoại lệ sắp hết hạn</h2>
			<ul className={styles.statuses}>
				{items.map((item) => (
					<li key={item.case_id}>
						<Link href={`/?status=exception&alert=${encodeURIComponent(item.alert_id)}`}>
							<PassageName passage={item.target} />
						</Link>
						: còn giá trị đến hết ngày {formatDate(item.expires_on)}. {item.decided_by} đã đánh dấu.
					</li>
				))}
			</ul>
		</section>
	);
}

function FollowUp({ overview }: { overview: Overview }) {
	const { reopened, to_close, wrong, still_wrong } = overview.follow_up;
	const rows = [
		["Việc còn tồn", `${overview.unfinished}, trong đó ${overview.overdue} quá hạn`],
		["Việc từng được mở lại", String(reopened)],
		["Thường mất bao lâu để xử lý xong", daysText(to_close)],
		["Hướng dẫn sai thường được dùng bao lâu trước khi sửa xong", daysText(wrong)],
		["Hướng dẫn sai chưa sửa thường đã được dùng bao lâu", daysText(still_wrong)],
	] as const;
	return (
		<section className={styles.section} aria-labelledby="follow-up">
			<h2 id="follow-up">Theo dõi xử lý</h2>
			<dl className={styles.numbers}>
				{rows.map(([name, value]) => (
					<div key={name}>
						<dt>{name}</dt>
						<dd>{value}</dd>
					</div>
				))}
			</dl>
			<p className={styles.soft}>
				“Thường” là số trung vị: một nửa số vụ việc không vượt quá số này. Hạn xử lý theo <Link href="/ngay-nghi">ngày nghỉ và ngày làm bù</Link> đã khai báo.
			</p>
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
