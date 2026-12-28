import * as contract from "./contract.ts";
import type {
	Alert,
	CaseLink,
	CaseStatus,
	DayKind,
	DecisionKind,
	DocumentInfo,
	JobKind,
	Label,
	OpenAlert,
	Role,
	SourceFile,
	Stage,
	TargetKind,
} from "./contract.ts";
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

/** Chỉ gửi khi kho chia phòng ban. */
type DepartmentRights = { department?: string; is_admin?: boolean };
export type NewAccount = DepartmentRights & {
	username: string;
	display_name: string;
	role: Role;
	unit: string;
	email: string;
	password: string;
};
export type AccountChange = DepartmentRights & {
	display_name?: string;
	role?: Role;
	unit?: string;
	email?: string;
	active?: boolean;
	password?: string;
};

/** Điều kiện của ngoại lệ. Trường nào trống thì không gửi. */
export type ExceptionTerms = { scope?: string; basis?: string; expires_on?: IsoDate };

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

	loginSessions: (username: string, signal?: AbortSignal) =>
		read(null, `/accounts/${segment(username)}/sessions`, contract.loginSessions, { signal }),

	endLoginSessions: (username: string) =>
		send(null, `/accounts/${segment(username)}/sessions`, { method: "DELETE" }),

	documents: (who: Identity, signal?: AbortSignal) => read(who, "/documents", contract.documents, { signal }),

	documentVersion: (who: Identity, docId: string, version: string, signal?: AbortSignal) =>
		read(who, `/documents/${segment(docId)}/versions/${segment(version)}`, contract.documentVersion, { signal }),

	confirmSource: (who: Identity, { doc_id, version }: DocumentInfo, confirmed: boolean) =>
		read(who, `/documents/${segment(doc_id)}/versions/${segment(version)}/authority`, contract.documentInfo, {
			method: "PUT",
			body: { confirmed },
		}),

	/** Phiên bản chưa ghi ai được xem mà người gọi phụ trách, gồm cả dữ liệu có từ trước. */
	unclassified: (who: Identity, signal?: AbortSignal) =>
		read(who, "/documents/unclassified", contract.documents, { signal }),

	changeAccess: (who: Identity, { doc_id, version }: DocumentInfo, visibleTo: readonly Role[], localOnly: boolean | null) =>
		read(who, `/documents/${segment(doc_id)}/versions/${segment(version)}/access`, contract.documentInfo, {
			method: "PUT",
			body: { visible_to: visibleTo, local_only: localOnly },
		}),

	departments: (who: Identity, signal?: AbortSignal) => read(who, "/departments", contract.departments, { signal }),

	/** Không trả về tài liệu, vì người chuyển có thể không còn được xem nó. */
	changeDepartment: (who: Identity, docId: string, department: string, sharedWith: readonly string[]) =>
		send(who, `/documents/${segment(docId)}/department`, {
			method: "PUT",
			body: { department, shared_with: sharedWith },
		}),

	confirmReading: (who: Identity, { doc_id, version }: DocumentInfo, confirmed: boolean, note: string) =>
		read(
			who,
			`/documents/${segment(doc_id)}/versions/${segment(version)}/reading-confirmations`,
			contract.documentInfo,
			{ method: "POST", body: { confirmed, note } },
		),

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

	startJob: (who: Identity, kind: JobKind, docId: string | null, asOf: IsoDate) =>
		read(who, "/jobs", contract.job, { method: "POST", body: { kind, doc_id: docId, as_of: asOf } }),

	jobs: (who: Identity, signal?: AbortSignal) => read(who, "/jobs", contract.jobs, { signal }),

	job: (who: Identity, jobId: string, signal?: AbortSignal) =>
		read(who, `/jobs/${segment(jobId)}`, contract.jobDetail, { signal }),

	cancelJob: (who: Identity, jobId: string) =>
		read(who, `/jobs/${segment(jobId)}/cancel`, contract.job, { method: "POST" }),

	resumeJob: (who: Identity, jobId: string) =>
		read(who, `/jobs/${segment(jobId)}/resume`, contract.job, { method: "POST" }),

	/** Trả về lượt mới. Bấm hai lần vẫn nhận cùng một lượt. */
	replaceJob: (who: Identity, jobId: string) =>
		read(who, `/jobs/${segment(jobId)}/replace`, contract.job, { method: "POST" }),

	outbound: (who: Identity, signal?: AbortSignal) => read(who, "/outbound", contract.outbound, { signal }),

	stopOutbound: (who: Identity, stopped: boolean, note: string) =>
		read(who, "/outbound/stop", contract.outbound, { method: "PUT", body: { stopped, note } }),

	source: (who: Identity, signal?: AbortSignal) => read(who, "/source", contract.source, { signal }),

	syncSource: (who: Identity) => read(who, "/source/sync", contract.source, { method: "POST" }),

	importFile: (who: Identity, { file_key, checksum }: SourceFile, meta: DocumentMeta | null) =>
		read(who, `/source/files/${segment(file_key)}/import`, contract.documentInfo, {
			method: "POST",
			body: { checksum: checksum ?? "", meta },
		}),

	cases: (
		who: Identity,
		filter: { status: CaseStatus | null; label: Label | null; mine: boolean },
		signal?: AbortSignal,
	) => {
		const query = new URLSearchParams();
		if (filter.status !== null) query.set("status", filter.status);
		if (filter.label !== null) query.set("label", filter.label);
		if (filter.mine) query.set("mine", "true");
		return read(who, `/cases?${query}`, contract.cases, { signal });
	},

	caseDetail: (who: Identity, caseId: string, signal?: AbortSignal) =>
		read(who, `/cases/${segment(caseId)}`, contract.caseDetail, { signal }),

	/** `same` là hai vụ việc cùng một vấn đề. `false` để giữ riêng hoặc tách ra. */
	linkCases: (who: Identity, { case_id, other_id }: CaseLink, same: boolean) =>
		read(who, `/cases/${segment(case_id)}/links`, contract.linkedCase, {
			method: "POST",
			body: { other_id, same },
		}),

	assignees: (who: Identity, caseId: string, signal?: AbortSignal) =>
		read(who, `/cases/${segment(caseId)}/assignees`, contract.assignees, { signal }),

	/** `revision` lấy từ việc đang xem, để API từ chối khi người khác vừa chuyển. */
	transferCase: (who: Identity, caseId: string, to: string, reason: string, revision: number) =>
		read(who, `/cases/${segment(caseId)}/transfers`, contract.linkedCase, {
			method: "POST",
			body: { to, reason, revision },
		}),

	notifications: (who: Identity, signal?: AbortSignal) =>
		read(who, "/notifications", contract.notifications, { signal }),

	readNotifications: (who: Identity, ids: readonly number[]) =>
		read(who, "/notifications/read", contract.notifications, { method: "POST", body: { ids } }),

	outbox: (who: Identity, signal?: AbortSignal) => read(who, "/outbox", contract.outbox, { signal }),

	retryEmail: (who: Identity, id: number) =>
		read(who, `/outbox/${id}/retry`, contract.outbox, { method: "POST" }),

	calendar: (who: Identity, signal?: AbortSignal) => read(who, "/calendar", contract.calendar, { signal }),

	/** `kind` là `null` để bỏ khai báo. */
	markDays: (who: Identity, days: readonly IsoDate[], kind: DayKind | null, note: string) =>
		read(who, "/calendar", contract.calendar, { method: "PUT", body: { days, kind, note } }),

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

	/** Gửi kèm dấu của bằng chứng đang xem, để API từ chối khi bằng chứng đã đổi. */
	decide: (who: Identity, alert: OpenAlert, decision: DecisionKind, note: string, terms: ExceptionTerms = {}) =>
		read<Alert>(who, `/alerts/${segment(alert.alert_id)}/decisions`, contract.alert, {
			method: "POST",
			body: { decision, note, evidence: alert.evidence, ...terms },
		}),

	fixDraft: async (who: Identity, alertId: string) => {
		const response = await send(who, `/alerts/${segment(alertId)}/fix`, {});
		const isWord = response.headers.get("Content-Type")?.includes("wordprocessingml") ?? false;
		return { content: await response.blob(), isWord };
	},

	draftPreview: (who: Identity, alertId: string) =>
		read(who, `/alerts/${segment(alertId)}/draft-preview`, contract.draftPreview),

	drafts: (who: Identity, alertId: string, signal?: AbortSignal) =>
		read(who, `/alerts/${segment(alertId)}/drafts`, contract.drafts, { signal }),

	publishDraft: (who: Identity, alertId: string, fingerprint: string, acknowledged: boolean) =>
		read(who, `/alerts/${segment(alertId)}/drafts`, contract.draft, {
			method: "POST",
			body: { fingerprint, acknowledge_restricted: acknowledged },
		}),

	undoDraft: (who: Identity, alertId: string, draftId: number) =>
		read(who, `/alerts/${segment(alertId)}/drafts/${draftId}/undo`, contract.draft, { method: "POST" }),

	runChat: (who: Identity, asOf: IsoDate, stage: Stage, target: TargetKind) =>
		read(who, "/chat/runs", contract.chatRun, { method: "POST", body: { as_of: asOf, stage, target } }),

	askChat: (who: Identity, question: string) =>
		read(who, "/chat/ask", contract.chatReply, { method: "POST", body: { question } }),

	reviewChatAnswer: (who: Identity, runId: string, answerId: string, correct: boolean, note: string) =>
		read(who, `/chat/runs/${segment(runId)}/answers/${segment(answerId)}/reviews`, contract.chatRun, {
			method: "POST",
			body: { correct, note },
		}),

	chatTargets: (who: Identity, signal?: AbortSignal) => read(who, "/chat/targets", contract.chatTargets, { signal }),

	syncTasks: (who: Identity, signal?: AbortSignal) => read(who, "/chat/sync-tasks", contract.syncTasks, { signal }),

	waiveQuestion: (who: Identity, taskId: number, key: number, note: string, closeTask: boolean) =>
		read(who, `/chat/sync-tasks/${taskId}/questions/${key}/waiver`, contract.syncTask, {
			method: "POST",
			body: { note, close_task: closeTask },
		}),

	chatRuns: (who: Identity, signal?: AbortSignal) => read(who, "/chat/runs", contract.chatRuns, { signal }),

	resetDemo: (who: Identity) => send(who, "/demo/reset", { method: "POST" }),
};
