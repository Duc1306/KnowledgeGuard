import {
	array,
	boolean,
	DecodeError,
	isoDate,
	nullable,
	number,
	object,
	oneOf,
	string,
	type Decoded,
	type Decoder,
} from "./decode.ts";

/** Kiểu dữ liệu của `docs/delivery-plan/api.md`, suy ra từ phần đọc JSON. */

const docStatus = oneOf("published", "archived");
const label = oneOf("CONFLICT", "STALE", "COMPATIBLE", "NEEDS_REVIEW");
const alertStatus = oneOf("pending", "approved", "exception", "verifying", "resolved");
const decisionKind = oneOf("approve", "exception", "verify");
const stage = oneOf("before", "after");
const role = oneOf("hr", "doc_owner", "ai_team", "staff");

export type Label = Decoded<typeof label>;
export type AlertStatus = Decoded<typeof alertStatus>;
export type DecisionKind = Decoded<typeof decisionKind>;
export type Stage = Decoded<typeof stage>;
export type Role = Decoded<typeof role>;

export const health = object({
	status: string,
	auth: oneOf("demo", "password"),
	needs_first_account: boolean,
	judge: string,
	retrieval: string,
	llm_configured: boolean,
	today: isoDate,
});
export type Health = Decoded<typeof health>;

export const account = object({
	username: string,
	display_name: string,
	role,
	active: boolean,
	must_change_password: boolean,
	/** Khớp với người phụ trách ghi trong tài liệu. Trống khi vai trò không cần. */
	unit: string,
});
export type Account = Decoded<typeof account>;
export const accounts = array(account);

/** Một lần xác nhận hoặc bỏ xác nhận nguồn chuẩn. */
const authorityChange = object({ confirmed: boolean, changed_by: string, changed_at: string });
export type AuthorityChange = Decoded<typeof authorityChange>;

export const documentInfo = object({
	doc_id: string,
	version: string,
	title: string,
	owner: string,
	status: docStatus,
	effective_from: isoDate,
	effective_to: nullable(isoDate),
	supersedes: nullable(string),
	/** Đã có người xác nhận phiên bản này là nguồn chuẩn. */
	confirmed: boolean,
	/** Người đang xem được xác nhận hoặc bỏ xác nhận phiên bản này. */
	can_confirm: boolean,
	/** Cũ nhất trước. Trống khi kho xác nhận từ trước khi có lịch sử, hoặc khi người xem không đủ quyền. */
	authority_changes: array(authorityChange),
	versions: array(string),
	/** `null` khi vai đang chọn không được xem tài liệu. */
	visible_to: nullable(array(role)),
	readable: boolean,
});
export type DocumentInfo = Decoded<typeof documentInfo>;
export const documents = array(documentInfo);

const visiblePassage = object({
	chunk_id: string,
	doc_id: string,
	version: string,
	title: string,
	owner: string,
	locator: string,
	heading: string,
	quote: string,
	status: docStatus,
	effective_from: isoDate,
	effective_to: nullable(isoDate),
});
export type VisiblePassage = Decoded<typeof visiblePassage>;

/** Đoạn mà vai trò không được xem. API chỉ bảo đảm mã tài liệu và người phụ trách. */
const hiddenPassage = object({ doc_id: string, owner: string });
export type HiddenPassage = Decoded<typeof hiddenPassage> & { quote: null };

export type Passage = VisiblePassage | HiddenPassage;

export const passage: Decoder<Passage> = (value, path) =>
	isHidden(value) ? { ...hiddenPassage(value, path), quote: null } : visiblePassage(value, path);

function isHidden(value: unknown): boolean {
	return typeof value === "object" && value !== null && "quote" in value && value.quote === null;
}

export const documentVersion = object({ document: documentInfo, chunks: array(visiblePassage) });
export type DocumentVersion = Decoded<typeof documentVersion>;

export const upload = object({
	document: documentInfo,
	kind: oneOf("new", "new_version", "unchanged"),
	changed_clauses: array(string),
	/** Phần của file gốc mà hệ thống không đọc được. */
	warnings: array(string),
});
export type Upload = Decoded<typeof upload>;

const decision = object({
	decision: decisionKind,
	decided_by: string,
	decided_at: string,
	note: string,
});
export type Decision = Decoded<typeof decision>;

const rawAlert = object({
	alert_id: string,
	label,
	as_of: isoDate,
	status: alertStatus,
	assignee: string,
	due_on: isoDate,
	overdue: boolean,
	judge: string,
	hidden: boolean,
	reason: nullable(string),
	question: nullable(string),
	ask: nullable(string),
	proposed_text: nullable(string),
	problems: array(string),
	/** Người đang xem phụ trách cảnh báo này. */
	can_decide: boolean,
	can_approve: boolean,
	source: passage,
	/** Đã có người xác nhận tài liệu ở `source` là nguồn chuẩn. */
	source_official: boolean,
	target: passage,
	superseded: nullable(passage),
	decisions: array(decision),
});
type RawAlert = Decoded<typeof rawAlert>;

/** Vai trò không được xem một trong hai nguồn, nên không có nội dung nào để hiển thị. */
export type HiddenAlert = Pick<
	RawAlert,
	"alert_id" | "label" | "as_of" | "status" | "assignee" | "due_on" | "overdue"
> & { hidden: true; source: Pick<Passage, "doc_id" | "owner">; target: Pick<Passage, "doc_id" | "owner"> };

export type OpenAlert = Omit<RawAlert, "hidden" | "reason" | "source" | "target" | "superseded"> & {
	hidden: false;
	reason: string;
	source: VisiblePassage;
	target: VisiblePassage;
	superseded: VisiblePassage | null;
};

export type Alert = HiddenAlert | OpenAlert;

export const alert: Decoder<Alert> = (value, path) => {
	const raw = rawAlert(value, path);
	if (raw.hidden) return { ...raw, hidden: true };
	const visible = (part: Passage, name: string): VisiblePassage => {
		if (part.quote === null) throw new DecodeError(`${path}.${name}.quote`, "chuỗi");
		return part;
	};
	return {
		...raw,
		hidden: false,
		reason: string(raw.reason, `${path}.reason`),
		source: visible(raw.source, "source"),
		target: visible(raw.target, "target"),
		superseded: raw.superseded && visible(raw.superseded, "superseded"),
	};
};
export const alerts = array(alert);

export const evaluation = object({
	as_of: isoDate,
	label,
	reason: string,
	source: visiblePassage,
	upcoming: nullable(string),
});
export type Evaluation = Decoded<typeof evaluation>;

const keptPair = object({ source: passage, target: passage, reason: string });

/** Điều khoản không được quét, hoặc đoạn liên quan chưa được đối chiếu. */
const uncheckedPassage = object({ passage, reason: string });
export type UncheckedPassage = Decoded<typeof uncheckedPassage>;

export const scanResult = object({
	doc_id: string,
	as_of: isoDate,
	judge: string,
	duration_ms: number,
	cost_usd: nullable(number),
	alerts,
	compatible: array(keptPair),
	upcoming: array(keptPair),
	unchecked: array(uncheckedPassage),
});
export type ScanResult = Decoded<typeof scanResult>;

export const auditResult = object({
	as_of: isoDate,
	judge: string,
	duration_ms: number,
	cost_usd: nullable(number),
	documents: number,
	clauses: number,
	/** Số cặp đã có kết luận. Nhỏ hơn `related_pairs` khi lượt rà soát dừng sớm hoặc có cặp gặp lỗi. */
	pairs: number,
	related_pairs: number,
	/** Lượt chạy dừng vì hết ngân sách. Chạy lại cùng ngày thì làm tiếp phần còn lại. */
	out_of_budget: boolean,
	alerts,
	compatible: array(keptPair),
	unchecked: array(uncheckedPassage),
	/** Tài liệu không áp dụng vào ngày đối chiếu. */
	skipped: array(object({ document: documentInfo, reason: string })),
});
export type AuditResult = Decoded<typeof auditResult>;

const count = object({ CONFLICT: number, STALE: number, NEEDS_REVIEW: number });
/** Cảnh báo chưa xử lý xong, gồm cả cảnh báo đã đồng ý sửa nhưng chưa có bản sửa. */
export const overview = object({
	today: isoDate,
	documents: number,
	unfinished: number,
	overdue: number,
	labels: count,
	statuses: object({ pending: number, approved: number, exception: number, verifying: number, resolved: number }),
	owners: array(object({ assignee: string, next_due: isoDate, labels: count, overdue: number })),
});
export type Overview = Decoded<typeof overview>;

export const rescanResult = object({ resolved: alerts, remaining: alerts });
export type RescanResult = Decoded<typeof rescanResult>;

const chatAnswer = object({
	id: string,
	question: string,
	expected: string,
	expected_source: nullable(string),
	retrieved: array(passage),
	answer: nullable(string),
	cited: array(string),
	source_correct: nullable(boolean),
	/** Chỉ khác `null` khi chatbot không trả lời được. Câu trả lời bị ẩn theo vai dùng `hidden`. */
	error: nullable(string),
	hidden: boolean,
});
export type ChatAnswer = Decoded<typeof chatAnswer>;

export const chatRun = object({
	run_id: string,
	stage,
	as_of: isoDate,
	model: nullable(string),
	created_at: string,
	answers: array(chatAnswer),
});
export type ChatRun = Decoded<typeof chatRun>;
export const chatRuns = array(chatRun);

export const failure = object({ error: object({ code: string, message: string }) });
