"use client";

import Link from "next/link";
import { useState } from "react";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice } from "@/components/notice";
import { toApiError, useResource } from "@/components/use-resource";
import { api, type ApiError } from "@/lib/api";
import type { CaseDecision, CaseLink, Observation } from "@/lib/contract";
import { formatTime } from "@/lib/dates";
import { DECISIONS, observationLine, placeOf, termsOf } from "@/lib/wording";
import styles from "./case-history.module.css";

/** Quét hằng ngày tạo nhiều dòng giống nhau, nên chỉ mở sẵn các lần gần nhất. */
const RECENT = 5;

type CaseHistoryProps = {
	caseId: string;
	/** Cảnh báo đang mở. Quyết định của nó đã hiện ở phần trên. */
	alertId: string | null;
	/** Đổi khi cảnh báo đổi, để đọc lại lịch sử. */
	version: string;
	onReload: () => void;
};

export function CaseHistory({ caseId, alertId, version, onReload }: CaseHistoryProps) {
	const identity = useIdentity();
	const detail = useResource(`${caseId} ${version}`, (signal) => api.caseDetail(identity, caseId, signal));
	const shown = detail.data ?? detail.last;
	if (detail.error !== null)
		return <ErrorNotice title="Chưa mở được lịch sử" error={detail.error} onRetry={detail.reload} />;
	if (shown === null) return null;
	const seen = shown.history.observations.toReversed();
	const earlier = shown.history.decisions.filter((item) => item.alert_id !== alertId);
	return (
		<div className={styles.history}>
			{shown.continued_in === null ? null : (
				<p>
					Chính sách đã sang giai đoạn hiệu lực mới.{" "}
					<Link href={`/?status=all&case=${encodeURIComponent(shown.continued_in)}`}>Mở việc của giai đoạn mới</Link>
				</p>
			)}
			{shown.links.length === 0 ? null : (
				<Links
					links={shown.links}
					onChanged={() => {
						detail.reload();
						onReload();
					}}
				/>
			)}
			{earlier.length === 0 ? null : (
				<section>
					<h2>Quyết định trước đó cho cùng vấn đề</h2>
					<ol>
						{earlier.map((item, index) => (
							<EarlierDecision key={index} item={item} />
						))}
					</ol>
				</section>
			)}
			<section>
				<h2>Các lần đối chiếu</h2>
				<Observations items={seen.slice(0, RECENT)} />
				{seen.length > RECENT ? (
					<details>
						<summary>Xem {seen.length - RECENT} lần trước đó</summary>
						<Observations items={seen.slice(RECENT)} />
					</details>
				) : null}
			</section>
		</div>
	);
}

function Observations({ items }: { items: readonly Observation[] }) {
	return (
		<ol>
			{items.map((item, index) => (
				<li key={index}>
					<p>{observationLine(item)}</p>
					<p className={styles.soft}>
						{item.hidden || item.source.quote === null || item.target.quote === null
							? "Hai đoạn bị ẩn vì bạn không được xem."
							: `${placeOf(item.target)}, bản ${item.target.version}, so với ${placeOf(item.source)}, bản ${item.source.version}.`}{" "}
						{item.judge === "rules" ? "Đối chiếu bằng luật viết sẵn." : `Đối chiếu bằng ${item.model ?? item.judge}.`}
					</p>
				</li>
			))}
		</ol>
	);
}

function EarlierDecision({ item }: { item: CaseDecision }) {
	return (
		<li>
			<p>
				{item.decided_by}, {formatTime(item.decided_at)}: {DECISIONS[item.decision]}
				{item.target.quote === null ? "" : `, cho ${placeOf(item.target)}, bản ${item.target.version}`}
			</p>
			{[...(item.note === "" ? [] : [item.note]), ...termsOf(item)].map((line) => (
				<p key={line} className={styles.note}>
					{line}
				</p>
			))}
		</li>
	);
}

function Links({ links, onChanged }: { links: readonly CaseLink[]; onChanged: () => void }) {
	const identity = useIdentity();
	const [busy, setBusy] = useState(false);
	const [error, setError] = useState<ApiError | null>(null);

	const answer = async (link: CaseLink, same: boolean) => {
		setBusy(true);
		setError(null);
		try {
			await api.linkCases(identity, link, same);
			onChanged();
		} catch (cause) {
			setError(toApiError(cause));
		} finally {
			setBusy(false);
		}
	};

	return (
		<section>
			<h2>Có thể là cùng vấn đề</h2>
			<ul>
				{links.map((link) => (
					<li key={`${link.case_id} ${link.other_id}`} className={styles.link}>
						{link.state === "linked" ? (
							<p>
								{link.decided_by} đã gộp {placeOf(link.passage)} vào việc này.
							</p>
						) : (
							<p>
								<Place link={link} /> cũng trái với điều khoản này, và một trong hai đoạn mới xuất hiện ở bản sửa. Gộp lại
								thì hai đoạn chung một hạn xử lý, lấy hạn sớm hơn.
							</p>
						)}
						{!link.can_decide ? null : link.state === "linked" ? (
							<button type="button" disabled={busy} onClick={() => void answer(link, false)}>
								Tách ra thành hai việc
							</button>
						) : (
							<div className={styles.buttons}>
								<button type="button" disabled={busy} onClick={() => void answer(link, true)}>
									Gộp thành một việc
								</button>
								<button type="button" disabled={busy} onClick={() => void answer(link, false)}>
									Giữ là hai việc riêng
								</button>
							</div>
						)}
					</li>
				))}
			</ul>
			{error === null ? null : <ErrorNotice title="Chưa lưu được" error={error} />}
		</section>
	);
}

function Place({ link }: { link: CaseLink }) {
	const place = <span translate="no">{placeOf(link.passage)}</span>;
	return link.alert_id === null ? (
		place
	) : (
		<Link href={`/?status=all&alert=${encodeURIComponent(link.alert_id)}`}>{place}</Link>
	);
}
