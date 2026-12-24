import Link from "next/link";
import { useEffect, useRef } from "react";
import { Verdict } from "@/components/verdict";
import type { Alert } from "@/lib/contract";
import { formatDate, type IsoDate } from "@/lib/dates";
import { placeOf, STATUSES } from "@/lib/wording";
import styles from "./queue-list.module.css";

type QueueListProps = {
	alerts: readonly Alert[];
	selectedId: string | null;
	hrefOf: (alertId: string) => string;
};

type Group = { due: IsoDate; overdue: boolean; alerts: Alert[] };

export function QueueList({ alerts, selectedId, hrefOf }: QueueListProps) {
	const repeated = repeatedPlaces(alerts);
	const selected = useRef<HTMLAnchorElement>(null);
	useEffect(() => {
		// Trên màn hình hẹp danh sách không có vùng cuộn riêng, nên không cuộn cả trang.
		const item = selected.current;
		const pane = item?.offsetParent;
		if (item == null || pane == null || pane === document.body) return;
		const isVisible =
			item.offsetTop >= pane.scrollTop && item.offsetTop + item.offsetHeight <= pane.scrollTop + pane.clientHeight;
		if (!isVisible) pane.scrollTop = item.offsetTop - pane.clientHeight / 3;
	}, [selectedId]);
	return (
		<div className={styles.list}>
			{groupByDeadline(alerts).map((group) => (
				<section key={`${group.due} ${group.overdue}`} className={styles.group} data-overdue={group.overdue}>
					<h2>
						{group.overdue ? "Đã quá hạn" : "Hạn xử lý"} {formatDate(group.due)}
					</h2>
					<ul>
						{group.alerts.map((alert) => (
							<li key={alert.alert_id}>
								<Link
									ref={alert.alert_id === selectedId ? selected : undefined}
									href={hrefOf(alert.alert_id)}
									scroll={false}
									className={styles.item}
									aria-current={alert.alert_id === selectedId ? "true" : undefined}
								>
									<span className={styles.place} translate="no">
										{placeOf(alert.target)}
									</span>
									<Verdict label={alert.label} />
									{alert.hidden ? null : <span className={styles.detail}>{alert.target.title}</span>}
									{repeated.has(placeOf(alert.target)) ? (
										<span className={styles.detail}>
											So với {placeOf(alert.source)}, ngày {formatDate(alert.as_of)}
										</span>
									) : null}
									<span className={styles.detail}>
										{alert.hidden ? "Bị ẩn với vai này" : STATUSES[alert.status]}, giao cho {alert.assignee}
									</span>
								</Link>
							</li>
						))}
					</ul>
				</section>
			))}
		</div>
	);
}

/** Một đoạn có thể trái với nhiều nguồn hoặc ở nhiều ngày, nên các dòng đó cần thêm chi tiết để phân biệt. */
function repeatedPlaces(alerts: readonly Alert[]): Set<string> {
	const places = alerts.map((alert) => placeOf(alert.target));
	return new Set(places.filter((place, index) => places.indexOf(place) !== index));
}

/** Quá hạn đứng trước. Trong mỗi phần, API đã xếp theo hạn. */
function groupByDeadline(alerts: readonly Alert[]): Group[] {
	const groups: Group[] = [];
	const late = alerts.filter((alert) => alert.overdue);
	const rest = alerts.filter((alert) => !alert.overdue);
	for (const alert of [...late, ...rest]) {
		const last = groups.at(-1);
		if (last?.due === alert.due_on && last.overdue === alert.overdue) last.alerts.push(alert);
		else groups.push({ due: alert.due_on, overdue: alert.overdue, alerts: [alert] });
	}
	return groups;
}
