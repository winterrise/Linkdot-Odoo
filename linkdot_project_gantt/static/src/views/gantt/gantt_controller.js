import { Component, signal, t, useProps } from "@odoo/owl";

import { useModel } from "@web/model/model";
import { useSetupAction } from "@web/search/action_hook";
import { CogMenu } from "@web/search/cog_menu/cog_menu";
import { Layout } from "@web/search/layout";
import { SearchBar } from "@web/search/search_bar/search_bar";
import { useSearchBarToggler } from "@web/search/search_bar/search_bar_toggler";
import { standardViewProps } from "@web/views/standard_view_props";
import { ActionHelper } from "@web/views/action_helper";

export class GanttController extends Component {
    static components = { Layout, CogMenu, SearchBar, ActionHelper };
    static template = "linkdot_project_gantt.GanttView";

    props = useProps({
        ...standardViewProps,
        Model: t.function(),
        Renderer: t.function(),
        archInfo: t.object(),
    });

    rootRef = signal.ref();

    setup() {
        const localState = this.props.state || {};
        this.model = useModel(this.props.Model, {
            resModel: this.props.resModel,
            defaultScale: this.props.archInfo.defaultScale,
            collapsed: localState.modelState?.collapsed,
        });
        // UI state kept when coming back to the view (breadcrumbs, view switch)
        this.uiState = { ...(localState.uiState || {}) };
        useSetupAction({
            rootRef: this.rootRef,
            getLocalState: () => ({
                modelState: this.model.exportState(),
                uiState: this.uiState,
            }),
        });
        this.searchBarToggler = useSearchBarToggler();
    }

    openRecord(resId) {
        const activeIds = this.model.rows.filter((r) => r.type === "task").map((r) => r.id);
        this.props.selectRecord(resId, { activeIds });
    }
}
