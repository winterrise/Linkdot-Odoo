from odoo import api, models


class SmsSms(models.Model):
    _inherit = 'sms.sms'

    @api.model_create_multi
    def create(self, vals_list):
        if self.env.context.get('mass_mailing_sms_flydove_test'):
            # The test button sends these itself through the provider API; queued as
            # "outgoing" they would be sent a second time by the SMS queue cron.
            for vals in vals_list:
                vals['to_delete'] = True
        return super().create(vals_list)
