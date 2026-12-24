import type { Metadata } from "next";
import { AuditScreen } from "@/components/library/audit-screen";

export const metadata: Metadata = { title: "Rà soát toàn kho" };

export default function Page() {
	return <AuditScreen />;
}
