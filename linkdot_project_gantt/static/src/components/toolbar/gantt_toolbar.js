import { Component, useProps } from "@odoo/owl";

import { Dropdown } from "@web/core/dropdown/dropdown";

import { SCALE_NAMES, scaleLabel } from "../../utils/timeline_scale";

/** Toolbar of the Gantt chart: structure, zoom and display actions. */
export class GanttToolbar extends Component {
    static template = "linkdot_project_gantt.GanttToolbar";
    static components = { Dropdown };

    props = useProps();

    get scales() {
        return SCALE_NAMES.map((name) => ({ name, label: scaleLabel(name) }));
    }
}
