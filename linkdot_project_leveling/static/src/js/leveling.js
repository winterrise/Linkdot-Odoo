/**
 * "Level..." button of the resource panel (chart of one project): opens the
 * resource leveling proposal, then reloads the chart.
 */
import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";

import { GanttRenderer } from "@linkdot_project_gantt/views/gantt/gantt_renderer";

patch(GanttRenderer.prototype, {
    setup() {
        super.setup(...arguments);
        this.levelingActionService = useService("action");
    },

    async onToolbarAction(action) {
        if (action === "levelResources") {
            const projectId = this.model.data && this.model.data.single_project_id;
            if (!projectId) {
                return;
            }
            return this.levelingActionService.doAction("linkdot_project_leveling.linkdot_gantt_leveling_wizard_action", {
                additionalContext: { default_project_id: projectId },
                onClose: () => this.model.reload(),
            });
        }
        return super.onToolbarAction(...arguments);
    },
});
