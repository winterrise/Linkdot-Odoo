import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";

import { GanttModel } from "@linkdot_project_gantt/views/gantt/gantt_model";

const TYPE_CODES = { fs: "FS", ss: "SS", ff: "FF", sf: "SF" };

/** "2.1SS+3": predecessor WBS, type (omitted for FS) and lag, as in MS Project */
export function linkLabel(wbs, link) {
    let label = wbs || "?";
    if (link.type !== "fs" || link.lag) {
        label += TYPE_CODES[link.type];
    }
    if (link.lag) {
        label += (link.lag > 0 ? "+" : "") + link.lag;
    }
    return label;
}

patch(GanttModel.prototype, {
    _process(data) {
        super._process(data);
        this.links = data.links || [];
        this.linksBySuccessor = {};
        for (const link of this.links) {
            (this.linksBySuccessor[link.succ] ||= []).push(link);
        }
        this.linkEditor = null;
    },

    predecessorsText(row) {
        const links = this.linksBySuccessor?.[row.id] || [];
        return links
            .map((link) => linkLabel(this.rowsById[link.pred]?.wbs, link))
            .join(", ");
    },

    _datesSnapshot() {
        const snapshot = {};
        for (const row of this.rows) {
            if (row.type === "task" && !row.is_summary) {
                snapshot[row.id] = `${row.start}|${row.finish}`;
            }
        }
        return snapshot;
    },

    _notifyMoved(count) {
        if (count > 0) {
            this.notification.add(
                count === 1
                    ? _t("1 dependent task was moved later.")
                    : _t("%s dependent tasks were moved later.", count),
                { type: "info" }
            );
        }
    },

    async applyChanges(changes) {
        const before = this._datesSnapshot();
        const saved = await super.applyChanges(changes);
        if (saved) {
            const edited = new Set(changes.map(({ row }) => row.id));
            const after = this._datesSnapshot();
            const moved = Object.keys(after).filter(
                (id) => !edited.has(Number(id)) && before[id] !== undefined && before[id] !== after[id]
            );
            this._notifyMoved(moved.length);
        }
        return saved;
    },

    async _linkCall(method, args) {
        this.linkEditor = null;
        const result = await this._call(method, args);
        if (result === false) {
            return false;
        }
        await this.reload();
        if (Array.isArray(result)) {
            this._notifyMoved(result.length);
        }
        return true;
    },

    createLink(predId, succId, type = "fs", lag = 0) {
        return this._linkCall("linkdot_dependency_create", [predId, succId, type, lag]);
    },

    updateLink(link, type, lag) {
        return this._linkCall("linkdot_dependency_update", [link.pred, link.succ, type, lag]);
    },

    deleteLink(link) {
        return this._linkCall("linkdot_dependency_delete", [link.pred, link.succ]);
    },

    openLinkEditor(link, x, y) {
        this.linkEditor = { link, x, y };
        this.notify();
    },

    closeLinkEditor() {
        if (this.linkEditor) {
            this.linkEditor = null;
            this.notify();
        }
    },
});
