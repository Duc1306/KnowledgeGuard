import assert from "node:assert/strict";
import { test } from "node:test";
import { highlightDifferences, trackedChanges, type Segment } from "../lib/diff.ts";

const marked = (segments: Segment[]) => segments.filter((s) => s.changed).map((s) => s.text);
const joined = (segments: Segment[]) => segments.map((s) => s.text).join("");

test("tô trọn cụm số lượng khi chỉ con số khác nhau", () => {
	const policy = "Nhân viên chính thức khối văn phòng Hà Nội được làm việc từ xa tối đa 1 ngày/tuần.";
	const handbook = "Nhân viên chính thức khối văn phòng Hà Nội được làm việc từ xa tối đa 2 ngày/tuần.";
	const result = highlightDifferences(policy, handbook);
	assert.equal(result.scope, "words");
	assert.deepEqual(marked(result.left), ["1 ngày/tuần"]);
	assert.deepEqual(marked(result.right), ["2 ngày/tuần"]);
	assert.equal(joined(result.left), policy);
	assert.equal(joined(result.right), handbook);
});

test("tô cách gọi khác và mức khác trong cùng một câu", () => {
	const result = highlightDifferences(
		"Nhân viên Hà Nội được làm việc từ xa tối đa 1 ngày/tuần.",
		"Nhân viên Hà Nội được làm tại nhà tối đa 3 ngày/tuần.",
	);
	assert.deepEqual(marked(result.left), ["việc từ xa", "1 ngày/tuần"]);
	assert.deepEqual(marked(result.right), ["tại nhà", "3 ngày/tuần"]);
});

test("từ chỉ khác dấu là từ khác nhau", () => {
	const result = highlightDifferences("Phép được chuyển sang năm sau", "Phép được chuyền sang năm sau");
	assert.deepEqual(marked(result.left), ["chuyển"]);
	assert.deepEqual(marked(result.right), ["chuyền"]);
});

test("dấu dựng sẵn và dấu tổ hợp là cùng một từ, chữ gốc được giữ nguyên", () => {
	const composed = "Ngoại lệ, chữ ký, đề xuất 5 ngày".normalize("NFC");
	const decomposed = composed.normalize("NFD");
	const result = highlightDifferences(composed, decomposed);
	assert.deepEqual(marked(result.left), []);
	assert.deepEqual(marked(result.right), []);
	assert.equal(joined(result.right), decomposed);
});

test("cụm chỉ đổi chỗ trong câu và hư từ không được tô, đối tượng bị thiếu thì có", () => {
	const reordered = highlightDifferences(
		"Nhân viên chính thức đi công tác trong nước được phụ cấp ăn 400.000 đồng/ngày.",
		"Khi đi công tác trong nước, nhân viên chính thức nhận phụ cấp ăn 300.000 đồng/ngày.",
	);
	assert.deepEqual(marked(reordered.left), ["400.000 đồng/ngày"]);
	assert.deepEqual(marked(reordered.right), ["300.000 đồng/ngày"]);
	const narrower = highlightDifferences(
		"Nhân viên chính thức được nghỉ.",
		"Nhân viên chính thức khối văn phòng được nghỉ.",
	);
	assert.deepEqual(marked(narrower.right), ["khối văn phòng"]);
});

test("số tiền có dấu chấm và ngày tháng không bị cắt", () => {
	const money = highlightDifferences("phụ cấp ăn 400.000 đồng/ngày.", "phụ cấp ăn 300.000 đồng/ngày.");
	assert.deepEqual(marked(money.left), ["400.000 đồng/ngày"]);
	const date = highlightDifferences("tối đa 2 ngày/tuần đến hết ngày 31/12/2026.", "tối đa 2 ngày/tuần.");
	assert.deepEqual(marked(date.left), ["đến hết ngày 31/12/2026"]);
	assert.deepEqual(marked(date.right), []);
});

test("hai câu viết quá khác nhau chỉ tô con số", () => {
	const result = highlightDifferences(
		"Nhân viên nộp chứng từ công tác trong nước trong vòng 5 ngày làm việc sau khi kết thúc chuyến đi.",
		"Hạn cuối: 10 ngày làm việc. Kế toán không nhận hồ sơ muộn.",
	);
	assert.equal(result.scope, "numbers");
	assert.deepEqual(marked(result.left), ["5 ngày làm việc"]);
	assert.deepEqual(marked(result.right), ["10 ngày làm việc"]);
});

test("theo dõi thay đổi: xóa đứng trước chèn, ghép lại ra đúng bản mới", () => {
	const before = "Hà Nội được làm việc từ xa tối đa 2 ngày/tuần.";
	const after = "Hà Nội được làm việc từ xa tối đa 1 ngày/tuần, theo HR-02.";
	const edits = trackedChanges(before, after);
	assert.deepEqual(
		edits.filter((e) => e.kind !== "same").map((e) => [e.kind, e.text.trim()]),
		[
			["deleted", "2"],
			["inserted", "1"],
			["inserted", ", theo HR-02"],
		],
	);
	const text = (skip: string) =>
		edits
			.filter((e) => e.kind !== skip)
			.map((e) => e.text)
			.join("");
	assert.equal(text("deleted"), after);
	assert.equal(text("inserted"), before);
});

test("đoạn trống không làm hỏng phép so sánh", () => {
	assert.deepEqual(trackedChanges("", ""), []);
	assert.deepEqual(trackedChanges("", "Mục mới"), [{ kind: "inserted", text: "Mục mới" }]);
	assert.deepEqual(marked(highlightDifferences("", "2 ngày").right), ["2 ngày"]);
});
