"use client";

import { useEffect, useEffectEvent } from "react";

/** Gọi `reload` đều đặn khi `active`, để màn hình theo kịp việc đang chạy ở máy chủ. */
export function useLive(active: boolean, reload: () => void, milliseconds = 2000): void {
	const tick = useEffectEvent(reload);
	useEffect(() => {
		if (!active) return;
		const timer = window.setInterval(() => {
			if (!document.hidden) tick();
		}, milliseconds);
		return () => window.clearInterval(timer);
	}, [active, milliseconds]);
}
