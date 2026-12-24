import type { Metadata } from "next";
import { VersionScreen } from "@/components/library/version-screen";

type Props = PageProps<"/kho/[docId]/[version]">;

async function readParams({ params }: Props) {
	const { docId, version } = await params;
	return { docId: decodeURIComponent(docId), version: decodeURIComponent(version) };
}

export async function generateMetadata(props: Props): Promise<Metadata> {
	const { docId, version } = await readParams(props);
	return { title: `${docId} ${version}` };
}

export default async function Page(props: Props) {
	return <VersionScreen {...await readParams(props)} />;
}
