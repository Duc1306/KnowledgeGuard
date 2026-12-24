// Phần dùng chung của các script lái trình duyệt: mở Chrome hoặc Edge có sẵn trên máy và nạp dữ liệu mẫu.
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";

export const WEB = process.env.WEB_URL ?? "http://localhost:3100";
export const UPDATES = fileURLToPath(new URL("../../data/updates/dev/", import.meta.url));

export async function launch() {
	const failures = [];
	for (const channel of ["chrome", "msedge"]) {
		try {
			return await chromium.launch({ channel });
		} catch (error) {
			failures.push(`${channel}: ${error.message.split("\n")[0]}`);
		}
	}
	throw new Error(`Không mở được Chrome hoặc Edge.\n${failures.join("\n")}`);
}

const headers = { "X-KG-User": encodeURIComponent("Phòng Nhân sự"), "X-KG-Role": "hr" };

export async function call(path, body) {
	const isForm = body instanceof FormData;
	const response = await fetch(`${WEB}/api${path}`, {
		method: "POST",
		headers: isForm || body === undefined ? headers : { ...headers, "Content-Type": "application/json" },
		body: isForm ? body : JSON.stringify(body),
	});
	if (!response.ok) throw new Error(`${path}: ${response.status} ${await response.text()}`);
	return response.json();
}
