import type { Metadata } from "next";
import { PasswordScreen } from "@/components/account/password-screen";

export const metadata: Metadata = { title: "Đổi mật khẩu" };

export default function Page() {
	return <PasswordScreen />;
}
