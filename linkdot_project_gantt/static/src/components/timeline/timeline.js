import { Component, onMounted, onWillUnmount, signal, useProps } from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";

import { GanttDrag } from "../../hooks/gantt_drag";
import { formatDay } from "../../utils/dates";
import { barClass, barGeometry, barStatusLabel } from "../task_bar/task_bar";

const HORIZONTAL_BUFFER = 300; // px rendered on each side of the visible area

export class Timeline extends Component {
    static template = "linkdot_project_gantt.Timeline";

    props = useProps();
    bodyRef = signal.ref();

    setup() {
        this.formatDay = formatDay;
        this.statusLabels = {
            summary: _t("Summary task"),
            done: _t("Done"),
            overdue: _t("Behind schedule"),
        };
        this.drag = new GanttDrag({
            getScale: () => this.props.scale,
            getWorkingDays: () => this.props.model.workingDays,
            getScroller: () => this.bodyRef(),
            onPreview: (preview) => this.props.onPreview(preview),
            onCommit: (row, values) => this.props.onCommit(row, values),
        });
        this.scrollFrame = null;
        onMounted(() => {
            const body = this.bodyRef();
            this.props.registerScroller(body);
            this.resizeObserver = new ResizeObserver(() => this.reportScroll());
            this.resizeObserver.observe(body);
            this.reportScroll();
        });
        onWillUnmount(() => {
            this.resizeObserver?.disconnect();
            this.drag.cancel();
            cancelAnimationFrame(this.scrollFrame);
        });
    }

    // ------------------------------------------------------------------
    // Scrolling
    // ------------------------------------------------------------------

    onScroll() {
        if (!this.scrollFrame) {
            this.scrollFrame = requestAnimationFrame(() => {
                this.scrollFrame = null;
                this.reportScroll();
            });
        }
    }

    reportScroll() {
        const body = this.bodyRef();
        if (body) {
            this.props.onScroll({
                top: body.scrollTop,
                left: body.scrollLeft,
                width: body.clientWidth,
                height: body.clientHeight,
            });
        }
    }

    // ------------------------------------------------------------------
    // Rendering helpers
    // ------------------------------------------------------------------

    get visibleLeft() {
        return Math.max(0, this.props.scrollLeft - HORIZONTAL_BUFFER);
    }

    get visibleRight() {
        return this.props.scrollLeft + this.props.viewportWidth + HORIZONTAL_BUFFER;
    }

    get canvasHeight() {
        return Math.max(this.props.totalHeight, 1);
    }

    get topCells() {
        return this.props.scale.topCells(this.visibleLeft, this.visibleRight);
    }

    get bottomCells() {
        return this.props.scale.bottomCells(this.visibleLeft, this.visibleRight);
    }

    /** merged ranges of non-working days in the visible area */
    get nonWorkingRanges() {
        const scale = this.props.scale;
        if (!scale.config.shadeNonWorking) {
            return [];
        }
        const wd = this.props.model.workingDays;
        const first = Math.max(scale.rangeStart, scale.xToDay(this.visibleLeft));
        const last = Math.min(scale.rangeEnd, scale.xToDay(this.visibleRight));
        const ranges = [];
        let current = null;
        for (let day = first; day <= last; day++) {
            if (!wd.isWorking(day)) {
                if (current && current.end === day - 1) {
                    current.end = day;
                } else {
                    current = { start: day, end: day };
                    ranges.push(current);
                }
            }
        }
        return ranges.map((r) => ({
            key: r.start,
            x: scale.dayToX(r.start),
            width: (r.end - r.start + 1) * scale.pxPerDay,
        }));
    }

    get todayX() {
        const scale = this.props.scale;
        const today = this.props.model.today;
        if (today < scale.rangeStart || today > scale.rangeEnd) {
            return null;
        }
        return scale.dayToX(today) + scale.pxPerDay / 2;
    }

    geometry(row) {
        return barGeometry(row, this.props.scale, this.props.preview);
    }

    barClass(row, geometry) {
        return barClass(row, this.props.selectedId, geometry);
    }

    statusLabel(row) {
        return barStatusLabel(row, this.statusLabels);
    }

    pct(value) {
        return `${Math.round(value || 0)}%`;
    }

    userNames(row) {
        return row.user_ids.map((u) => u[1]).join(", ");
    }

    canCreateRange(row) {
        return row.type === "task" && row.editable && !row.is_summary && row.start === null;
    }

    // ------------------------------------------------------------------
    // Mouse
    // ------------------------------------------------------------------

    onBarPointerDown(ev, row, mode) {
        this.props.onSelect(row);
        this.props.onHover(null);
        if (!row.editable || row.is_summary) {
            return; // read only, or rolled up from the sub-tasks
        }
        const bar = ev.currentTarget.closest(".o_lgantt_bar");
        this.drag.start(ev, mode, row, bar);
    }

    onRowPointerDown(ev, row) {
        if (row.type !== "task") {
            return;
        }
        this.props.onSelect(row);
        if (this.canCreateRange(row)) {
            this.drag.start(ev, "create", row);
        }
    }

    onBarClick(ev, row) {
        ev.stopPropagation();
        if (!this.drag.clickSuppressed) {
            this.props.onSelect(row);
        }
    }

    onBarDblClick(ev, row) {
        ev.stopPropagation();
        if (!this.drag.clickSuppressed) {
            this.props.onOpen(row);
        }
    }

    onBarHover(ev, row) {
        if (!this.drag.active) {
            this.props.onHover({ row, x: ev.clientX, y: ev.clientY });
        }
    }

    onMilestoneHover(ev, row) {
        this.props.onHover({ row, x: ev.clientX, y: ev.clientY });
    }

    onBarLeave() {
        this.props.onHover(null);
    }
}
