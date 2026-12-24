/** Ngày lịch dạng `YYYY-MM-DD`, đã kiểm tra là có thật. */
export type IsoDate = string & { readonly __brand: "IsoDate" };

const DAY_MS = 86_400_000;

export function isIsoDate(value: string): value is IsoDate {
	if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
	const time = Date.parse(`${value}T00:00:00Z`);
	return !Number.isNaN(time) && new Date(time).toISOString().startsWith(value);
}

/** Số ngày tính từ 1970-01-01. Mọi phép tính trên thước dùng số này. */
export function toDay(date: IsoDate): number {
	return Date.parse(`${date}T00:00:00Z`) / DAY_MS;
}

export function fromDay(day: number): IsoDate {
	const iso = new Date(day * DAY_MS).toISOString().slice(0, 10);
	if (!isIsoDate(iso)) throw new RangeError(`Ngày nằm ngoài phạm vi: ${day}`);
	return iso;
}

/** Cộng tháng và giữ ở cuối tháng khi tháng đích ngắn hơn. */
export function addMonths(day: number, months: number): number {
	const date = new Date(day * DAY_MS);
	const year = date.getUTCFullYear();
	const month = date.getUTCMonth() + months;
	const lastOfMonth = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
	return Date.UTC(year, month, Math.min(date.getUTCDate(), lastOfMonth)) / DAY_MS;
}

const dateFormat = new Intl.DateTimeFormat("vi-VN", {
	day: "2-digit",
	month: "2-digit",
	year: "numeric",
	timeZone: "UTC",
});

const timeFormat = new Intl.DateTimeFormat("vi-VN", {
	hour: "2-digit",
	minute: "2-digit",
	day: "2-digit",
	month: "2-digit",
	year: "numeric",
	timeZone: "Asia/Ho_Chi_Minh",
});

export function formatDate(date: IsoDate): string {
	return dateFormat.format(toDay(date) * DAY_MS);
}

export function formatTime(timestamp: string): string {
	return timeFormat.format(new Date(timestamp));
}

/** Đọc ngày người dùng gõ theo thứ tự ngày, tháng, năm. */
export function parseTypedDate(text: string): IsoDate | null {
	const match = /^(\d{1,2})[/.\-\s](\d{1,2})[/.\-\s](\d{4})$/.exec(text.trim());
	if (match === null) return null;
	const [, day = "", month = "", year = ""] = match;
	const iso = `${year}-${month.padStart(2, "0")}-${day.padStart(2, "0")}`;
	return isIsoDate(iso) ? iso : null;
}
