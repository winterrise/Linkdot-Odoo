from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    # 勾選後登入頁只留 OAuth 按鈕；管理者仍可用 /web/login?password_login=1 以密碼登入
    linkdot_oauth_only = fields.Boolean(
        string="OAuth Login Only",
        config_parameter='linkdot_auth_oauth_email.oauth_only',
        help="Hide the login/password form when an OAuth provider is enabled. "
             "Administrators can still use /web/login?password_login=1.")
