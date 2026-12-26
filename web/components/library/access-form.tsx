"use client";

import { useState, type FormEvent } from "react";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice } from "@/components/notice";
import { toApiError } from "@/components/use-resource";
import { api, type ApiError } from "@/lib/api";
import type { DocumentInfo } from "@/lib/contract";
import { ROLES, type Role } from "@/lib/identity";
import { readerName, Readers } from "./meta-fields";
import styles from "./access-form.module.css";

export function readersText({ visible_to, awaiting_classification, department }: DocumentInfo): string {
	const isDivided = department !== null;
	if (awaiting_classification) {
		return `Đang chờ phân loại. Chỉ ${isDivided ? "người phân xử" : "HR"} và người phụ trách thấy nội dung.`;
	}
	return (visible_to ?? []).map((role) => readerName(role, isDivided)).join(", ");
}

type AccessFormProps = { document: DocumentInfo; onChanged: (document: DocumentInfo) => void };

/** Phân loại ai được xem và tài liệu có được gửi ra ngoài không. */
export function AccessForm({ document, onChanged }: AccessFormProps) {
	const identity = useIdentity();
	const [chosen, setChosen] = useState<readonly Role[]>(document.visible_to ?? []);
	const [picked, setLocalOnly] = useState<boolean | null>(null);
	// Thu hẹp người xem thì giữ lại trong máy, cho tới khi người dùng tự bỏ dấu.
	const isNarrower = ROLES.some((role) => !chosen.includes(role)) && document.visible_to?.length !== chosen.length;
	const localOnly = picked ?? (document.local_only || isNarrower);
	const [problem, setProblem] = useState<string>();
	const [busy, setBusy] = useState(false);
	const [error, setError] = useState<ApiError | null>(null);

	const save = async (event: FormEvent) => {
		event.preventDefault();
		if (!chosen.includes("hr")) {
			const name = readerName("hr", document.department !== null);
			setProblem(`${name} phải luôn xem được tài liệu. Chọn ${name} rồi lưu lại.`);
			return;
		}
		setProblem(undefined);
		setBusy(true);
		setError(null);
		try {
			onChanged(await api.changeAccess(identity, document, chosen, picked));
		} catch (cause) {
			setError(toApiError(cause));
		} finally {
			setBusy(false);
		}
	};

	return (
		<details open={document.awaiting_classification}>
			<summary>{document.awaiting_classification ? "Phân loại ai được xem" : "Đổi ai được xem"}</summary>
			<form className={styles.form} onSubmit={(event) => void save(event)}>
				<Readers chosen={chosen} problem={problem} onChange={setChosen} />
				<label className={styles.local}>
					<input type="checkbox" checked={localOnly} onChange={(event) => setLocalOnly(event.target.checked)} />
					Không gửi tài liệu này ra dịch vụ bên ngoài, kể cả LLM
				</label>
				<p className={styles.note}>
					Tài liệu không mở cho mọi vai thì mặc định không gửi ra ngoài. Bỏ dấu ở trên nếu công ty cho phép gửi.
				</p>
				<p className={styles.note}>
					Vai không được chọn mất quyền xem mọi phiên bản của {document.doc_id} ngay khi lưu.
				</p>
				<div>
					<button type="submit" disabled={busy}>
						{busy ? "Đang lưu…" : "Lưu quyền xem"}
					</button>
				</div>
				{error === null ? null : <ErrorNotice title="Chưa lưu được" error={error} />}
			</form>
		</details>
	);
}
