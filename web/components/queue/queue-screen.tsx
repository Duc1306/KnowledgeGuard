"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice, Loading, Notice } from "@/components/notice";
import { useResource } from "@/components/use-resource";
import { api } from "@/lib/api";
import type { Alert, AlertStatus } from "@/lib/contract";
import { isIsoDate } from "@/lib/dates";
import type { Identity } from "@/lib/identity";
import { LABELS, STATUSES } from "@/lib/wording";
import { Comparison } from "./comparison";
import { QueueList } from "./queue-list";
import styles from "./queue-screen.module.css";

const ALL = "all";
const DEFAULT_STATUS: AlertStatus = "pending";

export function QueueScreen() {
	const identity = useIdentity();
	return <Queue key={identity.id} identity={identity} />;
}

function Queue({ identity }: { identity: Identity }) {
	const router = useRouter();
	const params = useSearchParams();
	const [decided, setDecided] = useState<Alert | null>(null);

	const statusParam = params.get("status") ?? DEFAULT_STATUS;
	const status = isKeyOf(STATUSES, statusParam) ? statusParam : null;
	const labelParam = params.get("label") ?? ALL;
	const label = isKeyOf(LABELS, labelParam) ? labelParam : null;
	const openedId = params.get("alert");
	const dateParam = params.get("as_of") ?? "";

	const list = useResource(`${status} ${label}`, (signal) => api.alerts(identity, { status, label }, signal));
	const alerts = list.data ?? list.last;
	const selectedId = openedId ?? alerts?.[0]?.alert_id ?? null;
	const listed = decided?.alert_id === selectedId ? decided : alerts?.find((alert) => alert.alert_id === selectedId);
	const single = useResource(alerts !== null && listed === undefined ? selectedId : null, (signal) =>
		api.alert(identity, selectedId ?? "", signal),
	);
	const selected = listed ?? single.data;

	const hrefWith = (changes: Record<string, string | null>) => {
		const next = new URLSearchParams(params);
		for (const [name, value] of Object.entries(changes)) {
			if (value === null) next.delete(name);
			else next.set(name, value);
		}
		return next.size === 0 ? "/" : `/?${next}`;
	};
	const filterBy = (name: "status" | "label", value: string) =>
		router.replace(hrefWith({ [name]: value, alert: null, as_of: null }), { scroll: false });

	return (
		<div className={styles.desk} data-opened={openedId !== null}>
			<section className={styles.queue} aria-labelledby="queue-title">
				<h2 id="queue-title" className={styles.title}>
					Hàng chờ
				</h2>
				<div className={styles.filters}>
					<label>
						Trạng thái
						<select value={status ?? ALL} onChange={(event) => filterBy("status", event.target.value)}>
							<option value={ALL}>Tất cả</option>
							{Object.entries(STATUSES).map(([value, name]) => (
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
				</div>
				{list.error !== null ? (
					<ErrorNotice title="Chưa mở được hàng chờ" error={list.error} onRetry={list.reload} />
				) : alerts === null ? (
					<Loading>Đang mở hàng chờ…</Loading>
				) : alerts.length === 0 ? (
					<EmptyQueue filtered={status !== DEFAULT_STATUS || label !== null} />
				) : (
					<QueueList
						alerts={alerts}
						selectedId={selectedId}
						hrefOf={(alertId) => hrefWith({ alert: alertId, as_of: null })}
					/>
				)}
			</section>
			<div className={styles.reading}>
				{selected ? (
					<Comparison
						key={selected.alert_id}
						alert={selected}
						opened={openedId !== null}
						initialDate={isIsoDate(dateParam) ? dateParam : null}
						backHref={hrefWith({ alert: null, as_of: null })}
						onDate={(asOf) =>
							window.history.replaceState(null, "", hrefWith({ alert: selected.alert_id, as_of: asOf }))
						}
						onDecided={(updated) => {
							setDecided(updated);
							window.history.replaceState(null, "", hrefWith({ alert: updated.alert_id }));
							list.reload();
						}}
					/>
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

function isKeyOf<T extends object>(record: T, key: string): key is Extract<keyof T, string> {
	return Object.hasOwn(record, key);
}
