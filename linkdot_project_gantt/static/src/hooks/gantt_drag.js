/**
 * Drag & drop of the timeline bars.
 *
 * Modes:
 * - "move":     whole bar, keeps the working-day duration
 * - "start":    left handle, changes the start (duration recomputed)
 * - "finish":   right handle, changes the finish (duration recomputed)
 * - "progress": completion handle
 * - "create":   drag on the row of an unscheduled task to schedule it
 *
 * The preview is computed in the browser (requestAnimationFrame, whole days,
 * working calendar mirror).  Nothing is sent to the server before the mouse is
 * released; Escape cancels.  The server then recomputes the real values and
 * the chart is reloaded.
 */
import { serializeDay } from "../utils/dates";

const MOVE_THRESHOLD = 3; // px before a press becomes a drag
const AUTOSCROLL_EDGE = 40; // px
const AUTOSCROLL_SPEED = 18; // px per frame

export class GanttDrag {
    /**
     * @param {Object} params
     * @param {() => import("../utils/timeline_scale").TimelineScale} params.getScale
     * @param {() => import("../utils/working_days").WorkingDays} params.getWorkingDays
     * @param {() => HTMLElement} params.getScroller
     * @param {(preview: Object|null) => void} params.onPreview
     * @param {(row: Object, values: Object) => Promise<boolean>} params.onCommit
     */
    constructor(params) {
        this.params = params;
        this.state = null;
        this.suppressClickUntil = 0;
        this._onMove = this._onMove.bind(this);
        this._onUp = this._onUp.bind(this);
        this._onKey = this._onKey.bind(this);
        this._frame = this._frame.bind(this);
    }

    get active() {
        return Boolean(this.state);
    }

    /** true right after a drag, so that the click/dblclick that follows is ignored */
    get clickSuppressed() {
        return Date.now() < this.suppressClickUntil;
    }

    start(ev, mode, row, barElement = null) {
        if (ev.button !== 0) {
            return;
        }
        ev.preventDefault();
        ev.stopPropagation();
        const scroller = this.params.getScroller();
        const scale = this.params.getScale();
        const canvasRect = scroller.firstElementChild.getBoundingClientRect();
        this.state = {
            mode,
            row,
            originX: ev.clientX,
            clientX: ev.clientX,
            clientY: ev.clientY,
            originScrollLeft: scroller.scrollLeft,
            moved: false,
            orig: {
                start: row.start,
                finish: row.finish,
                duration: row.duration,
                progress: row.progress || 0,
            },
            createDay: scale.xToDay(ev.clientX - canvasRect.left),
            bar: barElement ? { left: barElement.offsetLeft, width: barElement.offsetWidth } : null,
            values: null,
            rafId: null,
        };
        window.addEventListener("pointermove", this._onMove);
        window.addEventListener("pointerup", this._onUp);
        window.addEventListener("keydown", this._onKey, true);
        this.state.rafId = requestAnimationFrame(this._frame);
    }

    cancel() {
        if (!this.state) {
            return;
        }
        this._cleanup();
        this.params.onPreview(null);
    }

    _cleanup() {
        if (this.state?.rafId) {
            cancelAnimationFrame(this.state.rafId);
        }
        window.removeEventListener("pointermove", this._onMove);
        window.removeEventListener("pointerup", this._onUp);
        window.removeEventListener("keydown", this._onKey, true);
        this.state = null;
    }

    _onMove(ev) {
        const state = this.state;
        state.clientX = ev.clientX;
        state.clientY = ev.clientY;
        if (!state.moved && Math.abs(ev.clientX - state.originX) >= MOVE_THRESHOLD) {
            state.moved = true;
        }
    }

    _onKey(ev) {
        if (ev.key === "Escape") {
            ev.preventDefault();
            ev.stopPropagation();
            this.suppressClickUntil = Date.now() + 300;
            this.cancel();
        }
    }

    /** one animation frame: auto-scroll, then recompute and publish the preview */
    _frame() {
        const state = this.state;
        if (!state) {
            return;
        }
        const scroller = this.params.getScroller();
        if (state.moved) {
            const rect = scroller.getBoundingClientRect();
            if (state.clientX < rect.left + AUTOSCROLL_EDGE) {
                scroller.scrollLeft -= AUTOSCROLL_SPEED;
            } else if (state.clientX > rect.right - AUTOSCROLL_EDGE) {
                scroller.scrollLeft += AUTOSCROLL_SPEED;
            }
            const values = this._compute(scroller);
            const key = JSON.stringify(values);
            if (key !== state.lastKey) {
                state.lastKey = key;
                state.values = values;
            }
            this.params.onPreview({
                rowId: state.row.id,
                mode: state.mode,
                values: state.values,
                x: state.clientX,
                y: state.clientY,
            });
        }
        state.rafId = requestAnimationFrame(this._frame);
    }

    _compute(scroller) {
        const { mode, orig } = this.state;
        const scale = this.params.getScale();
        const wd = this.params.getWorkingDays();
        const dx = this.state.clientX - this.state.originX + (scroller.scrollLeft - this.state.originScrollLeft);
        const deltaDays = Math.round(dx / scale.pxPerDay);
        switch (mode) {
            case "move": {
                if (!deltaDays) {
                    return { ...orig };
                }
                const res = wd.fromStart(orig.start + deltaDays, orig.duration || 1);
                return { ...orig, ...res };
            }
            case "start": {
                const start = Math.min(orig.start + deltaDays, orig.finish);
                return { ...orig, ...wd.between(start, orig.finish) };
            }
            case "finish": {
                const finish = Math.max(orig.finish + deltaDays, orig.start);
                return { ...orig, ...wd.between(orig.start, finish) };
            }
            case "progress": {
                const bar = this.state.bar;
                const canvasRect = scroller.firstElementChild.getBoundingClientRect();
                const x = this.state.clientX - canvasRect.left - bar.left;
                const progress = Math.round(Math.min(100, Math.max(0, (x / Math.max(bar.width, 1)) * 100)));
                return { ...orig, progress };
            }
            case "create": {
                const canvasRect = scroller.firstElementChild.getBoundingClientRect();
                const day = scale.xToDay(this.state.clientX - canvasRect.left);
                const first = Math.min(day, this.state.createDay);
                const last = Math.max(day, this.state.createDay);
                return { ...orig, ...wd.between(first, last) };
            }
        }
        return { ...orig };
    }

    async _onUp() {
        const state = this.state;
        if (!state) {
            return;
        }
        const scroller = this.params.getScroller();
        const moved = state.moved;
        const values = moved ? this._compute(scroller) : null;
        const { row, mode, orig } = state;
        this._cleanup();
        if (!moved) {
            this.params.onPreview(null);
            return;
        }
        this.suppressClickUntil = Date.now() + 300;
        let changes = null;
        switch (mode) {
            case "move":
                if (values.start !== orig.start) {
                    changes = { schedule_start: serializeDay(values.start) };
                }
                break;
            case "start":
                if (values.start !== orig.start) {
                    changes = { schedule_start: serializeDay(values.start), schedule_finish: serializeDay(orig.finish) };
                }
                break;
            case "finish":
                if (values.finish !== orig.finish) {
                    changes = { schedule_finish: serializeDay(values.finish) };
                }
                break;
            case "progress":
                if (values.progress !== Math.round(orig.progress)) {
                    changes = { physical_progress: values.progress };
                }
                break;
            case "create":
                changes = { schedule_start: serializeDay(values.start), schedule_finish: serializeDay(values.finish) };
                break;
        }
        if (!changes) {
            this.params.onPreview(null);
            return;
        }
        // keep the previewed position until the server answers (no jump back and forth)
        this.params.onPreview({ rowId: row.id, mode, values, pending: true });
        try {
            await this.params.onCommit(row, changes);
        } finally {
            this.params.onPreview(null);
        }
    }
}
