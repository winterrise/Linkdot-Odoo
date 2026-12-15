/**
 * Critical path display: the server sends the total float and the critical
 * flag of every task and link (computed on the whole project); the toolbar
 * button only shows or hides them.  The choice is kept in the browser.
 */
import { _t } from "@web/core/l10n/translation";
import { browser } from "@web/core/browser/browser";
import { patch } from "@web/core/utils/patch";

import { GRID_COLUMNS, TaskGrid } from "@linkdot_project_gantt/components/task_grid/task_grid";
import { Timeline } from "@linkdot_project_gantt/components/timeline/timeline";
import { GanttModel } from "@linkdot_project_gantt/views/gantt/gantt_model";
import { GanttRenderer } from "@linkdot_project_gantt/views/gantt/gantt_renderer";
// loaded after the link editor, so that the float column comes after the predecessors
import "./link_editor";

const STORAGE_KEY = "linkdot_project_dependency.critical_path";

patch(GanttModel.prototype, {
    _process(data) {
        super._process(data);
        if (this.criticalPath === undefined) {
            this.criticalPath = browser.localStorage.getItem(STORAGE_KEY) === "1";
        }
        this.criticalAvailable = (data.groups || []).some((group) => group.project?.allow_dependencies);
    },

    toggleCriticalPath() {
        this.criticalPath = !this.criticalPath;
        browser.localStorage.setItem(STORAGE_KEY, this.criticalPath ? "1" : "0");
        this.notify();
    },

    isCritical(row) {
        return Boolean(this.criticalPath && row?.critical);
    },
});

patch(GanttRenderer.prototype, {
    async onToolbarAction(action) {
        if (action === "criticalPath") {
            return this.model.toggleCriticalPath();
        }
        return super.onToolbarAction(...arguments);
    },
});

patch(Timeline.prototype, {
    barClass(row, geometry) {
        const classes = super.barClass(row, geometry);
        classes.o_lgantt_bar_critical = this.props.model.isCritical(row);
        return classes;
    },

    statusLabel(row) {
        const label = super.statusLabel(row);
        return this.props.model.isCritical(row) ? `${label}, ${_t("critical task")}` : label;
    },

    isCriticalLink(link) {
        return Boolean(this.props.model.criticalPath && link.critical);
    },
});

// "Total float" column (hidden by default): working days a task can slip
// without delaying the end of the project
GRID_COLUMNS.splice(GRID_COLUMNS.findIndex((c) => c.name === "predecessors") + 1, 0, {
    name: "total_float",
    label: _t("Total Float (days)"),
    width: 96,
    align: "end",
    default: false,
});

patch(TaskGrid.prototype, {
    rowClass(row) {
        const classes = super.rowClass(row);
        classes.o_lgantt_row_critical = row.type === "task" && this.props.model.isCritical(row);
        return classes;
    },

    cellText(row, column) {
        if (column.name === "total_float") {
            if (row.type !== "task" || row.total_float === null || row.total_float === undefined) {
                return "";
            }
            return String(row.total_float);
        }
        return super.cellText(row, column);
    },
});
