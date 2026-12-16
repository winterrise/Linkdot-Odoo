from odoo import api, fields, models

from ..models.project_project import TASK_START


class ProjectTemplateCreateWizard(models.TransientModel):
    _inherit = 'project.template.create.wizard'

    linkdot_template_planned = fields.Boolean(compute='_compute_linkdot_plan')
    linkdot_task_start = fields.Date(
        'Schedule Start', default=fields.Date.context_today,
        help='The first task of the template starts on this day (or the next working day); the other tasks keep '
             'their working days after it and their durations.')
    linkdot_task_finish = fields.Date('Estimated Finish', compute='_compute_linkdot_plan')

    @api.depends('template_id', 'linkdot_task_start')
    def _compute_linkdot_plan(self):
        Project = self.env['project.project']
        for wizard in self:
            template = wizard.template_id
            plan = Project._linkdot_plan_of(template) if template else {}
            wizard.linkdot_template_planned = bool(plan)
            finish = False
            if plan and wizard.linkdot_task_start:
                calendar = template._get_working_calendar()
                shifted = template._linkdot_shifted_plan(plan, calendar, wizard.linkdot_task_start)
                finish = max(dates[1] for dates in shifted.values())
            wizard.linkdot_task_finish = finish

    @api.onchange('date_start')
    def _onchange_date_start_linkdot(self):
        if self.date_start:
            self.linkdot_task_start = self.date_start

    def _create_project_from_template(self):
        if self.linkdot_template_planned and self.linkdot_task_start:
            template = self.template_id
            if self.template_has_dates and not self.date_start:
                # the dates of the project follow its plan, not today
                self.date_start = self.linkdot_task_start
                self.date = self.linkdot_task_start + (template.date - template.date_start)
            self = self.with_context(**{TASK_START: fields.Date.to_string(self.linkdot_task_start)})
        return super(ProjectTemplateCreateWizard, self)._create_project_from_template()
