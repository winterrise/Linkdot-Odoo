from odoo import fields, models


class SlideChannel(models.Model):
    _inherit = 'slide.channel'

    # 新課程預設只給課程學員看、邀請制，並自動把所有內部使用者（員工）加成學員；
    # 個別課程仍可在「選項」分頁改回公開
    visibility = fields.Selection(default='members')
    enroll = fields.Selection(default='invite')
    enroll_group_ids = fields.Many2many(default=lambda self: self.env.ref('base.group_user'))
