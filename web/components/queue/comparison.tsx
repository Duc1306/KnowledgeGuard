"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice } from "@/components/notice";
import { PassageName } from "@/components/passage-name";
import { PassageSheet } from "@/components/passage-sheet";
import { useResource } from "@/components/use-resource";
import { UnreadDocuments } from "@/components/unread-documents";
import { Verdict } from "@/components/verdict";
import { api } from "@/lib/api";
import type { Alert, HiddenAlert, OpenAlert, Passage } from "@/lib/contract";
import { formatDate, fromDay, toDay, type IsoDate } from "@/lib/dates";
import { highlightDifferences } from "@/lib/diff";
import { roleSubject } from "@/lib/identity";
import { domainAround, domainIncluding, type Validity } from "@/lib/timescale";
import { LABELS, passageHref, placeOf, STATUSES } from "@/lib/wording";
import { CaseHistory } from "./case-history";
import styles from "./comparison.module.css";
import { DecisionPanel } from "./decision-panel";
import panel from "./decision-panel.module.css";
import { ValidityRuler, type Lane } from "./validity-ruler";

const SETTLE_MS = 180;

type ComparisonProps = {
	alert: Alert;
	/** Người dùng đã mở đúng cảnh báo này, khác với cảnh báo đầu danh sách được mở sẵn. */
	opened: boolean;
	/** Vừa sang từ việc trước bằng nút Mở việc tiếp theo. */
	advanced: boolean;
	initialDate: IsoDate | null;
	backHref: string;
	/** Ngày xem thử, `null` khi trùng ngày của cảnh báo. */
	onDate: (asOf: IsoDate | null) => void;
	/** Việc được chuyển cho người khác. */
	onChanged: (alert: Alert) => void;
	onDecided: (alert: Alert) => void;
	/** Bằng chứng hoặc vụ việc đã đổi ở máy chủ, nên phải đọc lại. */
	onReload: () => void;
	/** Lời báo sau khi vừa quyết định cảnh báo này. */
	confirmation: ReactNode;
};

export function Comparison(props: ComparisonProps) {
	const { alert } = props;
	return alert.hidden ? <HiddenComparison {...props} alert={alert} /> : <OpenComparison {...props} alert={alert} />;
}

function OpenComparison(props: ComparisonProps & { alert: OpenAlert }) {
	const { alert, opened, advanced, initialDate, backHref, onDate, onChanged, onDecided, onReload, confirmation } = props;
	const identity = useIdentity();
	const [asOf, setAsOf] = useState(initialDate ?? alert.as_of);
	// Con chạy đi theo tay ngay, còn API chỉ được hỏi khi con chạy dừng lại.
	const [settled, setSettled] = useState(asOf);
	const [domain, setDomain] = useState(() =>
		domainIncluding(domainAround(alert.as_of, alert.source.effective_from), toDay(asOf)),
	);
	const timer = useRef<number>(undefined);
	useEffect(() => () => window.clearTimeout(timer.current), []);

	const previewing = asOf !== alert.as_of;
	const preview = useResource(settled === alert.as_of ? null : `${alert.alert_id} ${settled}`, (signal) =>
		api.evaluate(identity, alert.alert_id, settled, signal),
	);
	const waiting = previewing && (asOf !== settled || preview.loading);
	const shown = previewing ? (preview.data ?? preview.last ?? alert) : alert;
	const upcoming = "upcoming" in shown ? shown.upcoming : null;

	const changeDate = (next: IsoDate) => {
		setAsOf(next);
		setDomain((current) => domainIncluding(current, toDay(next)));
		window.clearTimeout(timer.current);
		timer.current = window.setTimeout(() => {
			setSettled(next);
			onDate(next === alert.as_of ? null : next);
		}, SETTLE_MS);
	};

	const difference = useMemo(
		() => highlightDifferences(shown.source.quote, alert.target.quote),
		[shown.source.quote, alert.target.quote],
	);
	const lanes = useMemo(() => lanesOf(alert), [alert]);

	return (
		<div className={styles.comparison}>
			<Top
				opened={opened}
				advanced={advanced}
				backHref={backHref}
				title={<PairTitle target={alert.target} source={shown.source} />}
			>
				<Deadline alert={alert} />
			</Top>
			<ValidityRuler
				lanes={lanes}
				domain={domain}
				asOf={asOf}
				conclusion={waiting ? "đang đối chiếu" : LABELS[shown.label]}
				onChange={changeDate}
			/>
			{previewing && preview.error !== null && !waiting ? (
				<ErrorNotice
					title={`Chưa đối chiếu được ngày ${formatDate(asOf)}`}
					error={preview.error}
					onRetry={preview.reload}
				/>
			) : (
				<div className={styles.conclusion} aria-live="polite" aria-busy={waiting}>
					{waiting ? (
						<p>Đang đối chiếu ngày {formatDate(asOf)}…</p>
					) : (
						<p>
							<Verdict label={shown.label} stamp /> vào ngày {formatDate(asOf)}
						</p>
					)}
					<p className={styles.reason}>{shown.reason}</p>
					{upcoming === null ? null : <p className={styles.reason}>{upcoming}</p>}
				</div>
			)}
			{alert.unread.length > 0 ? (
				<section className={styles.unread}>
					<h2>Bằng chứng còn thiếu</h2>
					<UnreadDocuments items={alert.unread} />
					{alert.status === "resolved" ? null : (
						<p>Khi kiểm tra lại, cảnh báo này không tự đóng cho tới khi phần thiếu được xác nhận.</p>
					)}
				</section>
			) : null}
			<div className={styles.sheets}>
				<PassageSheet role={sourceRole(alert)} passage={shown.source} segments={difference.left}>
					{alert.superseded !== null && shown.source.chunk_id === alert.source.chunk_id ? (
						<Link href={passageHref(alert.superseded)}>Xem bản bị thay thế: {placeOf(alert.superseded)}</Link>
					) : null}
				</PassageSheet>
				<PassageSheet role="Đang công bố" passage={alert.target} segments={difference.right} />
			</div>
			{difference.scope === "numbers" ? (
				<p className={styles.scope}>Hai đoạn viết khác nhau nhiều, nên chỉ con số được tô.</p>
			) : null}
			{previewing ? (
				<div className={`${panel.bar} ${styles.preview}`} data-docked="true">
					<p>
						Bạn đang xem thử ngày {formatDate(asOf)}. Bản sửa và quyết định gắn với ngày đối chiếu{" "}
						{formatDate(alert.as_of)}.
					</p>
					<button type="button" onClick={() => changeDate(alert.as_of)}>
						Về ngày {formatDate(alert.as_of)} để quyết định
					</button>
				</div>
			) : (
				<DecisionPanel
					alert={alert}
					onChanged={onChanged}
					onDecided={onDecided}
					onReload={onReload}
					confirmation={confirmation}
				/>
			)}
			<CaseHistory
				key={alert.case_id}
				caseId={alert.case_id}
				alertId={alert.alert_id}
				version={`${alert.status} ${alert.evidence} ${alert.decisions.length}`}
				onReload={onReload}
			/>
		</div>
	);
}

function HiddenComparison({ alert, opened, advanced, backHref }: ComparisonProps & { alert: HiddenAlert }) {
	const identity = useIdentity();
	return (
		<div className={styles.comparison}>
			<Top opened={opened} advanced={advanced} backHref={backHref} title={`Nội dung cảnh báo ${alert.alert_id} bị ẩn`}>
				<Deadline alert={alert} />
			</Top>
			<p>
				{roleSubject(identity)} không được xem một trong hai tài liệu. Liên hệ người phụ trách để xin quyền xem.
			</p>
			{alert.task.attention !== null && alert.task.mine ? (
				<p>
					Chưa có ai đọc được đủ hai tài liệu để xử lý việc này, nên việc nằm ở hàng chờ của bạn. Xin chia sẻ tài liệu rồi giao
					cho người phụ trách.
				</p>
			) : null}
			<ul className={styles.hiddenList}>
				{[alert.source, alert.target].map((passage, index) => (
					<li key={index}>
						<b translate="no">{placeOf(passage)}</b>, người phụ trách: {passage.owner}
					</li>
				))}
			</ul>
		</div>
	);
}

/** Đoạn cần xem lại đứng trước, nguồn đối chiếu ở dòng thứ hai. */
export function PairTitle({ target, source }: { target: Passage; source: Passage }) {
	return (
		<>
			<PassageName passage={target} />{" "}
			<span className={styles.against}>
				so với <PassageName passage={source} />
			</span>
		</>
	);
}

type TopProps = Pick<ComparisonProps, "opened" | "backHref"> & {
	advanced?: boolean;
	title: ReactNode;
	children: ReactNode;
};

export function Top({ opened, advanced = false, title, backHref, children }: TopProps) {
	const heading = useRef<HTMLHeadingElement>(null);
	useEffect(() => {
		// Trên màn hình hẹp, danh sách biến mất khi mở cảnh báo nên tiêu điểm phải chuyển theo.
		// Nút Mở việc tiếp theo cũng biến mất sau khi bấm, ở mọi bề rộng.
		if (!advanced && !(opened && window.matchMedia("(max-width: 760px)").matches)) return;
		heading.current?.focus({ preventScroll: true });
		window.scrollTo({ top: 0 });
	}, [opened, advanced]);
	return (
		<header className={styles.top}>
			<Link href={backHref} className={styles.back}>
				Về hàng chờ
			</Link>
			<h1 ref={heading} tabIndex={-1}>
				{title}
			</h1>
			{children}
		</header>
	);
}

function Deadline({ alert }: Pick<ComparisonProps, "alert">) {
	return (
		<p>
			{STATUSES[alert.status]}.{" "}
			{alert.overdue ? <strong>Đã quá hạn {formatDate(alert.due_on)}.</strong> : `Hạn xử lý ${formatDate(alert.due_on)}.`}{" "}
			Giao cho {alert.assignee}.
		</p>
	);
}

/** Lượt rà soát vẫn so hai tài liệu khi chưa ai xác nhận bên nào là chuẩn. */
function sourceRole({ source_official }: Pick<OpenAlert, "source_official">): string {
	return source_official ? "Nguồn chuẩn" : "Nguồn đối chiếu, chưa ai xác nhận";
}

function lanesOf({ source, source_official, superseded, target }: OpenAlert): Lane[] {
	const replaced = superseded === null ? [] : [{ ...superseded, effective_to: endOfReplaced(superseded, source) }];
	return [
		{ name: source_official ? "Nguồn chuẩn" : "Nguồn đối chiếu", documents: [...replaced, source] },
		{ name: "Đang công bố", documents: [target] },
	];
}

/** Bản bị thay thế ngừng áp dụng muộn nhất là một ngày trước khi bản mới có hiệu lực. */
function endOfReplaced(superseded: Validity, source: Validity): IsoDate {
	const dayBefore = fromDay(toDay(source.effective_from) - 1);
	return superseded.effective_to !== null && superseded.effective_to < dayBefore
		? superseded.effective_to
		: dayBefore;
}
