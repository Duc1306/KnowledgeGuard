"use client";

import Link from "next/link";
import { useMemo } from "react";
import { PassageSheet } from "@/components/passage-sheet";
import type { CaseItem } from "@/lib/contract";
import { formatDate } from "@/lib/dates";
import { highlightDifferences } from "@/lib/diff";
import { LABELS } from "@/lib/wording";
import { CaseHistory } from "./case-history";
import { PairTitle, Top } from "./comparison";
import styles from "./comparison.module.css";

type UpcomingCaseProps = { item: CaseItem; opened: boolean; backHref: string; onReload: () => void };

/** Đoạn sẽ trái chính sách khi bản mới có hiệu lực. Chưa có gì để duyệt, chỉ cần chuẩn bị bản sửa. */
export function UpcomingCase({ item, opened, backHref, onReload }: UpcomingCaseProps) {
	const { source, target, applies_from: starts } = item;
	const difference = useMemo(
		() => highlightDifferences(source.quote ?? "", target.quote ?? ""),
		[source.quote, target.quote],
	);
	return (
		<div className={styles.comparison}>
			<Top opened={opened} backHref={backHref} title={<PairTitle target={target} source={source} />}>
				<p>
					{starts === null ? null : `Cần chuẩn bị sửa trước ngày ${formatDate(starts)}. `}Người phụ trách: {item.assignee}.
				</p>
			</Top>
			{item.needs_check ? (
				<div className={styles.conclusion}>
					<p>Chính sách mới đã tới ngày hiệu lực, nhưng chưa ai quét lại</p>
					<Link href={`/kho/quet?doc=${encodeURIComponent(source.doc_id)}`}>Quét kho theo {source.doc_id}</Link>
				</div>
			) : (
				<div className={styles.conclusion}>
					<p>Hiện chưa trái chính sách đang áp dụng</p>
				</div>
			)}
			{source.quote === null || target.quote === null ? (
				<p>Bạn không được xem một trong hai tài liệu. Liên hệ người phụ trách để xin quyền xem.</p>
			) : (
				<>
					<p className={styles.reason}>
						{starts === null ? null : `Kết luận cho ngày ${formatDate(starts)}: ${LABELS[item.label].toLowerCase()}. `}
						{item.reason}
					</p>
					<div className={styles.sheets}>
						<PassageSheet role="Chính sách sắp có hiệu lực" passage={source} segments={difference.left} />
						<PassageSheet role="Đang công bố" passage={target} segments={difference.right} />
					</div>
				</>
			)}
			<CaseHistory caseId={item.case_id} alertId={null} version={String(item.observations)} onReload={onReload} />
		</div>
	);
}
