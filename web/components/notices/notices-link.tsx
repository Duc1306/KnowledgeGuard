"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useEffectEvent } from "react";
import { useIdentity } from "@/components/identity-context";
import { useResource } from "@/components/use-resource";
import { api } from "@/lib/api";
import { onNoticesChanged } from "./changed";

/** Liên kết tới trang thông báo, kèm số chưa đọc. Đọc lại mỗi khi người dùng sang trang khác. */
export function NoticesLink() {
	const identity = useIdentity();
	const pathname = usePathname();
	const notices = useResource(`notices ${identity.id} ${pathname}`, (signal) => api.notifications(identity, signal));
	const reload = useEffectEvent(notices.reload);
	useEffect(() => onNoticesChanged(() => reload()), []);
	const unread = (notices.data ?? notices.last)?.unread ?? 0;
	return (
		<Link href="/thong-bao" aria-current={pathname === "/thong-bao" ? "page" : undefined}>
			Thông báo
			{unread === 0 ? null : (
				<>
					{" "}
					({unread}
					<span className="visuallyHidden"> chưa đọc</span>)
				</>
			)}
		</Link>
	);
}
