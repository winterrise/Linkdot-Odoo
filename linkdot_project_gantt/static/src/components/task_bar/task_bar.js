/**
 * Geometry and styling of the timeline bars (tasks, summary tasks, milestones).
 * The bars themselves are rendered by the templates of task_bar.xml, called
 * from the timeline for the visible rows only.
 */

const MIN_BAR_WIDTH = 4;

/**
 * @param {Object} row task row (with start/finish day numbers)
 * @param {import("../../utils/timeline_scale").TimelineScale} scale
 * @param {Object|null} preview drag preview for this row
 */
export function barGeometry(row, scale, preview) {
    const values = preview && preview.rowId === row.id ? { ...row, ...preview.values } : row;
    if (values.start === null || values.finish === null || values.start === undefined) {
        return null;
    }
    const x = scale.dayToX(values.start);
    const width = Math.max(MIN_BAR_WIDTH, (values.finish - values.start + 1) * scale.pxPerDay);
    return {
        x,
        width,
        progress: Math.max(0, Math.min(100, values.progress || 0)),
        values,
        previewing: Boolean(preview && preview.rowId === row.id),
    };
}

export function barClass(row, selectedId, geometry) {
    return {
        o_lgantt_bar_summary: row.is_summary,
        o_lgantt_bar_done: row.is_done && !row.is_summary,
        o_lgantt_bar_overdue: row.overdue && !row.is_summary,
        o_lgantt_bar_selected: row.id === selectedId,
        o_lgantt_bar_readonly: !row.editable,
        o_lgantt_bar_context: row.context_only,
        o_lgantt_bar_previewing: geometry?.previewing,
        o_lgantt_bar_narrow: geometry && geometry.width < 44,
    };
}

/** text alternative to the colors (screen readers, colour blindness) */
export function barStatusLabel(row, labels) {
    if (row.is_summary) {
        return labels.summary;
    }
    if (row.is_done) {
        return labels.done;
    }
    if (row.overdue) {
        return labels.overdue;
    }
    return "";
}
