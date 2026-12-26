import Link from "next/link";
import { PassageName } from "@/components/passage-name";
import { UnreadDocuments } from "@/components/unread-documents";
import { Verdict } from "@/components/verdict";
import { auditSummaryOf, reasonsByPassage } from "@/lib/audit-summary";
import type { Alert, AuditResult, Passage, RescanResult, ScanResult, UnreadDocument } from "@/lib/contract";
import { hasNothingToCompare, missingNotes, summaryOf } from "@/lib/scan-summary";
import { exceptionNote, passageHref, placeOf, versionHref } from "@/lib/wording";
import { Foldable } from "./foldable";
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

/**
 * Thứ tự cố định: kết luận, việc cần làm, phần chưa kiểm tra, rồi phần không cần làm gì được gập lại. `scanHref` là đường
 * tới bước chọn ngày. Màn hình quét đã có bước đó ngay phía trên nên không truyền.
 */
export function ScanReport({ result, scanHref }: { result: ScanResult; scanHref?: string }) {
	const { doc_id, compared_pairs, missing_pairs, upcoming, unchecked, compatible } = result;
	const { exceptions, open } = splitAlerts(result.alerts);
	const [first] = open;
	const missing = missing_pairs === null ? [] : missingNotes(missing_pairs);
	const isEmpty = hasNothingToCompare(result) && open.length + upcoming.length === 0;
	return (
		<div className={styles.report}>
			<div className={styles.summary}>
				<Summary sentences={summaryOf(result, open.length, exceptions.length)} />
				{missing.length > 0 ? (
					<ul className={styles.missing}>
						{missing.map((note) => (
							<li key={note}>{note}</li>
						))}
					</ul>
				) : null}
				{isEmpty ? (
					<p>
						Thêm tài liệu rồi quét lại, hoặc{" "}
						{scanHref === undefined ? "chọn ngày đối chiếu khác" : <Link href={scanHref}>chọn ngày đối chiếu khác</Link>}.
						{unchecked.length > 0 ? " Lý do từng điều khoản không được quét nằm ở dưới." : null}
					</p>
				) : null}
				<JudgeNote judge={result.judge} />
				<Actions
					items={[
						first === undefined ? null : ["Mở đoạn đầu tiên cần xem lại", alertHref(first)],
						upcoming.length === 0 ? null : ["Xem việc cần chuẩn bị", "/?status=upcoming"],
						first === undefined ? readGap(result.unread) : null,
						compared_pairs !== null || scanHref === undefined ? null : [`Quét lại theo ${doc_id}`, scanHref],
						isEmpty ? ["Thêm sổ tay hoặc câu hỏi thường gặp", "/kho/quet"] : null,
					]}
				/>
			</div>
			<AlertSection title="Cần xem lại" alerts={open} />
			<PassageSection title="Cần chuẩn bị sửa" items={upcoming.map(aboutTarget)} />
			<UncheckedSection unread={result.unread} items={unchecked} />
			<Exceptions alerts={exceptions} />
			{compatible.length > 0 ? (
				<details>
					<summary>Xem {compatible.length} đoạn liên quan không có cảnh báo</summary>
					<PassageList items={compatible.map(aboutTarget)} />
				</details>
			) : null}
			<RunTime run={result} name="Lượt quét" />
		</div>
	);
}

/** Câu đầu là kết luận nên đứng riêng. Các câu sau nói kết luận đó dựa trên những gì đã đối chiếu. */
function Summary({ sentences: [lead, ...rest] }: { sentences: readonly string[] }) {
	return (
		<div role="status">
			<p className={styles.lead}>{lead}</p>
			{rest.length === 0 ? null : <p>{rest.join(" ")}</p>}
		</div>
	);
}

type Action = readonly [text: string, href: string];

/** Không có cảnh báo nào để mở thì phần chưa đọc được là chỗ cần người xem trước. */
function readGap(unread: readonly UnreadDocument[]): Action | null {
	const gap = unread.find(({ document }) => document.readable)?.document;
	return gap === undefined ? null : ["Xem phần chưa đọc được", versionHref(gap.doc_id, gap.version)];
}

/** Việc nên làm tiếp. Chỉ việc đầu tiên là nút chính. */
function Actions({ items }: { items: readonly (Action | null)[] }) {
	const actions = items.filter((item) => item !== null);
	if (actions.length === 0) return null;
	return (
		<p className={styles.actions}>
			{actions.map(([text, href], index) => (
				<Link key={href} href={href} data-button={index === 0 ? "primary" : ""}>
					{text}
				</Link>
			))}
		</p>
	);
}

/** Mỗi cảnh báo của lượt rà soát là một cặp, nên hiện cả hai vị trí. */
export function AuditReport({ result }: { result: AuditResult }) {
	const { exceptions, open } = splitAlerts(result.alerts);
	const [first] = open;
	return (
		<div className={styles.report}>
			<div className={styles.summary}>
				<Summary sentences={auditSummaryOf(result, open.length)} />
				{result.out_of_budget ? (
					<p>
						Lượt này dừng vì chạm giới hạn chi phí hoặc thời gian. Bấm <b>Rà soát toàn kho</b> lần nữa với cùng ngày để
						làm tiếp. Các cặp đã xong không tốn thêm chi phí.
					</p>
				) : null}
				<JudgeNote judge={result.judge} />
				<Actions
					items={[first === undefined ? readGap(result.unread) : ["Mở cặp đầu tiên cần xem lại", alertHref(first)]]}
				/>
			</div>
			<AlertSection title="Cần xem lại" alerts={open} showSource />
			<UncheckedSection unread={result.unread} items={reasonsByPassage(result.unchecked)} />
			{result.skipped.length > 0 ? (
				<details>
					<summary>Xem {result.skipped.length} tài liệu không được xét vì không áp dụng vào ngày này</summary>
					<ul>
						{result.skipped.map(({ document, reason }) => (
							<li key={document.doc_id}>{reason}</li>
						))}
					</ul>
				</details>
			) : null}
			<Exceptions alerts={exceptions} showSource />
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
			<RunTime run={result} name="Lượt rà soát" />
		</div>
	);
}

/** Đứng cạnh kết luận, vì cách đối chiếu quyết định những gì có thể bị bỏ sót. */
function JudgeNote({ judge }: Pick<ScanResult, "judge">) {
	return (
		<p className={styles.soft}>
			{judge === "rules"
				? "Đối chiếu bằng luật viết sẵn, không dùng LLM. Câu diễn đạt tự do hoặc viết bằng tiếng Anh có thể bị bỏ sót."
				: `Đối chiếu bằng ${judge}.`}
		</p>
	);
}

type RunTimeProps = { run: Pick<ScanResult, "duration_ms" | "cost_usd">; name: "Lượt quét" | "Lượt rà soát" };

function RunTime({ run, name }: RunTimeProps) {
	return (
		<p className={styles.soft}>
			{name} chạy trong {seconds.format(run.duration_ms / 1000)} giây
			{run.cost_usd ? `, chi phí ${usd.format(run.cost_usd)}` : ""}.
		</p>
	);
}

export function RescanReport({ docId, result }: { docId: string; result: RescanResult }) {
	const { resolved, remaining, held, unread, unchecked } = result;
	const open = remaining.length + held.length;
	const [first] = remaining;
	return (
		<div className={styles.report}>
			<div className={styles.summary}>
				<Summary
					sentences={[
						resolved.length + open === 0
							? `${docId} không có cảnh báo nào đang mở.`
							: `Đã xử lý ${resolved.length} cảnh báo của ${docId}, còn lại ${open}.`,
					]}
				/>
				<Actions
					items={[
						first === undefined ? readGap(unread) : ["Mở cảnh báo đầu tiên còn lại", alertHref(first)],
						resolved.length === 0 ? null : ["Kiểm tra chatbot sau khi sửa", "/chatbot"],
					]}
				/>
			</div>
			<AlertSection title="Còn phải xem lại" alerts={remaining} />
			<AlertSection title="Chưa đóng được vì tài liệu đọc thiếu" alerts={held} />
			{unread.length > 0 ? (
				<section>
					<h3>Có phần chưa đọc được</h3>
					<UnreadDocuments items={unread} />
				</section>
			) : null}
			<PassageSection title="Chưa được kiểm tra" items={unchecked} />
			<AlertSection title="Đã xử lý" alerts={resolved} />
		</div>
	);
}

/** `showSource` nêu cả hai đoạn, vì mỗi cảnh báo của lượt rà soát là một cặp. */
type AlertListProps = { alerts: readonly Alert[]; showSource?: boolean };

function AlertSection({ title, ...list }: AlertListProps & { title: string }) {
	if (list.alerts.length === 0) return null;
	return (
		<section>
			<h3>{title}</h3>
			<AlertList {...list} />
		</section>
	);
}

function Exceptions(list: AlertListProps) {
	if (list.alerts.length === 0) return null;
	return (
		<details>
			<summary>Xem {list.alerts.length} ngoại lệ đã đánh dấu từ trước</summary>
			<AlertList {...list} />
		</details>
	);
}

function AlertList({ alerts, showSource = false }: AlertListProps) {
	return (
		<ul className={styles.alerts}>
			{alerts.map((alert) => (
				<li key={alert.alert_id}>
					<Verdict label={alert.label} />
					<div>
						<Link href={alertHref(alert)}>
							{showSource ? <PairName alert={alert} /> : alert.hidden ? placeOf(alert.target) : <PassageName passage={alert.target} />}
						</Link>
						<p>{alert.hidden ? "Bạn không được xem nội dung này." : alert.reason}</p>
						{alert.status === "exception" && !alert.hidden ? (
							<p className={styles.note}>{exceptionNote(alert.decisions)}</p>
						) : null}
					</div>
				</li>
			))}
		</ul>
	);
}

/** Hai tên tài liệu ở trên, hai vị trí đứng liền nhau ở dòng dưới. */
function PairName({ alert }: { alert: Alert }) {
	const places = `${placeOf(alert.source)} và ${placeOf(alert.target)}`;
	if (alert.hidden) return places;
	return (
		<>
			{alert.source.title} và {alert.target.title}{" "}
			<span className={styles.places} translate="no">
				{places}
			</span>
		</>
	);
}

const alertHref = ({ alert_id }: Alert) => `/?alert=${encodeURIComponent(alert_id)}`;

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
			<Foldable count={items.length} summary={`Xem ${items.length} đoạn chưa được kiểm tra và lý do`}>
				<PassageList items={items} />
			</Foldable>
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
							<Link href={passageHref(passage)}>
								<PassageName passage={passage} />
							</Link>
							<blockquote>{passage.quote}</blockquote>
						</div>
					)}
					<p>{reason}</p>
				</li>
			))}
		</ul>
	);
}
