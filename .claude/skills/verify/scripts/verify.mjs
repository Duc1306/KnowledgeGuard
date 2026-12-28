// Đi trọn kịch bản demo trên trình duyệt với FastAPI thật và cơ sở dữ liệu tạm.
// Dùng: node .claude/skills/verify/scripts/verify.mjs <thư mục bằng chứng>
import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, openSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = fileURLToPath(new URL("../../../../", import.meta.url));
const OUT = resolve(process.argv[2] ?? join(ROOT, ".audit", "verify"));
const API_PORT = 8201;
const WEB_PORT = 3201;
const API = `http://127.0.0.1:${API_PORT}`;
process.env.WEB_URL = `http://localhost:${WEB_PORT}`;
const { call, launch, UPDATES, WEB } = await import(new URL("../../../../web/scripts/browser.mjs", import.meta.url));

const windows = process.platform === "win32";
const python = process.env.KG_PYTHON ?? join(ROOT, ".venv", windows ? "Scripts/python.exe" : "bin/python");
const scratch = mkdtempSync(join(tmpdir(), "kg-verify-"));
const started = [];
const log = [];
mkdirSync(OUT, { recursive: true });

function step(text) {
	log.push(text);
	console.log(`- ${text}`);
}

async function requireFree(port) {
	await new Promise((done, fail) => {
		const probe = createServer().once("error", () => fail(new Error(`Cổng ${port} đang có chương trình khác dùng`)));
		probe.listen(port, "127.0.0.1", () => probe.close(done));
	});
}

function start(name, command, args, options) {
	const output = openSync(join(OUT, `${name}.log`), "w");
	const child = spawn(command, args, { ...options, stdio: ["ignore", output, output] });
	started.push(child);
	return child;
}

async function ready(url) {
	// Máy ít RAM có thể mất hơn 30 giây chỉ để nạp thư viện của API.
	for (let attempt = 0; attempt < 480; attempt++) {
		if (started.some((child) => child.exitCode !== null)) break;
		const response = await fetch(url).catch(() => null);
		if (response?.ok) return response;
		await new Promise((done) => setTimeout(done, 250));
	}
	throw new Error(`${url} chưa sẵn sàng. Xem log trong ${OUT}`);
}

function stop(child) {
	if (child.exitCode !== null) return;
	if (windows) execFileSync("taskkill", ["/PID", String(child.pid), "/T", "/F"], { stdio: "ignore" });
	else child.kill();
}

let browser;
try {
	assert.ok(existsSync(join(ROOT, "web/.next/BUILD_ID")), "Chưa có bản build. Chạy npm --prefix web run build");
	await requireFree(API_PORT);
	await requireFree(WEB_PORT);

	// Luôn chạy mã nguồn cạnh script, kể cả khi môi trường Python cài bản ở thư mục khác.
	const source = { PYTHONPATH: join(ROOT, "src") };
	const env = { ...process.env, ...source, KG_DB: join(scratch, "verify.db"), KG_TODAY: "2027-01-04" };
	Object.assign(env, { KG_JUDGE: "rules", KG_EMBEDDINGS: "off", PYTHONUTF8: "1" });
	// Không có khóa thì phần chatbot không thể gọi dịch vụ trả phí.
	delete env.ANTHROPIC_API_KEY;
	delete env.ANTHROPIC_AUTH_TOKEN;
	delete env.AWS_BEARER_TOKEN_BEDROCK;
	delete env.OPENAI_API_KEY;
	delete env.KG_LLM;
	delete env.KG_LLM_MODEL;
	const demoApi = start("api", python, ["-m", "uvicorn", "knowledgeguard.api:app", "--port", String(API_PORT)], { cwd: ROOT, env });
	const next = ["--import", "./scripts/no-telemetry.mjs", "node_modules/next/dist/bin/next", "start", "-p", `${WEB_PORT}`];
	start("web", process.execPath, next, { cwd: join(ROOT, "web"), env: { ...env, KG_API_URL: API } });
	await Promise.all([ready(`${API}/api/health`), ready(WEB)]);
	const health = await (await ready(`${WEB}/api/health`)).json();
	assert.deepEqual([health.judge, health.llm_configured, health.today], ["rules", false, "2027-01-04"]);
	step(`API thật trả lời qua giao diện: ${JSON.stringify(health)}`);

	browser = await launch();
	const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, locale: "vi-VN" });
	const crashes = [];
	page.on("pageerror", (error) => crashes.push(error.message));
	const see = (text) => page.getByText(text).first().waitFor({ timeout: 60_000 });
	const click = (role, name) => page.getByRole(role, { name }).first().click();
	const persona = (id) => page.getByLabel("Xem thử với vai").selectOption(id);
	const shots = [];
	/** Chụp ở hai bề rộng. Màn hình đang báo lỗi hoặc tràn ngang thì không đạt. */
	const shot = async (name) => {
		const errors = await page.locator("[role=alert]:not(#__next-route-announcer__)").allInnerTexts();
		const shown = errors.filter((text) => text.trim() !== "");
		for (const width of [1440, 390]) {
			await page.setViewportSize({ width, height: 900 });
			const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
			assert.ok(wide <= 0, `${name} tràn ngang ${wide}px ở ${width}px`);
			const file = `${String(shots.length + 1).padStart(2, "0")}-${name}-${width}.png`;
			await page.screenshot({ path: join(OUT, file), fullPage: true });
			shots.push(file);
		}
		await page.setViewportSize({ width: 1440, height: 900 });
		assert.deepEqual(shown, [], `Màn hình ${name} đang báo lỗi`);
	};
	const upload = async (file, choice) => {
		await page.goto(`${WEB}/kho/quet`);
		await page.locator("input[type=file]").setInputFiles(file);
		await page.getByLabel(choice).check();
		await click("button", "Tải tài liệu lên");
	};

	await page.goto(`${WEB}/kho`);
	await click("button", "Nạp lại kho giả lập");
	await page.getByRole("dialog").getByRole("button", { name: "Nạp lại kho giả lập" }).click();
	await see("Đã nạp lại kho giả lập.");
	step("Nạp lại kho demo từ giao diện");
	await shot("kho");

	await page.goto(`${WEB}/chatbot`);
	await click("button", "Chạy bộ câu hỏi trước khi sửa");
	await see("Chạy lúc");
	step("Chạy bộ câu hỏi chatbot trước khi sửa, không có LLM");

	const faq = readFileSync(join(ROOT, "data/docs/dev/FAQ-HN.md"), "utf8");
	const restricted = new FormData();
	const text = faq.replace(/^version: .*$/m, "version: v9\nvisible_to: hr");
	restricted.set("file", new File([text], "FAQ-HN.md"));
	await call("/documents", restricted);
	step("Tải lên bản FAQ-HN chỉ dành cho HR");

	const wordFile = join(ROOT, "tests/fixtures/quy-che-word.docx");
	await upload(wordFile, /Tài liệu đang dùng/);
	await see("Nhập mã tài liệu, ví dụ HR-05.");
	step("Thiếu thông tin tài liệu thì biểu mẫu báo đúng ô");
	await page.goto(`${WEB}/kho/quet`);
	await page.locator("input[type=file]").setInputFiles(wordFile);
	await page.getByLabel(/Tài liệu đang dùng/).check();
	await page.getByLabel("Mã tài liệu", { exact: true }).fill("QC-LH");
	await page.getByLabel("Tên tài liệu").fill("Quy chế làm việc linh hoạt");
	await page.getByLabel("Người phụ trách").fill("Hành chính Hà Nội");
	await page.getByLabel("Có hiệu lực từ ngày").fill("01/01/2026");
	for (const reader of ["HR", "Chủ tài liệu", "Nhóm Dữ liệu & AI", "Nhân viên"])
		await page.getByRole("checkbox", { name: reader }).check();
	await shot("thong-tin-file-word");
	await click("button", "Tải tài liệu lên");
	await see("Có phần của file chưa được đọc");
	await shot("da-tai-file-word");
	await page.getByRole("link", { name: "Xem các mục đã đọc được" }).click();
	await see("300.000 đồng/ngày");
	await shot("noi-dung-file-word");
	step("Tải file Word thật lên, nhập thông tin và đọc được bảng, số mục tự động");

	await upload(join(UPDATES, "HR-02.md"), /Nguồn chuẩn đã được ban hành/);
	await see("Đã thêm");
	await page.getByLabel("Đối chiếu vào ngày").fill("04/01/2027");
	await click("button", "Quét kho theo HR-02");
	await page.getByRole("heading", { name: /^(Cần xem lại|Chưa quét được)$/ }).waitFor({ timeout: 60_000 });
	await page.getByRole("link", { name: /QC-LH/ }).first().waitFor();
	await shot("ket-qua-quet");
	step("Tải HR-02 lên và quét cho ngày 04/01/2027");

	await page.goto(WEB);
	await page.getByRole("link", { name: /HB-04/ }).first().click();
	await see("Lỗi thời vào ngày 04/01/2027");
	await see("tối đa 1 ngày/tuần");
	await shot("canh-bao-handbook");
	const alertUrl = page.url();
	const date = page.getByRole("textbox", { name: "Ngày đối chiếu" });
	await date.fill("23/12/2026");
	await date.press("Enter");
	await see("Không mâu thuẫn vào ngày 23/12/2026");
	step("Handbook lỗi thời vào 04/01/2027 và còn đúng vào 23/12/2026");
	await shot("doi-ngay");

	await persona("staff");
	await page.goto(alertUrl);
	await see("Vai đang chọn chỉ được xem");
	assert.equal(await page.getByRole("button", { name: "Đồng ý sửa" }).count(), 0);
	step("Vai nhân viên không có nút duyệt");

	await persona("onboarding");
	await page.goto(alertUrl);
	await see("Phần này do Phòng Nhân sự và Chủ tài liệu Handbook phụ trách");
	assert.equal(await page.getByRole("button", { name: "Đồng ý sửa" }).count(), 0);
	await shot("khong-phu-trach");
	const asOther = { "X-KG-User": encodeURIComponent("Nhóm Onboarding"), "X-KG-Role": "doc_owner", "Content-Type": "application/json" };
	const alertPath = `${WEB}/api/alerts/${new URL(alertUrl).searchParams.get("alert")}/decisions`;
	const refused = await fetch(alertPath, { method: "POST", headers: asOther, body: JSON.stringify({ decision: "approve" }) });
	assert.equal(refused.status, 403, "Chủ tài liệu khác vẫn quyết định được");
	await page.goto(`${WEB}/kho/HB-04/v3`);
	await see("Phần này do Chủ tài liệu Handbook phụ trách");
	assert.equal(await page.getByRole("button", { name: "Xác nhận là nguồn chuẩn" }).count(), 0);
	step("Chủ tài liệu khác đọc được nhưng không quyết định và không xác nhận nguồn chuẩn được");

	const asStaff = await fetch(`${WEB}/api/alerts`, { headers: { "X-KG-User": "Nhan%20vien", "X-KG-Role": "staff" } });
	const seen = await asStaff.text();
	const faqAlert = JSON.parse(seen).find(({ target }) => target.doc_id === "FAQ-HN");
	assert.ok(faqAlert.hidden, "Cảnh báo FAQ-HN chưa bị ẩn với nhân viên");
	const quote = faq.split(/^## Câu 8.*$/m)[1].trim().split("\n")[0];
	for (const secret of [quote, "Câu 8"]) assert.ok(!seen.includes(secret), `API lộ “${secret}” cho nhân viên`);
	await page.goto(`${WEB}/?alert=${faqAlert.alert_id}`);
	await see("Vai đang chọn không được xem một trong hai tài liệu");
	assert.ok(!(await page.locator("main").innerText()).includes(quote), "Giao diện lộ nội dung bị ẩn");
	await shot("thieu-quyen");
	step("FAQ-HN bị ẩn với nhân viên, cả trong phản hồi API lẫn trên màn hình");
	await persona("hr");

	await page.goto(alertUrl);
	await page.getByLabel("Ghi chú cho người sửa").fill("Đã đối chiếu với HR-02.");
	await click("button", "Đồng ý sửa");
	await see("Tải bản nháp đã sửa");
	const [download] = await Promise.all([page.waitForEvent("download"), click("button", "Tải bản nháp đã sửa")]);
	const draft = join(OUT, "HB-04-ban-sua.md");
	await download.saveAs(draft);
	const fixed = readFileSync(draft, "utf8");
	for (const line of ["tối đa 1 ngày/tuần", "version: v4", "effective_from: 2027-01-01"])
		assert.ok(fixed.includes(line), `Bản nháp thiếu “${line}”`);
	await shot("da-duyet");
	step("Duyệt và tải bản nháp: ghi 1 ngày/tuần, bản v4, hiệu lực từ 01/01/2027");

	await page.goto(WEB);
	await page.getByRole("link", { name: /QC-LH/ }).first().click();
	await see("Lỗi thời vào ngày 04/01/2027");
	await click("button", "Đồng ý sửa");
	await see("Tải bản nháp đã sửa");
	const [word] = await Promise.all([page.waitForEvent("download"), click("button", "Tải bản nháp đã sửa")]);
	assert.equal(word.suggestedFilename(), "QC-LH-ban-sua.docx");
	const wordFix = join(OUT, "QC-LH-ban-sua.docx");
	await word.saveAs(wordFix);
	await see("Chỗ sửa được đánh dấu bằng Track Changes");
	await shot("ban-sua-word");
	// Chọn file trước khi danh sách tài liệu tải xong thì thông tin vẫn phải được điền sẵn.
	await page.route("**/api/documents", async (route) => {
		await new Promise((done) => setTimeout(done, 1500));
		await route.continue();
	});
	await upload(wordFix, /Bản đã sửa theo cảnh báo/);
	await page.waitForFunction(() => document.querySelector("input[name=version]").value === "v2", null, { timeout: 30_000 });
	await page.unroute("**/api/documents");
	await page.getByLabel("Có hiệu lực từ ngày").fill("01/01/2027");
	await click("button", "Tải tài liệu lên");
	await see("chấp nhận hoặc từ chối mọi thay đổi");
	step("Tài liệu Word nhận bản sửa Word, và phải duyệt Track Changes trước khi tải lên lại");

	await page.goto(`${WEB}/tong-quan`);
	await see(/cảnh báo chưa xử lý xong/);
	const [report] = await Promise.all([page.waitForEvent("download"), click("button", "Tải báo cáo Word")]);
	await report.saveAs(join(OUT, "bao-cao.docx"));
	assert.equal(readFileSync(join(OUT, "bao-cao.docx")).subarray(0, 2).toString(), "PK", "Báo cáo không phải file Word");
	await shot("tong-quan");
	step("Màn hình Tổng quan và tải báo cáo Word");

	await upload(draft, /Bản đã sửa theo cảnh báo/);
	await see("Đã thêm phiên bản mới vào kho.");
	await click("button", "Kiểm tra lại cảnh báo của HB-04");
	await see("Đã xử lý 1 cảnh báo của HB-04, còn lại 0.");
	await shot("kiem-tra-lai");
	step("Tải bản sửa lên, kiểm tra lại và cảnh báo Handbook được đóng");

	await page.goto(`${WEB}/chatbot`);
	await click("button", "Chạy bộ câu hỏi sau khi sửa");
	await page.waitForFunction(() => (document.body.innerText.match(/Chạy lúc/g) ?? []).length === 2);
	await shot("chatbot");
	step("Chạy bộ câu hỏi chatbot sau khi sửa");

	// FAQ-HN đang chỉ dành cho HR, nên HR tìm được còn nhân viên thì không.
	const ask = async () => {
		await page.getByLabel("Câu hỏi về quy định của công ty").fill("Nhân viên Hà Nội được làm tại nhà mấy ngày mỗi tuần?");
		await page.keyboard.press("Enter");
		const summary = page.getByText(/^Xem \d+ đoạn liên quan tìm được$/);
		await summary.waitFor();
		await summary.click();
		return page.getByRole("region", { name: "Hỏi thử một câu" }).innerText();
	};
	assert.match(await ask(), /FAQ-HN/);
	await persona("staff");
	await page.getByText(/^Xem \d+ đoạn liên quan tìm được$/).waitFor({ state: "detached" });
	assert.doesNotMatch(await ask(), /FAQ-HN/);
	await shot("hoi-thu-nhan-vien");
	await persona("hr");
	step("Hỏi thử một câu: nhân viên không thấy đoạn chỉ dành cho HR, đổi vai thì câu trả lời cũ biến mất");

	await page.goto(`${WEB}/kho`);
	await click("link", "Rà soát toàn kho");
	await click("button", "Rà soát toàn kho");
	await see(/Đã đối chiếu \d+ cặp đoạn liên quan/);
	await shot("ra-soat");
	const unconfirmed = JSON.parse(await (await fetch(`${WEB}/api/alerts?status=pending`, { headers: { "X-KG-User": "hr", "X-KG-Role": "hr" } })).text())
		.find((alert) => !alert.source_official);
	assert.ok(unconfirmed, "Rà soát không tạo cảnh báo nào từ nguồn chưa xác nhận");
	await page.goto(`${WEB}/?alert=${unconfirmed.alert_id}`);
	await see("Nguồn đối chiếu, chưa ai xác nhận");
	await shot("nguon-chua-xac-nhan");
	step("Rà soát toàn kho, cảnh báo nói rõ khi chưa ai xác nhận nguồn chuẩn");

	// Từ đây API bắt buộc đăng nhập và dùng một kho mới, như khi giao cho người dùng thật.
	stop(demoApi);
	started.splice(started.indexOf(demoApi), 1);
	await new Promise((done) => (demoApi.exitCode === null && demoApi.signalCode === null ? demoApi.once("exit", done) : done()));
	const secured = { ...env, KG_DB: join(scratch, "login.db"), KG_AUTH: "password" };
	const password = "mật khẩu để thử 2027";
	const addAccount = ["-m", "knowledgeguard.accounts", "add", "lan", "--name", "HR thử nghiệm", "--role", "hr"];
	execFileSync(python, [...addAccount, "--password-stdin"], { cwd: ROOT, env: secured, input: password });
	start("api-login", python, ["-m", "uvicorn", "knowledgeguard.api:app", "--port", String(API_PORT)], { cwd: ROOT, env: secured });
	await ready(`${API}/api/health`);
	const forged = { headers: { "X-KG-User": "hr", "X-KG-Role": "hr" } };
	for (const path of ["documents", "alerts", "overview", "report", "accounts"])
		assert.equal((await fetch(`${WEB}/api/${path}`, forged)).status, 401, `${path} mở được khi chưa đăng nhập`);
	step("Chưa đăng nhập thì API từ chối, kể cả khi tự gửi header vai HR");

	await page.goto(`${WEB}/kho`);
	await page.waitForURL(/dang-nhap/);
	await page.getByLabel("Tên đăng nhập").fill("lan");
	await page.getByLabel("Mật khẩu", { exact: true }).fill("sai mật khẩu rồi");
	await click("button", "Đăng nhập");
	await see(/Chưa đăng nhập được/);
	await page.reload();
	await shot("dang-nhap");
	await page.getByLabel("Tên đăng nhập").fill("lan");
	await page.getByLabel("Mật khẩu", { exact: true }).fill(password);
	await click("button", "Đăng nhập");
	await page.waitForURL(/\/kho$/);
	await see("HR thử nghiệm");
	await shot("kho-moi");
	step("Sai mật khẩu bị từ chối, đúng mật khẩu thì vào thẳng trang đang mở dở");

	const files = ["HB-04", "FAQ-HN"].map((name) => join(ROOT, `data/docs/dev/${name}.md`));
	await page.goto(`${WEB}/kho/quet`);
	await page.locator("input[type=file]").setInputFiles([wordFile, ...files]);
	await see("Còn 2 file nữa sau file này.");
	assert.equal(await page.getByLabel("Tên tài liệu").inputValue(), "quy che word");
	await shot("nhieu-file");
	await click("button", "Bỏ qua file này");
	await see("Còn 1 file nữa sau file này.");
	await click("button", "Tải tài liệu lên");
	await see("Đây là file cuối cùng.");
	await click("button", "Tải tài liệu lên");
	await page.getByRole("status").getByText("FAQ-HN").waitFor();
	step("Chọn ba file một lần, bỏ qua một file và tải lần lượt hai file còn lại");

	await page.goto(`${WEB}/kho/ra-soat`);
	await page.getByLabel("Đối chiếu vào ngày").fill("04/01/2027");
	await click("button", "Rà soát toàn kho");
	await page.getByRole("link", { name: /FAQ-HN.*HB-04|HB-04.*FAQ-HN/ }).first().click();
	await see("Nguồn đối chiếu, chưa ai xác nhận");
	await page.goto(`${WEB}/kho/HB-04/v3`);
	await click("button", "Xác nhận là nguồn chuẩn");
	await see("Đã được xác nhận");
	await see(/HR thử nghiệm \(lan\) xác nhận lúc/);
	await shot("nguon-chuan");
	await page.goto(`${WEB}/kho/ra-soat`);
	await page.getByLabel("Đối chiếu vào ngày").fill("04/01/2027");
	await click("button", "Rà soát toàn kho");
	await page.getByRole("link", { name: /HB-04.*và FAQ-HN/ }).first().click();
	await see(/^Nguồn chuẩn: HB-04/);
	step("Rà soát, xác nhận nguồn chuẩn rồi rà soát lại thì có bên đúng");

	await click("link", "Tài khoản");
	await page.getByLabel("Tên đăng nhập").fill("minh");
	await page.getByLabel("Tên hiển thị").first().fill("Người xem thử");
	await page.getByLabel("Vai trò").first().selectOption("staff");
	await page.getByLabel("Mật khẩu", { exact: true }).fill("một mật khẩu khác");
	await page.locator("form button[type=submit]").first().click();
	await page.getByRole("button", { name: "Sửa tài khoản minh" }).waitFor();
	await page.getByLabel("Tên đăng nhập").fill("ha");
	await page.getByLabel("Tên hiển thị").first().fill("Người giữ sổ tay");
	await page.getByLabel("Vai trò").first().selectOption("doc_owner");
	await page.getByLabel("Mật khẩu", { exact: true }).fill("một mật khẩu khác");
	await page.locator("form button[type=submit]").first().click();
	await see("Chủ tài liệu cần có đơn vị phụ trách");
	await page.getByLabel("Đơn vị phụ trách").fill("Chủ tài liệu Handbook");
	await page.locator("form button[type=submit]").first().click();
	await page.getByRole("button", { name: "Sửa tài khoản ha" }).waitFor();
	await see("Chủ tài liệu, Chủ tài liệu Handbook");
	step("Tài khoản chủ tài liệu phải có đơn vị phụ trách");
	await shot("tai-khoan");
	await click("button", "Đăng xuất");
	await page.waitForURL(/dang-nhap/);
	await page.getByLabel("Tên đăng nhập").fill("minh");
	await page.getByLabel("Mật khẩu", { exact: true }).fill("một mật khẩu khác");
	await click("button", "Đăng nhập");
	await see("Mật khẩu bạn vừa dùng do HR đặt");
	assert.equal(await page.getByRole("link", { name: "Hàng chờ" }).count(), 0);
	await shot("doi-mat-khau-lan-dau");
	await page.getByLabel("Mật khẩu hiện tại", { exact: true }).fill("một mật khẩu khác");
	await page.getByLabel("Mật khẩu mới", { exact: true }).fill("mật khẩu riêng của minh họa");
	await page.getByLabel("Nhập lại mật khẩu mới", { exact: true }).fill("mật khẩu riêng của minh họa");
	await page.locator("form button[type=submit]").first().click();
	await page.waitForURL(/dang-nhap/);
	await page.getByLabel("Tên đăng nhập").fill("minh");
	await page.getByLabel("Mật khẩu", { exact: true }).fill("mật khẩu riêng của minh họa");
	await click("button", "Đăng nhập");
	await see("Người xem thử");
	assert.equal(await page.getByRole("link", { name: "Tài khoản" }).count(), 0);
	await page.goto(`${WEB}/kho/ra-soat`);
	await see("Tài khoản của bạn không được rà soát kho");
	step("HR tải tài liệu và thêm tài khoản, tài khoản chỉ xem không thấy phần quản lý");

	assert.deepEqual(crashes, [], "Trang có lỗi JavaScript");
	step("Đạt. Không có lỗi JavaScript và không trang nào tràn ngang");
} catch (error) {
	step(`Không đạt: ${error.message}`);
	const open = browser?.contexts()[0]?.pages()[0];
	await open?.screenshot({ path: join(OUT, "loi.png"), fullPage: true }).catch(() => {});
	process.exitCode = 1;
} finally {
	await browser?.close();
	for (const child of started) stop(child);
	await new Promise((done) => setTimeout(done, 500));
	rmSync(scratch, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
	writeFileSync(join(OUT, "walk.txt"), `${log.join("\n")}\n`);
	console.log(`Bằng chứng: ${OUT}`);
}
