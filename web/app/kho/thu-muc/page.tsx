import type { Metadata } from "next";
import { SourceScreen } from "@/components/source/source-screen";

export const metadata: Metadata = { title: "Thư mục được theo dõi" };

export default function Page() {
	return <SourceScreen />;
}
