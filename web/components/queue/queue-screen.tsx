"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice, Loading, Notice } from "@/components/notice";
import { announceNoticesChanged } from "@/components/notices/changed";
import { useResource } from "@/components/use-resource";
import { api } from "@/lib/api";
import type { Alert, CaseItem, CaseStatus } from "@/lib/contract";
import { isIsoDate } from "@/lib/dates";
import type { Identity } from "@/lib/identity";
import { CASE_STATUSES, LABELS } from "@/lib/wording";
import { Comparison } from "./comparison";
import { QueueList } from "./queue-list";
import styles from "./queue-screen.module.css";
import { UpcomingCase } from "./upcoming-case";

const ALL = "all";
const DEFAULT_STATUS: CaseStatus = "pending";

export function QueueScreen() {
	const identity = useIdentity();
	return <Queue key={identity.id} identity={identity} />;
}

function Queue({ identity }: { identity: Identity }) {
	const router = useRouter();
	const params = useSearchParams();
	const [decided, setDecided] = useState<Alert | null>(null);

	const statusParam = params.get("status") ?? DEFAULT_STATUS;
	const status = isKeyOf(CASE_STATUSES, statusParam) ? statusParam : null;
	const labelParam = params.get("label") ?? ALL;
	const label = isKeyOf(LABELS, labelParam) ? labelParam : null;
	const mine = params.get("mine") === "1";
	const openedAlert = params.get("alert");
	// Việc sắp tới chưa có cảnh báo, nên được mở bằng mã vụ việc.
	const openedCase = openedAlert === null ? params.get("case") : null;
	const opened = openedAlert !== null || openedCase !== null;
	const dateParam = params.get("as_of") ?? "";

	const list = useResource(`${status} ${label} ${mine}`, (signal) =>
		api.cases(identity, { status, label, mine }, signal),
	);
	const cases = list.data ?? list.last;
	const listed = !opened
		? cases?.[0]
		: cases?.find((item) => (openedAlert === null ? item.case_id === openedCase : isShowing(item, openedAlert)));
	const isUnlisted = cases !== null && listed === undefined && opened;
	const single = useResource(isUnlisted ? `${openedAlert} ${openedCase}` : null, async (signal) => {
		if (openedAlert !== null) return { alert: await api.alert(identity, openedAlert, signal), item: null };
		const item = await api.caseDetail(identity, openedCase ?? "", signal);
		return { alert: item.alert, item };
	});
	const item = listed ?? (isUnlisted ? single.data?.item : null) ?? null;
	const found = listed === undefined ? (isUnlisted ? (single.data?.alert ?? null) : null) : listed.alert;
	const selected = decided !== null && decided.alert_id === (openedAlert ?? found?.alert_id) ? decided : found;
	const reload = () => {
		setDecided(null);
		list.reload();
		single.reload();
	};

	const hrefWith = (changes: Record<string, string | null>) => {
		const next = new URLSearchParams(params);
		for (const [name, value] of Object.entries(changes)) {
			if (value === null) next.delete(name);
			else next.set(name, value);
		}
		return next.size === 0 ? "/" : `/?${next}`;
	};
	const filterBy = (name: "status" | "label" | "mine", value: string | null) =>
		router.replace(hrefWith({ [name]: value, alert: null, case: null, as_of: null }), { scroll: false });

	const backHref = hrefWith({ alert: null, case: null, as_of: null });

	return (
		<div className={styles.desk} data-opened={opened}>
			<section className={styles.queue} aria-labelledby="queue-title">
				<h2 id="queue-title" className={styles.title}>
					Hàng chờ
				</h2>
				<div className={styles.filters}>
					<label>
						Trạng thái
						<select value={status ?? ALL} onChange={(event) => filterBy("status", event.target.value)}>
							<option value={ALL}>Tất cả</option>
							{Object.entries(CASE_STATUSES).map(([value, name]) => (
								<option key={value} value={value}>
									{name}
								</option>
							))}
						</select>
					</label>
					<label>
						Kết luận
						<select value={label ?? ALL} onChange={(event) => filterBy("label", event.target.value)}>
							<option value={ALL}>Tất cả</option>
							{Object.entries(LABELS)
								.filter(([value]) => value !== "COMPATIBLE")
								.map(([value, name]) => (
									<option key={value} value={value}>
										{name}
									</option>
								))}
						</select>
					</label>
					<label className={styles.mine}>
						<input
							type="checkbox"
							checked={mine}
							onChange={(event) => filterBy("mine", event.target.checked ? "1" : null)}
						/>
						Việc của tôi
					</label>
				</div>
				{list.error !== null ? (
					<ErrorNotice title="Chưa mở được hàng chờ" error={list.error} onRetry={list.reload} />
				) : cases === null ? (
					<Loading>Đang mở hàng chờ…</Loading>
				) : cases.length === 0 ? (
					<EmptyQueue filtered={status !== DEFAULT_STATUS || label !== null || mine} />
				) : (
					<QueueList
						cases={cases}
						selectedId={listed?.case_id ?? null}
						hrefOf={(item) =>
							hrefWith({
								alert: item.alert?.alert_id ?? null,
								case: item.alert === null ? item.case_id : null,
								as_of: null,
							})
						}
					/>
				)}
			</section>
			<div className={styles.reading}>
				{selected ? (
					<Comparison
						key={selected.alert_id}
						alert={selected}
						opened={opened}
						initialDate={isIsoDate(dateParam) ? dateParam : null}
						backHref={backHref}
						onDate={(asOf) =>
							window.history.replaceState(null, "", hrefWith({ alert: selected.alert_id, case: null, as_of: asOf }))
						}
						onDecided={(updated) => {
							setDecided(updated);
							announceNoticesChanged();
							window.history.replaceState(null, "", hrefWith({ alert: updated.alert_id, case: null }));
							list.reload();
						}}
						onReload={reload}
					/>
				) : item !== null ? (
					<UpcomingCase key={item.case_id} item={item} opened={opened} backHref={backHref} onReload={reload} />
				) : single.error !== null ? (
					<ErrorNotice title="Chưa mở được cảnh báo" error={single.error} onRetry={single.reload} />
				) : single.loading ? (
					<Loading>Đang mở cảnh báo…</Loading>
				) : null}
			</div>
		</div>
	);
}

function EmptyQueue({ filtered }: { filtered: boolean }) {
	return filtered ? (
		<Notice title="Không có cảnh báo nào khớp bộ lọc">
			<Link href="/?status=all">Xem tất cả cảnh báo</Link>
		</Notice>
	) : (
		<Notice title="Không còn cảnh báo nào chờ duyệt">
			<p>Khi có chính sách mới, tải lên để tìm những đoạn cần sửa theo.</p>
			<Link href="/kho/quet">Tải chính sách mới lên</Link>
		</Notice>
	);
}

function isShowing(item: CaseItem, alertId: string): boolean {
	return item.alert?.alert_id === alertId;
}

function isKeyOf<T extends object>(record: T, key: string): key is Extract<keyof T, string> {
	return Object.hasOwn(record, key);
}
