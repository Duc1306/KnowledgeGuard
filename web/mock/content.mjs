// Đọc kho dev và khai báo kết quả đối chiếu mẫu. Lý do và câu hỏi viết theo mục 2 và 5 của PRD.
import { readdirSync, readFileSync } from "node:fs";

const DATA = new URL("../../data/", import.meta.url);

export function parseMarkdown(text) {
	const [, head = "", body = ""] = /^---\r?\n([\s\S]*?)\r?\n---\r?\n([\s\S]*)$/.exec(text) ?? [];
	const meta = Object.fromEntries(
		head.split(/\r?\n/).map((line) => {
			const [key, ...rest] = line.split(":");
			return [key.trim(), rest.join(":").trim().replace(/^"|"$/g, "")];
		}),
	);
	if (!meta.id || !meta.version || !meta.title) return null;
	const sections = body
		.split(/^## /m)
		.slice(1)
		.map((part) => {
			const [heading, ...lines] = part.split(/\r?\n/);
			return { heading: heading.trim(), locator: heading.split(". ")[0].trim(), quote: lines.join("\n").trim() };
		});
	return {
		doc_id: meta.id,
		version: meta.version,
		title: meta.title,
		owner: meta.owner,
		status: meta.status,
		effective_from: meta.effective_from,
		effective_to: meta.effective_to || null,
		supersedes: meta.supersedes || null,
		sections,
	};
}

export function readFolder(folder) {
	const url = new URL(`${folder}/`, DATA);
	return readdirSync(url)
		.filter((name) => name.endsWith(".md"))
		.map((name) => parseMarkdown(readFileSync(new URL(name, url), "utf8")));
}

export const QUESTIONS = readFileSync(new URL("../../eval/chatbot_questions.jsonl", import.meta.url), "utf8")
	.trim()
	.split("\n")
	.slice(0, 4)
	.map((line) => JSON.parse(line));

export const CASES = {
	"HR-02": {
		as_of: "2027-01-04",
		due_on: "2027-01-11",
		alerts: [
			{
				source: "Mục 2.1",
				target: ["HB-04", "Mục 4.2"],
				superseded: "Mục 2",
				label: "STALE",
				reason: "HR-02 thay thế HR-01 từ 01/01/2027. Sổ tay vẫn hiển thị mức cũ cho cùng nhóm nhân viên.",
				replace: ["2 ngày/tuần", "1 ngày/tuần"],
			},
			{
				source: "Mục 2.1",
				target: ["FAQ-HN", "Câu 8"],
				superseded: "Mục 2",
				label: "CONFLICT",
				reason:
					"FAQ ghi 3 ngày/tuần cho cùng nhóm nhân viên. Mức này khác cả HR-01 lẫn HR-02 nên chưa rõ nguyên nhân.",
				replace: ["3 ngày/tuần", "1 ngày/tuần"],
			},
			{
				source: "Mục 2.1",
				target: ["OB-REMOTE", "Trang 2"],
				superseded: "Mục 2",
				label: "NEEDS_REVIEW",
				reason: "Đoạn này không nêu đối tượng và địa điểm, nên chưa đủ căn cứ để so với HR-02.",
				question: "Câu “Mỗi tuần được làm tại nhà 2 ngày” áp dụng cho nhóm nhân viên nào, ở địa điểm nào?",
			},
		],
		compatible: [
			{
				source: "Mục 2.1",
				target: ["FAQ-DN", "Câu 3"],
				reason: "Khác địa điểm. HR-02 giữ nguyên quy định riêng của chi nhánh Đà Nẵng.",
			},
			{
				source: "Mục 2.1",
				target: ["HB-04", "Mục 4.3"],
				reason: "Đoạn này nói về ngày được chọn, không nói về hạn mức. Hai quy định cùng đúng.",
			},
			{ source: "Mục 2.1", target: ["HR-01", "Mục 2"], reason: "Đúng đến hết 31/12/2026. Giữ làm bản lưu trữ." },
		],
	},
	"CT-02": {
		as_of: "2027-02-01",
		due_on: "2027-02-08",
		alerts: [
			{
				source: "Mục 2",
				target: ["HB-07", "Mục 7.1"],
				superseded: "Mục 2",
				label: "STALE",
				reason: "CT-02 thay thế CT-01 từ 01/02/2027. Sổ tay vẫn ghi mức phụ cấp cũ cho cùng nhóm nhân viên.",
				replace: ["300.000", "400.000"],
			},
			{
				source: "Mục 4",
				target: ["FAQ-CT", "Câu 2"],
				superseded: "Mục 4",
				label: "CONFLICT",
				reason: "FAQ cho 10 ngày làm việc để nộp chứng từ. Mức này khác cả CT-01 lẫn CT-02.",
				replace: ["10 ngày", "5 ngày"],
			},
			{
				source: "Mục 2",
				target: ["OB-CT", "Trang 2"],
				superseded: "Mục 2",
				label: "NEEDS_REVIEW",
				reason: "Đoạn này không nêu công tác trong nước hay nước ngoài, nên chưa so được với CT-02.",
				question: "Mức hỗ trợ tiền ăn 300 nghìn mỗi ngày áp dụng cho chuyến công tác trong nước hay nước ngoài?",
			},
		],
		compatible: [
			{
				source: "Mục 2",
				target: ["FAQ-CT", "Câu 6"],
				reason: "Khác loại chuyến đi. CT-02 chỉ áp dụng cho công tác trong nước.",
			},
			{ source: "Mục 2", target: ["KT-CT", "Mục 1"], reason: "Hai mức bằng nhau. 0,4 triệu đồng là 400.000 đồng." },
		],
		unchecked: [
			{ passage: ["CT-02", "Mục 1"], reason: "Điều khoản này chỉ nêu phạm vi và hiệu lực, nên không được quét." },
			{
				passage: ["HB-07", "Mục 7.2"],
				reason: "Đoạn có liên quan nhưng chưa được đối chiếu, vì lượt quét đã đủ 5 đoạn.",
			},
		],
	},
	"LV-02": {
		as_of: "2027-03-01",
		due_on: "2027-03-08",
		alerts: [
			{
				source: "Mục 3.1",
				target: ["HB-06", "Mục 6.3"],
				superseded: "Mục 3.1",
				label: "STALE",
				reason: "LV-02 thay thế LV-01 từ 01/03/2027. Sổ tay vẫn dẫn chính sách cũ.",
				replace: ["5 ngày", "3 ngày"],
				problems: ["Trích dẫn đoạn cần kiểm tra HB-06@v3#Mục 6.3 không khớp nguyên văn đã lưu."],
			},
			{
				source: "Mục 3.1",
				target: ["FAQ-LV", "Câu 5"],
				superseded: "Mục 3.1",
				label: "CONFLICT",
				reason: "FAQ cho mang 7 ngày phép sang năm sau. Mức này khác cả LV-01 lẫn LV-02.",
				replace: ["7 ngày", "3 ngày"],
			},
			{
				source: "Mục 3.1",
				target: ["BT-LV", "Tin 2"],
				superseded: "Mục 3.1",
				label: "NEEDS_REVIEW",
				reason: "Bộ đối chiếu không trả lời cho cặp này, nên chưa có kết luận.",
				question: "Hai đoạn này có áp dụng cho cùng nhóm nhân viên và cùng thời gian không?",
				problems: ["Chưa đối chiếu được cặp này: LLM không phản hồi sau 3 lần gọi."],
			},
		],
		compatible: [
			{
				source: "Mục 3.1",
				target: ["LV-02-A", "Mục A.2"],
				reason: "Phụ lục đặt mức riêng cho nhân viên vận hành theo ca. Đây là ngoại lệ hợp lệ theo Mục 3.2.",
			},
		],
	},
};
