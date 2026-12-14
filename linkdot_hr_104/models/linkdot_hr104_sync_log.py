from odoo import fields, models


class LinkdotHr104SyncLog(models.Model):
    _name = 'linkdot.hr104.sync.log'
    _description = '104 HRM Sync Log'
    _order = 'id desc'
    _rec_name = 'date'

    date = fields.Datetime(default=fields.Datetime.now, required=True, readonly=True)
    user_id = fields.Many2one('res.users', string="Run By", default=lambda self: self.env.user, readonly=True)
    state = fields.Selection([
        ('done', 'Done'),
        ('warning', 'Done with Warnings'),
        ('failed', 'Failed'),
    ], required=True, readonly=True)
    employees_fetched = fields.Integer(string="Employees in 104", readonly=True)
    employees_created = fields.Integer(readonly=True)
    employees_updated = fields.Integer(readonly=True)
    employees_archived = fields.Integer(readonly=True)
    departments_created = fields.Integer(readonly=True)
    departments_updated = fields.Integer(readonly=True)
    users_created = fields.Integer(readonly=True)
    users_linked = fields.Integer(string="Users Linked", readonly=True)
    users_archived = fields.Integer(readonly=True)
    users_reactivated = fields.Integer(readonly=True)
    message = fields.Text(readonly=True)
