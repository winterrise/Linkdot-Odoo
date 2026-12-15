from odoo import api, fields, models

from ..services.working_calendar import WorkingCalendar

GANTT_SCALES = [
    ('day', 'Day'),
    ('week', 'Week'),
    ('month', 'Month'),
    ('quarter', 'Quarter'),
    ('year', 'Year'),
]


class ProjectProject(models.Model):
    _inherit = 'project.project'

    allow_gantt = fields.Boolean(
        'Gantt Chart',
        help='Plan the tasks of this project in the Gantt chart. When disabled, the Gantt chart '
             'only shows the tasks and cannot change their schedule.')
    schedule_calendar_id = fields.Many2one(
        'resource.calendar', string='Scheduling Calendar',
        compute='_compute_schedule_calendar_id', store=True, readonly=False,
        domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]",
        help='Working schedule used to compute task durations. Days without working hours '
             'and company-wide time off are non-working days. Defaults to the company schedule.')
    schedule_duration_unit = fields.Selection(
        [('day', 'Working Days')], string='Duration Unit', default='day', required=True,
        help='Unit of the task durations. Version 1 schedules whole working days.')
    gantt_default_scale = fields.Selection(
        GANTT_SCALES, string='Default Timeline Scale', default='week', required=True)

    @api.depends('company_id')
    def _compute_schedule_calendar_id(self):
        for project in self:
            if not project.schedule_calendar_id or (
                project.schedule_calendar_id.company_id
                and project.company_id
                and project.schedule_calendar_id.company_id != project.company_id
            ):
                project.schedule_calendar_id = (
                    project.company_id.resource_calendar_id or self.env.company.resource_calendar_id
                )

    def write(self, vals):
        old_calendars = {project.id: project._get_schedule_calendar() for project in self} \
            if 'schedule_calendar_id' in vals or 'company_id' in vals else {}
        result = super().write(vals)
        changed = self.filtered(lambda p: p.id in old_calendars and old_calendars[p.id] != p._get_schedule_calendar())
        if changed:
            # keep the planned dates, recount the working days with the new calendar
            self.env['project.task'].search([
                ('project_id', 'in', changed.ids), ('schedule_start', '!=', False),
            ])._schedule_recompute_durations()
        return result

    def _get_schedule_calendar(self):
        """The ``resource.calendar`` used to schedule the tasks of this project."""
        self.ensure_one()
        return (
            self.schedule_calendar_id
            or self.company_id.resource_calendar_id
            or self.env.company.resource_calendar_id
        )

    def _get_working_calendar(self):
        """:class:`WorkingCalendar` of this project (company calendar without project)."""
        if not self:
            return WorkingCalendar(self.env.company.resource_calendar_id, self.env.company.tz)
        return WorkingCalendar(self._get_schedule_calendar(), (self.company_id or self.env.company).tz)
