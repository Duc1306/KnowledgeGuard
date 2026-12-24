import type { Metadata } from "next";
import { Suspense } from "react";
import { ScanScreen } from "@/components/library/scan-screen";
import { Loading } from "@/components/notice";

export const metadata: Metadata = { title: "Tải tài liệu lên và quét" };

export default function Page() {
	return (
		<Suspense fallback={<Loading>Đang mở…</Loading>}>
			<ScanScreen />
		</Suspense>
	);
}
