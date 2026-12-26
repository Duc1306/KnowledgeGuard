import Link from "next/link";
import { UnreadDocuments } from "@/components/unread-documents";
import { Verdict } from "@/components/verdict";
import { auditSummaryOf, reasonsByPassage } from "@/lib/audit-summary";
import type { Alert, AuditResult, Passage, RescanResult, ScanResult, UnreadDocument } from "@/lib/contract";
import { hasNothingToCompare, missingNotes, summaryOf } from "@/lib/scan-summary";
import { exceptionNote, passageHref, placeOf } from "@/lib/wording";
import styles from "./scan-report.module.css";

const seconds = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 1 });
const usd = new Intl.NumberFormat("vi-VN", { style: "currency", currency: "USD", maximumFractionDigits: 4 });

// Quét lại vẫn trả về đoạn đã được chấp nhận là ngoại lệ. Đoạn đó không cần xem lại lần nữa.
function splitAlerts(alerts: readonly Alert[]) {
	return {
		exceptions: alerts.filter((alert) => alert.status === "exception"),
		open: alerts.filter((alert) => alert.status !== "exception"),
	};
}

/** `scanHref` là đường tới bước chọn ngày. Màn hình quét đã có bước đó ngay phía trên nên không truyền. */
export function ScanReport({ result, scanHref }: { result: ScanResult; scanHref?: string }) {
	const { exceptions, open } = splitAlerts(result.alerts);
	return (
		<div className={styles.report}>
			<div>
				<p className={styles.lead} role="status">
					{summaryOf(result, open.length, exceptions.length)}
				</p>
				<NextStep result={result} open={open.length} scanHref={scanHref} />
				<RunNote run={result} name="Lượt quét" />
			</div>
			<AlertSection title="Cần xem lại" alerts={open} />
			<UncheckedSection unread={result.unread} items={result.unchecked} />
			<PassageSection title="Cần chuẩn bị sửa" items={result.upcoming.map(aboutTarget)} />
			<AlertSection title="Đã đánh dấu ngoại lệ từ trước" alerts={exceptions} />
			{result.compatible.length > 0 ? (
				<details>
					<summary>Xem {result.compatible.length} đoạn liên quan không có cảnh báo</summary>
					<PassageList items={result.compatible.map(aboutTarget)} />
				</details>
			) : null}
		</div>
	);
}

/** Việc nên làm tiếp khi lượt quét chưa cho kết luận, hoặc khi chỉ có thay đổi sắp tới. */
function NextStep({ result, open, scanHref }: { result: ScanResult; open: number; scanHref: string | undefined }) {
	const { compared_pairs, missing_pairs, upcoming, unchecked } = result;
	const missing = missing_pairs === null ? [] : missingNotes(missing_pairs);
	const isEmpty = hasNothingToCompare(result) && open + upcoming.length === 0;
	return (
		<>
			{compared_pairs === null && scanHref !== undefined ? (
				<p>
					<Link href={scanHref}>Quét lại theo {result.doc_id}</Link>
				</p>
			) : null}
			{isEmpty ? (
				<p>
					<Link href="/kho/quet">Thêm sổ tay hoặc câu hỏi thường gặp</Link> rồi quét lại, hoặc{" "}
					{scanHref === undefined ? "chọn ngày đối chiếu khác" : <Link href={scanHref}>chọn ngày đối chiếu khác</Link>}.
					{unchecked.length > 0 ? " Lý do từng điều khoản không được quét nằm ở dưới." : null}
				</p>
			) : null}
			{missing.length > 0 ? (
				<ul className={styles.missing}>
					{missing.map((note) => (
						<li key={note}>{note}</li>
					))}
				</ul>
			) : null}
			{upcoming.length > 0 ? (
				<p>
					<Link href="/?status=upcoming">Xem việc cần chuẩn bị</Link>
				</p>
			) : null}
		</>
	);
}

/** Mỗi cảnh báo của lượt rà soát là một cặp, nên hiện cả hai vị trí. */
export function AuditReport({ result }: { result: AuditResult }) {
	const { exceptions, open } = splitAlerts(result.alerts);
	return (
		<div className={styles.report}>
			<div>
				<p className={styles.lead} role="status">
					{auditSummaryOf(result, open.length)}
				</p>
				{result.out_of_budget ? (
					<p>
						Lượt này dừng vì chạm giới hạn chi phí hoặc thời gian. Bấm <b>Rà soát toàn kho</b> lần nữa với cùng ngày để
						làm tiếp. Các cặp đã xong không tốn thêm chi phí.
					</p>
				) : null}
				<RunNote run={result} name="Lượt rà soát" />
			</div>
			<AlertSection title="Cần xem lại" alerts={open} showSource />
			<UncheckedSection unread={result.unread} items={reasonsByPassage(result.unchecked)} />
			{result.skipped.length > 0 ? (
				<section>
					<h3>Tài liệu không áp dụng vào ngày này</h3>
					<ul>
						{result.skipped.map(({ document, reason }) => (
							<li key={document.doc_id}>{reason}</li>
						))}
					</ul>
				</section>
			) : null}
			<AlertSection title="Đã đánh dấu ngoại lệ từ trước" alerts={exceptions} showSource />
			{result.compatible.length > 0 ? (
				<details>
					<summary>Xem {result.compatible.length} cặp đoạn không thấy trái nhau</summary>
					<PassageList
						items={result.compatible.map(({ source, target, reason }) => ({
							passage: target,
							reason: `So với ${placeOf(source)}. ${reason}`,
						}))}
					/>
				</details>
			) : null}
		</div>
	);
}

function RunNote({
	run,
	name,
}: {
	run: Pick<ScanResult, "judge" | "duration_ms" | "cost_usd">;
	name: "Lượt quét" | "Lượt rà soát";
}) {
	return (
		<p className={styles.soft}>
			{run.judge === "rules"
				? "Đối chiếu bằng luật viết sẵn, không dùng LLM. Câu diễn đạt tự do hoặc viết bằng tiếng Anh có thể bị bỏ sót."
				: `Đối chiếu bằng ${run.judge}.`}{" "}
			{name} chạy trong {seconds.format(run.duration_ms / 1000)} giây
			{run.cost_usd ? `, chi phí ${usd.format(run.cost_usd)}` : ""}.
		</p>
	);
}

export function RescanReport({ docId, result }: { docId: string; result: RescanResult }) {
	const { resolved, remaining, held, unread, unchecked } = result;
	const open = remaining.length + held.length;
	return (
		<div className={styles.report}>
			<p className={styles.lead} role="status">
				{resolved.length + open === 0
					? `${docId} không có cảnh báo nào đang mở.`
					: `Đã xử lý ${resolved.length} cảnh báo của ${docId}, còn lại ${open}.`}
			</p>
			{unread.length > 0 ? (
				<section>
					<h3>Có phần chưa đọc được</h3>
					<UnreadDocuments items={unread} />
				</section>
			) : null}
			<AlertSection title="Chưa đóng được vì tài liệu đọc thiếu" alerts={held} />
			<AlertSection title="Còn phải xem lại" alerts={remaining} />
			<PassageSection title="Chưa được kiểm tra" items={unchecked} />
			<AlertSection title="Đã xử lý" alerts={resolved} />
			{resolved.length > 0 ? (
				<p>
					<Link href="/chatbot">Kiểm tra chatbot sau khi sửa</Link>
				</p>
			) : null}
		</div>
	);
}

function AlertSection({
	title,
	alerts,
	showSource = false,
}: {
	title: string;
	alerts: readonly Alert[];
	showSource?: boolean;
}) {
	if (alerts.length === 0) return null;
	return (
		<section>
			<h3>{title}</h3>
			<ul className={styles.alerts}>
				{alerts.map((alert) => (
					<li key={alert.alert_id}>
						<Verdict label={alert.label} />
						<Link href={`/?alert=${encodeURIComponent(alert.alert_id)}`}>
							{showSource ? `${placeOf(alert.source)} và ${placeOf(alert.target)}` : placeOf(alert.target)}
						</Link>
						<div>
							<p>{alert.hidden ? "Bạn không được xem nội dung này." : alert.reason}</p>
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

/** Phần không đọc được của file gốc cũng là phần chưa kiểm tra. */
function UncheckedSection({ unread, items }: { unread: readonly UnreadDocument[]; items: readonly PassageNote[] }) {
	if (unread.length + items.length === 0) return null;
	return (
		<section>
			<h3>Chưa được kiểm tra</h3>
			<UnreadDocuments items={unread} />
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
