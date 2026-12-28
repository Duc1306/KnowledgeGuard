// Chụp các màn hình ở 1440 và 390 px để tự xem lại.
// Cách dùng: node scripts/shots.mjs <thư mục lưu ảnh> [lọc theo tên cảnh]
// Script nạp lại kho giả lập, nên chỉ chạy với API giả lập hoặc kho demo.
import { mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { call, launch, UPDATES, WEB } from "./browser.mjs";

const [, , outDir = "shots", only = ""] = process.argv;
const SIZES = [
	{ width: 1440, height: 900 },
	{ width: 390, height: 844 },
];

async function seed() {
	await call("/demo/reset");
	await call("/chat/runs", { as_of: "2027-01-04", stage: "before" });
	for (const [docId, asOf] of [
		["HR-02", "2027-01-04"],
		["CT-02", "2027-02-01"],
		["LV-02", "2027-03-01"],
	]) {
		const form = new FormData();
		form.set("file", new File([readFileSync(join(UPDATES, `${docId}.md`))], `${docId}.md`));
		form.set("authoritative", "true");
		await call("/documents", form);
		await call("/scans", { doc_id: docId, as_of: asOf });
	}
	await call("/chat/runs", { as_of: "2027-01-04", stage: "after" });
	const response = await fetch(`${WEB}/api/alerts`, { headers: { "X-KG-Role": "hr" } });
	const alerts = await response.json();
	return Object.fromEntries(alerts.map((alert) => [alert.target.doc_id, alert.alert_id]));
}

/** Sửa phản hồi của API để dựng tình huống mà dữ liệu mẫu không có. */
const rewrite = (pattern, change) => async (page) => {
	await page.route(pattern, async (route) => {
		const response = await route.fetch();
		await route.fulfill({ response, json: change(await response.json()) });
	});
};

const asPersona = (id) => (page) => page.addInitScript((value) => localStorage.setItem("kg-identity", value), id);

function scenes(ids) {
	const open = (docId) => `/?status=all&alert=${ids[docId]}`;
	return [
		{ name: "hang-cho", url: "/" },
		{ name: "loi-thoi", url: open("HB-04") },
		{ name: "doi-ngay", url: `${open("HB-04")}&as_of=2026-12-23` },
		{ name: "mau-thuan", url: open("FAQ-HN") },
		{ name: "can-xac-minh", url: open("OB-REMOTE") },
		{ name: "bi-khoa-duyet", url: open("HB-06") },
		{ name: "doi-chieu-loi", url: open("BT-LV") },
		{ name: "chi-xem", url: open("HB-04"), before: asPersona("staff") },
		{ name: "thieu-quyen", url: open("FAQ-LV"), before: asPersona("finance") },
		{
			name: "da-dong-y",
			url: open("HB-07"),
			act: async (page) => {
				await page.getByRole("button", { name: "Đồng ý sửa" }).waitFor();
				// Trên màn hình hẹp, ghi chú nằm sau một nút mở.
				const more = page.getByRole("button", { name: /^Thêm ghi chú/ });
				if (await more.isVisible()) await more.click();
				await page.getByLabel("Ghi chú cho người sửa").fill("Mức mới theo CT-02, Mục 2.");
				await page.getByRole("button", { name: "Đồng ý sửa" }).click();
				await page.getByRole("button", { name: "Tải bản nháp đã sửa" }).waitFor();
			},
		},
		// Cần cảnh "da-dong-y" chạy trước.
		{ name: "da-dong-y-vai-ai", url: open("HB-07"), before: asPersona("ai") },
		{
			name: "doan-dai",
			url: open("HB-04"),
			before: rewrite("**/api/cases?*", (cases) =>
				cases.map(({ alert, ...item }) => {
					const long = `${`${alert.target.quote} `.repeat(9)}Mã${"dài".repeat(40)}`;
					const target = { ...alert.target, quote: long };
					const proposed_text = alert.proposed_text && long.replace("2 ngày/tuần", "1 ngày/tuần");
					return { ...item, target, alert: { ...alert, target, proposed_text } };
				}),
			),
		},
		{ name: "trong", url: "/", before: rewrite("**/api/cases?*", () => []) },
		{
			name: "api-khong-chay",
			url: "/",
			before: (page) =>
				page.route("**/api/**", (route) => route.fulfill({ status: 500, body: "Internal Server Error" })),
		},
		{ name: "kho", url: "/kho" },
		{ name: "kho-chi-xem", url: "/kho", before: asPersona("staff") },
		{ name: "van-ban", url: `/kho/HB-04/v3?doan=${encodeURIComponent("Mục 4.2")}` },
		{ name: "van-ban-chi-xem", url: "/kho/HB-04/v3", before: asPersona("staff") },
		{ name: "tai-len", url: "/kho/quet" },
		{ name: "tai-len-vai-ai", url: "/kho/quet", before: asPersona("ai") },
		{ name: "quet-chi-xem", url: "/kho/quet", before: asPersona("staff") },
		{
			name: "ket-qua-quet",
			url: "/kho/quet",
			act: async (page) => {
				await page.locator("input[type=file]").setInputFiles(join(UPDATES, "HR-02.md"));
				await page.getByLabel("Nguồn chuẩn đã được ban hành").check();
				await page.getByRole("button", { name: "Tải tài liệu lên" }).click();
				await page.getByRole("button", { name: "Quét kho theo HR-02" }).click();
				await page.getByText(/^Xem \d+ đoạn liên quan/).click();
			},
		},
		{
			name: "quet-con-thieu",
			url: "/kho/quet?doc=CT-02",
			act: async (page) => {
				await page.getByRole("button", { name: "Quét kho theo CT-02" }).click();
				await page.getByText("Chưa được kiểm tra", { exact: true }).waitFor();
			},
		},
		{
			name: "quet-khong-canh-bao",
			url: "/kho/quet?doc=LV-02-A",
			act: async (page) => {
				await page.getByRole("button", { name: "Quét kho theo LV-02-A" }).click();
				await page.getByText("Chưa được kiểm tra", { exact: true }).waitFor();
			},
		},
		{
			name: "ngoai-le-khi-quet",
			url: "/kho/quet?doc=HR-02",
			act: async (page) => {
				await call(`/alerts/${ids["FAQ-HN"]}/decisions`, {
					decision: "exception",
					note: "Nhóm trực tổng đài được duyệt riêng tới hết quý 1.",
				});
				await page.getByLabel("Đối chiếu vào ngày").fill("01/02/2027");
				await page.getByRole("button", { name: "Quét kho theo HR-02" }).click();
				await page.getByText(/ngoại lệ đã đánh dấu từ trước/).waitFor();
			},
		},
		{ name: "ngoai-le", url: open("FAQ-HN") },
		{ name: "chatbot", url: "/chatbot" },
		{ name: "chatbot-chi-xem", url: "/chatbot", before: asPersona("staff") },
		{
			name: "chatbot-hoi-thu",
			url: "/chatbot",
			before: asPersona("staff"),
			act: async (page) => {
				await page.getByLabel("Câu hỏi về quy định của công ty").fill("Ở Hà Nội được làm tại nhà mấy ngày mỗi tuần?");
				await page.getByRole("button", { name: "Hỏi chatbot" }).click();
				await page.getByText("Chatbot có thể trả lời sai.").waitFor();
			},
		},
		{
			name: "chatbot-bi-an-va-loi",
			url: "/chatbot",
			before: rewrite("**/api/chat/runs", (runs) =>
				runs.map((run) => ({
					...run,
					answers: run.answers.map((answer) => {
						if (answer.id === "Q2")
							return { ...answer, answer: null, cited: [], source_correct: null, outcome: "error", error: "LLM không trả lời kịp." };
						if (answer.id !== "Q1") return answer;
						const hide = (passage) =>
							passage.doc_id === "HB-04" ? { doc_id: "HB-04", owner: passage.owner, quote: null } : passage;
						return {
							...answer,
							retrieved: answer.retrieved.map(hide),
							answer: null,
							cited: ["hidden-7f3a91c2"],
							error: null,
							hidden: true,
						};
					}),
				})),
			),
		},
		{
			name: "chatbot-khong-llm",
			url: "/chatbot",
			before: async (page) => {
				await rewrite("**/api/health", (health) => ({ ...health, llm_configured: false }))(page);
				await rewrite("**/api/chat/runs", (runs) =>
					runs.map((run) => ({
						...run,
						model: null,
						answers: run.answers.map((answer) => ({
							...answer,
							answer: null,
							cited: [],
							source_correct: null,
							outcome: "error",
							error: "Chưa có khóa LLM nên chatbot chưa trả lời. Đặt ANTHROPIC_API_KEY rồi chạy lại.",
						})),
					})),
				)(page);
			},
		},
		// Đứng cuối, vì các cảnh sau sẽ mở chatbot vừa được kiểm tra.
		{
			name: "chatbot-dich",
			url: "/chatbot",
			act: async (page) => {
				await page.getByLabel("Chatbot được kiểm tra").selectOption("http");
				await page.getByRole("button", { name: "Chạy bộ câu hỏi trước khi sửa" }).click();
				await page.getByText("Chạy lúc").first().waitFor();
				await page.getByRole("button", { name: "Chạy bộ câu hỏi sau khi sửa" }).click();
				await page.getByRole("heading", { name: "Việc đồng bộ chatbot" }).waitFor();
				await page.getByRole("heading", { name: /^So với trước khi sửa/ }).waitFor();
				await page.getByRole("button", { name: "Câu trả lời đúng" }).last().click();
				await page.getByText(/xác nhận câu trả lời đúng lúc/).waitFor();
			},
		},
	];
}

mkdirSync(outDir, { recursive: true });
const browser = await launch();
const problems = [];
try {
	for (const size of SIZES) {
		const ids = await seed();
		for (const scene of scenes(ids).filter(({ name }) => name.includes(only))) {
			const context = await browser.newContext({ viewport: size, locale: "vi-VN", reducedMotion: "reduce" });
			const page = await context.newPage();
			const label = `${scene.name}-${size.width}`;
			page.on("pageerror", (error) => problems.push(`${label}: ${error.message}`));
			page.on("console", (message) => {
				if (message.type() === "error" && !message.text().includes("Failed to load resource"))
					problems.push(`${label}: ${message.text()}`);
			});
			await scene.before?.(page);
			await page.goto(WEB + scene.url);
			await page.waitForLoadState("networkidle");
			await scene.act?.(page);
			await page.evaluate(() => document.fonts.ready);
			const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
			if (overflow > 0) problems.push(`${label}: tràn ngang ${overflow}px`);
			await page.screenshot({ path: join(outDir, `${label}.png`), fullPage: true });
			await context.close();
		}
	}
} finally {
	await browser.close();
}
console.log(problems.length === 0 ? "Không có lỗi console hay tràn ngang." : problems.join("\n"));
process.exitCode = problems.length === 0 ? 0 : 1;
