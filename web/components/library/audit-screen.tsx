"use client";

import Link from "next/link";
import { useState } from "react";
import { DateField } from "@/components/date-field";
import { useIdentity } from "@/components/identity-context";
import { ErrorNotice, Loading, Notice } from "@/components/notice";
import { toApiError, useResource } from "@/components/use-resource";
import { api, type ApiError } from "@/lib/api";
import { BackgroundButton } from "@/components/jobs/background-button";
import type { AuditResult } from "@/lib/contract";
import type { IsoDate } from "@/lib/dates";
import { canRun, roleSubject, viewOnlyNote } from "@/lib/identity";
import { AuditReport } from "./scan-report";
import { Elapsed } from "./scan-screen";
import styles from "./scan-screen.module.css";

export function AuditScreen() {
	const identity = useIdentity();
	const health = useResource(`health ${identity.id}`, (signal) => api.health(identity, signal));

	if (!canRun(identity)) {
		return (
			<div className={styles.scan}>
				<h1>Rà soát toàn kho</h1>
				<Notice title={`${roleSubject(identity)} không được rà soát kho`}>
					<p>{viewOnlyNote(identity, "HR, chủ tài liệu hoặc nhóm AI", "rà soát kho")}</p>
					<Link href="/kho">Xem kho tài liệu</Link>
				</Notice>
			</div>
		);
	}

	return (
		<div className={styles.scan}>
			<h1>Rà soát toàn kho</h1>
			{health.error !== null ? (
				<ErrorNotice title="Chưa mở được kho tài liệu" error={health.error} onRetry={health.reload} />
			) : health.data === null ? (
				<Loading>Đang mở kho tài liệu…</Loading>
			) : (
				<AuditForm key={identity.id} today={health.data.today} />
			)}
		</div>
	);
}

function AuditForm({ today }: { today: IsoDate }) {
	const identity = useIdentity();
	const [asOf, setAsOf] = useState(today);
	const [running, setRunning] = useState(false);
	const [error, setError] = useState<ApiError | null>(null);
	const [result, setResult] = useState<AuditResult | null>(null);

	const run = async () => {
		setRunning(true);
		setError(null);
		setResult(null);
		try {
			setResult(await api.audit(identity, asOf));
		} catch (cause) {
			setError(toApiError(cause));
		} finally {
			setRunning(false);
		}
	};

	return (
		<>
			<div className={styles.body}>
				<p>
					Tìm những đoạn đang trái nhau giữa các tài liệu có sẵn trong kho. Bạn không cần tải thêm file.
					<br />
					<span className={styles.soft}>
						Chỉ xét tài liệu áp dụng vào ngày bạn chọn. Muốn kiểm tra tài liệu sắp có hiệu lực, chọn một ngày sau đó.
					</span>
				</p>
				<div className={styles.run}>
					<DateField label="Đối chiếu vào ngày" value={asOf} onChange={setAsOf} />
					<button type="button" data-primary={result === null ? "" : undefined} disabled={running} onClick={() => void run()}>
						Rà soát toàn kho
					</button>
					<BackgroundButton kind="audit" docId={null} asOf={asOf} disabled={running} onError={setError} />
				</div>
			</div>
			{running ? <Elapsed /> : null}
			{error === null ? null : <ErrorNotice title="Chưa rà soát được" error={error} />}
			{result === null ? null : (
				<section className={styles.body}>
					<h2>Kết quả</h2>
					<AuditReport result={result} />
				</section>
			)}
		</>
	);
}
