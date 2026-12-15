import { Component, onMounted, proxy, signal, useListener, useProps } from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";

import { GRID_COLUMNS, TaskGrid } from "@linkdot_project_gantt/components/task_grid/task_grid";
import { GanttRenderer } from "@linkdot_project_gantt/views/gantt/gantt_renderer";

const WIDTH = 300;

/** Popover to change the type and the lag of a link, or to remove it. */
export class LinkEditor extends Component {
    static template = "linkdot_project_dependency.LinkEditor";

    props = useProps();
    rootRef = signal.ref();

    setup() {
        const link = this.props.editor.link;
        this.state = proxy({ type: link.type, lag: String(link.lag), error: false });
        this.types = [
            ["fs", _t("Finish-to-Start (FS)")],
            ["ss", _t("Start-to-Start (SS)")],
            ["ff", _t("Finish-to-Finish (FF)")],
            ["sf", _t("Start-to-Finish (SF)")],
        ];
        useListener(document, "pointerdown", (ev) => {
            if (this.rootRef() && !this.rootRef().contains(ev.target)) {
                this.props.model.closeLinkEditor();
            }
        }, { capture: true });
        useListener(document, "keydown", (ev) => {
            if (ev.key === "Escape") {
                this.props.model.closeLinkEditor();
            }
        });
        onMounted(() => {
            const el = this.rootRef();
            if (!el) {
                return;
            }
            // keep the whole popover inside the window, whatever its real height
            const rect = el.getBoundingClientRect();
            const overflow = rect.bottom - (window.innerHeight - 8);
            if (overflow > 0) {
                el.style.top = `${Math.max(8, rect.top - overflow)}px`;
            }
            el.querySelector("select")?.focus();
        });
    }

    get link() {
        return this.props.editor.link;
    }

    get predecessor() {
        return this.props.model.rowsById[this.link.pred];
    }

    get successor() {
        return this.props.model.rowsById[this.link.succ];
    }

    get style() {
        const left = Math.max(8, Math.min(this.props.editor.x + 8, window.innerWidth - WIDTH - 8));
        const top = Math.max(8, Math.min(this.props.editor.y + 8, window.innerHeight - 200));
        return `left:${left}px; top:${top}px; width:${WIDTH}px`;
    }

    onTypeChange(ev) {
        this.state.type = ev.target.value;
    }

    onLagInput(ev) {
        this.state.lag = ev.target.value;
        this.state.error = false;
    }

    onKeydown(ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            this.save();
        }
    }

    save() {
        const lag = Number(this.state.lag || 0);
        if (!Number.isInteger(lag) || Math.abs(lag) > 3650) {
            this.state.error = true;
            return;
        }
        if (lag === this.link.lag && this.state.type === this.link.type) {
            this.props.model.closeLinkEditor();
            return;
        }
        this.props.model.updateLink(this.link, this.state.type, lag);
    }

    remove() {
        this.props.model.deleteLink(this.link);
    }

    close() {
        this.props.model.closeLinkEditor();
    }
}

GanttRenderer.components = { ...GanttRenderer.components, LinkEditor };

// "Predecessors" column of the task table, after the finish
GRID_COLUMNS.splice(GRID_COLUMNS.findIndex((c) => c.name === "finish") + 1, 0, {
    name: "predecessors",
    label: _t("Predecessors"),
    width: 110,
    default: true,
});

patch(TaskGrid.prototype, {
    cellText(row, column) {
        if (column.name === "predecessors") {
            return row.type === "task" ? this.props.model.predecessorsText(row) : "";
        }
        return super.cellText(row, column);
    },
});
