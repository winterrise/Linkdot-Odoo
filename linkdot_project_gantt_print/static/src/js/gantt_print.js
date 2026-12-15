/**
 * "PDF" button of the Gantt toolbar: opens the print options with the search
 * of the chart (and the baseline shown, when the baseline module is installed).
 */
import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";

import { GanttRenderer } from "@linkdot_project_gantt/views/gantt/gantt_renderer";

patch(GanttRenderer.prototype, {
    setup() {
        super.setup(...arguments);
        this.printActionService = useService("action");
    },

    async onToolbarAction(action) {
        if (action === "printPdf") {
            const model = this.model;
            return this.printActionService.doAction("linkdot_project_gantt_print.linkdot_gantt_print_wizard_action", {
                additionalContext: {
                    linkdot_print_domain: JSON.stringify(model.searchParams.domain || []),
                    linkdot_print_project_id: (model.data && model.data.single_project_id) || false,
                    linkdot_baseline: model.baselineChoice || "latest",
                },
            });
        }
        return super.onToolbarAction(...arguments);
    },
});
