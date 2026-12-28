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
	/** Máy chủ được phép gửi nội dung tài liệu tới nhà cung cấp LLM. Không tính chatbot đích. */
	outbound: boolean,
	today: isoDate,
	/** Máy chủ có thư mục nhận bản nháp đã duyệt. */
	draft_folder: boolean,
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
	/** Trống khi kho không chia phòng ban. */
	department: string,
	/** Quản lý tài khoản. Khi kho không chia phòng ban thì mọi HR đều là `true`. */
	is_admin: boolean,
	/** Nơi nhận thông báo, do HR nhập. Trống thì chỉ có thông báo trong ứng dụng. */
	email: string,
});
export type Account = Decoded<typeof account>;
export const accounts = array(account);

/** Một phiên đăng nhập còn hạn. `last_seen` chính xác tới khoảng một phút. */
const loginSession = object({ started_at: string, last_seen: string, expires_at: string });
export type LoginSession = Decoded<typeof loginSession>;
export const loginSessions = array(loginSession);

/** Một lần xác nhận hoặc bỏ xác nhận nguồn chuẩn. */
const authorityChange = object({ confirmed: boolean, changed_by: string, changed_at: string });
export type AuthorityChange = Decoded<typeof authorityChange>;

/** Một lần đổi người được xem hoặc đổi việc được gửi ra ngoài. */
const accessChange = object({ visible_to: array(role), local_only: boolean, changed_by: string, changed_at: string });

/** Phần của file gốc mà bộ đọc bỏ qua. */
const gap = object({
	kind: oneOf(
		"page",
		"image",
		"text_box",
		"note",
		"embedded",
		"chart",
		"hidden_text",
		"margin",
		"comment",
		"symbol",
		"equation",
		"annotation",
		"table",
		"font",
		"struck",
		"markup",
		"ocr",
		"other",
	),
	reason: string,
	/** Phần bị bỏ có thể chứa quy định, nên có thể đổi kết luận. */
	matters: boolean,
	place: nullable(string),
	/** Chữ đầu của phần bị bỏ, khi lấy được. */
	excerpt: nullable(string),
});
export type Gap = Decoded<typeof gap>;

/** Một lần xác nhận đã tự đọc phần thiếu, hoặc rút lại xác nhận. */
const readingChange = object({
	confirmed: boolean,
	changed_by: string,
	note: string,
	changed_at: string,
	/** `false` khi danh sách phần thiếu đã đổi sau lần này. */
	is_current: boolean,
});
export type ReadingChange = Decoded<typeof readingChange>;

const reading = object({
	/** `unknown` là tài liệu có từ trước khi kho ghi mức đọc. */
	status: oneOf("full", "partial", "unknown"),
	/** Còn phần thiếu có thể đổi kết luận mà chưa ai xác nhận đã tự đọc. */
	needs_review: boolean,
	parser: nullable(string),
	/** Được đọc bằng bộ đọc cũ, có thể thiếu những gì bộ đọc hiện nay nhận ra. */
	outdated: boolean,
	pages: nullable(number),
	blocks: nullable(number),
	gaps: array(gap),
	/** Đã có người xác nhận tự đọc đúng các phần đang thiếu. */
	confirmed: boolean,
	history: array(readingChange),
});
export type Reading = Decoded<typeof reading>;

/** Phòng ban giữ tài liệu. Phòng ban trong `shared_with` chỉ được đọc. */
const documentDepartment = object({
	name: string,
	shared_with: array(string),
	/** Người đang xem được chọn phòng ban nào đọc cùng. */
	can_share: boolean,
	/** Người đang xem được chuyển tài liệu sang phòng ban khác. */
	can_move: boolean,
	/** Cũ nhất trước. */
	changes: array(
		object({ department: string, shared_with: array(string), changed_by: string, changed_at: string }),
	),
});
export type DocumentDepartment = Decoded<typeof documentDepartment>;
/** Rỗng khi kho không chia phòng ban. */
export const departments = array(string);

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
	/** `null` khi vai đang chọn không được xem tài liệu. */
	reading: nullable(reading),
	/** Người đang xem được xác nhận đã tự đọc phần còn thiếu, hoặc rút lại xác nhận. */
	can_confirm_reading: boolean,
	versions: array(string),
	/** Người đang xem phụ trách tài liệu: thêm phiên bản, đổi người xem và kiểm tra lại cảnh báo được. */
	can_update: boolean,
	/** Chưa ghi ai được xem, nên chỉ HR và người phụ trách thấy nội dung. Bản demo luôn là `false`. */
	awaiting_classification: boolean,
	/** Tệp của phiên bản này đã bị xóa hoặc thu hồi khỏi kho nguồn. Chỉ HR và người phụ trách còn xem được. */
	withdrawn: boolean,
	/** Tài liệu không được gửi ra dịch vụ bên ngoài. */
	local_only: boolean,
	/** Cũ nhất trước. Trống khi người xem không đủ quyền. */
	access_changes: array(accessChange),
	/** `null` khi vai đang chọn không được xem tài liệu. Trống khi còn chờ phân loại. */
	visible_to: nullable(array(role)),
	readable: boolean,
	/** `null` khi kho không chia phòng ban, hoặc khi người xem không đủ quyền. */
	department: nullable(documentDepartment),
});
export type DocumentInfo = Decoded<typeof documentInfo>;
export const documents = array(documentInfo);

/** Tài liệu còn phần chưa đọc được, nên không có cảnh báo không có nghĩa là không có vấn đề. */
const unreadDocument = object({ document: documentInfo, reason: string });
export type UnreadDocument = Decoded<typeof unreadDocument>;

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

const decisionFields = {
	decision: decisionKind,
	decided_by: string,
	decided_at: string,
	note: string,
	/** Ba trường sau chỉ có khi đánh dấu ngoại lệ, và đều không bắt buộc. */
	scope: string,
	basis: string,
	/** Ngày cuối cùng ngoại lệ còn giá trị. */
	expires_on: nullable(isoDate),
};
const decision = object(decisionFields);
export type Decision = Decoded<typeof decision>;

/** Một lần đổi người giữ việc, hoặc lần việc được mở lại. */
const taskEvent = object({
	kind: oneOf("reopened", "transferred", "escalated"),
	day: nullable(isoDate),
	at: nullable(string),
	actor: nullable(string),
	recipient_name: nullable(string),
	reason: nullable(string),
});
export type TaskEvent = Decoded<typeof taskEvent>;

/** Ai đang giữ việc và vì sao. */
const task = object({
	/** Tài khoản nhận việc. `null` ở bản demo, hoặc khi người xem không đủ quyền. */
	people: nullable(array(string)),
	reason: string,
	/** Vì sao không còn ai xử lý được, nên việc nằm ở hàng chờ của HR hoặc người phân xử. */
	attention: nullable(string),
	/** Việc của người đang xem. */
	mine: boolean,
	can_transfer: boolean,
	/** Gửi lại khi chuyển việc, để API từ chối khi người khác vừa chuyển. */
	revision: number,
	/** Cũ nhất trước. */
	history: array(taskEvent),
});
export type Task = Decoded<typeof task>;

/** Người nhận được một việc. */
const assignee = object({ username: string, name: string });
export type Assignee = Decoded<typeof assignee>;
export const assignees = array(assignee);

const rawAlert = object({
	alert_id: string,
	case_id: string,
	/** Dấu nhận dạng của bằng chứng đang hiển thị, gửi lại khi quyết định. */
	evidence: nullable(string),
	/** Bản đang áp dụng thay cho nguồn hoặc đích. Khác rỗng thì không quyết định trên cảnh báo này được nữa. */
	outdated: array(object({ side: oneOf("source", "target"), doc_id: string, version: string })),
	label,
	as_of: isoDate,
	status: alertStatus,
	assignee: string,
	task,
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
	/** Phần chưa đọc được của hai bản trong cảnh báo và của bản mới hơn đang chờ kiểm tra lại. */
	unread: array(unreadDocument),
	decisions: array(decision),
});
type RawAlert = Decoded<typeof rawAlert>;

/** Vai trò không được xem một trong hai nguồn, nên không có nội dung nào để hiển thị. */
export type HiddenAlert = Pick<
	RawAlert,
	"alert_id" | "case_id" | "label" | "as_of" | "status" | "assignee" | "task" | "due_on" | "overdue"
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

/** Vụ việc khác có thể là cùng vấn đề, hoặc đã được gộp vào vụ việc đang xem. */
const caseLink = object({
	case_id: string,
	other_id: string,
	state: oneOf("suggested", "linked"),
	decided_by: nullable(string),
	passage,
	alert_id: nullable(string),
	due_on: nullable(isoDate),
	can_decide: boolean,
});
export type CaseLink = Decoded<typeof caseLink>;

const caseFields = {
	case_id: string,
	/** `upcoming` là đoạn sẽ trái chính sách khi bản mới có hiệu lực, chưa phải cảnh báo. */
	status: oneOf("pending", "approved", "exception", "verifying", "resolved", "upcoming"),
	label,
	as_of: isoDate,
	applies_from: nullable(isoDate),
	/** Đã tới ngày trong `applies_from` nhưng chưa ai quét lại. */
	needs_check: boolean,
	assignee: string,
	task,
	due_on: nullable(isoDate),
	overdue: boolean,
	hidden: boolean,
	reason: nullable(string),
	source: passage,
	target: passage,
	/** Cảnh báo đại diện, trên phiên bản mới nhất. `null` khi việc mới chỉ sắp tới. */
	alert: nullable(alert),
	/** Số lần các lượt quét đã đối chiếu vụ việc này. */
	observations: number,
	last_as_of: isoDate,
	links: array(caseLink),
	continued_in: nullable(string),
};
const caseItem = object(caseFields);
/** Một vấn đề, dù được thấy ở nhiều lượt quét hoặc nhiều phiên bản. */
export type CaseItem = Decoded<typeof caseItem>;
export type CaseStatus = CaseItem["status"];
export const cases = array(caseItem);
export const linkedCase = caseItem;

const observation = object({
	observed_at: nullable(string),
	as_of: isoDate,
	applies_from: nullable(isoDate),
	label,
	judge: string,
	model: nullable(string),
	hidden: boolean,
	source: passage,
	target: passage,
});
export type Observation = Decoded<typeof observation>;

const caseDecision = object({ ...decisionFields, alert_id: string, hidden: boolean, target: passage });
export type CaseDecision = Decoded<typeof caseDecision>;

export const caseDetail = object({
	...caseFields,
	history: object({ observations: array(observation), decisions: array(caseDecision) }),
});
export type CaseDetail = Decoded<typeof caseDetail>;
/** Khác biệt giữa bản nháp và bản trong kho, và nơi sẽ ghi. Chưa ghi gì. */
export const draftPreview = object({
	/** Gửi lại khi xác nhận. API từ chối nếu có gì đã đổi từ lúc xem trước. */
	fingerprint: string,
	file_name: string,
	destination: string,
	is_word: boolean,
	doc_id: string,
	base_version: string,
	locator: string,
	before: string,
	after: string,
	/** Dòng thông tin đầu file khác với bản trong kho. Trống với file Word. */
	meta_changes: array(object({ field: string, before: string, after: string })),
	/** Tài liệu không mở cho mọi người mà bản nháp dựa vào. */
	restricted: array(object({ doc_id: string, owner: string })),
	/** Người đang xem phụ trách mọi tài liệu trong `restricted`. */
	can_acknowledge: boolean,
});
export type DraftPreview = Decoded<typeof draftPreview>;

/** Bản nháp đã đưa ra thư mục. Không phải là phiên bản của tài liệu. */
export const draft = object({
	id: number,
	file_name: string,
	/** `null` khi người xem không được quyết định cảnh báo. */
	destination: nullable(string),
	base_version: string,
	sha256: string,
	published_by: string,
	published_at: string,
	undone_by: nullable(string),
	undone_at: nullable(string),
	/** File so với lúc ghi. `null` khi đã hoàn tác. */
	file: nullable(oneOf("intact", "changed", "missing", "unavailable")),
	can_undo: boolean,
});
export type Draft = Decoded<typeof draft>;
export const drafts = array(draft);

export const evaluation = object({
	as_of: isoDate,
	label,
	reason: string,
	source: visiblePassage,
	upcoming: nullable(string),
});
export type Evaluation = Decoded<typeof evaluation>;

const pairFields = { source: passage, target: passage, reason: string };
const keptPair = object(pairFields);
/** `applies_from` là ngày đoạn bắt đầu trái. `null` khi cặp bị ẩn hoặc kết quả được lưu từ trước. */
const upcomingPair = object({ ...pairFields, applies_from: nullable(isoDate) });

/** Điều khoản không được quét, hoặc đoạn liên quan chưa được đối chiếu. */
const uncheckedPassage = object({ passage, reason: string });
export type UncheckedPassage = Decoded<typeof uncheckedPassage>;

/** Cặp đoạn tìm thấy mà chưa có kết luận hợp lệ, chia theo lý do. */
const missingPairs = object({
	/** Bộ đối chiếu lỗi hoặc trả kết luận không hợp lệ. */
	failed: number,
	/** Không được gửi ra ngoài. */
	blocked: number,
	/** Hết ngân sách, vượt số đoạn tối đa hoặc tác vụ đang tạm dừng. */
	unreached: number,
});
export type MissingPairs = Decoded<typeof missingPairs>;

export const scanResult = object({
	doc_id: string,
	as_of: isoDate,
	judge: string,
	duration_ms: number,
	cost_usd: nullable(number),
	/** Số cặp đoạn có kết luận hợp lệ, mỗi cặp tính một lần. `null` khi kết quả được lưu từ trước lúc có số này. */
	compared_pairs: nullable(number),
	missing_pairs: nullable(missingPairs),
	alerts,
	compatible: array(keptPair),
	upcoming: array(upcomingPair),
	unchecked: array(uncheckedPassage),
	unread: array(unreadDocument),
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
	unread: array(unreadDocument),
	/** Tài liệu không áp dụng vào ngày đối chiếu. */
	skipped: array(object({ document: documentInfo, reason: string })),
});
export type AuditResult = Decoded<typeof auditResult>;

const count = object({ CONFLICT: number, STALE: number, NEEDS_REVIEW: number });
/** Trung vị số ngày trên `cases` vụ việc. `null` khi chưa có vụ việc nào tính được. */
const days = object({ median: nullable(number), cases: number });
export type Days = Decoded<typeof days>;
const followUp = object({
	/** Số vụ việc từng được mở lại. */
	reopened: number,
	to_close: days,
	/** Từ ngày hướng dẫn bắt đầu trái tới ngày xử lý xong. */
	wrong: days,
	/** Như trên, tính tới hôm nay với việc còn mở. */
	still_wrong: days,
});
export type FollowUp = Decoded<typeof followUp>;
/** Cảnh báo chưa xử lý xong, gồm cả cảnh báo đã đồng ý sửa nhưng chưa có bản sửa. */
export const overview = object({
	today: isoDate,
	documents: number,
	unfinished: number,
	overdue: number,
	labels: count,
	statuses: object({ pending: number, approved: number, exception: number, verifying: number, resolved: number }),
	owners: array(object({ assignee: string, next_due: isoDate, labels: count, overdue: number })),
	/** Đoạn sẽ trái chính sách khi bản mới có hiệu lực. */
	upcoming: number,
	follow_up: followUp,
	/** Ngoại lệ hết hạn trong 30 ngày tới, sớm nhất trước. */
	expiring: array(
		object({ case_id: string, alert_id: string, target: passage, expires_on: isoDate, decided_by: string }),
	),
});
export type Overview = Decoded<typeof overview>;

export const rescanResult = object({
	resolved: alerts,
	remaining: alerts,
	/** Phần đọc được đã phù hợp, nhưng cảnh báo chưa đóng vì tài liệu trong `unread` còn đọc thiếu. */
	held: alerts,
	unread: array(unreadDocument),
	/** Đoạn không được gửi cho LLM, nên cảnh báo của nó chưa đóng được. */
	unchecked: array(uncheckedPassage),
});
export type RescanResult = Decoded<typeof rescanResult>;

const jobStatus = oneOf("queued", "running", "paused", "failed", "canceled", "outdated", "done");
export type JobStatus = Decoded<typeof jobStatus>;
const jobKind = oneOf("scan", "audit", "rescan");
export type JobKind = Decoded<typeof jobKind>;

/** Một lượt quét, rà soát hoặc quét lại chạy trong nền. */
export const job = object({
	job_id: string,
	kind: jobKind,
	/** `null` khi rà soát toàn kho, hoặc khi quản trị xem tác vụ về tài liệu của phòng ban khác. */
	doc_id: nullable(string),
	as_of: isoDate,
	judge: string,
	status: jobStatus,
	/** Vì sao tác vụ dừng, hoặc vì sao đang chờ để thử lại. */
	stop: nullable(object({ code: string, reason: string })),
	requested_by: string,
	judged: number,
	/** Cặp đã hỏi mà bộ đối chiếu không cho kết luận hợp lệ. */
	failed: number,
	/** `null` khi chưa biết. Với lượt quét, đây là số ít nhất. */
	remaining: nullable(number),
	/** Gồm cả `uncertain_usd`, phần của các lần gọi LLM không có câu trả lời. */
	cost_usd: number,
	uncertain_usd: number,
	next_try_at: nullable(string),
	created_at: string,
	finished_at: nullable(string),
	/** Tài liệu, quyền hoặc cách đối chiếu đã đổi, nên có một tác vụ mới thay cho tác vụ này. */
	replaced_by: nullable(string),
	has_result: boolean,
	can_cancel: boolean,
	can_resume: boolean,
	/** Tác vụ dừng vì cách đối chiếu đã đổi, và người xem được tạo lượt mới thay cho nó. */
	can_replace: boolean,
});
export type Job = Decoded<typeof job>;
export const jobs = array(job);

export type JobResult =
	| { kind: "scan"; result: ScanResult }
	| { kind: "audit"; result: AuditResult }
	| { kind: "rescan"; result: RescanResult };
export type JobDetail = { job: Job; outcome: JobResult | null };

export const jobDetail: Decoder<JobDetail> = (value, path) => {
	const read = job(value, path);
	const { result } = object({ result: (part) => part })(value, path);
	if (result === null) return { job: read, outcome: null };
	const place = `${path}.result`;
	switch (read.kind) {
		case "scan":
			return { job: read, outcome: { kind: "scan", result: scanResult(result, place) } };
		case "audit":
			return { job: read, outcome: { kind: "audit", result: auditResult(result, place) } };
		case "rescan":
			return { job: read, outcome: { kind: "rescan", result: rescanResult(result, place) } };
	}
};

/** Việc gửi nội dung ra ngoài và chi phí LLM trong ngày của cả hệ thống. */
export const outbound = object({
	/** Máy chủ được cấu hình để gửi. Công tắc `stopped` chỉ thu hẹp thêm. */
	allowed: boolean,
	stopped: boolean,
	can_change: boolean,
	/** Mới nhất trước. */
	history: array(object({ stopped: boolean, changed_by: string, note: string, changed_at: string })),
	today: object({ calls: number, cost_usd: number, uncertain_usd: number, max_usd: number }),
});
export type Outbound = Decoded<typeof outbound>;

const sourceFile = object({
	file_key: string,
	path: string,
	state: oneOf("waiting", "imported", "needs_info", "needs_approval", "needs_fix", "removed"),
	problem: nullable(string),
	/** Giờ sửa tệp, không phải ngày hiệu lực. */
	modified_at: string,
	synced_at: nullable(string),
	doc_id: nullable(string),
	version: nullable(string),
	/** Của nội dung mà người dùng đang xem. Gửi lại khi nhập để API biết tệp chưa đổi. */
	checksum: nullable(string),
	needs_meta: boolean,
	can_import: boolean,
});
export type SourceFile = Decoded<typeof sourceFile>;

/** Thư mục được theo dõi. Hệ thống chỉ đọc thư mục này. */
export const source = object({
	enabled: boolean,
	can_sync: boolean,
	autoscan: boolean,
	status: nullable(
		object({
			synced_at: nullable(string),
			checked_at: nullable(string),
			lost_since: nullable(string),
			problem: nullable(string),
			rejected: array(object({ path: string, reason: string })),
		}),
	),
	files: array(sourceFile),
});
export type Source = Decoded<typeof source>;

const noticeKind = oneOf("opened", "reopened", "transferred", "escalated", "unattended");
export type NoticeKind = Decoded<typeof noticeKind>;
const notice = object({
	id: number,
	kind: noticeKind,
	case_id: string,
	created_at: string,
	read: boolean,
	/** Việc còn mở và người đang xem vẫn đang giữ nó. */
	current: boolean,
	due_on: nullable(isoDate),
});
export type NoticeItem = Decoded<typeof notice>;
/** Thông báo của người đang đăng nhập, mới nhất trước. Bản demo luôn trống. */
export const notifications = object({ unread: number, items: array(notice) });
export type Notifications = Decoded<typeof notifications>;

/** Tình trạng gửi email thông báo. */
export const outbox = object({
	/** Vì sao máy chủ không gửi email. `null` khi kênh này đang bật. */
	problem: nullable(string),
	stopped: boolean,
	counts: object({ waiting: number, sent: number, failed: number, dropped: number }),
	problems: array(
		object({
			id: number,
			username: string,
			status: oneOf("waiting", "failed"),
			problem: string,
			attempts: number,
			kind: noticeKind,
			case_id: string,
		}),
	),
});
export type Outbox = Decoded<typeof outbox>;

const dayKind = oneOf("off", "work");
export type DayKind = Decoded<typeof dayKind>;
const markedDay = object({ day: isoDate, kind: dayKind, note: string });
export type MarkedDay = Decoded<typeof markedDay>;
/** Ngày nghỉ và ngày làm bù do HR khai báo. Trống thì chỉ cuối tuần được bỏ qua. */
export const calendar = object({
	days: array(markedDay),
	can_change: boolean,
	/** Mới nhất trước. `kind` là `null` khi bỏ khai báo. */
	changes: array(
		object({
			days: array(isoDate),
			kind: nullable(dayKind),
			note: string,
			changed_by: string,
			changed_at: string,
		}),
	),
});
export type Calendar = Decoded<typeof calendar>;

const targetKind = oneOf("sample", "http");
export type TargetKind = Decoded<typeof targetKind>;

const outcome = oneOf(
	"correct",
	/** Nguồn không có gì sai, chờ người duyệt chốt câu trả lời. */
	"needs_review",
	"index_outdated",
	"source_missing",
	"wrong_answer",
	"unchecked",
	"error",
);
export type Outcome = Decoded<typeof outcome>;

const sourceRef = object({ doc_id: string, version: string, locator: nullable(string) });
export type SourceRef = Decoded<typeof sourceRef>;

const chatReview = object({ correct: boolean, reviewed_by: string, note: string, reviewed_at: string });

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
	/** Đoạn liên quan không được gửi cho LLM, nên câu trả lời chưa xét tới. */
	withheld: array(uncheckedPassage),
	outcome,
	/** Nguồn sai ở đâu. Trống khi không có gì để nói, hoặc khi vai không được xem đủ các nguồn. */
	reason: string,
	/** Nguồn chatbot tự khai, gồm cả nguồn không có trong kho. */
	sources: array(sourceRef),
	/** Cũ nhất trước. */
	reviews: array(chatReview),
	can_review: boolean,
});
export type ChatAnswer = Decoded<typeof chatAnswer>;

export const chatRun = object({
	run_id: string,
	stage,
	as_of: isoDate,
	model: nullable(string),
	created_at: string,
	target: targetKind,
	target_name: string,
	prompt_version: nullable(string),
	retrieval: nullable(string),
	index_version: nullable(string),
	/** Lần chạy thứ mấy của cùng chatbot ở cùng giai đoạn. */
	run_number: number,
	/** Các bản đang áp dụng trong kho lúc chạy. Trống với lượt lưu trước khi có thông tin này. */
	library: array(object({ doc_id: string, version: string })),
	answers: array(chatAnswer),
});
export type ChatRun = Decoded<typeof chatRun>;
export const chatRuns = array(chatRun);

/** `problem` khác `null` khi đã khai báo chatbot nhưng chính sách chưa cho gửi câu hỏi tới đó. */
const chatTarget = object({ kind: targetKind, name: string, problem: nullable(string) });
export type ChatTarget = Decoded<typeof chatTarget>;
export const chatTargets = array(chatTarget);

/** Câu hỏi tự do. Chỉ có tài liệu mà người hỏi được xem, và không được lưu. */
export const chatReply = object({
	question: string,
	as_of: isoDate,
	answer: nullable(string),
	/** Chỉ khác `null` khi chatbot không trả lời được. */
	error: nullable(string),
	retrieved: array(passage),
	cited: array(string),
	/** Phần của `cited` đang có cảnh báo chưa xử lý vào ngày được hỏi. */
	doubted: array(string),
	withheld: array(uncheckedPassage),
});
export type ChatReply = Decoded<typeof chatReply>;

const syncGap = oneOf(
	/** Việc có từ trước khi lưu nội dung câu hỏi, và không còn lượt chạy nào cho biết câu gốc. */
	"question_unknown",
	"not_asked",
	"duplicate_id",
	"question_changed",
	"too_early",
	"no_answer",
	"wrong_source",
	"not_reviewed",
	"wrong_answer",
);
export type SyncGap = Decoded<typeof syncGap>;

/** Câu chưa được xác nhận lại ở lượt mới nhất. Câu bị đổi nội dung dưới cùng mã là hai câu, khác `key`. */
const missingQuestion = object({
	key: number,
	id: string,
	/** Câu gốc. `null` khi lượt chạy đã bị dọn hoặc người này không được xem. */
	question: nullable(string),
	reason: syncGap,
	can_waive: boolean,
	/** Bỏ câu này sẽ đóng việc dù chưa có câu nào được xác nhận đúng. */
	closes_task: boolean,
});
export type MissingQuestion = Decoded<typeof missingQuestion>;

/** Chatbot đích còn dùng bản cũ của một tài liệu. Việc này tách khỏi cảnh báo tài liệu. */
export const syncTask = object({
	id: number,
	target: string,
	doc_id: string,
	as_of: isoDate,
	questions: array(string),
	opened_at: string,
	closed_at: nullable(string),
	closed_by: nullable(string),
	missing: array(missingQuestion),
	/** Số câu còn thiếu về tài liệu của phòng ban khác, không nêu mã. */
	missing_elsewhere: number,
	/** Câu đã được bỏ có lý do. `note` trống khi người này không được xem nguồn của câu. */
	waivers: array(
		object({ id: string, question: nullable(string), waived_by: string, waived_at: string, note: string }),
	),
	/** Việc được đóng vì mọi câu đều bị bỏ, chưa có câu nào được xác nhận đúng. */
	closed_unconfirmed: boolean,
});
export type SyncTask = Decoded<typeof syncTask>;
export const syncTasks = array(syncTask);

export const failure = object({ error: object({ code: string, message: string }) });
