import { addMonths, fromDay, toDay, type IsoDate } from "./dates.ts";

/**
 * Khoảng ngày đang hiện trên thước, tính cả hai đầu. Mỗi ngày chiếm một ô có bề rộng bằng nhau,
 * nên một văn bản hết hiệu lực ngày 31/12 kéo dài tới hết ô 31/12.
 */
export type Domain = { readonly first: number; readonly last: number };

export type Validity = { readonly effective_from: IsoDate; readonly effective_to: IsoDate | null };

/** Vị trí theo phần trăm bề rộng thước. `startsInside` là `false` khi đoạn thẳng chạy ra ngoài mép trái. */
export type Span = {
	readonly left: number;
	readonly width: number;
	readonly startsInside: boolean;
};

const PADDING_DAYS = 40;
const FAR_DAYS = 200;

export function dayCount({ first, last }: Domain): number {
	return last - first + 1;
}

/**
 * Chọn khoảng ngày quanh ngày đối chiếu và ngày chuyển giao, làm tròn ra trọn tháng.
 * Ngày chuyển giao quá xa bị bỏ qua để một ngày trên thước vẫn đủ rộng mà kéo.
 */
export function domainAround(asOf: IsoDate, handover: IsoDate): Domain {
	const anchor = toDay(asOf);
	const other = Math.abs(toDay(handover) - anchor) <= FAR_DAYS ? toDay(handover) : anchor;
	return wholeMonths(Math.min(anchor, other), Math.max(anchor, other));
}

/** Nới thước khi ngày nhập tay nằm ngoài. Ngày đã nằm trong thì thước đứng yên, để kéo không làm thước chạy theo. */
export function domainIncluding(domain: Domain, day: number): Domain {
	if (day >= domain.first && day <= domain.last) return domain;
	const { first, last } = wholeMonths(day, day);
	return { first: Math.min(first, domain.first), last: Math.max(last, domain.last) };
}

function wholeMonths(from: number, to: number): Domain {
	return {
		first: monthStart(from - PADDING_DAYS),
		last: addMonths(monthStart(to + PADDING_DAYS), 1) - 1,
	};
}

/** Tâm ô của một ngày, theo phần trăm. */
export function positionOf(day: number, domain: Domain): number {
	return ((day - domain.first + 0.5) / dayCount(domain)) * 100;
}

/** Ngày nằm dưới một điểm trên thước. `ratio` đi từ 0 ở mép trái đến 1 ở mép phải. */
export function dayAt(ratio: number, domain: Domain): number {
	return clampDay(domain.first + Math.floor(ratio * dayCount(domain)), domain);
}

export function clampDay(day: number, domain: Domain): number {
	return Math.min(domain.last, Math.max(domain.first, day));
}

/** Đoạn thẳng của một văn bản, hoặc `null` khi văn bản không có hiệu lực ngày nào trên thước. */
export function spanOf(validity: Validity, domain: Domain): Span | null {
	const from = toDay(validity.effective_from);
	const to = validity.effective_to === null ? Infinity : toDay(validity.effective_to);
	if (from > domain.last || to < domain.first) return null;
	const start = Math.max(from, domain.first);
	const end = Math.min(to, domain.last);
	const total = dayCount(domain);
	return {
		left: ((start - domain.first) / total) * 100,
		width: ((end - start + 1) / total) * 100,
		startsInside: from >= domain.first,
	};
}

export function inForce(validity: Validity, on: IsoDate): boolean {
	return validity.effective_from <= on && (validity.effective_to === null || on <= validity.effective_to);
}

export type MonthTick = { readonly day: number; readonly left: number; readonly label: string };

/** Mốc đầu tháng. Bỏ bớt nhãn theo bước đều khi thước dài. */
export function monthTicks(domain: Domain, maxTicks: number): MonthTick[] {
	const starts: number[] = [];
	for (let day = monthStart(domain.first); day <= domain.last; day = addMonths(day, 1)) {
		if (day >= domain.first) starts.push(day);
	}
	const step = Math.ceil(starts.length / maxTicks);
	return starts
		.filter((_, index) => index % step === 0)
		.map((day) => {
			const [year, month] = fromDay(day).split("-");
			return {
				day,
				left: ((day - domain.first) / dayCount(domain)) * 100,
				label: `${month}/${year}`,
			};
		});
}

function monthStart(day: number): number {
	return day - Number(fromDay(day).slice(8)) + 1;
}
