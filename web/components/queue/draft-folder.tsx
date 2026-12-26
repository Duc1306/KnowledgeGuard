"use client";

import { useRef, useState } from "react";
import { useIdentity } from "@/components/identity-context";
import { toApiError, useResource } from "@/components/use-resource";
import { api, type ApiError } from "@/lib/api";
import type { Draft, DraftPreview, OpenAlert } from "@/lib/contract";
import { formatTime } from "@/lib/dates";
import { draftFileNote, metaChangeText } from "@/lib/drafts";
import panel from "./decision-panel.module.css";
import styles from "./draft-folder.module.css";
import { TrackedChanges } from "./tracked-text";

/** Đưa bản nháp ra thư mục mà máy chủ khai báo. Không hiện gì khi máy chủ chưa khai báo thư mục. */
export function DraftFolder({ alert }: { alert: OpenAlert }) {
	const identity = useIdentity();
	const health = useResource("health", (signal) => api.health(identity, signal));
	const isOn = health.data?.draft_folder ?? false;
	const known = useResource(isOn ? `drafts/${alert.alert_id}/${identity.id}` : null, (signal) =>
		api.drafts(identity, alert.alert_id, signal),
	);
	const [preview, setPreview] = useState<DraftPreview | null>(null);
	const [acknowledged, setAcknowledged] = useState(false);
	const [busy, setBusy] = useState(false);
	const [done, setDone] = useState("");
	const [error, setError] = useState<ApiError | null>(null);
	const heading = useRef<HTMLHeadingElement>(null);
	const drafts = known.data ?? known.last;
	const isApproved = alert.status === "approved" && alert.outdated.length === 0;
	if (!isOn || (drafts === null && known.error === null)) return null;
	if (!isApproved && (drafts ?? []).length === 0) return null;
	const isOut = (drafts ?? []).some(({ file }) => file === "intact");

	const run = async (action: () => Promise<void>) => {
		setBusy(true);
		setError(null);
		setDone("");
		try {
			await action();
		} catch (cause) {
			const problem = toApiError(cause);
			if (problem.code === "preview_outdated") setPreview(null);
			setError(problem);
		} finally {
			setBusy(false);
		}
	};
	const finish = (message: string) => {
		setPreview(null);
		setDone(message);
		known.reload();
		// Nút vừa bấm sẽ biến mất, nên tiêu điểm chuyển lên tiêu đề.
		heading.current?.focus();
	};

	const open = () =>
		run(async () => {
			setAcknowledged(false);
			setPreview(await api.draftPreview(identity, alert.alert_id));
		});
	const publish = ({ fingerprint }: DraftPreview) =>
		run(async () => {
			const written = await api.publishDraft(identity, alert.alert_id, fingerprint, acknowledged);
			finish(`Đã ghi ${written.file_name} vào thư mục.`);
		});
	const undo = (draft: Draft) =>
		run(async () => {
			await api.undoDraft(identity, alert.alert_id, draft.id);
			finish(`Đã gỡ ${draft.file_name} khỏi thư mục.`);
		});

	return (
		<section className={styles.folder} aria-labelledby="draft-folder">
			<h3 id="draft-folder" ref={heading} tabIndex={-1}>
				Bản nháp trong thư mục chung
			</h3>
			{isApproved ? (
				<p>
					Bản nháp ở đó chưa phải là bản công bố. Cảnh báo vẫn mở cho tới khi bạn tải bản đã sửa lên kho và kiểm tra
					lại.
				</p>
			) : null}
			{known.error === null ? null : <p className={panel.error}>Chưa xem được các bản nháp. {known.error.message}</p>}
			{drafts === null || drafts.length === 0 ? null : (
				<ul className={styles.drafts}>
					{drafts.map((draft) => (
						<li key={draft.id}>
							<p className={styles.path} translate="no">
								{draft.destination ?? draft.file_name}
							</p>
							<p className={panel.legend}>
								{draft.published_by} ghi lúc {formatTime(draft.published_at)}.
								{draft.undone_at === null ? null : ` ${draft.undone_by} hoàn tác lúc ${formatTime(draft.undone_at)}.`}
								{draftFileNote(draft.file)}
							</p>
							{draft.can_undo && draft.file === "intact" ? (
								<button
									type="button"
									disabled={busy}
									aria-label={`Hoàn tác ${draft.file_name}`}
									onClick={() => void undo(draft)}
								>
									Hoàn tác
								</button>
							) : null}
						</li>
					))}
				</ul>
			)}
			{!isApproved || isOut ? null : preview === null ? (
				<div>
					<button type="button" disabled={busy} onClick={() => void open()}>
						{busy ? "Đang mở…" : "Xem trước bản nháp"}
					</button>
				</div>
			) : (
				<div className={styles.preview}>
					<p>
						So với {preview.doc_id} {preview.base_version} trong kho, {preview.locator} đổi như sau:
					</p>
					<p className={panel.tracked}>
						<TrackedChanges before={preview.before} after={preview.after} />
					</p>
					{preview.is_word ? (
						<p className={panel.legend}>
							Chỗ sửa nằm trong Track Changes. Mọi phần khác của file Word gốc được giữ nguyên, kể cả bình luận và chữ ẩn.
						</p>
					) : (
						<ul className={panel.legend}>
							{preview.meta_changes.map((change) => (
								<li key={change.field}>{metaChangeText(change)}</li>
							))}
						</ul>
					)}
					<p>File sẽ được ghi vào:</p>
					<p className={styles.path} translate="no">
						{preview.destination}
					</p>
					{preview.restricted.length === 0 ? null : (
						<Restricted preview={preview} acknowledged={acknowledged} onChange={setAcknowledged} />
					)}
					<div className={panel.buttons}>
						<button
							type="button"
							data-primary=""
							disabled={busy || (preview.restricted.length > 0 && !(preview.can_acknowledge && acknowledged))}
							onClick={() => void publish(preview)}
						>
							{busy ? "Đang ghi…" : "Ghi bản nháp vào thư mục"}
						</button>
						<button type="button" disabled={busy} onClick={() => setPreview(null)}>
							Không ghi
						</button>
					</div>
				</div>
			)}
			<p role="status" className={styles.status}>
				{done}
			</p>
			{error === null ? null : (
				<p className={panel.error} role="alert">
					Chưa làm được. {error.message}
				</p>
			)}
		</section>
	);
}

type RestrictedProps = { preview: DraftPreview; acknowledged: boolean; onChange: (acknowledged: boolean) => void };

/** Thư mục có thể có nhiều người đọc hơn tài liệu, nên người phụ trách phải tự xác nhận. */
function Restricted({ preview, acknowledged, onChange }: RestrictedProps) {
	const names = preview.restricted.map(({ doc_id }) => doc_id).join(", ");
	if (!preview.can_acknowledge) {
		return (
			<p className={panel.error}>
				{names} không mở cho mọi người và bạn không phụ trách hết các tài liệu này, nên không ghi vào thư mục chung được.
				Bấm Tải bản nháp đã sửa để lấy file về máy.
			</p>
		);
	}
	return (
		<label className={styles.acknowledge}>
			<input type="checkbox" checked={acknowledged} onChange={(event) => onChange(event.target.checked)} />
			<span>{names} không mở cho mọi người. Tôi đồng ý để ai mở được thư mục này cũng đọc được bản nháp.</span>
		</label>
	);
}
