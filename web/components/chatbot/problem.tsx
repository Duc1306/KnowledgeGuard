import type { ReactNode } from "react";
import { splitTechnical } from "@/lib/chat-compare";
import styles from "./chatbot-screen.module.css";

/** Phần chỉ người quản trị hoặc đội chatbot cần. */
export function Technical({ children }: { children: ReactNode }) {
	return (
		<details className={styles.technical}>
			<summary>Chi tiết kỹ thuật</summary>
			{children}
		</details>
	);
}

/** Lỗi do API báo. Tên biến cấu hình được gập lại, không bị bỏ đi. */
export function Problem({ text }: { text: string }) {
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
