/**
 * Timeline scales: zoom levels, two-level headers and the conversion between
 * day numbers and horizontal pixels.
 *
 * The timeline always snaps to whole days: one day is the smallest unit that
 * can be dragged, whatever the zoom level.
 */
import { _t } from "@web/core/l10n/translation";

import {
    addMonths,
    splitDay,
    startOfMonth,
    startOfQuarter,
    startOfWeek,
    startOfYear,
    toDateTime,
} from "./dates";

export const SCALE_NAMES = ["day", "week", "month", "quarter", "year"];

export const SCALES = {
    day: { pxPerDay: 36, top: "month", bottom: "day", shadeNonWorking: true },
    week: { pxPerDay: 15, top: "month", bottom: "week", shadeNonWorking: true },
    month: { pxPerDay: 4.5, top: "year", bottom: "month", shadeNonWorking: false },
    quarter: { pxPerDay: 1.8, top: "year", bottom: "quarter", shadeNonWorking: false },
    year: { pxPerDay: 0.7, top: "year", bottom: "quarter", shadeNonWorking: false },
};

export function scaleLabel(name) {
    return {
        day: _t("Day"),
        week: _t("Week"),
        month: _t("Month"),
        quarter: _t("Quarter"),
        year: _t("Year"),
    }[name];
}

const UNIT_START = {
    day: (d) => d,
    week: startOfWeek,
    month: startOfMonth,
    quarter: startOfQuarter,
    year: startOfYear,
};

const UNIT_NEXT = {
    day: (d) => d + 1,
    week: (d) => d + 7,
    month: (d) => addMonths(d, 1),
    quarter: (d) => addMonths(d, 3),
    year: (d) => addMonths(d, 12),
};

function unitLabel(unit, start, compact) {
    const dt = toDateTime(start);
    switch (unit) {
        case "day": {
            return compact ? String(splitDay(start).day) : `${splitDay(start).day} ${dt.toFormat("ccccc")}`;
        }
        case "week":
            return dt.toFormat("M/d");
        case "month":
            return compact ? dt.toFormat("LLL") : dt.toFormat("LLLL yyyy");
        case "quarter":
            return compact ? `Q${dt.quarter}` : `${dt.year} Q${dt.quarter}`;
        case "year":
            return String(dt.year);
    }
    return "";
}

export class TimelineScale {
    /**
     * @param {string} name one of SCALE_NAMES
     * @param {number} rangeStart first day of the timeline
     * @param {number} rangeEnd last day of the timeline (inclusive)
     */
    constructor(name, rangeStart, rangeEnd) {
        this.name = name;
        this.config = SCALES[name];
        this.pxPerDay = this.config.pxPerDay;
        this.rangeStart = rangeStart;
        this.rangeEnd = rangeEnd;
    }

    get width() {
        return (this.rangeEnd - this.rangeStart + 1) * this.pxPerDay;
    }

    /** left pixel of a day */
    dayToX(day) {
        return (day - this.rangeStart) * this.pxPerDay;
    }

    /** day under a pixel */
    xToDay(x) {
        return this.rangeStart + Math.floor(x / this.pxPerDay);
    }

    /**
     * Header cells of ``unit`` intersecting the visible pixels.
     * @returns {{start: number, end: number, x: number, width: number, label: string}[]}
     */
    cells(unit, visibleLeft, visibleRight, compact) {
        const firstDay = Math.max(this.rangeStart, this.xToDay(visibleLeft));
        const lastDay = Math.min(this.rangeEnd, this.xToDay(visibleRight) + 1);
        const cells = [];
        let start = UNIT_START[unit](firstDay);
        let guard = 0;
        while (start <= lastDay && guard++ < 2000) {
            const next = UNIT_NEXT[unit](start);
            const x = this.dayToX(start);
            const width = (next - start) * this.pxPerDay;
            cells.push({ start, end: next, x, width, label: unitLabel(unit, start, compact) });
            start = next;
        }
        return cells;
    }

    topCells(left, right) {
        return this.cells(this.config.top, left, right, false);
    }

    bottomCells(left, right) {
        return this.cells(this.config.bottom, left, right, true);
    }
}
