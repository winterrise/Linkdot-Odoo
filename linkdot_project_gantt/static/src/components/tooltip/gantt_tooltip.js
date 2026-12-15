import { Component, useProps } from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";

import { formatDay } from "../../utils/dates";

/** Details of the hovered bar, or the dates being dragged. */
export class GanttTooltip extends Component {
    static template = "linkdot_project_gantt.GanttTooltip";

    props = useProps();

    get row() {
        return this.props.row;
    }

    get values() {
        return this.props.values ? { ...this.row, ...this.props.values } : this.row;
    }

    get style() {
        const x = Math.min(this.props.x + 14, window.innerWidth - 300);
        const y = Math.min(this.props.y + 16, window.innerHeight - 240);
        return `left:${x}px; top:${y}px`;
    }

    get lines() {
        const v = this.values;
        if (this.row.type === "milestone") {
            return [
                [_t("Milestone"), this.row.name],
                [_t("Deadline"), formatDay(this.row.deadline)],
                [_t("Reached"), this.row.is_reached ? _t("Yes") : _t("No")],
            ];
        }
        const lines = [
            [_t("WBS"), v.wbs || "-"],
            [_t("Planned Start"), formatDay(v.start) || "-"],
            [_t("Planned Finish"), formatDay(v.finish) || "-"],
            [_t("Duration"), v.start !== null ? `${v.duration} ${_t("working days")}` : "-"],
            [_t("Completion"), `${Math.round(v.progress || 0)}%`],
            [_t("Assignees"), v.user_ids.map((u) => u[1]).join(", ") || "-"],
            [_t("Deadline"), formatDay(v.deadline) || "-"],
            [_t("Behind schedule"), v.overdue ? _t("Yes") : _t("No")],
        ];
        if (v.is_summary) {
            lines.push([_t("Summary task"), _t("Computed from the sub-tasks")]);
            if (v.unscheduled_children) {
                lines.push([_t("Unscheduled sub-tasks"), String(v.unscheduled_children)]);
            }
        }
        return lines;
    }
}
