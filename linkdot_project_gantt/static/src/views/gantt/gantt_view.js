import { registry } from "@web/core/registry";

import { GanttArchParser } from "./gantt_arch_parser";
import { GanttController } from "./gantt_controller";
import { GanttModel } from "./gantt_model";
import { GanttRenderer } from "./gantt_renderer";

/**
 * Interactive Gantt chart for project tasks ("linkdot_gantt" view type).
 * Community-only implementation: it does not use the Enterprise web_gantt.
 */
export const linkdotGanttView = {
    type: "linkdot_gantt",
    ArchParser: GanttArchParser,
    Controller: GanttController,
    Model: GanttModel,
    Renderer: GanttRenderer,
    searchMenuTypes: ["filter", "favorite"],

    props: (genericProps, view) => {
        const { ArchParser, Model, Renderer } = view;
        return {
            ...genericProps,
            archInfo: new ArchParser().parse(genericProps.arch),
            Model,
            Renderer,
        };
    },
};

registry.category("views").add("linkdot_gantt", linkdotGanttView);
