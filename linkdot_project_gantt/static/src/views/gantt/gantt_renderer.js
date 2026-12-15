import { Component, onMounted, onPatched, onWillUnmount, proxy, signal, useListener, useProps } from "@odoo/owl";

import { browser } from "@web/core/browser/browser";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { ActionHelper } from "@web/views/action_helper";

import { GanttToolbar } from "../../components/toolbar/gantt_toolbar";
import { GRID_COLUMNS, TaskGrid } from "../../components/task_grid/task_grid";
import { Timeline } from "../../components/timeline/timeline";
import { GanttTooltip } from "../../components/tooltip/gantt_tooltip";
import { SCALES, SCALE_NAMES, TimelineScale } from "../../utils/timeline_scale";

const ROW_HEIGHT = 32;
const HEADER_HEIGHT = 50;
const ROW_BUFFER = 12; // rows rendered above and below the visible area
const STORAGE_KEY = "linkdot_project_gantt.ui";
const MIN_LEFT_WIDTH = 160;

function loadStoredUi() {
    try {
        return JSON.parse(browser.localStorage.getItem(STORAGE_KEY) || "{}");
    } catch {
        return {};
    }
}

/**
 * Split view: task table on the left, timeline on the right.  Both panes
 * render only the visible rows (virtual scrolling); the timeline body is the
 * single vertical scroll container and the table follows it.
 */
export class GanttRenderer extends Component {
    static template = "linkdot_project_gantt.GanttRenderer";
    static components = { GanttToolbar, TaskGrid, Timeline, GanttTooltip, ActionHelper };

    props = useProps();
    rootRef = signal.ref();
    leftRef = signal.ref();

    setup() {
        this.notification = useService("notification");
        const stored = loadStoredUi();
        const ui = this.props.uiState;
        const visibleColumns = stored.columns || GRID_COLUMNS.filter((c) => c.default).map((c) => c.name);
        this.state = proxy({
            scale: ui.scale || this.props.model.defaultScale,
            leftWidth: stored.leftWidth || 560,
            widths: stored.widths || {},
            visibleColumns,
            showLabels: Boolean(stored.showLabels),
            selectedId: ui.selectedId || null,
            scrollTop: 0,
            scrollLeft: 0,
            viewportWidth: 800,
            viewportHeight: 600,
            preview: null,
            hover: null,
            fullscreen: false,
            editing: false,
            editRequest: null,
        });
        this.scroller = null;
        this.pendingScroll = ui.scrollTop !== undefined ? { top: ui.scrollTop, left: ui.scrollLeft } : "today";
        this.createHint = _t("Drag here to schedule this task");

        onMounted(() => this.applyPendingScroll());
        onPatched(() => this.applyPendingScroll());
        useListener(document, "fullscreenchange", () => {
            this.state.fullscreen = document.fullscreenElement === this.rootRef();
        });
        useListener(window, "keydown", (ev) => this.onGlobalKeydown(ev));
        onWillUnmount(() => {
            Object.assign(this.props.uiState, {
                scale: this.state.scale,
                selectedId: this.state.selectedId,
                scrollTop: this.state.scrollTop,
                scrollLeft: this.state.scrollLeft,
            });
        });
    }

    get model() {
        return this.props.model;
    }

    get rowHeight() {
        return ROW_HEIGHT;
    }

    get headerHeight() {
        return HEADER_HEIGHT;
    }

    // ------------------------------------------------------------------
    // Derived data
    // ------------------------------------------------------------------

    get timelineScale() {
        const model = this.model;
        const key = `${this.state.scale}|${model.rangeStart}|${model.rangeEnd}`;
        if (this._scaleKey !== key) {
            this._scaleKey = key;
            this._scale = new TimelineScale(this.state.scale, model.rangeStart, model.rangeEnd);
        }
        return this._scale;
    }

    get allColumns() {
        return GRID_COLUMNS.filter((c) => c.name !== "project" || this.model.multiProject).map((c) => ({
            ...c,
            width: this.state.widths[c.name] || c.width,
            visible: c.name === "name" || this.state.visibleColumns.includes(c.name),
        }));
    }

    get columns() {
        return this.allColumns.filter((c) => c.visible);
    }

    get rows() {
        return this.model.visibleRows;
    }

    get totalHeight() {
        return this.rows.length * ROW_HEIGHT;
    }

    /** visible slice of the rows, with their index */
    get windowRows() {
        const rows = this.rows;
        const first = Math.max(0, Math.floor(this.state.scrollTop / ROW_HEIGHT) - ROW_BUFFER);
        const last = Math.min(
            rows.length,
            Math.ceil((this.state.scrollTop + this.state.viewportHeight) / ROW_HEIGHT) + ROW_BUFFER
        );
        const result = [];
        for (let index = first; index < last; index++) {
            result.push({ row: rows[index], index });
        }
        return result;
    }

    get selectedRow() {
        return this.state.selectedId ? this.model.rowsById[this.state.selectedId] : null;
    }

    get project() {
        return this.model.singleProject;
    }

    get readonlyProject() {
        const project = this.project;
        return project && !project.allow_gantt;
    }

    get can() {
        const row = this.selectedRow;
        const project = this.project;
        const canCreateHere = Boolean(this.model.data?.can_create && this.props.archInfo.activeActions.create !== false);
        return {
            create: canCreateHere,
            subtask: canCreateHere && Boolean(row && row.editable),
            move: Boolean(row && row.editable && project?.allow_gantt !== false && row.project.allow_gantt),
        };
    }

    get tooltip() {
        const preview = this.state.preview;
        if (preview && !preview.pending && preview.x !== undefined) {
            const row = this.model.rowsById[preview.rowId];
            if (row) {
                return { row, x: preview.x, y: preview.y, values: preview.values, mode: preview.mode };
            }
        }
        if (this.state.hover && !preview) {
            return this.state.hover;
        }
        return null;
    }

    // ------------------------------------------------------------------
    // Persistence of the display preferences (per browser)
    // ------------------------------------------------------------------

    saveUi() {
        browser.localStorage.setItem(
            STORAGE_KEY,
            JSON.stringify({
                leftWidth: this.state.leftWidth,
                widths: this.state.widths,
                columns: this.state.visibleColumns,
                showLabels: this.state.showLabels,
            })
        );
    }

    // ------------------------------------------------------------------
    // Scrolling
    // ------------------------------------------------------------------

    registerScroller(el) {
        this.scroller = el;
    }

    onTimelineScroll({ top, left, width, height }) {
        Object.assign(this.state, { scrollTop: top, scrollLeft: left, viewportWidth: width, viewportHeight: height });
    }

    /** wheel over the table scrolls the timeline (the only vertical scroller) */
    onGridWheel(ev) {
        if (!this.scroller) {
            return;
        }
        if (ev.deltaY) {
            ev.preventDefault();
            this.scroller.scrollTop += ev.deltaY;
        }
    }

    applyPendingScroll() {
        if (!this.pendingScroll || !this.scroller || !this.model.data) {
            return;
        }
        const pending = this.pendingScroll;
        this.pendingScroll = null;
        if (pending === "today") {
            this.scrollToDay(this.firstPlannedDay() ?? this.model.today);
        } else if (pending.center !== undefined) {
            const x = this.timelineScale.dayToX(pending.center);
            this.scroller.scrollLeft = Math.max(0, x - this.scroller.clientWidth / 2);
        } else if (pending.day !== undefined) {
            this.scrollToDay(pending.day);
        } else {
            this.scroller.scrollTop = pending.top || 0;
            this.scroller.scrollLeft = pending.left || 0;
        }
    }

    firstPlannedDay() {
        // open on today if it is inside the project, else on its first task
        const days = this.model.rows.filter((r) => r.type === "task" && r.start !== null).map((r) => r.start);
        if (!days.length) {
            return null;
        }
        const first = Math.min(...days);
        const last = Math.max(...this.model.rows.filter((r) => r.type === "task" && r.finish !== null).map((r) => r.finish));
        const today = this.model.today;
        return today >= first && today <= last ? today : first;
    }

    scrollToDay(day) {
        if (!this.scroller) {
            return;
        }
        const x = this.timelineScale.dayToX(day);
        this.scroller.scrollLeft = Math.max(0, x - this.scroller.clientWidth / 4);
    }

    scrollRowIntoView(row) {
        if (!this.scroller) {
            return;
        }
        const index = this.rows.indexOf(row);
        if (index < 0) {
            return;
        }
        const top = index * ROW_HEIGHT;
        if (top < this.scroller.scrollTop) {
            this.scroller.scrollTop = top;
        } else if (top + ROW_HEIGHT > this.scroller.scrollTop + this.scroller.clientHeight) {
            this.scroller.scrollTop = top + ROW_HEIGHT - this.scroller.clientHeight;
        }
        if (row.start !== null && row.start !== undefined) {
            const x = this.timelineScale.dayToX(row.start);
            if (x < this.scroller.scrollLeft || x > this.scroller.scrollLeft + this.scroller.clientWidth - 40) {
                this.scroller.scrollLeft = Math.max(0, x - 60);
            }
        }
    }

    // ------------------------------------------------------------------
    // Splitter between the panes
    // ------------------------------------------------------------------

    onSplitterPointerDown(ev) {
        ev.preventDefault();
        const startX = ev.clientX;
        const startWidth = this.state.leftWidth;
        const maxWidth = (this.rootRef()?.clientWidth || 1200) - 200;
        const onMove = (moveEv) => {
            this.state.leftWidth = Math.min(maxWidth, Math.max(MIN_LEFT_WIDTH, startWidth + moveEv.clientX - startX));
        };
        const onUp = () => {
            window.removeEventListener("pointermove", onMove);
            window.removeEventListener("pointerup", onUp);
            this.saveUi();
        };
        window.addEventListener("pointermove", onMove);
        window.addEventListener("pointerup", onUp);
    }

    // ------------------------------------------------------------------
    // Rows
    // ------------------------------------------------------------------

    onSelect(row, options = {}) {
        if (row.type !== "task") {
            return;
        }
        this.state.selectedId = row.id;
        if (options.scrollIntoView) {
            this.scrollRowIntoView(row);
        }
    }

    onOpen(row) {
        if (row.type === "task") {
            this.props.openRecord(row.id);
        }
    }

    onToggle(row) {
        this.model.toggleCollapse(row);
    }

    async onCommit(row, values) {
        return this.model.applyChanges([{ row, values }]);
    }

    onPreview(preview) {
        this.state.preview = preview;
    }

    onHover(hover) {
        this.state.hover = hover;
    }

    async onRowDrop(row, target, position) {
        if (row.project.id !== target.project.id) {
            this.notification.add(_t("Tasks can only be moved within the same project."), { type: "warning" });
            return;
        }
        await this.model.move(row, position, target);
    }

    onEditingChange(editing) {
        this.state.editing = editing;
    }

    // ------------------------------------------------------------------
    // Toolbar
    // ------------------------------------------------------------------

    onScale(scale) {
        if (!SCALE_NAMES.includes(scale) || !this.scroller) {
            this.state.scale = scale;
            return;
        }
        // keep the day at the center of the viewport
        const centerDay = this.timelineScale.xToDay(this.scroller.scrollLeft + this.scroller.clientWidth / 2);
        this.state.scale = scale;
        this.pendingScroll = { center: centerDay };
    }

    onToggleColumn(name) {
        const columns = new Set(this.state.visibleColumns);
        if (columns.has(name)) {
            columns.delete(name);
        } else {
            columns.add(name);
        }
        this.state.visibleColumns = GRID_COLUMNS.map((c) => c.name).filter((n) => columns.has(n));
        this.saveUi();
    }

    onColumnResize(name, width) {
        this.state.widths = { ...this.state.widths, [name]: width };
        clearTimeout(this._saveTimer);
        this._saveTimer = setTimeout(() => this.saveUi(), 300);
    }

    async onToolbarAction(action) {
        const row = this.selectedRow;
        switch (action) {
            case "add":
                return this.createTask(false);
            case "subtask":
                return this.createTask(true);
            case "indent":
            case "outdent":
            case "up":
            case "down":
                if (row) {
                    await this.model.move(row, action);
                    const moved = this.model.rowsById[row.id];
                    if (moved) {
                        this.scrollRowIntoView(moved);
                    }
                }
                return;
            case "expandAll":
                return this.model.expandAll();
            case "collapseAll":
                return this.model.collapseAll();
            case "today":
                return this.scrollToDay(this.model.today);
            case "fit":
                return this.zoomToFit();
            case "labels":
                this.state.showLabels = !this.state.showLabels;
                return this.saveUi();
            case "fullscreen":
                return this.toggleFullscreen();
        }
    }

    async createTask(asChild) {
        const project = this.project;
        if (!project) {
            return;
        }
        const row = this.selectedRow;
        let parentId = false;
        let afterId = false;
        if (asChild && row) {
            parentId = row.id;
        } else if (row) {
            parentId = row.parent_id || false;
            afterId = row.id;
        }
        const newId = await this.model.createTask({
            projectId: project.id,
            name: _t("New Task"),
            parentId,
            afterId,
        });
        if (newId) {
            const newRow = this.model.rowsById[newId];
            if (newRow) {
                this.state.selectedId = newId;
                this.scrollRowIntoView(newRow);
                this.state.editRequest = { rowId: newId, column: "name", nonce: Date.now() };
            }
        }
    }

    zoomToFit() {
        const tasks = this.model.rows.filter((r) => r.type === "task" && r.start !== null);
        if (!tasks.length || !this.scroller) {
            return this.scrollToDay(this.model.today);
        }
        const first = Math.min(...tasks.map((r) => r.start));
        const last = Math.max(...tasks.map((r) => r.finish));
        const span = last - first + 1;
        const width = this.scroller.clientWidth - 40;
        // the most detailed scale that shows everything
        const scale = SCALE_NAMES.find((name) => span * SCALES[name].pxPerDay <= width) || "year";
        this.state.scale = scale;
        this.pendingScroll = { day: first + Math.round((this.scroller.clientWidth / 4 - 20) / SCALES[scale].pxPerDay) };
    }

    async toggleFullscreen() {
        const root = this.rootRef();
        if (document.fullscreenElement) {
            await document.exitFullscreen();
        } else if (root?.requestFullscreen) {
            await root.requestFullscreen();
        }
    }

    onGlobalKeydown(ev) {
        // Escape cancels a drag; other keys are handled by the table
        if (ev.key === "Escape" && this.state.preview && !this.state.preview.pending) {
            this.state.preview = null;
        }
    }
}
