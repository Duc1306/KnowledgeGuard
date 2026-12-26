"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice } from "@/components/notice";
import { toApiError, useResource } from "@/components/use-resource";
import { api, type ApiError } from "@/lib/api";
import type { DocumentDepartment, DocumentInfo } from "@/lib/contract";
import styles from "./access-form.module.css";

export function departmentText({ name, shared_with }: DocumentDepartment): string {
	return shared_with.length === 0 ? name : `${name}. Chia sẻ để đọc với ${shared_with.join(", ")}`;
}

type DepartmentFormProps = {
	document: DocumentInfo;
	department: DocumentDepartment;
	onChanged: (document: DocumentInfo) => void;
};

/** Chọn phòng ban nào được đọc tài liệu, hoặc chuyển hẳn tài liệu sang phòng ban khác. */
export function DepartmentForm({ document, department, onChanged }: DepartmentFormProps) {
	const identity = useIdentity();
	const router = useRouter();
	const names = useResource("departments", (signal) => api.departments(identity, signal));
	const [home, setHome] = useState(department.name);
	const [shared, setShared] = useState<readonly string[]>(department.shared_with);
	const [busy, setBusy] = useState(false);
	const [error, setError] = useState<ApiError | null>(null);
	const others = (names.data ?? []).filter((name) => name !== home);
	const isLeaving = home !== identity.department && !shared.includes(identity.department ?? "");

	const save = async (event: FormEvent) => {
		event.preventDefault();
		setBusy(true);
		setError(null);
		try {
			await api.changeDepartment(identity, document.doc_id, home, shared.filter((name) => name !== home));
			if (isLeaving) {
				router.push("/kho");
				return;
			}
			onChanged((await api.documentVersion(identity, document.doc_id, document.version)).document);
		} catch (cause) {
			setError(toApiError(cause));
		} finally {
			setBusy(false);
		}
	};

	return (
		<details>
			<summary>{department.can_move ? "Chia sẻ hoặc chuyển phòng ban" : "Chia sẻ với phòng ban khác"}</summary>
			<form className={styles.form} onSubmit={(event) => void save(event)}>
				{department.can_move ? (
					<div className={styles.choice}>
						<label htmlFor="department-home">Phòng ban giữ tài liệu</label>
						<select id="department-home" value={home} onChange={(event) => setHome(event.target.value)}>
							{(names.data ?? [department.name]).map((name) => (
								<option key={name}>{name}</option>
							))}
						</select>
					</div>
				) : null}
				<fieldset className={styles.departments}>
					<legend>Phòng ban được đọc cùng</legend>
					{others.map((name) => (
						<label key={name} className={styles.local}>
							<input
								type="checkbox"
								checked={shared.includes(name)}
								onChange={(event) =>
									setShared(event.target.checked ? [...shared, name] : shared.filter((other) => other !== name))
								}
							/>
							{name}
						</label>
					))}
				</fieldset>
				<p className={styles.note}>
					Ở phòng ban được chia sẻ, chỉ các vai ghi ở mục Ai được xem đọc được, và họ không sửa được gì. Thay đổi áp dụng
					cho mọi phiên bản của {document.doc_id}.
				</p>
				{isLeaving ? (
					<p role="status">
						Sau khi lưu, {home} giữ {document.doc_id} và phòng ban của bạn không còn xem được nó.
					</p>
				) : null}
				<div>
					<button type="submit" disabled={busy || names.data === null}>
						{busy ? "Đang lưu…" : home === department.name ? "Lưu chia sẻ" : `Chuyển sang ${home}`}
					</button>
				</div>
				{names.error === null ? null : <ErrorNotice title="Chưa đọc được danh sách phòng ban" error={names.error} />}
				{error === null ? null : <ErrorNotice title="Chưa lưu được" error={error} />}
			</form>
		</details>
	);
}
