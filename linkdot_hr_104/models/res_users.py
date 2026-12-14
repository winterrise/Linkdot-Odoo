from odoo import fields, models


class ResUsers(models.Model):
    _inherit = 'res.users'

    # Set when the 104 sync archives the user of an employee who left, so that the sync
    # reactivates only users it archived itself (a rehired employee), never users an
    # administrator archived on purpose.
    linkdot_hr104_archived = fields.Boolean(string="Archived by 104 Sync", copy=False, groups='base.group_system')
