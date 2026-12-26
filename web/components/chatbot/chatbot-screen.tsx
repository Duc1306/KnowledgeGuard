"use client";

import Link from "next/link";
import { useState, type ReactNode } from "react";
import { DateField } from "@/components/date-field";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice, Loading, Notice } from "@/components/notice";
import { PassageName } from "@/components/passage-name";
import { toApiError, useResource } from "@/components/use-resource";
import { api, type ApiError } from "@/lib/api";
import {
	CHANGES,
	changesBetween,
	changeSummary,
	differentSetup,
	libraryChanges,
	outcomeText,
	runSummary,
	sourceText,
	splitTechnical,
	unknownSetup,
	type Change,
} from "@/lib/chat-compare";
import type { ChatAnswer, ChatRun, ChatTarget, Health, Outcome, Stage, SyncTask, TargetKind } from "@/lib/contract";
import { formatDate, formatTime, type IsoDate } from "@/lib/dates";
import { canRun, viewOnlyNote } from "@/lib/identity";
import { citedSources, isExpectedSource, readableSource, retrievalOf } from "@/lib/sources";
import { passageHref, placeOf } from "@/lib/wording";
import styles from "./chatbot-screen.module.css";
import { Review } from "./review-form";
import { SyncTasks } from "./sync-tasks";

const STAGES: Record<Stage, string> = { before: "Trước khi sửa", after: "Sau khi sửa" };
const STAGE_ORDER: readonly Stage[] = ["before", "after"];

export function ChatbotScreen() {
	const identity = useIdentity();
	const page = useResource(`chat ${identity.id}`, async (signal) => {
		const [health, runs, targets, tasks] = await Promise.all([
			api.health(identity, signal),
			api.chatRuns(identity, signal),
			api.chatTargets(identity, signal),
			api.syncTasks(identity, signal),
		]);
		return { health, runs, targets, tasks };
	});
	const data = page.data ?? page.last;

	return (
		<div className={styles.screen}>
			<div className={styles.intro}>
				<h1>Kiểm tra chatbot</h1>
				<p>Chạy cùng bộ câu hỏi trước và sau khi sửa tài liệu, rồi xem chatbot còn dùng nguồn cũ hay không.</p>
			</div>
			{page.error !== null ? (
				<ErrorNotice title="Chưa mở được kết quả kiểm tra" error={page.error} onRetry={page.reload} />
			) : data === null ? (
				<Loading>Đang mở kết quả kiểm tra…</Loading>
			) : (
				<Targets {...data} onRun={page.reload} />
			)}
		</div>
	);
}

type TargetsProps = {
	health: Health;
	runs: readonly ChatRun[];
	targets: readonly ChatTarget[];
	tasks: readonly SyncTask[];
	onRun: () => void;
};

function Targets({ health, runs, targets, tasks, onRun }: TargetsProps) {
	const [picked, setPicked] = useState<TargetKind | null>(null);
	// Chưa chọn thì mở chatbot vừa được kiểm tra gần nhất.
	const recent = targets.find(({ kind }) => kind === runs[0]?.target) ?? targets.at(-1);
	const target = targets.find(({ kind }) => kind === picked) ?? recent;
	if (target === undefined) return null;
	return (
		<>
			{targets.length < 2 ? null : (
				<div className={styles.target}>
					<label htmlFor="chat-target">Chatbot được kiểm tra</label>
					<select
						id="chat-target"
						value={target.kind}
						onChange={(event) =>
							setPicked(targets.find(({ kind }) => kind === event.target.value)?.kind ?? null)
						}
					>
						{targets.map(({ kind, name }) => (
							<option key={kind} value={kind}>
								{name}
							</option>
						))}
					</select>
				</div>
			)}
			{target.kind === "sample" ? <SampleNotice health={health} /> : null}
			{target.problem === null ? null : (
				<Notice title="Chưa hỏi được chatbot này">
					<Problem text={target.problem} />
				</Notice>
			)}
			<SyncTasks tasks={tasks} onWaived={onRun} />
			<Runs
				key={target.kind}
				runs={runs.filter((run) => run.target === target.kind)}
				target={target}
				today={health.today}
				onRun={onRun}
			/>
		</>
	);
}

function SampleNotice({ health }: { health: Health }) {
	if (!health.outbound) {
		return (
			<Notice title="Việc gửi nội dung ra ngoài đang tắt, nên chatbot không trả lời">
				<p>
					Bạn vẫn xem được các đoạn chatbot sẽ đọc. Muốn có câu trả lời, nhờ người quản trị bật việc gửi, nếu công ty cho
					phép gửi tài liệu tới nhà cung cấp LLM.
				</p>
				<Technical>
					<p>
						Bật <code>KG_OUTBOUND</code> trong cấu hình của máy chủ rồi chạy lại.
					</p>
				</Technical>
			</Notice>
		);
	}
	return health.llm_configured ? null : (
		<Notice title="Chưa cấu hình LLM, nên chatbot không trả lời">
			<p>
				Bạn vẫn xem được các đoạn chatbot sẽ đọc và nguồn mong đợi có nằm trong đó hay không. Muốn có câu trả lời, nhờ
				người quản trị nối LLM.
			</p>
			<Technical>
				<p>Thêm khóa LLM vào cấu hình của FastAPI rồi chạy lại.</p>
			</Technical>
		</Notice>
	);
}

/** Phần chỉ người quản trị hoặc đội chatbot cần. */
function Technical({ children }: { children: ReactNode }) {
	return (
		<details className={styles.technical}>
			<summary>Chi tiết kỹ thuật</summary>
			{children}
		</details>
	);
}

/** Lỗi do API báo. Tên biến cấu hình được gập lại, không bị bỏ đi. */
function Problem({ text }: { text: string }) {
	const { plain, technical } = splitTechnical(text);
	return (
		<>
			{plain === "" ? null : <p>{plain}</p>}
			{technical === "" ? null : (
				<>
					<p>Nhờ người quản trị xem phần dưới để xử lý.</p>
					<Technical>
						<p>{technical}</p>
					</Technical>
				</>
			)}
		</>
	);
}

type RunsProps = { runs: readonly ChatRun[]; target: ChatTarget; today: IsoDate; onRun: () => void };

function Runs({ runs, target, today, onRun }: RunsProps) {
	const identity = useIdentity();
	const [asOf, setAsOf] = useState(runs[0]?.as_of ?? today);
	const [running, setRunning] = useState<Stage | null>(null);
	const [error, setError] = useState<ApiError | null>(null);
	const latest: Record<Stage, ChatRun | undefined> = {
		before: runs.find((run) => run.stage === "before"),
		after: runs.find((run) => run.stage === "after"),
	};
	// Lượt nên chạy tiếp. Đủ hai lượt rồi thì việc chính là đọc kết quả.
	const next = STAGE_ORDER.find((stage) => latest[stage] === undefined);

	const run = async (stage: Stage) => {
		setRunning(stage);
		setError(null);
		try {
			await api.runChat(identity, asOf, stage, target.kind);
			onRun();
		} catch (cause) {
			setError(toApiError(cause));
		} finally {
			setRunning(null);
		}
	};

	return (
		<>
			<div className={styles.head}>
				{canRun(identity) ? (
					<DateField label="Hỏi như đang ở ngày" value={asOf} onChange={setAsOf} />
				) : (
					<p>{viewOnlyNote(identity, "HR, chủ tài liệu hoặc nhóm AI", "chạy bộ câu hỏi")}</p>
				)}
				{STAGE_ORDER.map((stage) => (
					<div key={stage} className={styles.stage}>
						<h2>{STAGES[stage]}</h2>
						<RunSummary run={latest[stage]} />
						{canRun(identity) ? (
							<button
								type="button"
								data-primary={stage === next ? "" : undefined}
								disabled={running !== null || target.problem !== null}
								onClick={() => void run(stage)}
							>
								{running === stage ? "Đang hỏi chatbot…" : `Chạy bộ câu hỏi ${STAGES[stage].toLowerCase()}`}
							</button>
						) : null}
						<Setup run={latest[stage]} />
					</div>
				))}
			</div>
			{error === null ? null : <ErrorNotice title="Chưa chạy được bộ câu hỏi" error={error} />}
			<Comparison before={latest.before} after={latest.after} />
			{runs.length === 0 ? (
				<Notice title="Chưa có lượt chạy nào">
					<p>
						{canRun(identity)
							? "Chạy bộ câu hỏi trước khi tải chính sách mới lên. Sau khi sửa tài liệu, chạy lại để so sánh."
							: "Kết quả sẽ hiện ở đây sau khi người có quyền chạy bộ câu hỏi."}
					</p>
				</Notice>
			) : (
				<Questions before={latest.before} after={latest.after} onReviewed={onRun} />
			)}
		</>
	);
}

function RunSummary({ run }: { run: ChatRun | undefined }) {
	if (run === undefined) return <p className={styles.soft}>Chưa chạy</p>;
	return (
		<>
			<p>{runSummary(run)}</p>
			<p className={styles.soft}>
				Chạy lúc {formatTime(run.created_at)}, hỏi cho ngày {formatDate(run.as_of)}
			</p>
		</>
	);
}

function Setup({ run }: { run: ChatRun | undefined }) {
	if (run === undefined) return null;
	const rows = [
		["Lần chạy", String(run.run_number)],
		["Mô hình trả lời", run.model ?? (run.target === "sample" ? "không có LLM" : null)],
		["Bộ hướng dẫn (prompt)", run.prompt_version],
		["Cách tìm tài liệu (truy xuất)", run.retrieval],
		["Dữ liệu chatbot tìm kiếm (chỉ mục)", run.index_version],
		["Kho lúc chạy", run.library.length === 0 ? null : `${run.library.length} tài liệu đang áp dụng`],
	] as const;
	return (
		<Technical>
			<dl className={styles.setup}>
				{rows.map(([name, value]) => (
					<div key={name}>
						<dt>{name}</dt>
						<dd>{value ?? "không rõ"}</dd>
					</div>
				))}
			</dl>
		</Technical>
	);
}

/** Hai lượt khác thiết lập thì không báo tốt lên hay giảm, vì khác biệt có thể do thiết lập. */
function Comparison({ before, after }: { before: ChatRun | undefined; after: ChatRun | undefined }) {
	if (before === undefined || after === undefined) return null;
	const different = differentSetup(before, after);
	if (different.length > 0) {
		return (
			<p>
				Hai lượt chạy khác {different.join(", ")}, nên chưa so sánh được. Chạy lại một lượt với cùng thiết lập.
			</p>
		);
	}
	const unknown = unknownSetup(before, after);
	const library = libraryChanges(before, after);
	return (
		<div className={styles.comparison}>
			<h2>So với trước khi sửa: {changeSummary(changesBetween(before, after).values())}</h2>
			{library === null ? null : (
				<p>{library.length === 0 ? "Kho tài liệu không đổi giữa hai lượt." : `Kho đã đổi: ${library.join("; ")}.`}</p>
			)}
			{unknown.length === 0 ? null : (
				<p className={styles.soft}>Chatbot không cho biết {unknown.join(", ")}, nên chưa chắc hai lượt cùng thiết lập.</p>
			)}
		</div>
	);
}

type QuestionsProps = { before: ChatRun | undefined; after: ChatRun | undefined; onReviewed: () => void };

function Questions({ before, after, onReviewed }: QuestionsProps) {
	const answersOf = (run: ChatRun | undefined) => new Map(run?.answers.map((answer) => [answer.id, answer]));
	const byStage = { before: answersOf(before), after: answersOf(after) };
	const runOf = { before, after };
	const isComparable = before !== undefined && after !== undefined && differentSetup(before, after).length === 0;
	const changes = isComparable ? changesBetween(before, after) : new Map<string, Change>();
	const questions = new Map([...byStage.before, ...byStage.after]);
	return (
		<ol className={styles.rows}>
			{Array.from(questions.values(), (question) => {
				const change = changes.get(question.id);
				return (
					<li key={question.id} className={styles.row}>
						<div className={styles.question}>
							<h3>{question.question}</h3>
							<dl>
								<div>
									<dt>Đáp án mong đợi</dt>
									<dd>{question.expected}</dd>
								</div>
								<div>
									<dt>Nguồn mong đợi</dt>
									<dd>
										{question.expected_source === null
											? "Không có, chatbot cần hỏi lại"
											: readableSource(question.expected_source)}
									</dd>
								</div>
								{change === undefined ? null : (
									<div>
										<dt>So với trước khi sửa</dt>
										<dd className={change === "worse" ? styles.wrong : change === "better" ? styles.right : undefined}>
											{CHANGES[change]}
										</dd>
									</div>
								)}
							</dl>
						</div>
						{STAGE_ORDER.map((stage) => {
							const answer = byStage[stage].get(question.id);
							const run = runOf[stage];
							return answer === undefined || run === undefined ? (
								<div key={stage} className={`${styles.answer} ${styles.missing}`}>
									<p>{STAGES[stage]}: chưa chạy câu này</p>
								</div>
							) : (
								<Answer key={stage} run={run} answer={answer} onReviewed={onReviewed} />
							);
						})}
					</li>
				);
			})}
		</ol>
	);
}

type AnswerProps = { run: ChatRun; answer: ChatAnswer; onReviewed: () => void };

function Answer({ run, answer, onReviewed }: AnswerProps) {
	const { expected_source: expected } = answer;
	const isSample = run.target === "sample";
	const retrieval = retrievalText(answer);
	return (
		<div className={styles.answer}>
			<h4>
				{STAGES[run.stage]}
				<span className="visuallyHidden">: </span>
				<b data-tone={TONES[answer.outcome]}>{outcomeText(answer)}</b>
			</h4>
			{!isSample || run.model !== null ? (
				<>
					<Reply answer={answer} />
					{answer.reason === "" ? null : <p>{answer.reason}</p>}
					{isSample ? <SourceCheck answer={answer} /> : <Sources answer={answer} />}
					<Review key={answer.reviews.length} runId={run.run_id} answer={answer} onReviewed={onReviewed} />
				</>
			) : retrieval === null ? null : (
				<p>{retrieval}</p>
			)}
			<details hidden={answer.retrieved.length === 0}>
				<summary>
					Xem {answer.retrieved.length}{" "}
					{isSample ? "đoạn chatbot đã đọc, theo thứ tự liên quan" : "đoạn chatbot khai đã dùng, theo kho hiện có"}
				</summary>
				<ol className={styles.retrieved}>
					{answer.retrieved.map((passage, index) =>
						passage.quote === null ? (
							<li key={index} className={styles.concealed}>
								<span translate="no">{passage.doc_id}</span>, bạn không được xem nội dung
							</li>
						) : (
							<li key={index}>
								<details>
									<summary>
										<PassageName passage={passage} />
										{passage.status === "archived" ? ", bản lưu trữ" : null}
										{expected !== null && isExpectedSource(passage, expected) ? <b>, nguồn mong đợi</b> : null}
									</summary>
									<blockquote>{passage.quote}</blockquote>
									<Link href={passageHref(passage)}>Mở trong tài liệu</Link>
								</details>
							</li>
						),
					)}
				</ol>
			</details>
			{answer.withheld.length === 0 ? null : (
				<div>
					<p className={styles.soft}>Chưa kiểm tra, vì đoạn không được gửi cho LLM</p>
					<ul className={styles.retrieved}>
						{answer.withheld.map(({ passage, reason }, index) => (
							<li key={index}>
								<span translate="no">{placeOf(passage)}</span>: {reason}
							</li>
						))}
					</ul>
				</div>
			)}
		</div>
	);
}

const TONES: Record<Outcome, "right" | "old" | "wrong" | "person" | undefined> = {
	correct: "right",
	index_outdated: "old",
	source_missing: "wrong",
	wrong_answer: "wrong",
	needs_review: "person",
	unchecked: undefined,
	error: undefined,
};

/** Chatbot đích có thể dẫn cả nguồn không có trong kho, nên hiện đúng những gì nó khai. */
function Sources({ answer: { answer, hidden, sources } }: { answer: ChatAnswer }) {
	if (hidden || answer === null) return null;
	return (
		<p className={styles.soft}>
			{sources.length === 0 ? "Không dẫn nguồn nào" : `Dẫn ${[...new Set(sources.map(sourceText))].join("; ")}`}
		</p>
	);
}

function Reply({ answer: { answer, error, hidden, outcome } }: { answer: ChatAnswer }) {
	if (hidden) return <p>Câu trả lời bị ẩn, vì chatbot đã đọc tài liệu mà bạn không được xem.</p>;
	if (answer !== null) return <p className={styles.text}>{answer}</p>;
	if (error === null) return null;
	return (
		<div className={styles.problem}>
			{outcome === "error" ? <p className={styles.wrong}>Câu này bị lỗi.</p> : null}
			<Problem text={error} />
		</div>
	);
}

const RETRIEVAL = {
	found: "Nguồn mong đợi có trong các đoạn đã đọc",
	missing: "Nguồn mong đợi không có trong các đoạn đã đọc",
	unknown: "Chưa rõ nguồn mong đợi có được đọc hay không, vì có đoạn bạn không được xem",
};

function retrievalText(answer: ChatAnswer): string | null {
	return answer.expected_source === null ? null : RETRIEVAL[retrievalOf(answer, answer.expected_source)];
}

function SourceCheck({ answer }: { answer: ChatAnswer }) {
	const cited = citedSources(answer).join("; ");
	if (answer.source_correct !== null) {
		return (
			<p>
				<span className={answer.source_correct ? styles.right : styles.wrong}>
					{answer.source_correct ? "Đúng nguồn" : "Sai nguồn"}
				</span>
				{cited === "" ? ", không dẫn nguồn nào" : `, dẫn ${cited}`}
			</p>
		);
	}
	const retrieval = retrievalText(answer);
	if (retrieval !== null) return <p>{retrieval}</p>;
	return cited === "" ? null : <p>Dẫn {cited}</p>;
}
