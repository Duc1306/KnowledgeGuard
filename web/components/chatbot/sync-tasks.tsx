import { useId, useState, type FormEvent } from "react";
import { useIdentity } from "@/components/identity-context";
import { toApiError } from "@/components/use-resource";
import { api } from "@/lib/api";
import { GAPS } from "@/lib/chat-compare";
import type { MissingQuestion, SyncTask } from "@/lib/contract";
import { formatDate, formatTime } from "@/lib/dates";
import styles from "./chatbot-screen.module.css";

type SyncTasksProps = { tasks: readonly SyncTask[]; onWaived: () => void };

/** Việc cập nhật chỉ mục của chatbot đích. Cảnh báo tài liệu đã đóng vẫn giữ nguyên trạng thái. */
export function SyncTasks({ tasks, onWaived }: SyncTasksProps) {
	if (tasks.length === 0) return null;
	const open = tasks.filter((task) => task.closed_at === null);
	const closed = tasks.filter((task) => task.closed_at !== null);
	return (
		<section className={styles.tasks} aria-labelledby="sync-tasks">
			<h2 id="sync-tasks">Việc đồng bộ chatbot</h2>
			{open.length === 0 ? (
				<p>Không còn việc nào đang mở.</p>
			) : (
				<>
					<p>
						Nhờ đội chatbot cập nhật dữ liệu tìm kiếm (chỉ mục), rồi chạy lại bộ câu hỏi với ngày hỏi từ{" "}
						{formatDate(latestDay(open))} trở đi. Việc đóng khi mọi câu dưới đây đều được hỏi lại, dẫn đúng nguồn và có
						người xác nhận câu trả lời đúng.
					</p>
					<ul className={styles.taskList}>
						{open.map((task) => (
							<li key={task.id}>
								<p>
									<b translate="no">{task.target}</b> còn dùng bản cũ của <b translate="no">{task.doc_id}</b>
								</p>
								<p className={styles.soft}>
									Mở lúc {formatTime(task.opened_at)}
									{task.questions.length === 0 ? null : `, ở câu ${task.questions.join(", ")}`}
								</p>
								<ul className={styles.missingList}>
									{task.missing.map((question) => (
										<Missing key={question.key} taskId={task.id} question={question} onWaived={onWaived} />
									))}
									{task.missing_elsewhere === 0 ? null : (
										<li>Còn thiếu {task.missing_elsewhere} câu về tài liệu của phòng ban khác.</li>
									)}
								</ul>
								<Waivers task={task} />
							</li>
						))}
					</ul>
					<p className={styles.soft}>Cảnh báo tài liệu không bị mở lại.</p>
				</>
			)}
			{closed.length === 0 ? null : (
				<details>
					<summary>Xem {closed.length} việc đã đóng</summary>
					<ul className={styles.taskList}>
						{closed.map((task) => (
							<li key={task.id}>
								<p className={styles.soft}>
									<span translate="no">
										{task.target}, {task.doc_id}
									</span>
									{task.closed_at === null
										? null
										: task.closed_unconfirmed
											? `, ${task.closed_by} đóng lúc ${formatTime(task.closed_at)} khi chưa có câu nào được xác nhận đúng`
											: `, ${task.closed_by} xác nhận lúc ${formatTime(task.closed_at)}`}
								</p>
								<Waivers task={task} />
							</li>
						))}
					</ul>
				</details>
			)}
		</section>
	);
}

type MissingProps = { taskId: number; question: MissingQuestion; onWaived: () => void };

function Missing({ taskId, question, onWaived }: MissingProps) {
	return (
		<li>
			<p>
				Còn thiếu <b translate="no">{question.id}</b>: {GAPS[question.reason]}.
			</p>
			{question.question === null ? null : <p className={styles.soft}>{question.question}</p>}
			{question.can_waive ? (
				<details>
					<summary>Không cần hỏi lại câu này nữa</summary>
					<WaiverForm taskId={taskId} question={question} onWaived={onWaived} />
				</details>
			) : null}
		</li>
	);
}

function WaiverForm({ taskId, question, onWaived }: MissingProps) {
	const identity = useIdentity();
	const id = useId();
	const [note, setNote] = useState("");
	const [busy, setBusy] = useState(false);
	const [error, setError] = useState<string | null>(null);

	const save = async (event: FormEvent) => {
		event.preventDefault();
		if (note.trim() === "") {
			setError("Ghi lý do trước khi bấm. Lý do được lưu cùng việc này.");
			return;
		}
		setBusy(true);
		setError(null);
		try {
			await api.waiveQuestion(identity, taskId, question.key, note, question.closes_task);
			onWaived();
		} catch (cause) {
			const { code, message } = toApiError(cause);
			setError(`Chưa bỏ được câu này. ${message}`);
			// Người khác vừa bỏ câu còn lại, nên câu này thành câu cuối. Đọc lại để hiện lời cảnh báo và nút đóng việc.
			if (code === "acknowledgement_required") onWaived();
		} finally {
			setBusy(false);
		}
	};

	return (
		<form className={styles.waiver} onSubmit={(event) => void save(event)} noValidate>
			{question.closes_task ? (
				<p>
					<strong>Đây là câu cuối cùng.</strong> Bỏ câu này sẽ đóng việc dù chưa có câu nào được xác nhận đúng.
				</p>
			) : (
				<p className={styles.soft}>Bỏ câu này không có nghĩa là chatbot đã trả lời đúng.</p>
			)}
			<label htmlFor={id}>Lý do, ví dụ câu nào thay cho câu này</label>
			<textarea
				id={id}
				rows={2}
				value={note}
				maxLength={2000}
				aria-invalid={error !== null}
				aria-describedby={error === null ? undefined : `${id}-error`}
				onChange={(event) => setNote(event.target.value)}
			/>
			<button type="submit" disabled={busy}>
				{question.closes_task ? "Bỏ câu này và đóng việc" : "Bỏ câu này"}
			</button>
			{error === null ? null : (
				<p id={`${id}-error`} role="alert" className={styles.wrong}>
					{error}
				</p>
			)}
		</form>
	);
}

function Waivers({ task }: { task: SyncTask }) {
	return task.waivers.map((waiver, index) => (
		<p key={index} className={styles.soft}>
			{waiver.waived_by} bỏ câu <span translate="no">{waiver.id}</span> lúc {formatTime(waiver.waived_at)}.{" "}
			{waiver.question === null ? null : `Nội dung câu đó: “${waiver.question}” `}
			{waiver.note === "" ? "Bạn không được xem lý do." : `Lý do: ${waiver.note}`}
		</p>
	));
}

function latestDay(tasks: readonly SyncTask[]) {
	return tasks.map((task) => task.as_of).reduce((latest, day) => (day > latest ? day : latest));
}
