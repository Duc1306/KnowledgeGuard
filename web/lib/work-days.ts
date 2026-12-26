import type { MarkedDay } from "./contract.ts";
import { formatDate, fromDay, parseTypedDate, toDay, type IsoDate } from "./dates.ts";

const LONGEST_RANGE = 62;

export type TypedDays = { days: IsoDate[]; unread: string[] };

/** Đọc nhiều ngày gõ cùng lúc: mỗi dòng hoặc mỗi dấu phẩy là một ngày, hoặc một khoảng `ngày đầu - ngày cuối`. */
export function parseDays(text: string): TypedDays {
	const days = new Set<IsoDate>();
	const unread: string[] = [];
	for (const part of text.split(/[\n,;]+/).map((item) => item.trim())) {
		if (part === "") continue;
		const [from, to = from, ...rest] = part.split(/\s+(?:-|–|đến)\s+/).map((item) => parseTypedDate(item));
		const isRead = from != null && to != null && rest.length === 0;
		if (!isRead || from > to || toDay(to) - toDay(from) >= LONGEST_RANGE) {
			unread.push(part);
			continue;
		}
		for (let day = toDay(from); day <= toDay(to); day++) days.add(fromDay(day));
	}
	return { days: [...days].sort(), unread };
}

export type DayRun = { days: IsoDate[]; kind: MarkedDay["kind"]; note: string };

/** Gộp các ngày liền nhau cùng loại và cùng ghi chú thành một dòng. */
export function runsOf(marked: readonly MarkedDay[]): DayRun[] {
	const runs: DayRun[] = [];
	for (const { day, kind, note } of marked) {
		const last = runs.at(-1);
		const before = last?.days.at(-1);
		if (last?.kind === kind && last.note === note && before !== undefined && toDay(day) === toDay(before) + 1)
			last.days.push(day);
		else runs.push({ days: [day], kind, note });
	}
	return runs;
}

export function runText({ days }: Pick<DayRun, "days">): string {
	const [first, last] = [days[0], days.at(-1)];
	if (first === undefined || last === undefined) return "";
	return first === last ? formatDate(first) : `${formatDate(first)} đến ${formatDate(last)}`;
}
