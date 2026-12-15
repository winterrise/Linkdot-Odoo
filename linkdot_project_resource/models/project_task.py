from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.addons.project.models.project_task import CLOSED_STATES

from ..services import load as load_rules

# safety limits of one request
MAX_USERS = 200
MAX_DAYS = 3 * 366 + 31


class ProjectTask(models.Model):
    _inherit = 'project.task'

    @api.model
    def linkdot_resource_load(self, user_ids, start, end):
        """Workload of ``user_ids`` between ``start`` and ``end`` (inclusive ISO dates).

        The load counts the open, planned tasks of the people in **every**
        project of the allowed companies, readable or not: a task the current
        user cannot read is counted but its name is not given.  Summary tasks
        are left out (their sub-tasks carry the work).

        :return: ``{'users': [{id, name, capacity: {day: hours},
                  load: {day: hours}, tasks: [{id, name, project, hours, days: {day: hours}}],
                  hidden: {day: hours}}]}``
        """
        if not self.env.user._is_internal():
            raise AccessError(self.env._("Only internal users can see the workload of people."))
        if not isinstance(user_ids, (list, tuple)) or not all(isinstance(u, int) for u in user_ids):
            raise UserError(self.env._('Invalid people.'))
        try:
            start = fields.Date.to_date(start)
            end = fields.Date.to_date(end)
        except ValueError:
            start = end = None
        if not start or not end or end < start:
            raise UserError(self.env._('Invalid period.'))
        end = min(end, start + timedelta(days=MAX_DAYS))
        users = self.env['res.users'].sudo().browse(user_ids[:MAX_USERS]).exists().filtered(lambda u: not u.share)
        company_ids = self.env.companies.ids

        result = {
            user.id: {
                'id': user.id,
                'name': user.display_name,
                'capacity': self._linkdot_capacity(user, start, end),
                'load': {},
                'hidden': {},
                'tasks': [],
            }
            for user in users
        }
        if not users:
            return {'users': []}

        Task = self.sudo().with_context(active_test=False)
        tasks = Task.search([
            ('user_ids', 'in', users.ids),
            ('schedule_start', '<=', end),
            ('schedule_finish', '>=', start),
            ('state', 'not in', list(CLOSED_STATES)),
            ('active', '=', True),
            '|', ('company_id', '=', False), ('company_id', 'in', company_ids),
        ])
        # summary tasks: the parents of planned sub-tasks of the same project
        summaries = set()
        children = Task.search([('parent_id', 'in', tasks.ids), ('active', '=', True)])
        for child in children:
            if child.project_id == child.parent_id.project_id:
                summaries.add(child.parent_id.id)
        readable = set(self.browse(tasks.ids)._filtered_access('read').ids)

        calendars = {}
        for task in tasks:
            if task.id in summaries:
                continue
            project = task.project_id
            key = project.id or False
            if key not in calendars:
                calendars[key] = (
                    project._get_working_calendar(),
                    project._get_schedule_calendar() if project else self.env.company.resource_calendar_id,
                )
            working_calendar, calendar = calendars[key]
            task_start, task_finish = task.schedule_start, task.schedule_finish
            working_days = working_calendar.count_working_days(task_start, task_finish)
            hours = load_rules.task_hours(task.allocated_hours, working_days, calendar.hours_per_day if calendar else 8.0)
            assignees = task.user_ids.filtered(lambda u: not u.share)
            per_day = load_rules.spread(task_start, task_finish, working_calendar.is_working_day, hours, len(assignees))
            per_day = {day: value for day, value in per_day.items() if start <= day <= end}
            if not per_day:
                continue
            days = {fields.Date.to_string(day): round(value, 4) for day, value in per_day.items()}
            for user in assignees:
                entry = result.get(user.id)
                if not entry:
                    continue
                for day, value in days.items():
                    entry['load'][day] = round(entry['load'].get(day, 0.0) + value, 4)
                if task.id in readable:
                    entry['tasks'].append({
                        'id': task.id,
                        'name': task.name,
                        'project': project.display_name if project else '',
                        'hours': round(hours / len(assignees), 2),
                        'days': days,
                    })
                else:
                    for day, value in days.items():
                        entry['hidden'][day] = round(entry['hidden'].get(day, 0.0) + value, 4)
        return {'users': sorted(result.values(), key=lambda u: (u['name'] or '').lower())}

    @api.model
    def _linkdot_capacity(self, user, start, end):
        """``{day: working hours}`` of ``user`` (working schedule minus time off),
        working days only."""
        company = user.company_id if user.company_id in self.env.companies else self.env.company
        resource = user.sudo().resource_ids.filtered(lambda r: r.company_id == company)[:1] \
            or user.sudo().resource_ids[:1]
        calendar = resource.calendar_id if resource else self.env['resource.calendar']
        if not calendar or calendar._is_flexible():
            calendar = company.resource_calendar_id
            resource = self.env['resource.resource']  # no personal schedule: company calendar
        if not calendar:
            return {}
        tz = ZoneInfo((resource.tz if resource else None) or company.tz or 'UTC')
        start_dt = datetime.combine(start, time.min, tzinfo=tz)
        end_dt = datetime.combine(end + timedelta(days=1), time.min, tzinfo=tz)
        if resource:
            intervals = calendar._work_intervals_batch(
                start_dt, end_dt, resources_per_tz=resource._get_resources_per_tz())[resource.id]
        else:
            intervals = calendar._work_intervals_batch(start_dt, end_dt)[False]
        capacity = {}
        for begin, stop, _records in intervals:
            begin, stop = begin.astimezone(tz), stop.astimezone(tz)
            while begin < stop:
                next_midnight = datetime.combine(begin.date() + timedelta(days=1), time.min, tzinfo=tz)
                piece_end = min(stop, next_midnight)
                day = fields.Date.to_string(begin.date())
                capacity[day] = round(capacity.get(day, 0.0) + (piece_end - begin).total_seconds() / 3600, 4)
                begin = piece_end
        return {day: hours for day, hours in capacity.items() if hours > 0}
