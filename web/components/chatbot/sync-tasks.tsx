import type { SyncTask } from "@/lib/contract";
import { formatDate, formatTime } from "@/lib/dates";
import styles from "./chatbot-screen.module.css";

/** Việc cập nhật chỉ mục của chatbot đích. Cảnh báo tài liệu đã đóng vẫn giữ nguyên trạng thái. */
export function SyncTasks({ tasks }: { tasks: readonly SyncTask[] }) {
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
					<ul className={styles.taskList}>
						{open.map((task) => (
							<li key={task.id}>
								<p>
									<b translate="no">{task.target}</b> còn dùng bản cũ của <b translate="no">{task.doc_id}</b>
								</p>
								<p className={styles.soft}>
									Mở lúc {formatTime(task.opened_at)}, ở câu {task.questions.join(", ")}
								</p>
							</li>
						))}
					</ul>
					<p className={styles.soft}>
						Nhờ đội chatbot cập nhật chỉ mục rồi chạy lại bộ câu hỏi, với ngày hỏi từ{" "}
						{formatDate(latestDay(open))} trở đi. Việc đóng khi các câu trên dẫn đúng nguồn và có người xác nhận câu trả
						lời đúng. Cảnh báo tài liệu không bị mở lại.
					</p>
				</>
			)}
			{closed.length === 0 ? null : (
				<details>
					<summary>Xem {closed.length} việc đã đóng</summary>
					<ul className={styles.taskList}>
						{closed.map((task) => (
							<li key={task.id} className={styles.soft}>
								<span translate="no">
									{task.target}, {task.doc_id}
								</span>
								{task.closed_at === null ? null : `, ${task.closed_by} xác nhận lúc ${formatTime(task.closed_at)}`}
							</li>
						))}
					</ul>
				</details>
			)}
		</section>
	);
}

function latestDay(tasks: readonly SyncTask[]) {
	return tasks.map((task) => task.as_of).reduce((latest, day) => (day > latest ? day : latest));
}
