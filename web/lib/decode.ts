import { isIsoDate, type IsoDate } from "./dates.ts";

/** Đọc JSON từ API thành kiểu đã kiểm tra. Sai hợp đồng thì báo đúng trường bị sai. */
export type Decoder<T> = (value: unknown, path: string) => T;
export type Decoded<D> = D extends Decoder<infer T> ? T : never;

export class DecodeError extends Error {
	constructor(path: string, expected: string) {
		super(`Trường ${path} phải là ${expected}`);
		this.name = "DecodeError";
	}
}

export const string: Decoder<string> = (value, path) => {
	if (typeof value !== "string") throw new DecodeError(path, "chuỗi");
	return value;
};

export const number: Decoder<number> = (value, path) => {
	if (typeof value !== "number") throw new DecodeError(path, "số");
	return value;
};

export const boolean: Decoder<boolean> = (value, path) => {
	if (typeof value !== "boolean") throw new DecodeError(path, "true hoặc false");
	return value;
};

export const isoDate: Decoder<IsoDate> = (value, path) => {
	if (typeof value !== "string" || !isIsoDate(value)) throw new DecodeError(path, "ngày YYYY-MM-DD");
	return value;
};

export function nullable<T>(decoder: Decoder<T>): Decoder<T | null> {
	return (value, path) => (value === null ? null : decoder(value, path));
}

export function array<T>(decoder: Decoder<T>): Decoder<T[]> {
	return (value, path) => {
		if (!Array.isArray(value)) throw new DecodeError(path, "danh sách");
		return value.map((item: unknown, index) => decoder(item, `${path}[${index}]`));
	};
}

export function oneOf<const T extends string>(...options: readonly T[]): Decoder<T> {
	return (value, path) => {
		const match = options.find((option) => option === value);
		if (match === undefined) throw new DecodeError(path, `một trong ${options.join(", ")}`);
		return match;
	};
}

export function object<S extends Record<string, Decoder<unknown>>>(
	shape: S,
): Decoder<{ [K in keyof S]: Decoded<S[K]> }> {
	return (value, path) => {
		if (typeof value !== "object" || value === null) throw new DecodeError(path, "đối tượng");
		const fields = new Map<string, unknown>(Object.entries(value));
		const result = Object.fromEntries(
			Object.entries(shape).map(([key, decoder]) => [key, decoder(fields.get(key), `${path}.${key}`)]),
		);
		// Mỗi khóa của `shape` vừa được đọc bằng đúng decoder của nó.
		return result as { [K in keyof S]: Decoded<S[K]> };
	};
}
