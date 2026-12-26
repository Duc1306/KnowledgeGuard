import type { Metadata } from "next";
import { JobScreen } from "@/components/jobs/job-screen";

export const metadata: Metadata = { title: "Tác vụ nền" };

export default async function Page({ params }: PageProps<"/tac-vu/[jobId]">) {
	const { jobId } = await params;
	return <JobScreen jobId={decodeURIComponent(jobId)} />;
}
