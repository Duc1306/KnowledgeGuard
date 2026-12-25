"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice, Loading, Notice } from "@/components/notice";
import { toApiError, useResource } from "@/components/use-resource";
import { api, type AccountChange, type ApiError } from "@/lib/api";
import type { Account } from "@/lib/contract";
import { ROLE_NAMES, ROLES, type Role } from "@/lib/identity";
import styles from "./account.module.css";
import table from "./accounts-screen.module.css";
import { PASSWORD_HINT, PasswordField, textOf } from "./password-field";

const ROLE_HINT =
	"HR quản lý tài khoản, quét và quyết định. Chủ tài liệu quét, và quyết định cảnh báo của đơn vị mình. Nhóm AI chỉ quét. Vai chỉ xem không thay đổi được gì.";

export function AccountsScreen() {
	const identity = useIdentity();
	const isManager = !identity.demo && identity.role === "hr";
	return (
		<div className={table.screen}>
			<h1>Tài khoản</h1>
			{isManager ? (
				<Manager />
			) : (
				<Notice
					title={identity.demo ? "Bản chạy thử không có tài khoản" : "Chỉ HR được quản lý tài khoản"}
				>
					<Link href="/">Mở hàng chờ</Link>
				</Notice>
			)}
		</div>
	);
}

function Manager() {
	const identity = useIdentity();
	const accounts = useResource("accounts", (signal) => api.accounts(signal));
	const documents = useResource("documents", (signal) => api.documents(identity, signal));
	const units = [...new Set(documents.data?.map((document) => document.owner))].sort((a, b) => a.localeCompare(b, "vi"));
	const [editing, setEditing] = useState<Account | null>(null);
	const [done, setDone] = useState("");
	const shown = accounts.data ?? accounts.last;

	const saved = (message: string) => {
		setDone(message);
		accounts.reload();
	};

	return (
		<>
			<p role="status" className={table.status}>
				{done}
			</p>
			{accounts.error !== null ? (
				<ErrorNotice title="Chưa mở được danh sách tài khoản" error={accounts.error} onRetry={accounts.reload} />
			) : shown === null ? (
				<Loading>Đang mở danh sách tài khoản…</Loading>
			) : (
				<AccountTable accounts={shown} onEdit={setEditing} />
			)}
			<AddAccount units={units} onSaved={saved} />
			{editing === null ? null : (
				<EditAccount key={editing.username} account={editing} units={units} onSaved={saved} onClose={() => setEditing(null)} />
			)}
		</>
	);
}

type AccountTableProps = { accounts: readonly Account[]; onEdit: (account: Account) => void };

function AccountTable({ accounts, onEdit }: AccountTableProps) {
	return (
		<table className={table.table} aria-label="Danh sách tài khoản">
			<thead>
				<tr>
					<th scope="col">Tên đăng nhập</th>
					<th scope="col">Tên hiển thị</th>
					<th scope="col">Vai trò</th>
					<th scope="col">Trạng thái</th>
					<th scope="col">
						<span className="visuallyHidden">Thao tác</span>
					</th>
				</tr>
			</thead>
			<tbody>
				{accounts.map((account) => (
					<tr key={account.username} data-active={account.active}>
						<th scope="row" translate="no">
							{account.username}
						</th>
						<td>{account.display_name}</td>
						<td>
							{roleLabel(account.role)}
							{account.role === "doc_owner" ? `, ${account.unit || "chưa có đơn vị phụ trách"}` : null}
						</td>
						<td>{account.active ? "Đang dùng" : "Đã khóa"}</td>
						<td>
							<button type="button" aria-label={`Sửa tài khoản ${account.username}`} onClick={() => onEdit(account)}>
								Sửa
							</button>
						</td>
					</tr>
				))}
			</tbody>
		</table>
	);
}

function roleLabel(role: Role): string {
	const name = ROLE_NAMES[role];
	return name.charAt(0).toLocaleUpperCase("vi") + name.slice(1);
}

/** Vai trò trong form luôn là một trong các lựa chọn của `RoleField`. */
function roleOf(form: FormData): Role {
	const value = form.get("role");
	const role = ROLES.find((option) => option === value);
	if (role === undefined) throw new Error(`Form không có vai trò ${String(value)}`);
	return role;
}

type RoleFieldsProps = { id: string; initial: Role; unit?: string; units: readonly string[] };

/** Vai trò, và đơn vị phụ trách khi vai trò là chủ tài liệu. */
function RoleFields({ id, initial, unit = "", units }: RoleFieldsProps) {
	const [role, setRole] = useState<Role>(initial);
	return (
		<>
			<div className={styles.field}>
				<label htmlFor={id}>Vai trò</label>
				<select
					id={id}
					name="role"
					value={role}
					aria-describedby={`${id}-hint`}
					onChange={(event) => setRole(ROLES.find((option) => option === event.target.value) ?? initial)}
				>
					{ROLES.map((option) => (
						<option key={option} value={option}>
							{roleLabel(option)}
						</option>
					))}
				</select>
				<small id={`${id}-hint`}>{ROLE_HINT}</small>
			</div>
			{role === "doc_owner" ? (
				<div className={styles.field}>
					<label htmlFor={`${id}-unit`}>Đơn vị phụ trách</label>
					<input
						id={`${id}-unit`}
						name="unit"
						type="text"
						autoComplete="off"
						required
						defaultValue={unit}
						list={`${id}-units`}
						aria-describedby={`${id}-unit-hint`}
					/>
					<datalist id={`${id}-units`}>
						{units.map((name) => (
							<option key={name} value={name} />
						))}
					</datalist>
					<small id={`${id}-unit-hint`}>Ghi đúng như ô Người phụ trách của các tài liệu họ giữ.</small>
				</div>
			) : null}
		</>
	);
}

function NameField({ id, initial }: { id: string; initial?: string }) {
	return (
		<div className={styles.field}>
			<label htmlFor={id}>Tên hiển thị</label>
			<input
				id={id}
				name="display-name"
				type="text"
				autoComplete="off"
				required
				defaultValue={initial}
				aria-describedby={`${id}-hint`}
			/>
			<small id={`${id}-hint`}>Tên này được ghi vào lịch sử quyết định.</small>
		</div>
	);
}

type AddAccountProps = { units: readonly string[]; onSaved: (message: string) => void };

function AddAccount({ units, onSaved }: AddAccountProps) {
	const [round, setRound] = useState(0);
	const [busy, setBusy] = useState(false);
	const [error, setError] = useState<ApiError | null>(null);

	const add = async (event: FormEvent<HTMLFormElement>) => {
		event.preventDefault();
		const element = event.currentTarget;
		const form = new FormData(element);
		setBusy(true);
		setError(null);
		try {
			const added = await api.addAccount({
				username: textOf(form, "new-username"),
				display_name: textOf(form, "display-name"),
				role: roleOf(form),
				unit: textOf(form, "unit"),
				password: textOf(form, "new-password"),
			});
			element.reset();
			setRound((previous) => previous + 1);
			onSaved(`Đã thêm tài khoản ${added.username}. Báo tên đăng nhập và mật khẩu cho người dùng. Họ sẽ phải đổi mật khẩu ở lần đăng nhập đầu tiên.`);
		} catch (cause) {
			setError(toApiError(cause));
		} finally {
			setBusy(false);
		}
	};

	return (
		<section className={styles.page}>
			<h2>Thêm tài khoản</h2>
			<form method="post" className={styles.form} noValidate onSubmit={(event) => void add(event)}>
				<div className={styles.field}>
					<label htmlFor="new-username">Tên đăng nhập</label>
					<input
						id="new-username"
						name="new-username"
						type="text"
						autoComplete="off"
						autoCapitalize="none"
						spellCheck={false}
						required
						aria-describedby="new-username-hint"
					/>
					<small id="new-username-hint">Dùng chữ không dấu và số, ví dụ lan.nguyen.</small>
				</div>
				<NameField id="new-name" />
				<RoleFields key={round} id="new-role" initial="staff" units={units} />
				<PasswordField label="Mật khẩu" name="new-password" autoComplete="new-password" hint={PASSWORD_HINT} />
				<button type="submit" data-primary="" disabled={busy}>
					{busy ? "Đang thêm…" : "Thêm tài khoản"}
				</button>
				{error === null ? null : (
					<p className={styles.error} role="alert">
						Chưa thêm được tài khoản. {error.message}
					</p>
				)}
			</form>
		</section>
	);
}

type EditAccountProps = { account: Account; units: readonly string[]; onSaved: (message: string) => void; onClose: () => void };

function EditAccount({ account, units, onSaved, onClose }: EditAccountProps) {
	const identity = useIdentity();
	const dialog = useRef<HTMLDialogElement>(null);
	const [busy, setBusy] = useState(false);
	const [error, setError] = useState<ApiError | null>(null);
	const { username } = account;

	useEffect(() => dialog.current?.showModal(), []);

	const save = async (change: AccountChange, message: string) => {
		setBusy(true);
		setError(null);
		try {
			await api.changeAccount(username, change);
			onSaved(message);
			// Đóng trước khi bỏ hộp thoại, để trình duyệt trả tiêu điểm về nút Sửa.
			dialog.current?.close();
		} catch (cause) {
			setError(toApiError(cause));
			setBusy(false);
		}
	};

	const saveProfile = (event: FormEvent<HTMLFormElement>) => {
		event.preventDefault();
		const form = new FormData(event.currentTarget);
		const change = { display_name: textOf(form, "display-name"), role: roleOf(form), unit: textOf(form, "unit") };
		void save(change, `Đã lưu thay đổi cho ${username}.`);
	};

	const resetPassword = (event: FormEvent<HTMLFormElement>) => {
		event.preventDefault();
		const password = textOf(new FormData(event.currentTarget), "new-password");
		void save({ password }, `Đã đặt lại mật khẩu của ${username}. Báo mật khẩu mới cho người dùng. Họ sẽ phải đổi lại khi đăng nhập.`);
	};

	return (
		<dialog ref={dialog} className={table.dialog} aria-labelledby="edit-title" onClose={onClose}>
			<h2 id="edit-title">Sửa tài khoản {username}</h2>
			{error === null ? null : (
				<p className={styles.error} role="alert">
					Chưa lưu được. {error.message}
				</p>
			)}
			<form method="post" className={styles.form} noValidate onSubmit={saveProfile}>
				<NameField id="edit-name" initial={account.display_name} />
				<RoleFields id="edit-role" initial={account.role} unit={account.unit} units={units} />
				<button type="submit" data-primary="" disabled={busy}>
					Lưu thay đổi
				</button>
			</form>
			<Part title="Đặt lại mật khẩu">
				{username === identity.id ? (
					<p>
						Đây là tài khoản của bạn. <Link href="/doi-mat-khau">Đổi mật khẩu của bạn</Link>
					</p>
				) : (
					<form method="post" className={styles.form} noValidate onSubmit={resetPassword}>
						<PasswordField
							label="Mật khẩu mới"
							name="new-password"
							autoComplete="new-password"
							hint={`${PASSWORD_HINT} Người dùng sẽ bị đăng xuất.`}
						/>
						<button type="submit" disabled={busy}>
							Đặt lại mật khẩu
						</button>
					</form>
				)}
			</Part>
			{account.active ? (
				<Part title="Khóa tài khoản">
					<p>Người dùng bị đăng xuất ngay và không đăng nhập lại được. Các quyết định cũ vẫn được giữ.</p>
					<button
						type="button"
						disabled={busy}
						onClick={() => void save({ active: false }, `Đã khóa tài khoản ${username}.`)}
					>
						Khóa tài khoản
					</button>
				</Part>
			) : (
				<Part title="Mở khóa tài khoản">
					<p>Người dùng đăng nhập lại được bằng mật khẩu cũ.</p>
					<button
						type="button"
						disabled={busy}
						onClick={() => void save({ active: true }, `Đã mở khóa tài khoản ${username}.`)}
					>
						Mở khóa tài khoản
					</button>
				</Part>
			)}
			<button type="button" className={table.close} onClick={() => dialog.current?.close()}>
				Đóng
			</button>
		</dialog>
	);
}

function Part({ title, children }: { title: string; children: ReactNode }) {
	return (
		<section className={table.part}>
			<h3>{title}</h3>
			{children}
		</section>
	);
}
