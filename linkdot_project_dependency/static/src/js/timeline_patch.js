import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";

import { Timeline } from "@linkdot_project_gantt/components/timeline/timeline";
import { linkLabel } from "./dependency_model";

const BAR_CENTER = 16; // px from the top of the row (bars are 20px high, 6px from the top)
const STUB = 8; // px of the horizontal segment leaving / entering a bar
const ARROW = 6;
const SVG_NS = "http://www.w3.org/2000/svg";

/**
 * Orthogonal path of a link, MS Project style.
 * @param {{x:number,y:number}} from point on the predecessor (its finish or its start)
 * @param {{x:number,y:number}} to point on the successor (its start or its finish)
 * @param {number} outDir +1 leaving to the right (from the finish), -1 to the left (from the start)
 * @param {number} inDir +1 entering from the left (into the start), -1 from the right (into the finish)
 * @param {number} rowHeight
 */
export function linkPath(from, to, outDir, inDir, rowHeight) {
    const a = from.x + outDir * STUB; // end of the leaving stub
    const b = to.x - inDir * STUB; // start of the entering stub
    let x = null;
    if (outDir === 1 && inDir === 1 && b >= a) {
        x = a;
    } else if (outDir === -1 && inDir === 1) {
        x = Math.min(a, b);
    } else if (outDir === 1 && inDir === -1) {
        x = Math.max(a, b);
    } else if (outDir === -1 && inDir === -1 && a >= b) {
        x = a;
    }
    let d;
    if (x !== null) {
        d = `M${from.x},${from.y} H${x} V${to.y} H${to.x}`;
    } else {
        // go around: down (or up) to the row boundary, across, then into the successor
        const midY = from.y + (to.y >= from.y ? 1 : -1) * (rowHeight / 2);
        d = `M${from.x},${from.y} H${a} V${midY} H${b} V${to.y} H${to.x}`;
    }
    const back = to.x - inDir * ARROW;
    const arrow = `${to.x},${to.y} ${back},${to.y - ARROW / 1.5} ${back},${to.y + ARROW / 1.5}`;
    return { d, arrow };
}

patch(Timeline.prototype, {
    setup() {
        super.setup(...arguments);
        this.linkTypeLabels = {
            fs: _t("Finish-to-Start"),
            ss: _t("Start-to-Start"),
            ff: _t("Finish-to-Finish"),
            sf: _t("Start-to-Finish"),
        };
    },

    /** index of every displayed row (the full list, not only the rendered window) */
    _rowIndexes() {
        const rows = this.props.model.visibleRows;
        if (this._indexedRows !== rows) {
            this._indexedRows = rows;
            this._rowIndex = {};
            rows.forEach((row, index) => {
                if (row.type === "task") {
                    this._rowIndex[row.id] = index;
                }
            });
        }
        return this._rowIndex;
    },

    canLink(row) {
        return Boolean(row.type === "task" && row.editable && row.project?.allow_dependencies && row.start !== null);
    },

    linkPaths() {
        const model = this.props.model;
        if (!model.links?.length) {
            return [];
        }
        const windowRows = this.props.rows;
        if (!windowRows.length) {
            return [];
        }
        const first = windowRows[0].index;
        const last = windowRows[windowRows.length - 1].index;
        const indexes = this._rowIndexes();
        const offset = this.visibleLeft;
        const rowHeight = this.props.rowHeight;
        const result = [];
        for (const link of model.links) {
            const predIndex = indexes[link.pred];
            const succIndex = indexes[link.succ];
            if (predIndex === undefined || succIndex === undefined) {
                continue; // collapsed or filtered out
            }
            if (Math.max(predIndex, succIndex) < first || Math.min(predIndex, succIndex) > last) {
                continue; // outside of the rendered rows
            }
            const pred = model.rowsById[link.pred];
            const succ = model.rowsById[link.succ];
            const predGeometry = this.geometry(pred);
            const succGeometry = this.geometry(succ);
            if (!predGeometry || !succGeometry) {
                continue; // unscheduled
            }
            const fromFinish = link.type === "fs" || link.type === "ff";
            const toFinish = link.type === "ff" || link.type === "sf";
            const from = {
                x: (fromFinish ? predGeometry.x + predGeometry.width : predGeometry.x) - offset,
                y: predIndex * rowHeight + BAR_CENTER,
            };
            const to = {
                x: (toFinish ? succGeometry.x + succGeometry.width : succGeometry.x) - offset,
                y: succIndex * rowHeight + BAR_CENTER,
            };
            const { d, arrow } = linkPath(from, to, fromFinish ? 1 : -1, toFinish ? -1 : 1, rowHeight);
            result.push({
                key: link.key,
                link,
                d,
                arrow,
                title: `${linkLabel(pred.wbs, link)} → ${succ.wbs} ${succ.name} (${this.linkTypeLabels[link.type]})`,
            });
        }
        return result;
    },

    onLinkClick(ev, link) {
        ev.stopPropagation();
        this.props.onHover(null);
        this.props.model.openLinkEditor(link, ev.clientX, ev.clientY);
    },

    /** drag from a connector of a bar to another bar to create a link */
    onLinkStart(ev, row, side) {
        if (ev.button !== 0) {
            return;
        }
        ev.stopPropagation();
        ev.preventDefault();
        this.props.onSelect(row);
        this.props.onHover(null);
        const canvas = this.bodyRef().firstElementChild;
        const canvasRect = canvas.getBoundingClientRect();
        const connector = ev.currentTarget.getBoundingClientRect();
        const x1 = connector.left + connector.width / 2 - canvasRect.left;
        const y1 = connector.top + connector.height / 2 - canvasRect.top;
        const svg = document.createElementNS(SVG_NS, "svg");
        svg.setAttribute("class", "o_lgantt_link_draft position-absolute top-0 start-0 pe-none");
        svg.setAttribute("width", canvas.offsetWidth);
        svg.setAttribute("height", canvas.offsetHeight);
        const line = document.createElementNS(SVG_NS, "line");
        line.setAttribute("x1", x1);
        line.setAttribute("y1", y1);
        line.setAttribute("x2", x1);
        line.setAttribute("y2", y1);
        svg.appendChild(line);
        canvas.appendChild(svg);
        let target = null;
        const targetAt = (moveEv) => {
            const bar = document.elementFromPoint(moveEv.clientX, moveEv.clientY)?.closest(".o_lgantt_bar");
            const id = bar ? Number(bar.dataset.taskId) : null;
            return id && id !== row.id ? bar : null;
        };
        const onMove = (moveEv) => {
            const rect = canvas.getBoundingClientRect();
            line.setAttribute("x2", moveEv.clientX - rect.left);
            line.setAttribute("y2", moveEv.clientY - rect.top);
            const bar = targetAt(moveEv);
            if (bar !== target) {
                target?.classList.remove("o_lgantt_bar_link_target");
                bar?.classList.add("o_lgantt_bar_link_target");
                target = bar;
            }
        };
        const cleanup = () => {
            window.removeEventListener("pointermove", onMove);
            window.removeEventListener("pointerup", onUp);
            window.removeEventListener("keydown", onKey, true);
            target?.classList.remove("o_lgantt_bar_link_target");
            svg.remove();
        };
        const onUp = (upEv) => {
            const bar = targetAt(upEv);
            cleanup();
            if (bar) {
                // from the finish: finish-to-start; from the start: start-to-start
                this.props.model.createLink(row.id, Number(bar.dataset.taskId), side === "finish" ? "fs" : "ss", 0);
            }
        };
        const onKey = (keyEv) => {
            if (keyEv.key === "Escape") {
                keyEv.stopPropagation();
                cleanup();
            }
        };
        window.addEventListener("pointermove", onMove);
        window.addEventListener("pointerup", onUp);
        window.addEventListener("keydown", onKey, true);
    },
});
