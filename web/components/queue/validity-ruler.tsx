"use client";

import type { KeyboardEvent, PointerEvent } from "react";
import { DateField } from "@/components/date-field";
import { addMonths, formatDate, fromDay, toDay, type IsoDate } from "@/lib/dates";
import {
	clampDay,
	dayAt,
	dayCount,
	inForce,
	monthTicks,
	positionOf,
	spanOf,
	type Domain,
	type Validity,
} from "@/lib/timescale";
import styles from "./validity-ruler.module.css";

const MAX_MONTHS = 8;
const MAX_DAY_TICKS = 220;

export type Lane = {
	readonly name: string;
	readonly documents: readonly (Validity & { readonly doc_id: string })[];
};

type ValidityRulerProps = {
	lanes: readonly Lane[];
	domain: Domain;
	asOf: IsoDate;
	conclusion: string;
	onChange: (asOf: IsoDate) => void;
};

export function ValidityRuler({ lanes, domain, asOf, conclusion, onChange }: ValidityRulerProps) {
	const today = toDay(asOf);
	const position = positionOf(today, domain);
	const move = (day: number) => {
		const next = fromDay(clampDay(day, domain));
		if (next !== asOf) onChange(next);
	};

	const moveToPointer = (event: PointerEvent<HTMLDivElement>) => {
		const track = event.currentTarget.getBoundingClientRect();
		move(dayAt((event.clientX - track.left) / track.width, domain));
	};

	const onKeyDown = (event: KeyboardEvent) => {
		const target = keyTarget(event.key, today, domain);
		if (target === null) return;
		event.preventDefault();
		move(target);
	};

	return (
		<section className={styles.ruler} aria-label="Thước hiệu lực">
			<div className={styles.date}>
				<DateField label="Ngày đối chiếu" value={asOf} onChange={onChange} />
			</div>
			<Scale domain={domain} />
			{lanes.map((lane, index) => (
				<LaneRow key={lane.name} lane={lane} row={index} domain={domain} asOf={asOf} />
			))}
			<p className={styles.hint} id="ruler-hint" data-side={position > 50 ? "left" : "right"}>
				Kéo <span className={styles.keys}>hoặc bấm phím mũi tên </span>để đổi ngày
			</p>
			<div className={styles.needleArea} aria-hidden="true">
				<div className={styles.needle} style={{ left: `${position}%` }} />
			</div>
			<div
				className={styles.track}
				onPointerDown={(event) => {
					if (event.button !== 0) return;
					event.preventDefault();
					event.currentTarget.setPointerCapture(event.pointerId);
					event.currentTarget.querySelector<HTMLElement>("[role=slider]")?.focus();
					moveToPointer(event);
				}}
				onPointerMove={(event) => {
					if (event.currentTarget.hasPointerCapture(event.pointerId)) moveToPointer(event);
				}}
			>
				<div
					className={styles.handle}
					style={{ "--at": `${position}%` }}
					role="slider"
					tabIndex={0}
					aria-label="Ngày đối chiếu"
					aria-describedby="ruler-hint"
					aria-valuemin={domain.first}
					aria-valuemax={domain.last}
					aria-valuenow={today}
					aria-valuetext={`${formatDate(asOf)}, ${conclusion}`}
					onKeyDown={onKeyDown}
				>
					{formatDate(asOf)}
				</div>
			</div>
		</section>
	);
}

function keyTarget(key: string, day: number, domain: Domain): number | null {
	switch (key) {
		case "ArrowRight":
		case "ArrowUp":
			return day + 1;
		case "ArrowLeft":
		case "ArrowDown":
			return day - 1;
		case "PageUp":
			return addMonths(day, 1);
		case "PageDown":
			return addMonths(day, -1);
		case "Home":
			return domain.first;
		case "End":
			return domain.last;
		default:
			return null;
	}
}

function Scale({ domain }: { domain: Domain }) {
	const days = dayCount(domain);
	const months = monthTicks(domain, MAX_MONTHS);
	const monthDays = new Set(months.map((month) => month.day - domain.first));
	const ticks = Array.from({ length: days <= MAX_DAY_TICKS ? days : 0 }, (_, day) => day).filter(
		(day) => !monthDays.has(day),
	);
	// 1970-01-01 là thứ Năm, nên thứ Hai là những ngày chia 7 dư 4.
	const isMonday = (day: number) => (domain.first + day) % 7 === 4;
	return (
		<div className={styles.scale} aria-hidden="true">
			<svg viewBox={`0 0 ${days} 100`} preserveAspectRatio="none">
				<path d={ticks.map((day) => `M${day} 0V${isMonday(day) ? 34 : 20}`).join("")} />
				<path className={styles.monthTick} d={[...monthDays].map((day) => `M${day} 0V100`).join("")} />
			</svg>
			{months.map((month) => (
				<span key={month.day} style={{ left: `${month.left}%` }}>
					{month.label}
				</span>
			))}
		</div>
	);
}

type LaneRowProps = { lane: Lane; row: number; domain: Domain; asOf: IsoDate };

function LaneRow({ lane, row, domain, asOf }: LaneRowProps) {
	return (
		<>
			<p className={styles.laneName} style={{ "--row": row }}>
				{lane.name}
			</p>
			<div className={styles.lane} style={{ "--row": row }}>
				{lane.documents.map((document) => {
					const span = spanOf(document, domain);
					if (span === null) return null;
					return (
						<div
							key={document.doc_id}
							className={styles.span}
							style={{ left: `${span.left}%`, width: `${span.width}%` }}
							data-in-force={inForce(document, asOf)}
							data-starts={span.startsInside}
						>
							<span>
								<b translate="no">{document.doc_id}</b> {limitOf(document, span.startsInside)}
							</span>
						</div>
					);
				})}
			</div>
		</>
	);
}

/** Mốc đáng đọc nhất của đoạn thẳng: ngày bắt đầu nếu thấy trên thước, nếu không thì ngày kết thúc. */
function limitOf({ effective_from, effective_to }: Validity, startsInside: boolean): string {
	if (startsInside || effective_to === null) return `từ ${formatDate(effective_from)}`;
	return `đến hết ${formatDate(effective_to)}`;
}
