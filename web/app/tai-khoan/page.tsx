import type { Metadata } from "next";
import { AccountsScreen } from "@/components/account/accounts-screen";

export const metadata: Metadata = { title: "Tài khoản" };

export default function Page() {
	return <AccountsScreen />;
}
