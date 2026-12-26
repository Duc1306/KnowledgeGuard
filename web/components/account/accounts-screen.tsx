"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice, Loading, Notice } from "@/components/notice";
import { toApiError, useResource } from "@/components/use-resource";
import { api, type AccountChange, type ApiError } from "@/lib/api";
import type { Account } from "@/lib/contract";
import { formatTime } from "@/lib/dates";
import { canManageAccounts, roleName, ROLES, type Role } from "@/lib/identity";
import styles from "./account.module.css";
import table from "./accounts-screen.module.css";
import { PASSWORD_HINT, PasswordField, textOf } from "./password-field";

const ROLE_HINT =
	"HR quản lý tài khoản, quét và quyết định. Chủ tài liệu quét, và quyết định cảnh báo của đơn vị mình. Nhóm AI chỉ quét. Vai chỉ xem không thay đổi được gì.";
const DEPARTMENT_ROLE_HINT =
	"Người phân xử quyết định mọi cảnh báo của phòng ban mình. Chủ tài liệu quyết định cảnh báo của đơn vị mình. Nhóm AI chỉ quét. Vai chỉ xem không thay đổi được gì.";

export function AccountsScreen() {
	const identity = useIdentity();
	const isManager = canManageAccounts(identity);
	return (
		<div className={table.screen}>
			<h1>Tài khoản</h1>
			{isManager ? (
				<Manager />
			) : (
				<Notice
					title={identity.demo ? "Bản chạy thử không có tài khoản" : `Chỉ ${identity.department === undefined ? "HR" : "quản trị"} được quản lý tài khoản`}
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
	const departments = useResource("departments", (signal) => api.departments(identity, signal)).data ?? [];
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
			<AddAccount units={units} departments={departments} onSaved={saved} />
			{editing === null ? null : (
				<EditAccount
					key={editing.username}
					account={editing}
					units={units}
					departments={departments}
					onSaved={saved}
					onClose={() => setEditing(null)}
				/>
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
							{roleLabel(account.role, account.department)}
							{account.role === "doc_owner" ? `, ${account.unit || "chưa có đơn vị phụ trách"}` : null}
							{account.role === "hr" && account.unit !== "" ? `, ${account.unit}` : null}
							{account.department === "" ? null : `, ${account.department}`}
							{account.department !== "" && account.is_admin ? ". Quản trị tài khoản" : null}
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

function roleLabel(role: Role, department: string): string {
	const name = roleName(role, department);
	return name.charAt(0).toLocaleUpperCase("vi") + name.slice(1);
}

/** Vai trò trong form luôn là một trong các lựa chọn của `RoleField`. */
function roleOf(form: FormData): Role {
	const value = form.get("role");
	const role = ROLES.find((option) => option === value);
	if (role === undefined) throw new Error(`Form không có vai trò ${String(value)}`);
	return role;
}

/** Phòng ban và quyền quản trị trong form. Rỗng khi kho không chia phòng ban. */
function departmentOf(form: FormData): { department?: string; is_admin?: boolean } {
	const department = form.get("department");
	return typeof department === "string" ? { department, is_admin: form.has("is-admin") } : {};
}

type RoleFieldsProps = {
	id: string;
	initial: Role;
	unit?: string;
	units: readonly string[];
	departments: readonly string[];
	department?: string;
	isAdmin?: boolean;
};

/** Phòng ban khi kho có chia, vai trò, và đơn vị phụ trách khi vai trò được quyết định cảnh báo. */
function RoleFields({ id, initial, unit = "", units, departments, department = "", isAdmin = false }: RoleFieldsProps) {
	const [role, setRole] = useState<Role>(initial);
	const isDivided = departments.length > 0;
	return (
		<>
			{isDivided ? (
				<div className={styles.field}>
					<label htmlFor={`${id}-department`}>Phòng ban</label>
					<select id={`${id}-department`} name="department" defaultValue={department} aria-describedby={`${id}-department-hint`}>
						<option value="" disabled>
							Chọn phòng ban
						</option>
						{departments.map((name) => (
							<option key={name}>{name}</option>
						))}
					</select>
					<small id={`${id}-department-hint`}>Người này chỉ đọc tài liệu của phòng ban mình và tài liệu được chia sẻ.</small>
				</div>
			) : null}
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
							{roleLabel(option, departments[0] ?? "")}
						</option>
					))}
				</select>
				<small id={`${id}-hint`}>{isDivided ? DEPARTMENT_ROLE_HINT : ROLE_HINT}</small>
			</div>
			{isDivided ? (
				<div className={styles.field}>
					<label className={table.check}>
						<input type="checkbox" name="is-admin" defaultChecked={isAdmin} aria-describedby={`${id}-admin-hint`} />
						Quản trị tài khoản
					</label>
					<small id={`${id}-admin-hint`}>Thêm, khóa và đổi tài khoản của mọi phòng ban. Quyền này không cho đọc thêm tài liệu nào.</small>
				</div>
			) : null}
			{role === "doc_owner" || role === "hr" ? (
				<div className={styles.field}>
					<label htmlFor={`${id}-unit`}>Đơn vị phụ trách</label>
					<input
						id={`${id}-unit`}
						name="unit"
						type="text"
						autoComplete="off"
						required={role === "doc_owner"}
						defaultValue={unit}
						list={`${id}-units`}
						aria-describedby={`${id}-unit-hint`}
					/>
					<datalist id={`${id}-units`}>
						{units.map((name) => (
							<option key={name} value={name} />
						))}
					</datalist>
					<small id={`${id}-unit-hint`}>
						Ghi đúng như ô Người phụ trách của các tài liệu họ giữ.
						{role === "hr" ? " Bỏ trống nếu không giữ tài liệu nào." : null}
					</small>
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

function EmailField({ id, initial }: { id: string; initial?: string }) {
	return (
		<div className={styles.field}>
			<label htmlFor={id}>Email nhận thông báo</label>
			<input
				id={id}
				name="email"
				type="text"
				inputMode="email"
				autoComplete="off"
				autoCapitalize="none"
				spellCheck={false}
				defaultValue={initial}
				aria-describedby={`${id}-hint`}
			/>
			<small id={`${id}-hint`}>
				Có thể bỏ trống. Email chỉ có mã việc, hạn và liên kết, và chỉ được gửi khi máy chủ đã bật kênh này.
			</small>
		</div>
	);
}

type AddAccountProps = {
	units: readonly string[];
	departments: readonly string[];
	onSaved: (message: string) => void;
};

function AddAccount({ units, departments, onSaved }: AddAccountProps) {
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
				email: textOf(form, "email"),
				password: textOf(form, "new-password"),
				...departmentOf(form),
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
				<RoleFields key={round} id="new-role" initial="staff" units={units} departments={departments} />
				<EmailField id="new-email" />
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

type EditAccountProps = {
	account: Account;
	units: readonly string[];
	departments: readonly string[];
	onSaved: (message: string) => void;
	onClose: () => void;
};

function EditAccount({ account, units, departments, onSaved, onClose }: EditAccountProps) {
	const identity = useIdentity();
	const dialog = useRef<HTMLDialogElement>(null);
	const [busy, setBusy] = useState(false);
	const [error, setError] = useState<ApiError | null>(null);
	const { username } = account;

	useEffect(() => dialog.current?.showModal(), []);

	const save = (change: AccountChange, message: string) => run(() => api.changeAccount(username, change), message);

	const run = async (action: () => Promise<unknown>, message: string) => {
		setBusy(true);
		setError(null);
		try {
			await action();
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
		const change = {
			display_name: textOf(form, "display-name"),
			role: roleOf(form),
			unit: textOf(form, "unit"),
			email: textOf(form, "email"),
			...departmentOf(form),
		};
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
				<RoleFields
					id="edit-role"
					initial={account.role}
					unit={account.unit}
					units={units}
					departments={departments}
					department={account.department}
					isAdmin={account.is_admin}
				/>
				<EmailField id="edit-email" initial={account.email} />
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
				<LoginSessions
					username={username}
					busy={busy}
					onEnd={() => void run(() => api.endLoginSessions(username), `Đã kết thúc mọi phiên của ${username}.`)}
				/>
			) : null}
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

type LoginSessionsProps = { username: string; busy: boolean; onEnd: () => void };

function LoginSessions({ username, busy, onEnd }: LoginSessionsProps) {
	const sessions = useResource(`sessions/${username}`, (signal) => api.loginSessions(username, signal));
	const [latest] = sessions.data ?? [];
	return (
		<Part title="Phiên đăng nhập">
			{sessions.error !== null ? (
				<p>Chưa xem được các phiên. {sessions.error.message}</p>
			) : sessions.data === null ? (
				<p>Đang xem các phiên…</p>
			) : latest === undefined ? (
				<p>Tài khoản này không có phiên nào đang mở.</p>
			) : (
				<>
					<p>
						Đang mở {sessions.data.length} phiên. Hoạt động gần nhất lúc {formatTime(latest.last_seen)}.
					</p>
					<button type="button" disabled={busy} onClick={onEnd}>
						Kết thúc mọi phiên
					</button>
				</>
			)}
		</Part>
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
