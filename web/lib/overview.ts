import type { Overview } from "./contract.ts";

type Owner = Overview["owners"][number];

/** Người giữ việc quá hạn đứng trước, rồi tới người có hạn gần nhất. */
export function ownersByUrgency<T extends Pick<Owner, "overdue" | "next_due">>(owners: readonly T[]): T[] {
	return owners.toSorted((a, b) => b.overdue - a.overdue || a.next_due.localeCompare(b.next_due));
}
