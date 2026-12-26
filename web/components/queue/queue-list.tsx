import Link from "next/link";
import { useEffect, useRef } from "react";
import { Verdict } from "@/components/verdict";
import type { CaseItem } from "@/lib/contract";
import { formatDate, type IsoDate } from "@/lib/dates";
import { inQueueOrder } from "@/lib/queue";
import { CASE_STATUSES, placeOf } from "@/lib/wording";
import styles from "./queue-list.module.css";

type QueueListProps = {
	cases: readonly CaseItem[];
	selectedId: string | null;
	/** Bộ lọc đang gộp nhiều trạng thái, nên mỗi dòng phải tự nêu. */
	showStatus: boolean;
	hrefOf: (item: CaseItem) => string;
};

type Group = { title: string; overdue: boolean; cases: CaseItem[] };

/** Mỗi vấn đề một dòng, dù nhiều lượt quét cùng thấy nó. */
export function QueueList({ cases, selectedId, showStatus, hrefOf }: QueueListProps) {
	const repeated = repeatedPlaces(cases);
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
			{groupByDeadline(cases).map((group) => (
				<section key={group.title} className={styles.group} data-overdue={group.overdue}>
					<h2>{group.title}</h2>
					<ul>
						{group.cases.map((item) => (
							<li key={item.case_id}>
								<Link
									ref={item.case_id === selectedId ? selected : undefined}
									href={hrefOf(item)}
									scroll={false}
									className={styles.item}
									aria-current={item.case_id === selectedId ? "true" : undefined}
								>
									{item.target.quote === null ? null : <span className={styles.title}>{item.target.title}</span>}
									<span className={styles.place} translate="no">
										{placeOf(item.target)}
									</span>
									{/* Việc sắp tới chưa trái gì, nên không mang nhãn như cảnh báo. */}
									{item.status === "upcoming" ? null : <Verdict label={item.label} />}
									{repeated.has(placeOf(item.target)) || item.status === "upcoming" ? (
										<span className={styles.detail}>So với {placeOf(item.source)}</span>
									) : null}
									<span className={styles.detail}>
										{item.hidden
											? "Bị ẩn với vai này, giao cho"
											: showStatus
												? `${CASE_STATUSES[item.status]}, giao cho`
												: "Giao cho"}{" "}
										{item.assignee}
									</span>
									{item.task.attention === null ? null : (
										<span className={styles.detail}>Chưa có người nhận, cần giao lại</span>
									)}
									{item.observations > 1 ? (
										<span className={styles.detail}>
											Đã đối chiếu {item.observations} lần, gần nhất cho ngày {formatDate(item.last_as_of)}
										</span>
									) : null}
								</Link>
							</li>
						))}
					</ul>
				</section>
			))}
		</div>
	);
}

/** Một đoạn có thể trái với nhiều nguồn, nên các dòng đó cần thêm chi tiết để phân biệt. */
function repeatedPlaces(cases: readonly CaseItem[]): Set<string> {
	const places = cases.map((item) => placeOf(item.target));
	return new Set(places.filter((place, index) => places.indexOf(place) !== index));
}

function groupByDeadline(cases: readonly CaseItem[]): Group[] {
	const groups: Group[] = [];
	for (const item of inQueueOrder(cases)) {
		const title = groupTitle(item);
		const last = groups.at(-1);
		if (last?.title === title) last.cases.push(item);
		else groups.push({ title, overdue: item.overdue, cases: [item] });
	}
	return groups;
}

function groupTitle({ status, due_on, applies_from, overdue }: CaseItem): string {
	const on = (title: string, day: IsoDate | null) => (day === null ? title : `${title} ${formatDate(day)}`);
	if (status === "upcoming") return on("Có hiệu lực từ", applies_from);
	return on(overdue ? "Đã quá hạn" : "Hạn xử lý", due_on);
}
