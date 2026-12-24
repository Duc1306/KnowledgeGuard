"use client";

import Link from "next/link";
import { useState } from "react";
import { DateField } from "@/components/date-field";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice, Loading, Notice } from "@/components/notice";
import { toApiError, useResource } from "@/components/use-resource";
import { api, type ApiError } from "@/lib/api";
import type { ChatAnswer, ChatRun, Stage } from "@/lib/contract";
import { formatDate, formatTime, type IsoDate } from "@/lib/dates";
import { canRun } from "@/lib/identity";
import { citedSources, isExpectedSource, readableSource, retrievalOf } from "@/lib/sources";
import { passageHref, placeOf } from "@/lib/wording";
import styles from "./chatbot-screen.module.css";

const STAGES: Record<Stage, string> = { before: "Trước khi sửa", after: "Sau khi sửa" };
const STAGE_ORDER: readonly Stage[] = ["before", "after"];

export function ChatbotScreen() {
	const identity = useIdentity();
	const page = useResource(`chat ${identity.id}`, async (signal) => {
		const [health, runs] = await Promise.all([api.health(identity, signal), api.chatRuns(identity, signal)]);
		return { health, runs };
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
				<>
					{data.health.llm_configured ? null : (
						<Notice title="Chưa cấu hình LLM, nên chatbot không trả lời">
							<p>
								Bạn vẫn xem được các đoạn chatbot sẽ đọc và nguồn mong đợi có nằm trong đó hay không. Để có câu trả
								lời, thêm khóa LLM vào cấu hình của FastAPI rồi chạy lại.
							</p>
						</Notice>
					)}
					<Runs runs={data.runs} today={data.health.today} onRun={page.reload} />
				</>
			)}
		</div>
	);
}

function Runs({ runs, today, onRun }: { runs: readonly ChatRun[]; today: IsoDate; onRun: () => void }) {
	const identity = useIdentity();
	const [asOf, setAsOf] = useState(runs[0]?.as_of ?? today);
	const [running, setRunning] = useState<Stage | null>(null);
	const [error, setError] = useState<ApiError | null>(null);
	const latest: Record<Stage, ChatRun | undefined> = {
		before: runs.find((run) => run.stage === "before"),
		after: runs.find((run) => run.stage === "after"),
	};
	const mismatch = mismatchOf(latest.before, latest.after);

	const run = async (stage: Stage) => {
		setRunning(stage);
		setError(null);
		try {
			await api.runChat(identity, asOf, stage);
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
					<p>Vai đang chọn chỉ được xem kết quả. Chọn vai HR, chủ tài liệu hoặc nhóm AI để chạy bộ câu hỏi.</p>
				)}
				{STAGE_ORDER.map((stage) => (
					<div key={stage} className={styles.stage}>
						<h2>{STAGES[stage]}</h2>
						<RunSummary run={latest[stage]} />
						{canRun(identity) ? (
							<button type="button" disabled={running !== null} onClick={() => void run(stage)}>
								{running === stage ? "Đang hỏi chatbot…" : `Chạy bộ câu hỏi ${STAGES[stage].toLowerCase()}`}
							</button>
						) : null}
					</div>
				))}
			</div>
			{error === null ? null : <ErrorNotice title="Chưa chạy được bộ câu hỏi" error={error} />}
			{mismatch === null ? null : <p>{mismatch}</p>}
			{runs.length === 0 ? (
				<Notice title="Chưa có lượt chạy nào">
					<p>
						{canRun(identity)
							? "Chạy bộ câu hỏi trước khi tải chính sách mới lên. Sau khi sửa tài liệu, chạy lại để so sánh."
							: "Kết quả sẽ hiện ở đây sau khi người có quyền chạy bộ câu hỏi."}
					</p>
				</Notice>
			) : (
				<Questions before={latest.before} after={latest.after} />
			)}
		</>
	);
}

function RunSummary({ run }: { run: ChatRun | undefined }) {
	if (run === undefined) return <p>Chưa chạy</p>;
	return (
		<p>
			Chạy lúc {formatTime(run.created_at)}, hỏi cho ngày {formatDate(run.as_of)}
			{run.model === null ? ", không có LLM" : `, model ${run.model}`}
		</p>
	);
}

/** PRD mục 7 yêu cầu giữ nguyên model và ngày, chỉ thay kho tài liệu. */
function mismatchOf(before: ChatRun | undefined, after: ChatRun | undefined): string | null {
	if (before === undefined || after === undefined) return null;
	const differences = [
		before.as_of === after.as_of ? null : "ngày hỏi",
		before.model === after.model ? null : "model",
	].filter((difference) => difference !== null);
	if (differences.length === 0) return null;
	return `Hai lượt chạy khác ${differences.join(" và ")}, nên chưa so sánh được. Chạy lại một lượt với cùng thiết lập.`;
}

function Questions({ before, after }: { before: ChatRun | undefined; after: ChatRun | undefined }) {
	const answersOf = (run: ChatRun | undefined) => new Map(run?.answers.map((answer) => [answer.id, answer]));
	const byStage = { before: answersOf(before), after: answersOf(after) };
	const hasModel = { before: before?.model != null, after: after?.model != null };
	const questions = new Map([...byStage.before, ...byStage.after]);
	return (
		<ol className={styles.rows}>
			{Array.from(questions.values(), (question) => (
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
						</dl>
					</div>
					{STAGE_ORDER.map((stage) => {
						const answer = byStage[stage].get(question.id);
						return answer === undefined ? (
							<div key={stage} className={`${styles.answer} ${styles.missing}`}>
								<p>{STAGES[stage]}: chưa chạy câu này</p>
							</div>
						) : (
							<Answer key={stage} stage={stage} answer={answer} hasModel={hasModel[stage]} />
						);
					})}
				</li>
			))}
		</ol>
	);
}

type AnswerProps = { stage: Stage; answer: ChatAnswer; hasModel: boolean };

function Answer({ stage, answer, hasModel }: AnswerProps) {
	const { expected_source: expected } = answer;
	return (
		<div className={styles.answer}>
			<h4>{STAGES[stage]}</h4>
			{hasModel ? (
				<>
					<Reply answer={answer} />
					<SourceCheck answer={answer} />
				</>
			) : (
				<div>
					<p className={styles.text}>{retrievalText(answer)}</p>
					<p className={styles.soft}>Không có câu trả lời</p>
				</div>
			)}
			<div>
				<p className={styles.soft}>Đoạn chatbot đã đọc, theo thứ tự liên quan</p>
				<ol className={styles.retrieved}>
					{answer.retrieved.map((passage, index) =>
						passage.quote === null ? (
							<li key={index} className={styles.concealed}>
								<span translate="no">{passage.doc_id}</span>, nội dung bị ẩn với vai đang chọn
							</li>
						) : (
							<li key={index}>
								<details>
									<summary>
										<span translate="no">{placeOf(passage)}</span>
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
			</div>
		</div>
	);
}

function Reply({ answer: { answer, error, hidden } }: { answer: ChatAnswer }) {
	if (hidden) return <p>Câu trả lời bị ẩn, vì chatbot đã đọc tài liệu mà vai đang chọn không được xem.</p>;
	if (answer !== null) return <p className={styles.text}>{answer}</p>;
	if (error !== null) return <p className={styles.wrong}>Câu này bị lỗi. {error}</p>;
	return <p className={styles.soft}>Không có câu trả lời</p>;
}

const RETRIEVAL = {
	found: "Nguồn mong đợi có trong các đoạn đã đọc",
	missing: "Nguồn mong đợi không có trong các đoạn đã đọc",
	unknown: "Chưa rõ nguồn mong đợi có được đọc hay không, vì có đoạn bị ẩn với vai đang chọn",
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
