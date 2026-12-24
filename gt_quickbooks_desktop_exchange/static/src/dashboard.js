import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";

export class ExchangeDashboard extends Component {
    static template = "gt_quickbooks_desktop_exchange.Dashboard";
    props = useProps({ ...standardActionServiceProps });

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = proxy({ data: {}, start: "", end: "", busy: false });
        onWillStart(() => this.load());
    }

    async load(company = this.state.data.company, connection = this.state.data.connection) {
        this.state.busy = true;
        try {
            this.state.data = await this.orm.call("gt.qbd.connection", "dashboard", [
                company || false, connection || false, this.state.start, this.state.end,
            ]);
        } finally {
            this.state.busy = false;
        }
    }

    changeDate(field, event) {
        this.state[field] = event.target.value;
    }

    open(card) {
        return this.action.doAction({
            type: "ir.actions.act_window", name: card.title, res_model: card.model,
            domain: card.domain, views: [[false, "list"], [false, "form"]],
        });
    }

    investigate(id) {
        return this.action.doAction({
            type: "ir.actions.act_window", name: "Review exception",
            res_model: "gt.qbd.exception", res_id: id, views: [[false, "form"]],
        });
    }
}
registry.category("actions").add("gt_qbd.dashboard", ExchangeDashboard);
