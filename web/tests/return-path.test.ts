import assert from "node:assert/strict";
import { test } from "node:test";
import { loginHref, safeReturnPath } from "../lib/return-path.ts";

test("giữ nguyên đường dẫn trong trang, kể cả phần truy vấn", () => {
	for (const path of ["/", "/kho", "/kho/HR-02/v1?doan=M%E1%BB%A5c%202.1", "/?alert=a1&as_of=2027-01-04"])
		assert.equal(safeReturnPath(path), path);
});

test("không bao giờ đưa người dùng sang trang khác", () => {
	const outside = [
		null,
		"",
		"kho",
		"https://khac.example/",
		"//khac.example",
		"///khac.example",
		"/\\khac.example",
		"/\t/khac.example",
		"/\n/khac.example",
		"/.//khac.example",
		"/kho/..//khac.example",
		"javascript:alert(1)",
		" //khac.example",
		"http:/khac.example",
	];
	for (const raw of outside) assert.equal(safeReturnPath(raw), "/", JSON.stringify(raw));
});

test("không quay lại chính trang đăng nhập", () => {
	assert.equal(safeReturnPath("/dang-nhap?tiep=/kho"), "/");
});

test("đường dẫn đăng nhập mang theo trang đang mở", () => {
	assert.equal(loginHref("/"), "/dang-nhap");
	const href = loginHref("/kho/quet?doc=HR-02&viec=kiem-lai");
	const params = new URL(href, "http://localhost").searchParams;
	assert.equal(safeReturnPath(params.get("tiep")), "/kho/quet?doc=HR-02&viec=kiem-lai");
});
