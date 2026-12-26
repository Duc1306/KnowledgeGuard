import type { Role } from "./contract.ts";

export type { Role };

/** `demo` là vai xem thử do người dùng tự chọn. Còn lại là tài khoản đã đăng nhập, `id` là tên đăng nhập. */
export type Identity = {
	readonly id: string;
	readonly user: string;
	readonly role: Role;
	readonly demo: boolean;
	/** Đang dùng mật khẩu do HR đặt. API từ chối mọi việc khác cho tới khi người dùng đổi. */
	readonly mustChangePassword?: boolean;
	/** Chỉ có khi kho chia phòng ban. */
	readonly department?: string;
	readonly isAdmin?: boolean;
};

export const HR: Identity = { id: "hr", user: "Phòng Nhân sự", role: "hr", demo: true };

/** Tên lấy từ đơn vị phụ trách trong kho giả lập, không phải người thật. */
export const IDENTITIES: readonly Identity[] = [
	HR,
	{ id: "handbook", user: "Chủ tài liệu Handbook", role: "doc_owner", demo: true },
	{ id: "hanoi", user: "Hành chính Hà Nội", role: "doc_owner", demo: true },
	{ id: "onboarding", user: "Nhóm Onboarding", role: "doc_owner", demo: true },
	{ id: "finance", user: "Phòng Tài chính", role: "doc_owner", demo: true },
	{ id: "ai", user: "Nhóm Dữ liệu & AI", role: "ai_team", demo: true },
	{ id: "staff", user: "Nhân viên", role: "staff", demo: true },
];

/** Các quyền này chỉ để giao diện báo trước. API mới là nơi kiểm tra. */
export function canDecide({ role }: Identity): boolean {
	return role === "hr" || role === "doc_owner";
}

export function canRun({ role }: Identity): boolean {
	return role !== "staff";
}

/** Quản trị theo dõi được tác vụ, việc gửi ra ngoài và thư mục nguồn, kể cả khi vai của họ chỉ được xem. */
export function canFollowJobs(identity: Identity): boolean {
	return canRun(identity) || canManageAccounts(identity);
}

export function canOpenSource(identity: Identity): boolean {
	return canDecide(identity) || canManageAccounts(identity);
}

export function canManageAccounts({ demo, role, isAdmin }: Identity): boolean {
	return !demo && (isAdmin ?? role === "hr");
}

/** Khi chia phòng ban, vai `hr` là người phân xử của một phòng ban chứ không phụ trách cả kho. */
export function roleName(role: Role, department?: string): string {
	return role === "hr" && department ? "người phân xử" : ROLE_NAMES[role];
}

export function roleSubject({ demo }: Identity): string {
	return demo ? "Vai đang chọn" : "Tài khoản của bạn";
}

/** Ai đổi được công tắc gửi ra ngoài. Khi chia phòng ban, dừng thì dễ hơn mở lại. */
export function switchNote({ department }: Identity, stopped: boolean): string {
	if (department === undefined) return "Chỉ HR được dừng hoặc mở lại.";
	return stopped ? "Chỉ quản trị được mở lại." : "Người phân xử của mọi phòng ban và quản trị được dừng.";
}

/** Câu báo khi vai hiện tại không được làm `task`. `roles` là các vai làm được. */
export function viewOnlyNote({ demo, department }: Identity, roles: string, task: string): string {
	return demo
		? `Vai đang chọn chỉ được xem. Chọn vai ${roles} ở đầu trang để ${task}.`
		: `Tài khoản của bạn chỉ được xem. Liên hệ ${roleName("hr", department)} nếu bạn cần ${task}.`;
}

/** Câu báo khi vai này được quyết định, nhưng không phải với tài liệu của `owners`. */
export function otherOwnerNote(owners: readonly string[], task: string, department?: string): string {
	return `Phần này do ${[...new Set(owners)].join(" và ")} phụ trách. Nhờ họ hoặc ${roleName("hr", department)} ${task}.`;
}

export const ROLES: readonly Role[] = ["hr", "doc_owner", "ai_team", "staff"];

export const ROLE_NAMES: Record<Role, string> = {
	hr: "HR",
	doc_owner: "chủ tài liệu",
	ai_team: "nhóm AI",
	staff: "chỉ xem",
};
