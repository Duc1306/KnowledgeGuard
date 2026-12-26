"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useIdentity } from "@/components/identity-context";
import { toApiError } from "@/components/use-resource";
import { api, type ApiError } from "@/lib/api";
import type { JobKind } from "@/lib/contract";
import type { IsoDate } from "@/lib/dates";

type BackgroundButtonProps = {
	kind: JobKind;
	docId: string | null;
	asOf: IsoDate;
	disabled: boolean;
	onError: (error: ApiError) => void;
};

/** Xếp việc này thành tác vụ nền rồi mở trang theo dõi, để người dùng không phải giữ trang đang mở. */
export function BackgroundButton({ kind, docId, asOf, disabled, onError }: BackgroundButtonProps) {
	const identity = useIdentity();
	const router = useRouter();
	const [busy, setBusy] = useState(false);

	const start = async () => {
		setBusy(true);
		try {
			const job = await api.startJob(identity, kind, docId, asOf);
			router.push(`/tac-vu/${encodeURIComponent(job.job_id)}`);
		} catch (cause) {
			onError(toApiError(cause));
			setBusy(false);
		}
	};

	return (
		<button type="button" disabled={disabled || busy} onClick={() => void start()}>
			Chạy trong nền
		</button>
	);
}
