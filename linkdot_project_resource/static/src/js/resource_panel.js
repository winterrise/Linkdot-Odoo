/**
 * Resource load panel under the Gantt chart: one line per assignee of the
 * tasks of the chart, one cell per column of the timeline, with the load of the
 * person (all projects) compared with their working time.
 */
import { Component, useProps } from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";
import { browser } from "@web/core/browser/browser";
import { patch } from "@web/core/utils/patch";

import { formatDay, parseDay, serializeDay } from "@linkdot_project_gantt/utils/dates";
import { GanttModel } from "@linkdot_project_gantt/views/gantt/gantt_model";
import { GanttRenderer } from "@linkdot_project_gantt/views/gantt/gantt_renderer";

const STORAGE_KEY = "linkdot_project_resource.open";
const HORIZONTAL_BUFFER = 300;
const EPSILON = 0.005;
const SPLITTER_WIDTH = 5;

function toDayMap(values) {
    const map = new Map();
    for (const [day, value] of Object.entries(values || {})) {
        map.set(parseDay(day), value);
    }
    return map;
}

function sumDays(map, start, end) {
    let total = 0;
    for (let day = start; day < end; day++) {
        total += map.get(day) || 0;
    }
    return total;
}

/** "8", "7.5", "0.3" */
export function formatHours(hours) {
    const rounded = Math.round(hours * 10) / 10;
    return Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(1);
}

/** load of one person over [start, end[ */
export function cellLoad(person, start, end) {
    const load = sumDays(person.load, start, end);
    const capacity = sumDays(person.capacity, start, end);
    const overloaded = load > capacity + EPSILON;
    const ratio = capacity > 0 ? load / capacity : null;
    let level = "";
    if (load > EPSILON) {
        level = overloaded ? "over" : ratio !== null && ratio >= 0.8 ? "high" : "low";
    }
    return { load, capacity, overloaded, ratio, level };
}

export class ResourcePanel extends Component {
    static template = "linkdot_project_resource.ResourcePanel";

    props = useProps();

    get people() {
        return this.props.model.resourcePeople;
    }

    get nameWidth() {
        return this.props.leftWidth + SPLITTER_WIDTH;
    }

    get cells() {
        const left = Math.max(0, this.props.scrollLeft - HORIZONTAL_BUFFER);
        const right = this.props.scrollLeft + this.props.viewportWidth + HORIZONTAL_BUFFER;
        return this.props.scale.bottomCells(left, right);
    }

    cell(person, cell) {
        const start = Math.max(cell.start, this.props.scale.rangeStart);
        const end = Math.min(cell.end, this.props.scale.rangeEnd + 1);
        const result = cellLoad(person, start, end);
        let text = "";
        if (result.load > EPSILON) {
            text = result.ratio !== null ? `${Math.round(result.ratio * 100)}%` : `${formatHours(result.load)}h`;
        }
        return { ...result, text, start, end };
    }

    cellTitle(person, cell, data) {
        const last = data.end - 1;
        const period = data.start === last ? formatDay(data.start) : `${formatDay(data.start)} – ${formatDay(last)}`;
        const lines = [`${person.name} · ${period}`];
        lines.push(
            _t("Planned: %(load)s h / available: %(capacity)s h", {
                load: formatHours(data.load),
                capacity: formatHours(data.capacity),
            }) + (data.ratio !== null && data.load > EPSILON ? ` (${Math.round(data.ratio * 100)}%)` : "")
        );
        if (data.overloaded) {
            lines.push(_t("Overloaded"));
        }
        for (const task of person.tasks) {
            const hours = sumDays(task.days, data.start, data.end);
            if (hours > EPSILON) {
                const project = task.project ? ` (${task.project})` : "";
                lines.push(`• ${task.name}${project}: ${_t("%s h", formatHours(hours))}`);
            }
        }
        const hidden = sumDays(person.hidden, data.start, data.end);
        if (hidden > EPSILON) {
            lines.push(`• ${_t("Tasks you cannot see")}: ${_t("%s h", formatHours(hidden))}`);
        }
        return lines.join("\n");
    }

    close() {
        this.props.onClose();
    }
}

patch(GanttModel.prototype, {
    setup() {
        super.setup(...arguments);
        this.resourceOpen = browser.localStorage.getItem(STORAGE_KEY) === "1";
        this.resourcePeople = [];
        this.resourceLoading = false;
    },

    async load() {
        await super.load(...arguments);
        if (this.resourceOpen) {
            await this._loadResource();
        }
    },

    /** internal assignees of the tasks of the chart */
    get resourceUserIds() {
        const ids = new Set();
        for (const row of this.rows) {
            if (row.type === "task") {
                for (const [id] of row.user_ids || []) {
                    ids.add(id);
                }
            }
        }
        return [...ids];
    },

    async _loadResource() {
        const userIds = this.resourceUserIds;
        if (!userIds.length || this.rangeStart === undefined) {
            this.resourcePeople = [];
            return;
        }
        this.resourceLoading = true;
        try {
            const data = await this.orm.call("project.task", "linkdot_resource_load", [
                userIds,
                serializeDay(this.rangeStart),
                serializeDay(this.rangeEnd),
            ]);
            this.resourcePeople = data.users.map((user) => ({
                id: user.id,
                name: user.name,
                capacity: toDayMap(user.capacity),
                load: toDayMap(user.load),
                hidden: toDayMap(user.hidden),
                tasks: user.tasks.map((task) => ({ ...task, days: toDayMap(task.days) })),
            }));
        } finally {
            this.resourceLoading = false;
        }
    },

    async toggleResource() {
        this.resourceOpen = !this.resourceOpen;
        browser.localStorage.setItem(STORAGE_KEY, this.resourceOpen ? "1" : "0");
        if (this.resourceOpen) {
            await this._loadResource();
        }
        this.notify();
    },
});

GanttRenderer.components = { ...GanttRenderer.components, ResourcePanel };

patch(GanttRenderer.prototype, {
    async onToolbarAction(action) {
        if (action === "resource") {
            return this.model.toggleResource();
        }
        return super.onToolbarAction(...arguments);
    },

    onResourceWheel(ev) {
        // horizontal wheel or shift+wheel on the panel scrolls the timeline
        const delta = ev.deltaX || (ev.shiftKey ? ev.deltaY : 0);
        if (delta && this.scroller) {
            ev.preventDefault();
            this.scroller.scrollLeft += delta;
        }
    },
});
