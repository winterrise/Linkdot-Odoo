from odoo import fields, models

from .linkdot_hr104_sync import PARAM_API_KEY, PARAM_CREATE_USERS, PARAM_EMAIL_DOMAIN


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    linkdot_hr104_api_key = fields.Char(
        string="104 API Key", config_parameter=PARAM_API_KEY, groups='base.group_system',
        help="ak_oat_<client id>.<client secret>, from 104 企業大師 › 組織 › API 串接管理. "
             "Calls must come from an IP in the key's whitelist.")
    linkdot_hr104_email_domain = fields.Char(
        string="Company Email Domain", config_parameter=PARAM_EMAIL_DOMAIN, groups='base.group_system',
        help="If set, the domain of every company email from 104 is replaced by this one "
             "(e.g. 104 has name@old.org but mail is name@new.org). Leave empty to keep 104's.")
    linkdot_hr104_create_users = fields.Boolean(
        string="Create Users", config_parameter=PARAM_CREATE_USERS, groups='base.group_system',
        help="Give employees who are employed or on leave an internal user (login = company email, "
             "no password: they sign in with Google), and archive the users of employees who left.")

    def _linkdot_hr104_save(self):
        self.ensure_one()
        params = self.env['ir.config_parameter'].sudo()
        params.set_str(PARAM_API_KEY, (self.linkdot_hr104_api_key or '').strip())
        params.set_str(PARAM_EMAIL_DOMAIN, (self.linkdot_hr104_email_domain or '').strip())
        params.set_bool(PARAM_CREATE_USERS, self.linkdot_hr104_create_users)

    def action_linkdot_hr104_test(self):
        self._linkdot_hr104_save()
        companies = self.env['linkdot.hr104.sync'].test_connection()
        names = ', '.join((c.get('name') or '').strip() for c in companies)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'title': self.env._("Connected to 104"),
                'message': self.env._("104 lists %(count)s companies: %(names)s", count=len(companies), names=names),
            },
        }

    def action_linkdot_hr104_sync(self):
        self._linkdot_hr104_save()
        log = self.env['linkdot.hr104.sync'].run()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'linkdot.hr104.sync.log',
            'res_id': log.id,
            'view_mode': 'form',
            'target': 'current',
        }
