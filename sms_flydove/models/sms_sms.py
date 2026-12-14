from odoo import models

from ..tools.sms_api import SmsApiFlydove, flydove_enabled


class SmsSms(models.Model):
    _inherit = 'sms.sms'

    def _split_by_api(self):
        # send() and the queue cron pick the provider here; the core yields IAP unconditionally
        if flydove_enabled(self.env):
            yield SmsApiFlydove(self.env), self
        else:
            yield from super()._split_by_api()
