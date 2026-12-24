import type { Metadata } from "next";
import { LibraryScreen } from "@/components/library/library-screen";

export const metadata: Metadata = { title: "Kho tài liệu" };

export default function Page() {
	return <LibraryScreen />;
}
