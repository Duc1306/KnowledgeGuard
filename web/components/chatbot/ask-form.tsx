"use client";

import Link from "next/link";
import { useId, useState, type FormEvent } from "react";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice } from "@/components/notice";
import { PassageName } from "@/components/passage-name";
import { toApiError } from "@/components/use-resource";
import { api, type ApiError } from "@/lib/api";
import type { ChatReply } from "@/lib/contract";
import { formatDate, type IsoDate } from "@/lib/dates";
import { canRun } from "@/lib/identity";
import { passageHref, placeOf } from "@/lib/wording";
import styles from "./chatbot-screen.module.css";
import { PassageList } from "./passage-list";
import { Problem } from "./problem";

const MAX_LENGTH = 500;

/** Hỏi chatbot mẫu một câu tự do. Không có đáp án mong đợi nên không chấm đúng sai và không lưu. */
export function AskForm({ today }: { today: IsoDate }) {
	const identity = useIdentity();
	const id = useId();
	const [question, setQuestion] = useState("");
	const [asking, setAsking] = useState(false);
	const [reply, setReply] = useState<ChatReply | null>(null);
	const [error, setError] = useState<ApiError | null>(null);

	const ask = async (event: FormEvent) => {
		event.preventDefault();
		setAsking(true);
		setError(null);
		setReply(null);
		try {
			setReply(await api.askChat(identity, question.trim()));
		} catch (cause) {
			setError(toApiError(cause));
		} finally {
			setAsking(false);
		}
	};

	return (
		<section className={styles.ask} aria-labelledby={`${id}-title`}>
			<h2 id={`${id}-title`}>Hỏi thử một câu</h2>
			<form onSubmit={(event) => void ask(event)}>
				<label htmlFor={id}>Câu hỏi về quy định của công ty</label>
				<div className={styles.askLine}>
					<input
						id={id}
						type="text"
						autoComplete="off"
						maxLength={MAX_LENGTH}
						aria-describedby={`${id}-hint`}
						value={question}
						onChange={(event) => setQuestion(event.target.value)}
					/>
					<button
						type="submit"
						data-primary={canRun(identity) ? undefined : ""}
						disabled={asking || question.trim() === ""}
					>
						{asking ? "Đang hỏi chatbot…" : "Hỏi chatbot"}
					</button>
				</div>
				<p id={`${id}-hint`} className={styles.soft}>
					Chatbot mẫu chỉ đọc tài liệu bạn được xem, theo quy định áp dụng ngày {formatDate(today)}. Muốn hỏi cho ngày
					khác, ghi ngày đó vào câu hỏi. Câu hỏi không được lưu lại.
				</p>
			</form>
			<div aria-live="polite">{reply === null ? null : <Reply reply={reply} />}</div>
			{error === null ? null : <ErrorNotice title="Chưa hỏi được chatbot" error={error} />}
		</section>
	);
}

function Reply({ reply }: { reply: ChatReply }) {
	const { question, as_of, answer, error, retrieved, withheld } = reply;
	return (
		<div className={styles.answer}>
			<h3>{question}</h3>
			{answer === null ? null : (
				<>
					<p className={styles.text}>{answer}</p>
					<Cited reply={reply} />
				</>
			)}
			{error === null ? null : <Problem text={error} />}
			<p className={styles.soft}>Theo tài liệu áp dụng ngày {formatDate(as_of)}.</p>
			{retrieved.length === 0 ? (
				<p>Không tìm thấy đoạn nào liên quan trong các tài liệu bạn được xem.</p>
			) : (
				<details>
					<summary>
						{answer === null
							? `Xem ${retrieved.length} đoạn liên quan tìm được`
							: `Xem ${retrieved.length} đoạn chatbot đã đọc`}
					</summary>
					<PassageList passages={retrieved} />
				</details>
			)}
			{withheld.length === 0 ? null : (
				<div>
					<p className={styles.soft}>Câu trả lời chưa xét các đoạn này, vì chúng không được gửi cho LLM</p>
					<ul className={styles.retrieved}>
						{withheld.map(({ passage, reason }, index) => (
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

function Cited({ reply: { cited, doubted, retrieved } }: { reply: ChatReply }) {
	const sources = retrieved.flatMap((passage) =>
		passage.quote !== null && cited.includes(passage.chunk_id) ? [passage] : [],
	);
	if (sources.length === 0) return <p>Chatbot không dẫn nguồn nào, nên đừng coi câu này là quy định.</p>;
	return (
		<div>
			<p>Chatbot có thể trả lời sai. Mở nguồn để kiểm tra trước khi làm theo:</p>
			<ul className={styles.sources}>
				{sources.map((passage) => (
					<li key={passage.chunk_id}>
						<Link href={passageHref(passage)}>
							<PassageName passage={passage} />
						</Link>
						{doubted.includes(passage.chunk_id) ? (
							<p className={styles.doubted}>Đoạn này đang có cảnh báo chưa xử lý, nên có thể không còn đúng.</p>
						) : null}
					</li>
				))}
			</ul>
		</div>
	);
}
