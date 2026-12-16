from odoo import api, fields, models

from odoo.addons.linkdot_project_schedule.services.schedule_rules import DURATION, FINISH, START

# context keys
COPY_MAPPING = 'linkdot_copy_mapping'
TASK_START = 'linkdot_template_task_start'
NO_PUSH = 'linkdot_dependency_no_push'


class ProjectProject(models.Model):
    _inherit = 'project.project'

    def copy(self, default=None):
        mapping = {}
        new_projects = super(ProjectProject, self.with_context(**{COPY_MAPPING: mapping})).copy(default=default)
        from_template = self.env.context.get('copy_from_template') and not self.env.context.get('convert_to_template')
        for old_project, new_project in zip(self, new_projects):
            old_ids = set(self.env['project.task'].with_context(active_test=False).sudo().search(
                [('project_id', '=', old_project.id)]).ids)
            pairs = {old: new for old, new in mapping.items() if old in old_ids}
            if not pairs:
                continue
            task_start = None
            if from_template:
                task_start = fields.Date.to_date(self.env.context.get(TASK_START)) \
                    or new_project.date_start or fields.Date.context_today(self)
            new_project._linkdot_copy_plan(old_project, pairs, task_start)
        return new_projects

    # ------------------------------------------------------------------
    @api.model
    def _linkdot_plan_of(self, project):
        """``{task_id: (start, finish, duration)}`` of the planned tasks of ``project``."""
        tasks = self.env['project.task'].with_context(active_test=False).sudo().search([
            ('project_id', '=', project.id), ('schedule_start', '!=', False)])
        return {task.id: (task.schedule_start, task.schedule_finish, task.schedule_duration) for task in tasks}

    def _linkdot_shifted_plan(self, plan, source_calendar, task_start):
        """``plan`` moved so that its earliest start falls on ``task_start`` (next
        working day of ``self``'s calendar), keeping the working-day offsets of
        ``source_calendar`` and the durations.  ``task_start=None`` keeps the dates."""
        if not plan or not task_start:
            return dict(plan)
        calendar = self._get_working_calendar()
        origin = min(start for start, _finish, _duration in plan.values())
        first = calendar.next_working_day(task_start)
        result = {}
        for key, (start, finish, duration) in plan.items():
            offset = max(source_calendar.count_working_days(origin, start) - 1, 0) \
                if source_calendar.is_working_day(start) else source_calendar.count_working_days(origin, start)
            duration = duration or max(source_calendar.count_working_days(start, finish), 1)
            new_start = calendar.add_working_days(first, offset + 1)
            result[key] = (new_start, calendar.add_working_days(new_start, duration), duration)
        return result

    def _linkdot_copy_plan(self, source, pairs, task_start=None):
        """Give the copies of the tasks of ``source`` (``pairs``: original id ->
        copy id) the plan of their originals (moved to ``task_start``), and the
        types and lags of their dependencies."""
        self.ensure_one()
        plan = self._linkdot_plan_of(source)
        plan = {task_id: dates for task_id, dates in plan.items() if task_id in pairs}
        shifted = self._linkdot_shifted_plan(plan, source._get_working_calendar(), task_start)
        Task = self.env['project.task'].sudo().with_context(linkdot_schedule_raw=True, **{NO_PUSH: True})
        for original, (start, finish, duration) in shifted.items():
            Task.browse(pairs[original]).write({START: start, FINISH: finish, DURATION: duration})
        if 'linkdot.task.dependency' in self.env:
            details = self.env['linkdot.task.dependency'].sudo().search([
                ('task_id', 'in', list(pairs)), ('depends_on_id', 'in', list(pairs))])
            for detail in details:
                successor = Task.browse(pairs[detail.task_id.id])
                predecessor = Task.browse(pairs[detail.depends_on_id.id])
                if predecessor in successor.depend_on_ids:
                    Task._dependency_set_details(predecessor, successor, detail.link_type, detail.lag)
