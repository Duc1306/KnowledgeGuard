"use client";

import { useEffect, useEffectEvent, useState } from "react";
import { ApiError } from "@/lib/api";

export type Resource<T> = {
	/** Dữ liệu của đúng `key` hiện tại. */
	readonly data: T | null;
	/** Dữ liệu tải được gần nhất, kể cả của `key` trước, để màn hình không nhấp nháy. */
	readonly last: T | null;
	readonly error: ApiError | null;
	readonly loading: boolean;
	readonly reload: () => void;
};

type Settled<T> = { key: string; data: T | null; error: ApiError | null };

/** Tải dữ liệu theo `key` và hủy yêu cầu cũ khi `key` đổi. `null` nghĩa là chưa cần tải. */
export function useResource<T>(key: string | null, load: (signal: AbortSignal) => Promise<T>): Resource<T> {
	const [settled, setSettled] = useState<Settled<T> | null>(null);
	const [last, setLast] = useState<T | null>(null);
	const [attempt, setAttempt] = useState(0);
	const start = useEffectEvent(load);

	useEffect(() => {
		if (key === null) return;
		const controller = new AbortController();
		start(controller.signal).then(
			(data) => {
				if (controller.signal.aborted) return;
				setSettled({ key, data, error: null });
				setLast(data);
			},
			(error: unknown) => {
				if (!controller.signal.aborted) setSettled({ key, data: null, error: toApiError(error) });
			},
		);
		return () => controller.abort();
	}, [key, attempt]);

	const current = settled?.key === key ? settled : null;
	return {
		data: current?.data ?? null,
		last,
		error: current?.error ?? null,
		loading: key !== null && current === null,
		reload: () => setAttempt((count) => count + 1),
	};
}

export function toApiError(error: unknown): ApiError {
	if (error instanceof ApiError) return error;
	throw error;
}
