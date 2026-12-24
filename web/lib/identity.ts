export type Role = "hr" | "doc_owner" | "ai_team" | "staff";

/** Vai xem thử. Tên lấy từ đơn vị phụ trách trong kho giả lập, không phải người thật. */
export type Identity = { readonly id: string; readonly user: string; readonly role: Role };

export const HR: Identity = { id: "hr", user: "Phòng Nhân sự", role: "hr" };

export const IDENTITIES: readonly Identity[] = [
	HR,
	{ id: "handbook", user: "Chủ tài liệu Handbook", role: "doc_owner" },
	{ id: "hanoi", user: "Hành chính Hà Nội", role: "doc_owner" },
	{ id: "onboarding", user: "Nhóm Onboarding", role: "doc_owner" },
	{ id: "finance", user: "Phòng Tài chính", role: "doc_owner" },
	{ id: "ai", user: "Nhóm Dữ liệu & AI", role: "ai_team" },
	{ id: "staff", user: "Nhân viên", role: "staff" },
];

/** Các quyền này chỉ để giao diện báo trước. API mới là nơi kiểm tra. */
export function canDecide({ role }: Identity): boolean {
	return role === "hr" || role === "doc_owner";
}

export function canRun({ role }: Identity): boolean {
	return role !== "staff";
}

export const ROLE_NAMES: Record<Role, string> = {
	hr: "HR",
	doc_owner: "chủ tài liệu",
	ai_team: "nhóm AI",
	staff: "chỉ xem",
};
