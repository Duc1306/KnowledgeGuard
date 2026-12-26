import { trackedChanges, type Edit } from "@/lib/diff";

/** Khác biệt giữa hai câu ở dạng theo dõi thay đổi. */
export function TrackedChanges({ before, after }: { before: string; after: string }) {
	return trackedChanges(before, after).map((edit, index) => <TrackedText key={index} edit={edit} />);
}

/** Khoảng trắng cuối cụm đứng ngoài nét gạch. */
function TrackedText({ edit }: { edit: Edit }) {
	if (edit.kind === "same") return edit.text;
	const text = edit.text.trimEnd();
	const Tag = edit.kind === "deleted" ? "del" : "ins";
	return (
		<>
			<Tag>{text}</Tag>
			{edit.text.slice(text.length)}
		</>
	);
}
