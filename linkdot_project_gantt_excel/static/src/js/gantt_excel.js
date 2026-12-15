/**
 * "Excel" menu of the Gantt toolbar (single project): export the tasks of the
 * project, import a file (checked first), then reload the chart.
 */
import { download } from "@web/core/network/download";
import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";

import { GanttModel } from "@linkdot_project_gantt/views/gantt/gantt_model";
import { GanttRenderer } from "@linkdot_project_gantt/views/gantt/gantt_renderer";

patch(GanttModel.prototype, {
    /** what the Excel menu needs: the single project of the chart */
    get excelMenu() {
        const data = this.data;
        if (!data || !data.single_project_id) {
            return null;
        }
        return { projectId: data.single_project_id, canImport: Boolean(data.can_create) };
    },
});

patch(GanttRenderer.prototype, {
    setup() {
        super.setup(...arguments);
        this.excelActionService = useService("action");
        this.excelUi = useService("ui");
    },

    async onToolbarAction(action) {
        if (action && typeof action === "object" && "excel" in action) {
            const menu = this.model.excelMenu;
            if (!menu) {
                return;
            }
            if (action.excel === "export") {
                this.excelUi.block();
                try {
                    await download({
                        url: "/linkdot_project_gantt_excel/export",
                        data: { project_id: menu.projectId },
                    });
                } finally {
                    this.excelUi.unblock();
                }
                return;
            }
            if (action.excel === "import") {
                return this.excelActionService.doAction("linkdot_project_gantt_excel.linkdot_gantt_excel_import_action", {
                    additionalContext: { default_project_id: menu.projectId },
                    onClose: () => this.model.reload(),
                });
            }
            return;
        }
        return super.onToolbarAction(...arguments);
    },
});

