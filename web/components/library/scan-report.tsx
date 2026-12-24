import Link from "next/link";
import { Verdict } from "@/components/verdict";
import type { Alert, Passage, RescanResult, ScanResult } from "@/lib/contract";
import { summaryOf } from "@/lib/scan-summary";
import { exceptionNote, passageHref, placeOf } from "@/lib/wording";
import styles from "./scan-report.module.css";

const seconds = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 1 });
const usd = new Intl.NumberFormat("vi-VN", { style: "currency", currency: "USD", maximumFractionDigits: 4 });

export function ScanReport({ result }: { result: ScanResult }) {
	// Quét lại vẫn trả về đoạn đã được chấp nhận là ngoại lệ. Đoạn đó không cần xem lại lần nữa.
	const exceptions = result.alerts.filter((alert) => alert.status === "exception");
	const open = result.alerts.filter((alert) => alert.status !== "exception");
	return (
		<div className={styles.report}>
			<div>
				<p className={styles.lead} role="status">
					{summaryOf(result, open.length)}
				</p>
				<p className={styles.soft}>
					{result.judge === "rules"
						? "Đối chiếu bằng luật viết sẵn, không dùng LLM. Câu diễn đạt tự do hoặc viết bằng tiếng Anh có thể bị bỏ sót."
						: `Đối chiếu bằng ${result.judge}.`}{" "}
					Lượt quét chạy trong {seconds.format(result.duration_ms / 1000)} giây
					{result.cost_usd ? `, chi phí ${usd.format(result.cost_usd)}` : ""}.
				</p>
			</div>
			<AlertSection title="Cần xem lại" alerts={open} />
			<PassageSection title="Chưa được kiểm tra" items={result.unchecked} />
			<PassageSection title="Cần chuẩn bị sửa" items={result.upcoming.map(aboutTarget)} />
			<AlertSection title="Đã đánh dấu ngoại lệ từ trước" alerts={exceptions} />
			{result.compatible.length > 0 ? (
				<details>
					<summary>Xem {result.compatible.length} đoạn liên quan không thấy trái với {result.doc_id}</summary>
					<PassageList items={result.compatible.map(aboutTarget)} />
				</details>
			) : null}
		</div>
	);
}

export function RescanReport({ docId, result }: { docId: string; result: RescanResult }) {
	const { resolved, remaining } = result;
	return (
		<div className={styles.report}>
			<p className={styles.lead} role="status">
				{resolved.length + remaining.length === 0
					? `${docId} không có cảnh báo nào đang mở.`
					: `Đã xử lý ${resolved.length} cảnh báo của ${docId}, còn lại ${remaining.length}.`}
			</p>
			<AlertSection title="Còn phải xem lại" alerts={remaining} />
			<AlertSection title="Đã xử lý" alerts={resolved} />
			{resolved.length > 0 ? (
				<p>
					<Link href="/chatbot">Kiểm tra chatbot sau khi sửa</Link>
				</p>
			) : null}
		</div>
	);
}

function AlertSection({ title, alerts }: { title: string; alerts: readonly Alert[] }) {
	if (alerts.length === 0) return null;
	return (
		<section>
			<h3>{title}</h3>
			<ul className={styles.alerts}>
				{alerts.map((alert) => (
					<li key={alert.alert_id}>
						<Verdict label={alert.label} />
						<Link href={`/?alert=${encodeURIComponent(alert.alert_id)}`}>{placeOf(alert.target)}</Link>
						<div>
							<p>{alert.hidden ? "Nội dung bị ẩn với vai đang chọn." : alert.reason}</p>
							{alert.status === "exception" && !alert.hidden ? (
								<p className={styles.note}>{exceptionNote(alert.decisions)}</p>
							) : null}
						</div>
					</li>
				))}
			</ul>
		</section>
	);
}

type PassageNote = { passage: Passage; reason: string };

const aboutTarget = ({ target, reason }: { target: Passage; reason: string }): PassageNote => ({
	passage: target,
	reason,
});

function PassageSection({ title, items }: { title: string; items: readonly PassageNote[] }) {
	if (items.length === 0) return null;
	return (
		<section>
			<h3>{title}</h3>
			<PassageList items={items} />
		</section>
	);
}

function PassageList({ items }: { items: readonly PassageNote[] }) {
	return (
		<ul className={styles.kept}>
			{items.map(({ passage, reason }, index) => (
				<li key={index}>
					{passage.quote === null ? (
						<p>
							<b translate="no">{passage.doc_id}</b>, người phụ trách: {passage.owner}
						</p>
					) : (
						<div>
							<Link href={passageHref(passage)}>{placeOf(passage)}</Link>
							<blockquote>{passage.quote}</blockquote>
						</div>
					)}
					<p>{reason}</p>
				</li>
			))}
		</ul>
	);
}
