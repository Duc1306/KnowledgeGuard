"use client";

import { useId, type ReactNode } from "react";
import { useIdentity } from "@/components/identity-context";
import type { DocumentInfo } from "@/lib/contract";
import { ALL_ROLES, withDocument, type MetaDraft, type MetaField, type MetaProblems } from "@/lib/document-meta";
import type { Role } from "@/lib/identity";
import styles from "./meta-fields.module.css";

const READERS: Record<Role, string> = {
	hr: "HR",
	doc_owner: "Chủ tài liệu",
	ai_team: "Nhóm Dữ liệu & AI",
	staff: "Nhân viên",
};

type MetaFieldsProps = {
	draft: MetaDraft;
	problems: MetaProblems;
	documents: readonly DocumentInfo[];
	onChange: (draft: MetaDraft) => void;
};

/** Thông tin mà file Word và PDF không tự ghi được. */
export function MetaFields({ draft, problems, documents, onChange }: MetaFieldsProps) {
	const known = useId();
	const text = (field: Exclude<MetaField, "visibleTo">) => ({
		field,
		value: draft[field],
		problem: problems[field],
		onChange: (value: string) => onChange({ ...draft, [field]: value }),
	});
	const existing = documents.find((item) => item.doc_id === draft.docId.trim());

	return (
		<fieldset className={styles.fields}>
			<legend>Thông tin tài liệu</legend>
			<p className={styles.note}>
				File Word và PDF không ghi sẵn các thông tin này. Hệ thống dựa vào ngày hiệu lực để biết quy định nào đang áp
				dụng.
			</p>
			<TextField
				{...text("docId")}
				label="Mã tài liệu"
				list={known}
				hint={
					existing === undefined
						? "Mã ngắn để phân biệt, ví dụ HR-05. Nhập mã đã có để thêm phiên bản mới."
						: existing.can_update
							? "Mã này đã có trong kho. File sẽ được lưu thành phiên bản mới."
							: `Mã này đã có trong kho và do ${existing.owner} phụ trách. Chỉ họ hoặc HR thêm được phiên bản mới.`
				}
				onChange={(value) => onChange(withDocument(draft, value, documents))}
			/>
			<datalist id={known}>
				{documents.map((item) => (
					<option key={item.doc_id} value={item.doc_id}>
						{item.title}
					</option>
				))}
			</datalist>
			<TextField {...text("version")} label="Phiên bản" narrow />
			<TextField {...text("title")} label="Tên tài liệu" />
			<TextField {...text("owner")} label="Người phụ trách" hint="Người hoặc phòng sẽ nhận cảnh báo của tài liệu này." />
			<TextField {...text("from")} label="Có hiệu lực từ ngày" placeholder="04/01/2027…" narrow />
			<TextField
				{...text("to")}
				label="Hết hiệu lực ngày (không bắt buộc)"
				placeholder="31/12/2027…"
				hint="Để trống khi tài liệu chưa có ngày kết thúc."
				narrow
			/>
			<TextField
				{...text("supersedes")}
				label="Thay thế tài liệu (không bắt buộc)"
				list={known}
				hint="Mã của tài liệu cũ mà file này thay thế, ví dụ HR-01."
			/>
			<Readers
				chosen={draft.visibleTo}
				problem={problems.visibleTo}
				onChange={(visibleTo) => onChange({ ...draft, visibleTo })}
			/>
		</fieldset>
	);
}

type TextFieldProps = {
	field: string;
	label: string;
	value: string;
	problem: string | undefined;
	hint?: ReactNode;
	list?: string;
	placeholder?: string;
	narrow?: boolean;
	onChange: (value: string) => void;
};

function TextField({ field, label, value, problem, hint, list, placeholder, narrow, onChange }: TextFieldProps) {
	const id = useId();
	const notes = [hint === undefined ? null : `${id}-hint`, problem === undefined ? null : `${id}-error`];
	return (
		<div className={styles.field} data-narrow={narrow}>
			<label htmlFor={id}>{label}</label>
			<input
				id={id}
				name={field}
				type="text"
				autoComplete="off"
				value={value}
				list={list}
				placeholder={placeholder}
				aria-invalid={problem !== undefined}
				aria-describedby={notes.filter((note) => note !== null).join(" ") || undefined}
				onChange={(event) => onChange(event.target.value)}
			/>
			{hint === undefined ? null : <small id={`${id}-hint`}>{hint}</small>}
			{problem === undefined ? null : (
				<p id={`${id}-error`} className={styles.error}>
					{problem}
				</p>
			)}
		</div>
	);
}

/** Khi kho chia phòng ban, vai `hr` là người phân xử của phòng ban giữ tài liệu. */
export function readerName(role: Role, isDivided: boolean): string {
	return role === "hr" && isDivided ? "Người phân xử" : READERS[role];
}

type ReadersProps = { chosen: readonly Role[]; problem: string | undefined; onChange: (roles: readonly Role[]) => void };

export function Readers({ chosen, problem, onChange }: ReadersProps) {
	const id = useId();
	const { department } = useIdentity();
	return (
		<fieldset className={styles.readers} aria-describedby={problem === undefined ? undefined : `${id}-error`}>
			<legend>Ai được xem nội dung?</legend>
			{ALL_ROLES.map((role) => (
				<label key={role}>
					<input
						type="checkbox"
						name="visibleTo"
						checked={chosen.includes(role)}
						onChange={(event) =>
							onChange(ALL_ROLES.filter((item) => (item === role ? event.target.checked : chosen.includes(item))))
						}
					/>
					{readerName(role, department !== undefined)}
				</label>
			))}
			{problem === undefined ? null : (
				<p id={`${id}-error`} className={styles.error}>
					{problem}
				</p>
			)}
		</fieldset>
	);
}
