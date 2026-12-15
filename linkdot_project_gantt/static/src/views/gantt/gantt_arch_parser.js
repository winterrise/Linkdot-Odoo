import { getActiveActions } from "@web/views/utils";

const SCALES = ["day", "week", "month", "quarter", "year"];

/** Parse <linkdot_gantt string="..." default_scale="week" create="0" edit="0"/> */
export class GanttArchParser {
    parse(xmlDoc) {
        const scale = xmlDoc.getAttribute("default_scale");
        return {
            activeActions: getActiveActions(xmlDoc),
            defaultScale: SCALES.includes(scale) ? scale : null,
            string: xmlDoc.getAttribute("string") || "",
        };
    }
}
