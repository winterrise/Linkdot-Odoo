/**
 * Gantt model: loads the chart data in one RPC (linkdot_gantt_load), turns it
 * into the flat list of rows displayed by both panes and sends the changes to
 * the scheduling services.  All business rules (dates, durations, roll-ups,
 * WBS, permissions) stay on the server: after every change the chart is
 * reloaded with the values computed by the server.
 */
import { _t } from "@web/core/l10n/translation";
import { RPCError } from "@web/core/network/rpc";
import { KeepLast, Mutex } from "@web/core/utils/concurrency";
import { Model } from "@web/model/model";

import { parseDay } from "../../utils/dates";
import { WorkingDays } from "../../utils/working_days";

export class GanttModel extends Model {
    static services = ["notification"];

    setup(params, { notification }) {
        this.notification = notification;
        this.resModel = params.resModel;
        this.archDefaultScale = params.defaultScale;
        this.keepLast = new KeepLast();
        this.mutex = new Mutex();
        this.collapsed = new Set(params.collapsed || []);
        this.searchParams = { domain: [], context: {} };
        this.data = null;
        this.rows = [];
        this.rowsById = {};
        this._visibleRows = null;
    }

    // ------------------------------------------------------------------
    // Loading
    // ------------------------------------------------------------------

    async load(searchParams = {}) {
        this.searchParams = { ...this.searchParams, ...searchParams };
        const data = await this.keepLast.add(
            this.orm.call("project.task", "linkdot_gantt_load", [this.searchParams.domain || []], {
                default_scale: this.archDefaultScale || false,
                context: this.searchParams.context,
            })
        );
        this._process(data);
    }

    async reload() {
        await this.load();
        this.notify();
    }

    _process(data) {
        // changes on every load so that the renderer re-renders after a new search
        this.version = (this.version || 0) + 1;
        this.data = data;
        this.today = parseDay(data.today);
        this.rangeStart = parseDay(data.range.start);
        this.rangeEnd = parseDay(data.range.end);
        this.workingDays = new WorkingDays(data.non_working_days.map(parseDay));
        this.multiProject = data.groups.length > 1 || (data.groups.length === 1 && !data.groups[0].project);
        const rows = [];
        const rowsById = {};
        for (const group of data.groups) {
            const project = group.project || {
                id: false,
                name: _t("Private tasks"),
                allow_gantt: false,
                allow_milestones: false,
            };
            const groupKey = `p${project.id || 0}`;
            if (this.multiProject) {
                const header = {
                    type: "group",
                    key: groupKey,
                    project,
                    name: project.name,
                    depth: 0,
                    hasChildren: group.rows.length + group.milestones.length > 0,
                    taskCount: group.rows.filter((r) => !r.context_only).length,
                };
                rows.push(header);
            }
            for (const raw of group.rows) {
                const row = {
                    ...raw,
                    type: "task",
                    key: `t${raw.id}`,
                    project,
                    groupKey,
                    start: parseDay(raw.start),
                    finish: parseDay(raw.finish),
                    deadline: parseDay(raw.deadline),
                    depth: raw.depth + (this.multiProject ? 1 : 0),
                    hasChildren: raw.has_children,
                    editable: raw.can_write && project.allow_gantt,
                };
                rows.push(row);
                rowsById[row.id] = row;
            }
            if (group.milestones.length) {
                for (const milestone of group.milestones) {
                    rows.push({
                        ...milestone,
                        type: "milestone",
                        key: `m${milestone.id}`,
                        project,
                        groupKey,
                        deadline: parseDay(milestone.deadline),
                        depth: this.multiProject ? 1 : 0,
                        overdue: !milestone.is_reached && milestone.deadline && parseDay(milestone.deadline) < this.today,
                    });
                }
            }
        }
        this.rows = rows;
        this.rowsById = rowsById;
        this._visibleRows = null;
    }

    get defaultScale() {
        return this.data?.default_scale || this.archDefaultScale || "week";
    }

    get isEmpty() {
        return !this.rows.some((row) => row.type === "task");
    }

    get singleProject() {
        if (this.multiProject || !this.data?.groups.length) {
            return null;
        }
        return this.data.groups[0].project;
    }

    // ------------------------------------------------------------------
    // Expand / collapse
    // ------------------------------------------------------------------

    /** rows not hidden by a collapsed ancestor */
    get visibleRows() {
        if (!this._visibleRows) {
            const result = [];
            const hiddenParents = new Set();
            for (const row of this.rows) {
                if (row.type === "group") {
                    result.push(row);
                    continue;
                }
                if (this.collapsed.has(row.groupKey)) {
                    continue;
                }
                if (row.type === "task" && row.parent_id && (hiddenParents.has(row.parent_id) || this.collapsed.has(row.parent_id))) {
                    hiddenParents.add(row.id);
                    continue;
                }
                result.push(row);
            }
            this._visibleRows = result;
        }
        return this._visibleRows;
    }

    isCollapsed(row) {
        return this.collapsed.has(row.type === "group" ? row.key : row.id);
    }

    toggleCollapse(row) {
        const key = row.type === "group" ? row.key : row.id;
        if (this.collapsed.has(key)) {
            this.collapsed.delete(key);
        } else {
            this.collapsed.add(key);
        }
        this._visibleRows = null;
        this.notify();
    }

    expand(rowId) {
        if (this.collapsed.delete(rowId)) {
            this._visibleRows = null;
        }
    }

    expandAll() {
        this.collapsed.clear();
        this._visibleRows = null;
        this.notify();
    }

    collapseAll() {
        for (const row of this.rows) {
            if (row.type === "group") {
                continue;
            }
            if (row.hasChildren) {
                this.collapsed.add(row.id);
            }
        }
        this._visibleRows = null;
        this.notify();
    }

    // ------------------------------------------------------------------
    // Changes (always followed by a reload with the server values)
    // ------------------------------------------------------------------

    async _call(method, args, kwargs = {}) {
        return this.mutex.exec(async () => {
            try {
                return await this.orm.call("project.task", method, args, {
                    ...kwargs,
                    context: this.searchParams.context,
                });
            } catch (error) {
                if (error instanceof RPCError) {
                    const message = error.data?.message || error.message;
                    this.notification.add(message, { title: _t("The change was not saved"), type: "danger" });
                    await this.reload(); // restore the server state
                    return false;
                }
                throw error;
            }
        });
    }

    /**
     * @param {{row: Object, values: Object}[]} changes
     * @returns {Promise<boolean>} whether the change was saved
     */
    async applyChanges(changes) {
        const updates = changes.map(({ row, values }) => ({
            id: row.id,
            write_date: row.write_date,
            values,
        }));
        const result = await this._call("linkdot_schedule_apply", [updates]);
        if (result === false) {
            return false;
        }
        await this.reload();
        return true;
    }

    async move(row, action, target = null) {
        const result = await this.mutex.exec(async () => {
            try {
                return await this.orm.call("project.task", "linkdot_schedule_move", [[row.id], action], {
                    target_id: target ? target.id : false,
                    write_date: row.write_date,
                    context: this.searchParams.context,
                });
            } catch (error) {
                if (error instanceof RPCError) {
                    this.notification.add(error.data?.message || error.message, {
                        title: _t("The task was not moved"),
                        type: "danger",
                    });
                    return false;
                }
                throw error;
            }
        });
        await this.reload();
        return result !== false;
    }

    /** @returns {Promise<number|false>} id of the new task */
    async createTask({ projectId, name, parentId = false, afterId = false }) {
        const newId = await this._call("linkdot_schedule_create", [projectId, name], {
            parent_id: parentId,
            after_id: afterId,
        });
        if (newId === false) {
            return false;
        }
        if (parentId) {
            this.expand(parentId);
        }
        await this.reload();
        return newId;
    }

    async searchUsers(search) {
        return this.orm.call("project.task", "linkdot_gantt_users", [], { search, limit: 30 });
    }

    exportState() {
        return { collapsed: [...this.collapsed] };
    }
}
