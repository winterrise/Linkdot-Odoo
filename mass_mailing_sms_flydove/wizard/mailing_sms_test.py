from odoo import models


class MailingSmsTest(models.TransientModel):
    _inherit = 'mailing.sms.test'

    def action_send_sms(self):
        # Odoo 20.0 creates the test sms.sms in the queue and sends them directly,
        # without taking them out of the queue: keep them out of it from the start.
        return super(MailingSmsTest, self.with_context(mass_mailing_sms_flydove_test=True)).action_send_sms()
