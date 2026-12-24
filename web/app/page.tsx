import { Suspense } from "react";
import { Loading } from "@/components/notice";
import { QueueScreen } from "@/components/queue/queue-screen";

export default function Page() {
	return (
		<Suspense fallback={<Loading>Đang mở hàng chờ…</Loading>}>
			<QueueScreen />
		</Suspense>
	);
}
