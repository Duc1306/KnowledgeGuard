// Đi hết luồng duyệt chỉ bằng bàn phím, rồi kéo thử con chạy bằng chuột.
// Script nạp lại kho giả lập và dựa vào nội dung của API giả lập.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { call, launch, UPDATES, WEB } from "./browser.mjs";

const browser = await launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, locale: "vi-VN" });
const { keyboard } = page;

/** Bấm Tab tới khi tiêu điểm nằm trên phần tử có tên cần tìm. Trả về số lần bấm. */
async function tabTo(name, { key = "Tab", limit = 60 } = {}) {
	for (let presses = 1; presses <= limit; presses++) {
		await keyboard.press(key);
		const focused = await page.evaluate(() => {
			const element = document.activeElement;
			const label = element.labels?.[0]?.textContent ?? element.getAttribute("aria-label") ?? element.textContent;
			const visible = getComputedStyle(element).outlineStyle !== "none";
			return { label: label.trim(), visible };
		});
		if (focused.label.startsWith(name)) {
			assert.ok(focused.visible, `${name} không có viền tiêu điểm`);
			return presses;
		}
	}
	throw new Error(`Không tới được “${name}” sau ${limit} lần bấm Tab`);
}

async function press(key, times = 1) {
	for (let i = 0; i < times; i++) await keyboard.press(key);
}

const step = (text) => console.log(`- ${text}`);
const see = (text) => page.getByText(text).first().waitFor({ timeout: 5000 });

try {
	await call("/demo/reset");
	const upload = new FormData();
	upload.set("file", new File([readFileSync(join(UPDATES, "HR-02.md"))], "HR-02.md"));
	upload.set("authoritative", "true");
	await call("/documents", upload);
	await call("/scans", { doc_id: "HR-02", as_of: "2027-01-04" });

	await page.goto(WEB);
	await see("Lỗi thời vào ngày 04/01/2027");
	step(`Tới cảnh báo FAQ-HN: ${await tabTo("Câu hỏi thường gặp, văn phòng Hà Nội")} lần Tab, Enter mở cảnh báo`);
	await keyboard.press("Enter");
	await see("Mâu thuẫn vào ngày 04/01/2027");
	await page.goto(WEB);
	await see("Lỗi thời vào ngày 04/01/2027");
	await see("Lỗi thời vào ngày 04/01/2027");

	step(`Tới ô ngày: ${await tabTo("Ngày đối chiếu")} lần Tab, gõ 23/12/2026`);
	await keyboard.press("Control+A");
	await keyboard.type("23/12/2026");
	await keyboard.press("Enter");
	await see("Không mâu thuẫn vào ngày 23/12/2026");
	assert.match(page.url(), /as_of=2026-12-23/);

	step(`Tới con chạy: ${await tabTo("Ngày đối chiếu")} lần Tab, 9 lần mũi tên phải qua 01/01/2027`);
	await press("ArrowRight", 9);
	await see("Lỗi thời vào ngày 01/01/2027");
	await press("ArrowLeft");
	await see("Không mâu thuẫn vào ngày 31/12/2026");
	await press("ArrowRight", 4);
	await see("Lỗi thời vào ngày 04/01/2027");
	await page.waitForURL((url) => !url.searchParams.has("as_of"));

	step(`Tới ghi chú: ${await tabTo("Ghi chú cho người sửa")} lần Tab`);
	await keyboard.type("Đã đối chiếu với HR-02.");
	step(`Tới nút duyệt: ${await tabTo("Đồng ý sửa")} lần Tab, Enter`);
	await keyboard.press("Enter");
	await see("Tải bản nháp đã sửa");
	assert.equal(await page.evaluate(() => document.activeElement?.textContent), "Đã đồng ý sửa");
	await see("Đã đối chiếu với HR-02.");

	await tabTo("Tải bản nháp đã sửa");
	const [download] = await Promise.all([page.waitForEvent("download"), keyboard.press("Enter")]);
	const draft = await download.path();
	const text = readFileSync(draft, "utf8");
	assert.match(text, /tối đa 1 ngày\/tuần/);
	step(`Tải ${download.suggestedFilename()} bằng Enter, nội dung đã đổi thành 1 ngày/tuần`);

	await tabTo("Tải bản đã sửa lên kho");
	await keyboard.press("Enter");
	await page.waitForURL("**/kho/quet");
	await page
		.locator("input[type=file]")
		.setInputFiles({ name: "HB-04.md", mimeType: "text/markdown", buffer: Buffer.from(text) });
	await page.locator("input[type=file]").focus();
	await keyboard.press("Tab");
	await press("ArrowDown", 2);
	await tabTo("Tải tài liệu lên");
	await keyboard.press("Enter");
	await see("Đã thêm phiên bản mới vào kho.");
	await tabTo("Kiểm tra lại cảnh báo của HB-04");
	await keyboard.press("Enter");
	await see("Đã xử lý 1 cảnh báo của HB-04, còn lại 0.");
	step("Tải bản sửa lên và kiểm tra lại bằng bàn phím, cảnh báo HB-04 được đóng");

	await page.goto(WEB);
	const handle = page.getByRole("slider");
	const track = await handle.locator("..").boundingBox();
	const start = await handle.boundingBox();
	await page.mouse.move(start.x + start.width / 2, start.y + start.height / 2);
	await page.mouse.down();
	await page.mouse.move(track.x + track.width * 0.25, track.y + 20, { steps: 12 });
	await page.mouse.up();
	await see("Mâu thuẫn vào ngày 01/12/2026");
	step("Kéo chuột tới 25% thước dừng ở 01/12/2026");

	const fonts = await page.evaluate(() =>
		[...document.fonts].filter((font) => font.status === "loaded").map((font) => font.family),
	);
	assert.ok(fonts.some((name) => name.includes("Tinos")) && fonts.some((name) => name.includes("Archivo")));
	step("Tinos và Archivo đã nạp");
} finally {
	await browser.close();
}
