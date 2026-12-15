/**
 * Client mirror of the server working calendar, used only to *preview*
 * drags (dates and duration shown while the mouse moves).  The server
 * recomputes everything when the change is saved, and the chart is reloaded
 * with its results.
 *
 * The non-working days come from the server for the loaded date range;
 * outside of that range every day is considered a working day.
 */
const MAX_SEARCH = 3 * 366;

export class WorkingDays {
    /** @param {number[]} nonWorkingDays day numbers */
    constructor(nonWorkingDays) {
        this.nonWorking = new Set(nonWorkingDays);
    }

    isWorking(day) {
        return !this.nonWorking.has(day);
    }

    next(day) {
        for (let i = 0; i < MAX_SEARCH; i++) {
            if (this.isWorking(day + i)) {
                return day + i;
            }
        }
        return day;
    }

    previous(day) {
        for (let i = 0; i < MAX_SEARCH; i++) {
            if (this.isWorking(day - i)) {
                return day - i;
            }
        }
        return day;
    }

    count(start, finish) {
        let count = 0;
        for (let day = start; day <= finish; day++) {
            if (this.isWorking(day)) {
                count++;
            }
        }
        return count;
    }

    add(start, duration) {
        let day = this.next(start);
        let remaining = Math.max(duration, 1) - 1;
        while (remaining > 0) {
            day = this.next(day + 1);
            remaining--;
        }
        return day;
    }

    /** same rules as services/schedule_rules.py for "start + finish" */
    between(start, finish) {
        const s = this.next(start);
        let f = this.previous(finish);
        if (f < s) {
            f = s;
        }
        return { start: s, finish: f, duration: this.count(s, f) };
    }

    /** same rules as services/schedule_rules.py for "start + duration" */
    fromStart(start, duration) {
        const s = this.next(start);
        const f = this.add(s, duration);
        return { start: s, finish: f, duration: Math.max(duration, 1) };
    }
}
