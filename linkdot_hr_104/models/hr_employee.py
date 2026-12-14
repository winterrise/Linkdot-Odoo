from odoo import fields, models

WORK_STATUS = [
    ('0', 'To Report'),
    ('1', 'Employed'),
    ('2', 'Unpaid Leave'),
    ('3', 'Left'),
]


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    # 104 ids are 64-bit; Odoo Integer is 32-bit, so they are kept as text
    linkdot_hr104_id = fields.Char(
        string="104 Employee ID", copy=False, index='btree_not_null', readonly=True,
        groups='hr.group_hr_user',
        help="Internal employee ID in 104 HRM; set by the 104 sync.")
    linkdot_hr104_emp_no = fields.Char(
        string="104 Employee Number", copy=False, index='btree_not_null', groups='hr.group_hr_user')
    linkdot_hr104_english_name = fields.Char(string="English Name", groups='hr.group_hr_user')
    linkdot_hr104_hire_date = fields.Date(string="Hire Date (104)", groups='hr.group_hr_user')
    linkdot_hr104_work_status = fields.Selection(
        WORK_STATUS, string="Work Status (104)", groups='hr.group_hr_user')
    linkdot_hr104_company_name = fields.Char(string="Company (104)", groups='hr.group_hr_user')

    _linkdot_hr104_id_unique = models.Constraint(
        'unique(linkdot_hr104_id)', 'A 104 employee is imported once.')
