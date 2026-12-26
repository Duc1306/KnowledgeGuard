import type { Metadata } from "next";
import { JobsScreen } from "@/components/jobs/jobs-screen";

export const metadata: Metadata = { title: "Tác vụ nền" };

export default function Page() {
	return <JobsScreen />;
}
