import type { Metadata } from "next";
import { NoticesScreen } from "@/components/notices/notices-screen";

export const metadata: Metadata = { title: "Thông báo" };

export default function Page() {
	return <NoticesScreen />;
}
