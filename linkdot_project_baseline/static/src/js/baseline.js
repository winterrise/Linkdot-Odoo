/**
 * Baselines on the Gantt chart: the server sends the baselines of each project
 * and the dates of the chosen one on every task row; the toolbar menu picks the
 * baseline to compare with (kept in the browser) and saves new ones.
 */
import { Component, proxy, signal, onMounted, useProps } from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";
import { browser } from "@web/core/browser/browser";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";

import { GRID_COLUMNS, TaskGrid } from "@linkdot_project_gantt/components/task_grid/task_grid";
import { Timeline } from "@linkdot_project_gantt/components/timeline/timeline";
import { GanttTooltip } from "@linkdot_project_gantt/components/tooltip/gantt_tooltip";
import { formatDay, parseDay } from "@linkdot_project_gantt/utils/dates";
import { GanttModel } from "@linkdot_project_gantt/views/gantt/gantt_model";
import { GanttRenderer } from "@linkdot_project_gantt/views/gantt/gantt_renderer";

const STORAGE_KEY = "linkdot_project_baseline.choice";
const LATEST = "latest";
const NONE = "none";

function readChoice() {
    const stored = browser.localStorage.getItem(STORAGE_KEY);
    if (stored && /^\d+$/.test(stored)) {
        return Number(stored);
    }
    return stored === NONE ? NONE : LATEST;
}

/** "+2", "-1", "0" */
export function formatVariance(value) {
    if (value === null || value === undefined) {
        return "";
    }
    return value > 0 ? `+${value}` : String(value);
}

/** Dialog asking the name of a new baseline. */
export class BaselineDialog extends Component {
    static template = "linkdot_project_baseline.BaselineDialog";
    static components = { Dialog };

    props = useProps();
    inputRef = signal.ref();

    setup() {
        this.state = proxy({ name: this.props.defaultName, saving: false });
        onMounted(() => this.inputRef()?.select());
    }

    onInput(ev) {
        this.state.name = ev.target.value;
    }

    onKeydown(ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            this.save();
        }
    }

    async save() {
        const name = this.state.name.trim();
        if (!name || this.state.saving) {
            return;
        }
        this.state.saving = true;
        const saved = await this.props.save(name);
        if (saved) {
            this.props.close();
        } else {
            this.state.saving = false;
        }
    }
}

patch(GanttModel.prototype, {
    setup() {
        super.setup(...arguments);
        this.baselineChoice = readChoice();
        this.baselineProjects = [];
    },

    async load(searchParams = {}) {
        const context = searchParams.context || this.searchParams.context || {};
        return super.load({ ...searchParams, context: { ...context, linkdot_baseline: this.baselineChoice } });
    },

    _process(data) {
        super._process(data);
        for (const row of this.rows) {
            if (row.type === "task") {
                row.baseline_start = parseDay(row.baseline_start);
                row.baseline_finish = parseDay(row.baseline_finish);
            }
        }
        this.baselineProjects = (data.groups || [])
            .filter((group) => group.project && group.project.allow_gantt)
            .map((group) => ({
                id: group.project.id,
                name: group.project.name,
                baselines: group.project.baselines || [],
                shownId: group.project.baseline_id || false,
                canSave: Boolean(group.project.can_baseline),
            }));
    },

    /** what the toolbar menu needs */
    get baselineMenu() {
        const multi = this.baselineProjects.length > 1;
        const options = [];
        for (const project of this.baselineProjects) {
            for (const baseline of project.baselines) {
                options.push({
                    value: baseline.id,
                    label: multi ? `${project.name} — ${baseline.name}` : baseline.name,
                    date: formatDay(parseDay(baseline.date.slice(0, 10))),
                    user: baseline.user,
                });
            }
        }
        const shown = this.baselineProjects.flatMap((p) => p.baselines.filter((b) => b.id === p.shownId));
        return {
            available: this.baselineProjects.length > 0,
            choice: this.baselineChoice,
            options,
            shownLabel: shown.length === 1 ? shown[0].name : "",
            saveProjects: this.baselineProjects.filter((p) => p.canSave),
        };
    },

    async setBaseline(choice) {
        this.baselineChoice = choice;
        browser.localStorage.setItem(STORAGE_KEY, String(choice));
        await this.reload();
    },

    async saveBaseline(projectId, name) {
        const result = await this._call("linkdot_baseline_create", [projectId, name]);
        if (result === false) {
            return false;
        }
        await this.setBaseline(LATEST);
        this.notification.add(_t('Baseline "%s" saved.', name), { type: "success" });
        return true;
    },
});

patch(GanttRenderer.prototype, {
    setup() {
        super.setup(...arguments);
        this.dialogService = useService("dialog");
        this.actionService = useService("action");
    },

    async onToolbarAction(action) {
        if (action && typeof action === "object") {
            if ("baseline" in action) {
                return this.model.setBaseline(action.baseline);
            }
            if (action.saveBaseline) {
                const project = action.saveBaseline;
                this.dialogService.add(BaselineDialog, {
                    title: _t("Save a baseline of %s", project.name),
                    defaultName: _t("Baseline %s", formatDay(this.model.today)),
                    save: (name) => this.model.saveBaseline(project.id, name),
                });
                return;
            }
            if (action.manageBaselines) {
                const result = await this.model.orm.call("project.project", "action_linkdot_baselines", [[action.manageBaselines.id]]);
                return this.actionService.doAction(result);
            }
            return;
        }
        return super.onToolbarAction(...arguments);
    },
});

patch(Timeline.prototype, {
    baselineGeometry(row) {
        if (row.baseline_start === null || row.baseline_finish === null || row.baseline_start === undefined) {
            return null;
        }
        const scale = this.props.scale;
        return {
            x: scale.dayToX(row.baseline_start),
            width: Math.max(2, (row.baseline_finish - row.baseline_start + 1) * scale.pxPerDay),
        };
    },
});

patch(GanttTooltip.prototype, {
    get lines() {
        const lines = super.lines;
        const row = this.row;
        if (row.type === "task" && row.in_baseline) {
            const variance = row.finish_variance;
            lines.push(
                [_t("Baseline Start"), formatDay(row.baseline_start) || "-"],
                [_t("Baseline Finish"), formatDay(row.baseline_finish) || "-"],
                [
                    _t("Finish Variance"),
                    variance === null || variance === undefined
                        ? "-"
                        : variance === 0
                        ? _t("On baseline")
                        : `${formatVariance(variance)} ${_t("working days")}`,
                ]
            );
        }
        return lines;
    },
});

// optional columns, at the end of the list
GRID_COLUMNS.push(
    { name: "baseline_start", label: _t("Baseline Start"), width: 116, default: false },
    { name: "baseline_finish", label: _t("Baseline Finish"), width: 116, default: false },
    { name: "finish_variance", label: _t("Finish Variance (days)"), width: 104, default: false, align: "end" }
);

patch(TaskGrid.prototype, {
    cellText(row, column) {
        if (column.name === "baseline_start" || column.name === "baseline_finish") {
            return row.type === "task" ? formatDay(row[column.name]) || "" : "";
        }
        if (column.name === "finish_variance") {
            return row.type === "task" ? formatVariance(row.finish_variance) : "";
        }
        return super.cellText(row, column);
    },
});
