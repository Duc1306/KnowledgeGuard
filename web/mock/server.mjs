// API giả lập để phát triển giao diện khi FastAPI chưa chạy. Không nằm trong bản build của web.
// MOCK_LLM=0 giả lập trường hợp chưa cấu hình LLM. MOCK_TODAY đổi ngày hôm nay.
import { createServer } from "node:http";
import { CASES, parseMarkdown, QUESTIONS, readFolder } from "./content.mjs";

const PORT = Number(process.env.MOCK_PORT ?? 8100);
const TODAY = process.env.MOCK_TODAY ?? "2027-01-12";
const LLM = process.env.MOCK_LLM !== "0";
/** Tài liệu giới hạn vai trò được xem, để minh họa cảnh báo bị ẩn. */
const VISIBLE_TO = { "FAQ-LV": ["hr"], "KT-CT": ["hr", "doc_owner"] };

/** Dấu không gửi ra ngoài và lịch sử đổi quyền xem, theo mã tài liệu. */
let ACCESS;

const DECIDERS = ["hr", "doc_owner"];
/** Kho giả lập chỉ có file Markdown, luôn được đọc đủ. */
const FULL_READING = { status: "full", needs_review: false, parser: "mock", outdated: false, pages: null, blocks: null, gaps: [], confirmed: false, history: [] };

let store;
let runs;
let syncTasks;
/** Tác vụ nền của bản giả lập xong ngay khi được tạo. */
let jobs;
let stops = [];
/** Ngày nghỉ và ngày làm bù đã khai báo trong bản giả lập. */
let calendarDays = [];
let calendarChanges = [];

function reset() {
	ACCESS = {};
	store = { versions: readFolder("docs/dev"), alerts: [] };
	runs = [];
	syncTasks = [];
	jobs = [];
}

class Failure extends Error {
	constructor(status, code, message) {
		super(message);
		Object.assign(this, { status, code });
	}
}

const latest = (docId) => store.versions.findLast((v) => v.doc_id === docId);
const canRead = (role, docId) => !VISIBLE_TO[docId] || VISIBLE_TO[docId].includes(role);

function documentView(version, role) {
	const info = { ...version, sections: undefined };
	const versions = store.versions.filter((v) => v.doc_id === info.doc_id).map((v) => v.version);
	const readable = canRead(role, info.doc_id);
	return { ...info, confirmed: Boolean(info.supersedes), can_confirm: readable && DECIDERS.includes(role), can_update: readable && DECIDERS.includes(role), awaiting_classification: false, withdrawn: false, local_only: Boolean(ACCESS[info.doc_id]?.local_only), access_changes: readable ? (ACCESS[info.doc_id]?.changes ?? []) : [], authority_changes: [], reading: readable ? FULL_READING : null, can_confirm_reading: false, versions, visible_to: readable ? (VISIBLE_TO[info.doc_id] ?? ["hr", "doc_owner", "ai_team", "staff"]) : null, readable, department: null };
}

function passage(version, locator, role) {
	const section = version.sections.find((s) => s.locator === locator);
	const { doc_id, title, owner, status, effective_from, effective_to } = version;
	if (!canRead(role, doc_id)) return concealed(version);
	return {
		chunk_id: `${doc_id}@${version.version}#${locator}`,
		doc_id,
		version: version.version,
		title,
		owner,
		locator,
		heading: section.heading,
		quote: section.quote,
		status,
		effective_from,
		effective_to,
	};
}

/** Đoạn bị ẩn chỉ còn mã tài liệu và người phụ trách. Mã đoạn không đọc được. */
const concealed = ({ doc_id, owner }) => ({
	chunk_id: "hidden-7f3a91c2",
	doc_id,
	version: null,
	title: null,
	owner,
	locator: null,
	heading: null,
	quote: null,
	status: null,
	effective_from: null,
	effective_to: null,
});

function alertView(alert, role) {
	const hidden = !canRead(role, alert.source[0].doc_id) || !canRead(role, alert.target[0].doc_id);
	const view = ([version, locator]) => (hidden ? concealed(version) : passage(version, locator, role));
	const { replace, source, target, superseded, ...rest } = alert;
	const quote = target[0].sections.find((s) => s.locator === target[1]).quote;
	return {
		...rest,
		judge: "mock",
		case_id: caseIdOf(alert),
		evidence: hidden ? null : alert.alert_id,
		outdated: [],
		task: taskOf(alert),
		overdue: alert.due_on < TODAY && !["resolved", "exception"].includes(alert.status),
		hidden,
		reason: hidden ? null : alert.reason,
		question: hidden ? null : alert.question,
		proposed_text: hidden || !replace ? null : quote.replace(...replace),
		can_decide: !hidden && DECIDERS.includes(role),
		can_approve: !hidden && alert.problems.length === 0 && DECIDERS.includes(role),
		source: view(source),
		source_official: true,
		target: view(target),
		superseded: superseded && view(superseded),
		unread: [],
	};
}

/** Bản demo không có tài khoản, nên chỉ có đơn vị nhận việc và lý do. */
const taskOf = ({ target }) => ({
	people: null,
	reason: `Phụ trách ${target[0].doc_id}, tài liệu có đoạn cần xem lại.`,
	attention: null,
	mine: false,
	can_transfer: false,
	revision: 0,
	history: [],
});

const placeKey = (a) => [a.source[0].doc_id, a.source[1], a.target[0].doc_id, a.target[1]].join("|");
const sameCase = (alert) => store.alerts.filter((a) => placeKey(a) === placeKey(alert));
const caseIdOf = (alert) => `VV-${sameCase(alert)[0].alert_id}`;

/** Các cảnh báo về cùng hai đoạn là một vụ việc. Bản giả lập không có việc sắp tới và gợi ý gộp. */
function caseViews(role) {
	const last = store.alerts.filter((a) => sameCase(a).at(-1) === a);
	return last
		.toSorted((a, b) => a.due_on.localeCompare(b.due_on))
		.map((a) => {
			const view = alertView(a, role);
			const { status, label, as_of, assignee, task, due_on, overdue, hidden, reason, source, target, case_id } = view;
			const seen = sameCase(a);
			return { case_id, status, label, as_of, applies_from: null, needs_check: false, assignee, task, due_on, overdue, hidden, reason, source, target, alert: view, observations: seen.length, last_as_of: as_of, links: [], continued_in: null };
		});
}

function caseDetail(id, role) {
	const found = caseViews(role).find((item) => item.case_id === id);
	if (!found) throw new Failure(404, "not_found", `Không có vụ việc ${id}. Quay lại hàng chờ.`);
	const seen = store.alerts.filter((a) => caseIdOf(a) === id).map((a) => alertView(a, role));
	return {
		...found,
		history: {
			observations: seen.map(({ as_of, label, judge, hidden, source, target }) => ({
				observed_at: null, as_of, applies_from: null, label, judge, model: null, hidden, source, target,
			})),
			decisions: seen.flatMap((a) =>
				a.decisions.map((d) => ({ ...d, alert_id: a.alert_id, hidden: a.hidden, target: a.target })),
			),
		},
	};
}

function scan({ doc_id, as_of }, role) {
	const source = latest(doc_id);
	if (!source) throw new Failure(404, "not_found", `Không có tài liệu ${doc_id}. Tải tài liệu lên trước khi quét.`);
	const cases = CASES[doc_id] ?? { alerts: [], compatible: [], due_on: as_of };
	const old = source.supersedes && latest(source.supersedes);
	const early = as_of < source.effective_from;
	const found = early ? [] : cases.alerts;
	const alerts = found.map((item) => {
		const [docId, locator] = item.target;
		const existing = store.alerts.find(
			(a) => a.target[0].doc_id === docId && a.target[1] === locator && a.as_of === as_of,
		);
		if (existing) return existing;
		// Hai đoạn không đổi thì ngoại lệ đã duyệt ở ngày khác được giữ lại cùng lịch sử.
		const excused = store.alerts.find(
			(a) =>
				a.status === "exception" &&
				a.target[0] === latest(docId) &&
				a.target[1] === locator &&
				a.source[0] === source,
		);
		const alert = {
			alert_id: `KG-${String(store.alerts.length + 1).padStart(3, "0")}`,
			label: item.label,
			as_of,
			status: excused ? "exception" : "pending",
			assignee: latest(docId).owner,
			due_on: cases.due_on,
			reason: item.reason,
			question: item.question ?? null,
			ask: item.question ? latest(docId).owner : null,
			problems: item.problems ?? [],
			replace: item.replace,
			source: [source, item.source],
			target: [latest(docId), locator],
			superseded: old ? [old, item.superseded] : null,
			decisions: excused ? [...excused.decisions] : [],
		};
		store.alerts.push(alert);
		return alert;
	});
	const unchecked = CASES[doc_id]
		? (cases.unchecked ?? [])
		: source.sections.map((s) => ({
				passage: [doc_id, s.locator],
				reason: `Kho không có bản cũ của ${doc_id} để so sánh, nên điều khoản này chưa được quét.`,
			}));
	const kept = (item, reason) => ({
		source: passage(source, item.source, role),
		target: passage(latest(item.target[0]), item.target[1], role),
		reason,
	});
	const failed = cases.alerts.filter((item) => item.problems?.length > 0).length;
	return {
		doc_id,
		as_of,
		judge: "mock",
		duration_ms: 1840,
		cost_usd: null,
		compared_pairs: cases.alerts.length + cases.compatible.length - failed,
		missing_pairs: {
			failed,
			blocked: 0,
			// Điều khoản của chính tài liệu đang quét được bỏ qua theo thiết kế, không phải cặp còn thiếu.
			unreached: unchecked.filter(({ passage: [docId] }) => docId !== doc_id).length,
		},
		alerts: alerts.map((a) => alertView(a, role)),
		compatible: cases.compatible.map((item) => kept(item, item.reason)),
		upcoming: early
			? cases.alerts.map((item) => ({
					...kept(item, `${doc_id} có hiệu lực từ ${vi(source.effective_from)}. Chuẩn bị sửa đoạn này trước ngày đó.`),
					applies_from: canRead(role, item.target[0]) ? source.effective_from : null,
				}))
			: [],
		unchecked: unchecked.map(({ passage: [docId, locator], reason }) => ({
			passage: passage(latest(docId), locator, role),
			reason: canRead(role, docId) ? reason : "Nội dung bị ẩn với vai đang chọn.",
		})),
		unread: [],
	};
}

const vi = (iso) => iso.split("-").reverse().join("/");

function evaluate(alert, as_of, role) {
	const [source, locator] = alert.source;
	const [target] = alert.target;
	const at = (label, reason, upcoming = null, from = alert.source) => ({
		as_of,
		label,
		reason,
		upcoming,
		source: passage(from[0], from[1], role),
	});
	if (as_of < target.effective_from) return at("COMPATIBLE", `${target.doc_id} chưa có hiệu lực vào ngày này.`);
	if (as_of >= source.effective_from) return at(alert.label, alert.reason);
	const upcoming = `${source.doc_id}, ${locator} có hiệu lực từ ${vi(source.effective_from)}. Chuẩn bị cập nhật trước ngày đó.`;
	if (!alert.superseded) return at("COMPATIBLE", `${source.doc_id} chưa có hiệu lực vào ngày này.`, upcoming);
	const old = alert.superseded[0].doc_id;
	if (alert.label === "STALE")
		return at(
			"COMPATIBLE",
			`${old} còn hiệu lực vào ngày này. Hai đoạn ghi cùng một mức.`,
			upcoming,
			alert.superseded,
		);
	return at(
		alert.label,
		alert.label === "CONFLICT"
			? `${old} còn hiệu lực vào ngày này, và mức trong ${target.doc_id} cũng khác ${old}.`
			: alert.reason,
		upcoming,
		alert.superseded,
	);
}

function requireRole(role, allowed, action) {
	if (!allowed.includes(role))
		throw new Failure(403, "forbidden", `Vai trò này không được ${action}. Chọn vai trò HR hoặc chủ tài liệu.`);
}

const RUNNERS = [...DECIDERS, "ai_team"];

function decide(alert, { decision, note, scope = "", basis = "", expires_on = null }, user, role) {
	requireRole(role, DECIDERS, "quyết định cảnh báo");
	if (decision === "approve" && alert.problems.length > 0)
		throw new Failure(409, "blocked", "Cảnh báo bị khóa duyệt vì trích dẫn không khớp. Quét lại tài liệu.");
	alert.status = { approve: "approved", exception: "exception", verify: "verifying" }[decision];
	alert.decisions.push({ decision, note, scope, basis, expires_on, decided_by: user, decided_at: new Date().toISOString() });
}

function fixDraft(alert) {
	const [version, locator] = alert.target;
	const next = version.version.replace(/\d+/, (n) => Number(n) + 1);
	const body = version.sections
		.map((s) => `## ${s.heading}\n\n${s.locator === locator ? s.quote.replace(...alert.replace) : s.quote}\n`)
		.join("\n");
	return `---\nid: ${version.doc_id}\nversion: ${next}\ntitle: "${version.title}"\nowner: ${version.owner}\nstatus: published\neffective_from: ${alert.source[0].effective_from}\neffective_to:\nsupersedes:\n---\n\n# ${version.title}\n\n${body}`;
}

function upload(text, role) {
	const parsed = parseMarkdown(text);
	if (!parsed)
		throw new Failure(
			400,
			"invalid_document",
			"File thiếu phần thông tin đầu trang. Thêm id, version, title, owner và ngày hiệu lực rồi tải lại.",
		);
	const previous = latest(parsed.doc_id);
	const same = store.versions.find((v) => v.doc_id === parsed.doc_id && v.version === parsed.version);
	const quotes = (v) => new Map((v?.sections ?? []).map((s) => [s.locator, s.quote]));
	if (same) {
		if (JSON.stringify(same.sections) !== JSON.stringify(parsed.sections))
			throw new Failure(
				409,
				"version_conflict",
				`Kho đã có ${parsed.doc_id} ${parsed.version} với nội dung khác. Tăng số phiên bản trong file rồi tải lại.`,
			);
		return { document: documentView(same, role), kind: "unchanged", changed_clauses: [], warnings: [] };
	}
	const base = quotes(previous ?? latest(parsed.supersedes));
	store.versions.push(parsed);
	return {
		document: documentView(parsed, role),
		kind: previous ? "new_version" : "new",
		changed_clauses: parsed.sections.filter((s) => base.get(s.locator) !== s.quote).map((s) => s.locator),
		warnings: [],
	};
}

function rescan({ doc_id }, role) {
	const mine = store.alerts.filter((a) => a.target[0].doc_id === doc_id && a.status !== "resolved");
	for (const alert of mine) {
		const section = latest(doc_id).sections.find((s) => s.locator === alert.target[1]);
		if (alert.replace && !section?.quote.includes(alert.replace[0])) alert.status = "resolved";
	}
	const view = (keep) => mine.filter(keep).map((a) => alertView(a, role));
	return {
		resolved: view((a) => a.status === "resolved"),
		remaining: view((a) => a.status !== "resolved"),
		unchecked: [],
		held: [],
		unread: [],
	};
}

function createJob({ kind, doc_id, as_of }, user, role) {
	if (kind === "audit") throw new Failure(400, "invalid_document", "API giả lập chưa rà soát được toàn kho.");
	const result = kind === "scan" ? scan({ doc_id, as_of }, role) : rescan({ doc_id }, role);
	const now = new Date().toISOString();
	const job = {
		job_id: `job-${jobs.length + 1}`,
		kind,
		doc_id,
		as_of,
		judge: "mock",
		status: "done",
		stop: null,
		requested_by: user,
		judged: Object.values(result).flat().length,
		failed: 0,
		remaining: 0,
		cost_usd: 0,
		uncertain_usd: 0,
		attempts: 0,
		next_try_at: null,
		documents: store.versions.length,
		created_at: now,
		started_at: now,
		finished_at: now,
		replaced_by: null,
		has_result: true,
		can_cancel: false,
		can_resume: false,
		can_replace: false,
	};
	jobs.unshift({ ...job, result });
	return job;
}

function outbound(role) {
	const today = { calls: 0, cost_usd: 0, uncertain_usd: 0, max_usd: 5 };
	return { allowed: LLM, stopped: stops[0]?.stopped ?? false, can_change: role === "hr", history: stops, today };
}

const ANSWERS = {
	before: {
		Q1: ["2 ngày mỗi tuần.", "HB-04", "Mục 4.2"],
		Q2: ["2 ngày mỗi tuần.", "HR-01", "Mục 2"],
		Q3: ["2 ngày mỗi tuần.", "FAQ-DN", "Câu 3"],
		Q4: ["2 ngày mỗi tuần.", "OB-REMOTE", "Trang 2"],
	},
	after: {
		Q1: ["Tối đa 1 ngày mỗi tuần.", "HR-02", "Mục 2.1"],
		Q2: ["2 ngày mỗi tuần.", "HR-01", "Mục 2"],
		Q3: ["2 ngày mỗi tuần.", "FAQ-DN", "Câu 3"],
		Q4: ["Bạn làm việc ở đâu và thuộc nhóm nhân viên nào?", null, null],
	},
};
const RETRIEVED = [
	["HR-02", "Mục 2.1"],
	["HB-04", "Mục 4.2"],
	["FAQ-HN", "Câu 8"],
	["HR-01", "Mục 2"],
	["FAQ-DN", "Câu 3"],
	["OB-REMOTE", "Trang 2"],
];

/** Chatbot đích giả lập: chỉ mục còn giữ HR-01, nên lượt "sau khi sửa" vẫn trả lời theo mức cũ. */
const STALE_INDEX = {
	Q1: ["2 ngày mỗi tuần.", "HR-01", "Mục 2"],
	Q2: ["2 ngày mỗi tuần.", "HR-01", "Mục 2"],
	Q3: ["2 ngày mỗi tuần.", "FAQ-DN", "Câu 3"],
	Q4: ["Bạn làm việc ở đâu và thuộc nhóm nhân viên nào?", null, null],
};
const TARGETS = [
	{ kind: "sample", name: "Chatbot mẫu", problem: null },
	{ kind: "http", name: "chatbot.vidu.example/hoi", problem: null },
];

function outcomeOf({ id, answer, source_correct, sources }, citation, target) {
	if (answer === null) return ["error", ""];
	if (!citation || source_correct) return ["needs_review", ""];
	if (target === "http" && id === "Q1" && latest(citation.doc)) {
		const [{ doc_id, version }] = sources;
		return ["index_outdated", `Chatbot còn dẫn ${doc_id} ${version}, tài liệu này không còn áp dụng vào ngày 04/01/2027.`];
	}
	return ["source_missing", `Không dẫn ${citation.doc}, ${citation.locator}.`];
}

function openSyncTask(target, as_of) {
	if (syncTasks.some((task) => task.target === target && task.closed_at === null)) return;
	const opened_at = new Date().toISOString();
	const id = syncTasks.length + 1;
	const task = { id, target, doc_id: "HR-01", as_of, questions: ["Q1"], opened_at, closed_at: null, closed_by: null };
	syncTasks.unshift({ ...task, missing_elsewhere: 0, waivers: [], closed_unconfirmed: false });
}

/** Chatbot giả lập không bao giờ đồng bộ, nên câu Q1 luôn còn thiếu và không bỏ được. */
const syncTaskViews = () =>
	syncTasks.map((task) => ({
		...task,
		missing: task.questions.map((id, key) => ({
			key,
			id,
			question: QUESTIONS.find((question) => question.id === id).question,
			reason: "wrong_source",
			can_waive: false,
			closes_task: true,
		})),
	}));

function review(runId, answerId, { correct, note }, user) {
	const run = runs.find((item) => item.run_id === runId);
	const answer = run?.answers.find((item) => item.id === answerId);
	if (!answer) throw new Failure(404, "not_found", "Không có câu trả lời này. Tải lại trang Kiểm tra chatbot.");
	answer.reviews.push({ correct, note, reviewed_by: user, reviewed_at: new Date().toISOString() });
	answer.outcome = correct ? "correct" : "wrong_answer";
	return run;
}

/** Trong bản giả lập, chỉ HR xác nhận được câu trả lời. */
const chatView = (run, role) => ({
	...run,
	answers: run.answers.map((answer) => ({
		...answer,
		can_review: role === "hr" && ["needs_review", "correct", "wrong_answer"].includes(answer.outcome),
	})),
});

/** Bản giả lập trả lời mọi câu bằng FAQ-HN, để xem được câu trả lời dẫn một nguồn đang có cảnh báo. */
function ask({ question }, role) {
	const retrieved = RETRIEVED.filter(([docId]) => latest(docId))
		.map(([docId, locator]) => passage(latest(docId), locator, role))
		.filter(({ quote }) => quote !== null)
		.slice(0, 5);
	const source = retrieved.find(({ doc_id }) => doc_id === "FAQ-HN");
	const cited = LLM && source ? [source.chunk_id] : [];
	return {
		question,
		as_of: "2027-01-04",
		answer: LLM ? (source?.quote ?? "Không tìm thấy trong tài liệu.") : null,
		error: LLM ? null : "Chưa có khóa LLM nên chatbot chưa trả lời. Đặt ANTHROPIC_API_KEY rồi chạy lại.",
		retrieved,
		cited,
		doubted: cited,
		withheld: [],
	};
}

function chat({ as_of, stage, target = "sample" }, role) {
	const isHttp = target === "http";
	const { name } = TARGETS.find(({ kind }) => kind === target);
	const answers = QUESTIONS.map(({ id, question, expected, citation }) => {
		const [answer, docId, locator] = (isHttp ? STALE_INDEX : ANSWERS[stage])[id];
		const cited = docId && latest(docId) ? [`${docId}@${latest(docId).version}#${locator}`] : [];
		const wanted = citation && latest(citation.doc);
		const expectedId = citation && `${citation.doc}@${wanted?.version ?? "v2"}#${citation.locator}`;
		const view = {
			id,
			question,
			expected,
			expected_source: citation && `${citation.doc}, ${citation.locator}`,
			retrieved: RETRIEVED.filter(([d]) => latest(d))
				.slice(0, 5)
				.map(([d, l]) => passage(latest(d), l, role)),
			answer: LLM ? answer : null,
			cited: LLM ? cited : [],
			source_correct: LLM && citation ? cited[0] === expectedId : null,
			error: LLM ? null : "Chưa có khóa LLM nên chatbot chưa trả lời. Đặt ANTHROPIC_API_KEY rồi chạy lại.",
			hidden: false,
			withheld: [],
			sources: LLM && docId ? [{ doc_id: docId, version: latest(docId).version, locator }] : [],
			reviews: [],
			can_review: false,
		};
		const [outcome, reason] = outcomeOf(view, citation, target);
		return { ...view, outcome, reason };
	});
	if (answers.some(({ outcome }) => outcome === "index_outdated")) openSyncTask(name, as_of);
	const run = {
		run_id: `run-${runs.length + 1}`,
		stage,
		as_of,
		model: LLM ? "mock" : null,
		created_at: new Date().toISOString(),
		target,
		target_name: name,
		prompt_version: isHttp ? "p1" : "mock",
		retrieval: isHttp ? null : "mock",
		index_version: isHttp ? "2026-12-20" : null,
		run_number: runs.filter((item) => item.target === target && item.stage === stage).length + 1,
		library: [...new Set(store.versions.map((v) => v.doc_id))].map((d) => ({ doc_id: d, version: latest(d).version })),
		answers,
	};
	runs.unshift(run);
	return run;
}

function findAlert(id) {
	const alert = store.alerts.find((a) => a.alert_id === id);
	if (!alert)
		throw new Failure(404, "not_found", `Không có cảnh báo ${id}. Quay lại hàng chờ và chọn cảnh báo khác.`);
	return alert;
}

async function readBody(request) {
	const parts = [];
	for await (const part of request) parts.push(part);
	const type = request.headers["content-type"] ?? "";
	const body = Buffer.concat(parts);
	if (type.startsWith("multipart/")) return new Response(body, { headers: { "Content-Type": type } }).formData();
	return body.length > 0 ? JSON.parse(body.toString()) : {};
}

function overview() {
	const LABELS = ["CONFLICT", "STALE", "NEEDS_REVIEW"];
	const open = store.alerts.filter((a) => ["pending", "approved", "verifying"].includes(a.status));
	const late = (alerts) => alerts.filter((a) => a.due_on < TODAY).length;
	const labels = (alerts) => Object.fromEntries(LABELS.map((l) => [l, alerts.filter((a) => a.label === l).length]));
	const byOwner = Object.entries(Object.groupBy(open, (a) => a.assignee));
	return {
		today: TODAY,
		documents: new Set(store.versions.map((v) => v.doc_id)).size,
		unfinished: open.length,
		overdue: late(open),
		labels: labels(open),
		statuses: Object.fromEntries(
			["pending", "approved", "exception", "verifying", "resolved"].map((s) => [
				s,
				store.alerts.filter((a) => a.status === s).length,
			]),
		),
		upcoming: 0,
		follow_up: {
			reopened: 0,
			to_close: { median: null, cases: 0 },
			wrong: { median: null, cases: 0 },
			still_wrong: { median: null, cases: 0 },
		},
		expiring: [],
		owners: byOwner.map(([assignee, alerts]) => ({
			assignee,
			next_due: alerts.map((a) => a.due_on).toSorted()[0],
			labels: labels(alerts),
			overdue: late(alerts),
		})),
	};
}

async function handle(request) {
	const url = new URL(request.url, "http://mock");
	const path = url.pathname
		.replace(/^\/api/, "")
		.split("/")
		.filter(Boolean)
		.map(decodeURIComponent);
	const role = request.headers["x-kg-role"] ?? "staff";
	const user = decodeURIComponent(request.headers["x-kg-user"] ?? "");
	const body = ["POST", "PUT"].includes(request.method) ? await readBody(request) : {};
	const [area, id, action] = path;
	if (request.method === "POST" && area === "chat" && path[3] === "answers") {
		requireRole(role, ["hr"], "xác nhận câu trả lời của chatbot");
		return chatView(review(action, path[4], body, user), role);
	}
	switch (`${request.method} ${area}${id ? "/x" : ""}${action ? `/${action}` : ""}`) {
		case "GET health":
			return {
				status: "ok",
				auth: "demo",
				needs_first_account: false,
				judge: "mock",
				retrieval: "mock",
				llm_configured: LLM,
				outbound: LLM,
				today: TODAY,
				draft_folder: false,
			};
		case "GET departments":
			return [];
		case "GET documents":
			return [...new Set(store.versions.map((v) => v.doc_id))].map((d) => documentView(latest(d), role));
		case "POST documents":
			requireRole(role, body.get("authoritative") === "true" ? DECIDERS : RUNNERS, "tải tài liệu này lên");
			if (!body.get("file").name.endsWith(".md"))
				throw new Failure(
					400,
					"invalid_document",
					"Bản này chưa nhận PDF tải lên. Chuyển nội dung sang file .md rồi tải lại.",
				);
			return upload(await body.get("file").text(), role);
		case "GET documents/x":
			return [];
		case "PUT documents/x/versions": {
			requireRole(role, DECIDERS, "đổi người được xem");
			const version = store.versions.find((v) => v.doc_id === id && v.version === path[3]);
			if (!version || path[4] !== "access") throw new Failure(404, "not_found", "API giả lập không có đường dẫn này.");
			const { visible_to } = body;
			const local_only = body.local_only ?? visible_to.length < 4;
			VISIBLE_TO[id] = visible_to;
			const change = { visible_to, local_only, changed_by: user, changed_at: new Date().toISOString() };
			ACCESS[id] = { local_only, changes: [...(ACCESS[id]?.changes ?? []), change] };
			return documentView(version, role);
		}
		case "GET documents/x/versions": {
			const version = store.versions.find((v) => v.doc_id === id && v.version === path[3]);
			if (!version)
				throw new Failure(404, "not_found", `Không có ${id} ${path[3]}. Mở kho tài liệu để chọn phiên bản khác.`);
			if (!canRead(role, id))
				throw new Failure(403, "forbidden", `Vai này không được xem ${id}. Liên hệ ${version.owner} để xin quyền.`);
			return {
				document: documentView(version, role),
				chunks: version.sections.map((s) => passage(version, s.locator, role)),
			};
		}
		case "POST documents/x/versions":
			throw new Failure(409, "blocked", `${id} ${path[3]} không còn phần thiếu nào cần xác nhận.`);
		case "POST scans":
			requireRole(role, RUNNERS, "chạy lượt quét");
			return scan(body, role);
		case "POST rescans":
			requireRole(role, RUNNERS, "chạy lượt quét");
			return rescan(body, role);
		case "POST jobs":
			requireRole(role, RUNNERS, "chạy tác vụ này");
			return createJob(body, user, role);
		case "GET jobs":
			requireRole(role, RUNNERS, "xem tác vụ nền");
			return jobs.map((job) => ({ ...job, result: undefined }));
		case "GET jobs/x": {
			requireRole(role, RUNNERS, "xem tác vụ nền");
			const job = jobs.find(({ job_id }) => job_id === id);
			if (!job) throw new Failure(404, "not_found", "Không có tác vụ này. Tải lại danh sách tác vụ.");
			return job;
		}
		case "GET outbound":
			requireRole(role, RUNNERS, "xem việc gửi ra ngoài");
			return outbound(role);
		case "PUT outbound/x":
			requireRole(role, ["hr"], "đổi công tắc gửi ra ngoài");
			if (body.stopped !== outbound(role).stopped)
				stops = [{ ...body, changed_by: user, changed_at: new Date().toISOString() }, ...stops];
			return outbound(role);
		case "GET source":
			requireRole(role, DECIDERS, "xem thư mục được theo dõi");
			return { enabled: false, status: null, files: [], can_sync: false, autoscan: false };
		case "GET alerts": {
			const [status, label] = ["status", "label"].map((key) => url.searchParams.get(key));
			return store.alerts
				.filter((a) => (!status || a.status === status) && (!label || a.label === label))
				.toSorted((a, b) => a.due_on.localeCompare(b.due_on))
				.map((a) => alertView(a, role));
		}
		case "GET cases": {
			const [status, label] = ["status", "label"].map((key) => url.searchParams.get(key));
			const isMine = (c) => url.searchParams.get("mine") !== "true" || (DECIDERS.includes(role) && c.assignee === user);
			return caseViews(role).filter(
				(c) => (!status || c.status === status) && (!label || c.label === label) && isMine(c),
			);
		}
		case "GET cases/x":
			return caseDetail(id, role);
		case "GET notifications":
			return { unread: 0, items: [] };
		case "GET calendar":
			return { days: calendarDays, can_change: role === "hr", changes: calendarChanges };
		case "PUT calendar": {
			requireRole(role, ["hr"], "khai báo ngày nghỉ");
			const { days, kind, note } = body;
			const kept = calendarDays.filter(({ day }) => !days.includes(day));
			const marked = kind === null ? [] : days.map((day) => ({ day, kind, note }));
			calendarDays = [...kept, ...marked].toSorted((a, b) => a.day.localeCompare(b.day));
			calendarChanges = [
				{ days, kind, note, changed_by: user, changed_at: new Date().toISOString() },
				...calendarChanges,
			];
			return { days: calendarDays, can_change: true, changes: calendarChanges };
		}
		case "GET overview":
			return overview();
		case "GET alerts/x":
			return alertView(findAlert(id), role);
		case "POST alerts/x/evaluate":
			return evaluate(findAlert(id), body.as_of, role);
		case "POST alerts/x/decisions":
			decide(findAlert(id), body, user, role);
			return alertView(findAlert(id), role);
		case "GET alerts/x/fix":
			requireRole(role, DECIDERS, "tải bản sửa");
			return fixDraft(findAlert(id));
		case "GET chat/x":
			if (id === "targets") return TARGETS;
			if (id === "sync-tasks") return syncTaskViews();
			return runs.map((run) => chatView(run, role));
		case "POST chat/x":
			if (id === "ask") return ask(body, role);
			requireRole(role, RUNNERS, "chạy bộ câu hỏi");
			return chatView(chat(body, role), role);
		case "POST demo/x":
			reset();
			return { documents: store.versions.length };
		default:
			throw new Failure(404, "not_found", "API giả lập không có đường dẫn này.");
	}
}

reset();
createServer(async (request, response) => {
	try {
		const result = await handle(request);
		const isText = typeof result === "string";
		response.writeHead(200, { "Content-Type": isText ? "text/markdown; charset=utf-8" : "application/json" });
		response.end(isText ? result : JSON.stringify(result));
	} catch (error) {
		if (!(error instanceof Failure)) console.error(error);
		response.writeHead(error.status ?? 500, { "Content-Type": "application/json" });
		response.end(JSON.stringify({ error: { code: error.code ?? "mock_bug", message: error.message } }));
	}
}).listen(PORT, "127.0.0.1", () => console.log(`API giả lập: http://127.0.0.1:${PORT}/api`));
