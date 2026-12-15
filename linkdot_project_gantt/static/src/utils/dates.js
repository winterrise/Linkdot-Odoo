/**
 * Day arithmetic for the Gantt chart.
 *
 * A day is an integer "day number": the number of days since 1970-01-01.
 * Planned dates are calendar dates (no time, no timezone) so working on
 * integers avoids every daylight-saving or timezone shift in the browser.
 */
import { formatDate } from "@web/core/l10n/dates";
import { localization } from "@web/core/l10n/localization";
const { DateTime } = luxon;

const DAY_MS = 86400000;

/** "2027-03-01" -> day number (null for empty values) */
export function parseDay(value) {
    if (!value) {
        return null;
    }
    const [y, m, d] = value.split("-").map(Number);
    return Math.round(Date.UTC(y, m - 1, d) / DAY_MS);
}

/** day number -> "2027-03-01" */
export function serializeDay(day) {
    return new Date(day * DAY_MS).toISOString().slice(0, 10);
}

/** day number -> {year, month (1-12), day, weekday (1=Monday ... 7=Sunday)} */
export function splitDay(day) {
    const date = new Date(day * DAY_MS);
    const weekday = date.getUTCDay() || 7;
    return { year: date.getUTCFullYear(), month: date.getUTCMonth() + 1, day: date.getUTCDate(), weekday };
}

export function makeDay(year, month, day = 1) {
    // Date.UTC normalises overflowing months (month 13 -> January next year)
    return Math.round(Date.UTC(year, month - 1, day) / DAY_MS);
}

export function toDateTime(day) {
    const { year, month, day: d } = splitDay(day);
    return DateTime.fromObject({ year, month, day: d });
}

/** Localized short date, following the user's date format */
export function formatDay(day) {
    return day === null || day === undefined ? "" : formatDate(toDateTime(day));
}

/** First day of the week containing ``day``, according to the user's language */
export function startOfWeek(day) {
    const weekStart = localization.weekStart || 7; // 1 = Monday ... 7 = Sunday
    const { weekday } = splitDay(day);
    return day - ((weekday - weekStart + 7) % 7);
}

export function startOfMonth(day) {
    const { year, month } = splitDay(day);
    return makeDay(year, month, 1);
}

export function startOfQuarter(day) {
    const { year, month } = splitDay(day);
    return makeDay(year, month - ((month - 1) % 3), 1);
}

export function startOfYear(day) {
    return makeDay(splitDay(day).year, 1, 1);
}

export function addMonths(day, months) {
    const { year, month } = splitDay(day);
    return makeDay(year, month + months, 1);
}
