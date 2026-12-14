from odoo import fields, models


class HrDepartment(models.Model):
    _inherit = 'hr.department'

    linkdot_hr104_id = fields.Integer(
        string="104 Department ID", copy=False, index='btree_not_null', readonly=True,
        groups='hr.group_hr_user',
        help="Department ID in 104 HRM; set by the 104 sync.")

    _linkdot_hr104_id_unique = models.Constraint(
        'unique(linkdot_hr104_id, company_id)', 'A 104 department is imported once per company.')
