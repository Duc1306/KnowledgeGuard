import type { Metadata } from "next";
import { Suspense } from "react";
import { LoginScreen } from "@/components/account/login-screen";
import { Loading } from "@/components/notice";

export const metadata: Metadata = { title: "Đăng nhập" };

export default function Page() {
	return (
		<Suspense fallback={<Loading>Đang mở trang đăng nhập…</Loading>}>
			<LoginScreen />
		</Suspense>
	);
}
