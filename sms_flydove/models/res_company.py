from odoo import models

from ..tools.sms_api import SmsApiFlydove, flydove_enabled


class ResCompany(models.Model):
    _inherit = 'res.company'

    def _get_sms_api_class(self):
        # used by sms.sms._send without a context API and by the SMS Marketing test button
        if flydove_enabled(self.env):
            return SmsApiFlydove
        return super()._get_sms_api_class()
