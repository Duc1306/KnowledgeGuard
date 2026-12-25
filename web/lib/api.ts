import * as contract from "./contract.ts";
import type { AlertStatus, DecisionKind, DocumentInfo, Label, Role, Stage } from "./contract.ts";
import type { IsoDate } from "./dates.ts";
import { DecodeError, type Decoder } from "./decode.ts";
import type { DocumentMeta } from "./document-meta.ts";
import type { Identity } from "./identity.ts";
import { loginHref, openFresh } from "./return-path.ts";

/** Lỗi đã có câu chữ cho người dùng. `code` lấy từ hợp đồng API, cộng ba mã của phía trình duyệt. */
export class ApiError extends Error {
	readonly code: string;
	constructor(code: string, message: string) {
		super(message);
		this.name = "ApiError";
		this.code = code;
	}
}

type Request = { method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE"; body?: FormData | object; signal?: AbortSignal };

/** Chỉ vai xem thử mới gửi tên và vai. Tài khoản đã đăng nhập được API nhận ra qua cookie. */
async function send(identity: Identity | null, path: string, { method = "GET", body, signal }: Request) {
	const headers = new Headers();
	if (identity?.demo) {
		headers.set("X-KG-User", encodeURIComponent(identity.user));
		headers.set("X-KG-Role", identity.role);
	}
	const isForm = body instanceof FormData;
	if (body !== undefined && !isForm) headers.set("Content-Type", "application/json");
	let response: Response;
	try {
		response = await fetch(`/api${path}`, {
			method,
			headers,
			body: isForm ? body : JSON.stringify(body),
			signal,
			cache: "no-store",
		});
	} catch (cause) {
		if (signal?.aborted) throw cause;
		throw unreachable();
	}
	if (response.ok) return response;
	const isLogin = method === "POST" && path === "/session";
	if (response.status === 401 && !isLogin) {
		openFresh(loginHref(window.location.pathname + window.location.search));
	}
	throw await readFailure(response);
}

function unreachable(): ApiError {
	return new ApiError(
		"unreachable",
		"Không gọi được API KnowledgeGuard. Kiểm tra tiến trình FastAPI đang chạy rồi thử lại.",
	);
}

async function readFailure(response: Response): Promise<ApiError> {
	try {
		const { error } = contract.failure(await response.json(), "phản hồi");
		return new ApiError(error.code, error.message);
	} catch {
		// Proxy của Next.js trả văn bản thường khi không kết nối được FastAPI.
		if (response.status >= 500) return unreachable();
		return new ApiError(
			"unexpected",
			`API từ chối yêu cầu với mã ${response.status}. Xem nhật ký của FastAPI để biết lý do.`,
		);
	}
}

async function read<T>(identity: Identity | null, path: string, decoder: Decoder<T>, request: Request = {}) {
	const response = await send(identity, path, request);
	const body: unknown = await response.json();
	try {
		return decoder(body, "phản hồi");
	} catch (error) {
		if (!(error instanceof DecodeError)) throw error;
		throw new ApiError(
			"contract",
			`API trả dữ liệu khác hợp đồng. ${error.message}. Kiểm tra phiên bản của FastAPI.`,
		);
	}
}

const segment = encodeURIComponent;

export type NewAccount = { username: string; display_name: string; role: Role; unit: string; password: string };
export type AccountChange = { display_name?: string; role?: Role; unit?: string; active?: boolean; password?: string };

export const api = {
	health: (who: Identity | null, signal?: AbortSignal) => read(who, "/health", contract.health, { signal }),

	session: (signal?: AbortSignal) => read(null, "/session", contract.account, { signal }),

	logIn: (username: string, password: string) =>
		read(null, "/session", contract.account, { method: "POST", body: { username, password } }),

	logOut: () => send(null, "/session", { method: "DELETE" }),

	changePassword: (current: string, next: string) =>
		send(null, "/session/password", {
			method: "POST",
			body: { current_password: current, new_password: next },
		}),

	accounts: (signal?: AbortSignal) => read(null, "/accounts", contract.accounts, { signal }),

	addAccount: (body: NewAccount) => read(null, "/accounts", contract.account, { method: "POST", body }),

	changeAccount: (username: string, body: AccountChange) =>
		read(null, `/accounts/${segment(username)}`, contract.account, { method: "PATCH", body }),

	documents: (who: Identity, signal?: AbortSignal) => read(who, "/documents", contract.documents, { signal }),

	documentVersion: (who: Identity, docId: string, version: string, signal?: AbortSignal) =>
		read(who, `/documents/${segment(docId)}/versions/${segment(version)}`, contract.documentVersion, { signal }),

	confirmSource: (who: Identity, { doc_id, version }: DocumentInfo, confirmed: boolean) =>
		read(who, `/documents/${segment(doc_id)}/versions/${segment(version)}/authority`, contract.documentInfo, {
			method: "PUT",
			body: { confirmed },
		}),

	uploadDocument: (who: Identity, file: File, authoritative: boolean, meta: DocumentMeta | null) => {
		const body = new FormData();
		body.set("file", file);
		body.set("authoritative", String(authoritative));
		if (meta !== null) body.set("meta", JSON.stringify(meta));
		return read(who, "/documents", contract.upload, { method: "POST", body });
	},

	scan: (who: Identity, docId: string, asOf: IsoDate) =>
		read(who, "/scans", contract.scanResult, { method: "POST", body: { doc_id: docId, as_of: asOf } }),

	audit: (who: Identity, asOf: IsoDate) =>
		read(who, "/audits", contract.auditResult, { method: "POST", body: { as_of: asOf } }),

	rescan: (who: Identity, docId: string, asOf: IsoDate) =>
		read(who, "/rescans", contract.rescanResult, { method: "POST", body: { doc_id: docId, as_of: asOf } }),

	alerts: (who: Identity, filter: { status: AlertStatus | null; label: Label | null }, signal?: AbortSignal) => {
		const query = new URLSearchParams();
		if (filter.status !== null) query.set("status", filter.status);
		if (filter.label !== null) query.set("label", filter.label);
		return read(who, `/alerts?${query}`, contract.alerts, { signal });
	},

	overview: (who: Identity, signal?: AbortSignal) => read(who, "/overview", contract.overview, { signal }),

	report: async (who: Identity) => (await send(who, "/report", {})).blob(),

	alert: (who: Identity, alertId: string, signal?: AbortSignal) =>
		read(who, `/alerts/${segment(alertId)}`, contract.alert, { signal }),

	evaluate: (who: Identity, alertId: string, asOf: IsoDate, signal?: AbortSignal) =>
		read(who, `/alerts/${segment(alertId)}/evaluate`, contract.evaluation, {
			method: "POST",
			body: { as_of: asOf },
			signal,
		}),

	decide: (who: Identity, alertId: string, decision: DecisionKind, note: string) =>
		read(who, `/alerts/${segment(alertId)}/decisions`, contract.alert, {
			method: "POST",
			body: { decision, note },
		}),

	fixDraft: async (who: Identity, alertId: string) => {
		const response = await send(who, `/alerts/${segment(alertId)}/fix`, {});
		const isWord = response.headers.get("Content-Type")?.includes("wordprocessingml") ?? false;
		return { content: await response.blob(), isWord };
	},

	runChat: (who: Identity, asOf: IsoDate, stage: Stage) =>
		read(who, "/chat/runs", contract.chatRun, { method: "POST", body: { as_of: asOf, stage } }),

	chatRuns: (who: Identity, signal?: AbortSignal) => read(who, "/chat/runs", contract.chatRuns, { signal }),

	resetDemo: (who: Identity) => send(who, "/demo/reset", { method: "POST" }),
};
