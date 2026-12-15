import { Component, onPatched, onWillUnmount, proxy, signal, useProps } from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";

import { formatDay, parseDay, serializeDay } from "../../utils/dates";

/** Columns of the task table.  `editor` tells how a cell is edited. */
export const GRID_COLUMNS = [
    { name: "wbs", label: _t("WBS"), width: 56, default: true },
    { name: "name", label: _t("Task Name"), width: 220, default: true, editor: "text" },
    { name: "duration", label: _t("Duration (days)"), width: 84, default: true, editor: "integer", align: "end" },
    { name: "start", label: _t("Start"), width: 116, default: true, editor: "date" },
    { name: "finish", label: _t("Finish"), width: 116, default: true, editor: "date" },
    { name: "progress", label: _t("% Complete"), width: 76, default: true, editor: "percent", align: "end" },
    { name: "users", label: _t("Assignees"), width: 140, default: true, editor: "users" },
    { name: "deadline", label: _t("Deadline"), width: 116, default: false },
    { name: "stage", label: _t("Stage"), width: 110, default: false },
    { name: "priority", label: _t("Priority"), width: 72, default: false },
    { name: "tags", label: _t("Tags"), width: 130, default: false },
    { name: "project", label: _t("Project"), width: 140, default: false },
    { name: "milestone", label: _t("Milestone"), width: 130, default: false },
];

const SCHEDULE_EDITORS = new Set(["duration", "start", "finish", "progress"]);
const CLICK_DELAY = 250; // ms, to tell a click (edit) from a double click (open the form)

export class TaskGrid extends Component {
    static template = "linkdot_project_gantt.TaskGrid";

    props = useProps();
    bodyRef = signal.ref();
    inputRef = signal.ref();

    setup() {
        this.notification = useService("notification");
        this.edit = proxy({
            rowId: null,
            column: null,
            value: "",
            users: [],
            userOptions: [],
            userSearch: "",
        });
        this.rowDrag = proxy({ active: false, targetId: null, position: null });
        this.clickTimer = null;
        this.focusPending = false;
        this.handledEditRequest = null;
        onPatched(() => {
            const request = this.props.editRequest;
            if (request && request.nonce !== this.handledEditRequest) {
                const row = this.props.model.rowsById[request.rowId];
                if (row) {
                    this.handledEditRequest = request.nonce;
                    this.startEdit(row, request.column);
                    return;
                }
            }
            if (this.focusPending && this.inputRef()) {
                this.focusPending = false;
                const input = this.inputRef();
                input.focus();
                if (input.select) {
                    input.select();
                }
            }
        });
        onWillUnmount(() => {
            clearTimeout(this.clickTimer);
            this._stopRowDrag();
        });
    }

    get totalWidth() {
        return this.props.columns.reduce((sum, col) => sum + col.width, 0);
    }

    // ------------------------------------------------------------------
    // Display helpers
    // ------------------------------------------------------------------

    displayed(row) {
        // while a bar is dragged, show the previewed dates in the table too
        const preview = this.props.preview;
        if (preview && preview.rowId === row.id) {
            return { ...row, ...preview.values };
        }
        return row;
    }

    cellText(row, column) {
        const r = this.displayed(row);
        switch (column.name) {
            case "wbs":
                return r.wbs || "";
            case "duration":
                return r.start || r.duration ? String(r.duration || "") : "";
            case "start":
                return formatDay(r.start);
            case "finish":
                return formatDay(r.finish);
            case "progress":
                return `${Math.round(r.progress || 0)}%`;
            case "users":
                return r.user_ids.map((u) => u[1]).join(", ");
            case "deadline":
                return formatDay(r.deadline);
            case "stage":
                return r.stage;
            case "priority":
                return "★".repeat(Number(r.priority || 0));
            case "tags":
                return r.tags.map((tag) => tag[1]).join(", ");
            case "project":
                return r.project?.name || "";
            case "milestone":
                return r.milestone;
        }
        return "";
    }

    milestoneCellText(row, column) {
        if (column.name === "start" || column.name === "finish" || column.name === "deadline") {
            return formatDay(row.deadline);
        }
        if (column.name === "progress") {
            return row.is_reached ? _t("Reached") : "";
        }
        return "";
    }

    rowClass(row) {
        return {
            o_lgantt_row_selected: row.id === this.props.selectedId && row.type === "task",
            o_lgantt_row_summary: row.is_summary,
            o_lgantt_row_context: row.context_only,
            o_lgantt_row_closed: row.is_closed,
            o_lgantt_row_drop_before: this.rowDrag.active && this.rowDrag.targetId === row.id && this.rowDrag.position === "before",
            o_lgantt_row_drop_after: this.rowDrag.active && this.rowDrag.targetId === row.id && this.rowDrag.position === "after",
        };
    }

    isEditable(row, column) {
        if (row.type !== "task" || !column.editor || !row.editable) {
            return false;
        }
        if (row.is_summary && SCHEDULE_EDITORS.has(column.name)) {
            return false; // rolled up from the sub-tasks
        }
        return true;
    }

    isEditing(row, column) {
        return this.edit.rowId === row.id && this.edit.column === column.name;
    }

    // ------------------------------------------------------------------
    // Mouse
    // ------------------------------------------------------------------

    onCellClick(ev, row, column) {
        if (row.type !== "task") {
            return;
        }
        if (this.isEditing(row, column)) {
            return;
        }
        const wasSelected = row.id === this.props.selectedId;
        this.props.onSelect(row);
        clearTimeout(this.clickTimer);
        if (wasSelected && this.isEditable(row, column)) {
            this.clickTimer = setTimeout(() => this.startEdit(row, column.name), CLICK_DELAY);
        }
    }

    onCellDblClick(ev, row, column) {
        clearTimeout(this.clickTimer);
        if (row.type !== "task") {
            return;
        }
        if (column.name === "name") {
            // double click on the name opens the task form (like the list view)
            this.cancelEdit();
            this.props.onOpen(row);
        } else if (this.isEditable(row, column) && !this.isEditing(row, column)) {
            this.props.onSelect(row);
            this.startEdit(row, column.name);
        }
    }

    onToggle(ev, row) {
        ev.stopPropagation();
        this.props.onToggle(row);
    }

    onWheel(ev) {
        this.props.onWheel(ev);
    }

    // ------------------------------------------------------------------
    // Keyboard on the table (outside of an editor)
    // ------------------------------------------------------------------

    onKeydown(ev) {
        if (this.edit.rowId) {
            return;
        }
        const rows = this.props.allRows.filter((r) => r.type === "task");
        const index = rows.findIndex((r) => r.id === this.props.selectedId);
        if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
            ev.preventDefault();
            const next = rows[Math.min(rows.length - 1, Math.max(0, index + (ev.key === "ArrowDown" ? 1 : -1)))];
            if (next) {
                this.props.onSelect(next, { scrollIntoView: true });
            }
        } else if ((ev.key === "F2" || ev.key === "Enter") && index >= 0) {
            ev.preventDefault();
            const nameColumn = this.props.columns.find((c) => c.name === "name");
            if (nameColumn && this.isEditable(rows[index], nameColumn)) {
                this.startEdit(rows[index], "name");
            } else if (ev.key === "Enter") {
                this.props.onOpen(rows[index]);
            }
        }
    }

    // ------------------------------------------------------------------
    // Editing
    // ------------------------------------------------------------------

    startEdit(row, columnName) {
        const r = this.displayed(row);
        let value = "";
        switch (columnName) {
            case "name":
                value = r.name;
                break;
            case "duration":
                value = r.duration ? String(r.duration) : "";
                break;
            case "start":
                value = r.start !== null ? serializeDay(r.start) : "";
                break;
            case "finish":
                value = r.finish !== null ? serializeDay(r.finish) : "";
                break;
            case "progress":
                value = String(Math.round(r.progress || 0));
                break;
            case "users":
                this.edit.users = r.user_ids.map((u) => [...u]);
                this.edit.userSearch = "";
                this.loadUserOptions("");
                break;
        }
        Object.assign(this.edit, { rowId: row.id, column: columnName, value });
        this.focusPending = true;
        this.props.onEditingChange?.(true);
    }

    cancelEdit() {
        if (this.edit.rowId) {
            Object.assign(this.edit, { rowId: null, column: null, value: "" });
            this.props.onEditingChange?.(false);
        }
    }

    onInput(ev) {
        this.edit.value = ev.target.value;
    }

    async onEditorKeydown(ev, row) {
        if (ev.key === "Escape") {
            ev.preventDefault();
            ev.stopPropagation();
            this.cancelEdit();
            this.bodyRef()?.focus();
        } else if (ev.key === "Enter") {
            ev.preventDefault();
            ev.stopPropagation();
            await this.commit(row);
            this.bodyRef()?.focus();
        } else if (ev.key === "Tab") {
            ev.preventDefault();
            ev.stopPropagation();
            const column = this.edit.column;
            const saved = await this.commit(row);
            if (saved) {
                this.editNeighbour(row.id, column, ev.shiftKey ? -1 : 1);
            }
        }
    }

    onEditorBlur(row) {
        // clicking elsewhere saves the cell, like a spreadsheet
        if (this.edit.rowId === row.id && this.edit.column !== "users") {
            this.commit(row);
        }
    }

    editNeighbour(rowId, columnName, direction) {
        const row = this.props.model.rowsById[rowId];
        if (!row) {
            return;
        }
        const columns = this.props.columns;
        let index = columns.findIndex((c) => c.name === columnName);
        for (let i = 0; i < columns.length; i++) {
            index += direction;
            if (index < 0 || index >= columns.length) {
                return;
            }
            if (this.isEditable(row, columns[index])) {
                this.startEdit(row, columns[index].name);
                return;
            }
        }
    }

    /** @returns {Promise<boolean>} saved (or nothing to save) */
    async commit(row) {
        if (this.edit.rowId !== row.id) {
            return false;
        }
        const column = this.edit.column;
        const raw = (this.edit.value || "").trim();
        let values = null;
        const current = this.displayed(row);
        switch (column) {
            case "name":
                if (!raw) {
                    this.notification.add(_t("The task name cannot be empty."), { type: "warning" });
                    return false;
                }
                values = raw !== row.name ? { name: raw } : null;
                break;
            case "duration": {
                const duration = Number(raw);
                if (!raw || !Number.isInteger(duration) || duration < 1) {
                    this.notification.add(_t("The duration must be a whole number of working days (1 or more)."), { type: "warning" });
                    return false;
                }
                values = duration !== current.duration ? { schedule_duration: duration } : null;
                break;
            }
            case "start":
            case "finish": {
                const day = raw ? parseDay(raw) : null;
                if (raw && Number.isNaN(day)) {
                    this.notification.add(_t("Invalid date."), { type: "warning" });
                    return false;
                }
                const field = column === "start" ? "schedule_start" : "schedule_finish";
                values = day !== current[column] ? { [field]: raw || false } : null;
                break;
            }
            case "progress": {
                const progress = Number(raw);
                if (raw === "" || Number.isNaN(progress) || progress < 0 || progress > 100) {
                    this.notification.add(_t("The completion percentage must be between 0 and 100."), { type: "warning" });
                    return false;
                }
                values = progress !== Math.round(current.progress || 0) ? { physical_progress: progress } : null;
                break;
            }
            case "users": {
                const ids = this.edit.users.map((u) => u[0]);
                const before = row.user_ids.map((u) => u[0]);
                const same = ids.length === before.length && ids.every((id) => before.includes(id));
                values = same ? null : { user_ids: ids };
                break;
            }
        }
        this.cancelEdit();
        if (!values) {
            return true;
        }
        return this.props.onCommit(row, values);
    }

    // users editor --------------------------------------------------------

    async loadUserOptions(search) {
        this.edit.userSearch = search;
        const options = await this.props.model.searchUsers(search);
        if (this.edit.userSearch === search) {
            this.edit.userOptions = options;
        }
    }

    onUserSearch(ev) {
        this.loadUserOptions(ev.target.value);
    }

    isUserSelected(user) {
        return this.edit.users.some((u) => u[0] === user[0]);
    }

    toggleUser(user) {
        if (this.isUserSelected(user)) {
            this.edit.users = this.edit.users.filter((u) => u[0] !== user[0]);
        } else {
            this.edit.users = [...this.edit.users, user];
        }
    }

    async onUsersKeydown(ev, row) {
        if (ev.key === "Escape") {
            ev.preventDefault();
            this.cancelEdit();
            this.bodyRef()?.focus();
        } else if (ev.key === "Enter") {
            ev.preventDefault();
            await this.commit(row);
            this.bodyRef()?.focus();
        }
    }

    // ------------------------------------------------------------------
    // Column resize
    // ------------------------------------------------------------------

    onResizeStart(ev, column) {
        ev.preventDefault();
        ev.stopPropagation();
        const startX = ev.clientX;
        const startWidth = column.width;
        const onMove = (moveEv) => {
            const width = Math.max(40, Math.round(startWidth + moveEv.clientX - startX));
            this.props.onColumnResize(column.name, width);
        };
        const onUp = () => {
            window.removeEventListener("pointermove", onMove);
            window.removeEventListener("pointerup", onUp);
        };
        window.addEventListener("pointermove", onMove);
        window.addEventListener("pointerup", onUp);
    }

    // ------------------------------------------------------------------
    // Row drag & drop (WBS order)
    // ------------------------------------------------------------------

    onGripPointerDown(ev, row) {
        if (ev.button !== 0 || !row.editable) {
            return;
        }
        ev.preventDefault();
        ev.stopPropagation();
        this.props.onSelect(row);
        this.dragRow = row;
        this.rowDrag.active = true;
        this.rowDrag.targetId = null;
        this._onRowDragMove = (moveEv) => this.onRowDragMove(moveEv);
        this._onRowDragEnd = (upEv) => this.onRowDragEnd(upEv);
        this._onRowDragKey = (keyEv) => {
            if (keyEv.key === "Escape") {
                this._stopRowDrag();
            }
        };
        window.addEventListener("pointermove", this._onRowDragMove);
        window.addEventListener("pointerup", this._onRowDragEnd);
        window.addEventListener("keydown", this._onRowDragKey);
    }

    onRowDragMove(ev) {
        const body = this.bodyRef();
        if (!body) {
            return;
        }
        const rect = body.getBoundingClientRect();
        const y = ev.clientY - rect.top + this.props.scrollTop;
        const rows = this.props.allRows;
        const index = Math.floor(y / this.props.rowHeight);
        const target = rows[index];
        if (!target || target.type !== "task" || target.id === this.dragRow.id) {
            this.rowDrag.targetId = null;
        } else {
            const offset = y - index * this.props.rowHeight;
            this.rowDrag.targetId = target.id;
            this.rowDrag.position = offset < this.props.rowHeight / 2 ? "before" : "after";
        }
        // auto-scroll near the edges
        if (ev.clientY < rect.top + 24) {
            this.props.onWheel({ deltaY: -this.props.rowHeight, deltaX: 0, preventDefault() {} });
        } else if (ev.clientY > rect.bottom - 24) {
            this.props.onWheel({ deltaY: this.props.rowHeight, deltaX: 0, preventDefault() {} });
        }
    }

    onRowDragEnd() {
        const { targetId, position } = this.rowDrag;
        const row = this.dragRow;
        this._stopRowDrag();
        if (row && targetId) {
            const target = this.props.model.rowsById[targetId];
            if (target) {
                this.props.onRowDrop(row, target, position);
            }
        }
    }

    _stopRowDrag() {
        if (this._onRowDragMove) {
            window.removeEventListener("pointermove", this._onRowDragMove);
            window.removeEventListener("pointerup", this._onRowDragEnd);
            window.removeEventListener("keydown", this._onRowDragKey);
            this._onRowDragMove = null;
        }
        this.rowDrag.active = false;
        this.rowDrag.targetId = null;
        this.dragRow = null;
    }
}
