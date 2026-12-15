from datetime import date, timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

ONE_DAY = timedelta(days=1)
LATEST = 'latest'
NONE = 'none'


def _iso(value):
    return fields.Date.to_string(value) if value else False


def working_day_variance(calendar, baseline_day, day):
    """Signed working days from ``baseline_day`` to ``day``: positive when ``day`` is later."""
    if not baseline_day or not day:
        return None
    if day >= baseline_day:
        return calendar.count_working_days(baseline_day + ONE_DAY, day)
    return -calendar.count_working_days(day + ONE_DAY, baseline_day)


class ProjectTask(models.Model):
    _inherit = 'project.task'

    # ------------------------------------------------------------------
    # Services for the Gantt chart
    # ------------------------------------------------------------------
    @api.model
    def linkdot_baseline_create(self, project_id, name):
        """Save a baseline of the project.

        :return: id of the new baseline
        """
        if not isinstance(project_id, int) or isinstance(project_id, bool):
            raise UserError(self.env._('Invalid project.'))
        name = (name or '').strip() if isinstance(name, str) else ''
        if not name:
            raise UserError(self.env._('Give the baseline a name.'))
        project = self.env['project.project'].browse(project_id).exists()
        if not project:
            raise UserError(self.env._('This project no longer exists. Please reload the chart.'))
        project.check_access('read')
        if not project._linkdot_can_baseline():
            raise AccessError(self.env._('Only the administrators of the project can save a baseline.'))
        return self.env['linkdot.project.baseline']._snapshot(project, name[:200]).id

    @api.model
    def linkdot_baseline_delete(self, baseline_id):
        baseline = self.env['linkdot.project.baseline'].sudo().browse(baseline_id).exists()
        if not baseline:
            raise UserError(self.env._('This baseline no longer exists. Please reload the chart.'))
        baseline.project_id.check_access('read')
        if not baseline.project_id._linkdot_can_baseline():
            raise AccessError(self.env._('Only the administrators of the project can delete a baseline.'))
        baseline.unlink()
        return True

    # ------------------------------------------------------------------
    # Gantt data
    # ------------------------------------------------------------------
    @api.model
    def linkdot_gantt_load(self, domain, default_scale=False):
        """Adds the baselines of each project and, for the baseline chosen with the
        context key ``linkdot_baseline`` (``'latest'``, the default, ``'none'`` or a
        baseline id), its dates and the variances on each task row."""
        data = super().linkdot_gantt_load(domain, default_scale=default_scale)
        choice = self.env.context.get('linkdot_baseline', LATEST)
        project_ids = [group['project']['id'] for group in data['groups'] if group['project']]
        projects = self.env['project.project'].browse(project_ids)
        Baseline = self.env['linkdot.project.baseline'].sudo()
        baselines = Baseline.search([('project_id', 'in', project_ids)]) if project_ids else Baseline
        per_project = {}
        for baseline in baselines:  # newest first
            per_project.setdefault(baseline.project_id.id, []).append(baseline)
        extra_dates = []
        for group in data['groups']:
            if not group['project']:
                continue
            project = projects.browse(group['project']['id'])
            own = per_project.get(project.id, [])
            group['project']['baselines'] = [{
                'id': b.id,
                'name': b.name,
                'date': fields.Datetime.to_string(b.create_date),
                'user': b.create_uid.display_name,
            } for b in own]
            group['project']['can_baseline'] = project._linkdot_can_baseline()
            chosen = False
            if choice == LATEST and own:
                chosen = own[0]
            elif isinstance(choice, int) and not isinstance(choice, bool):
                chosen = next((b for b in own if b.id == choice), False)
            group['project']['baseline_id'] = chosen.id if chosen else False
            lines = {}
            if chosen:
                for line in chosen.line_ids:
                    lines[line.task_id.id] = line
            calendar = project._get_working_calendar() if lines else None
            for row in group['rows']:
                line = lines.get(row['id'])
                start = fields.Date.to_date(row['start']) if row['start'] else None
                finish = fields.Date.to_date(row['finish']) if row['finish'] else None
                if not line:
                    row.update(baseline_start=False, baseline_finish=False, baseline_duration=False,
                               start_variance=None, finish_variance=None, in_baseline=False)
                    continue
                extra_dates.extend(d for d in (line.start, line.finish) if d)
                row.update(
                    baseline_start=_iso(line.start),
                    baseline_finish=_iso(line.finish),
                    baseline_duration=line.duration if line.start else False,
                    start_variance=working_day_variance(calendar, line.start, start),
                    finish_variance=working_day_variance(calendar, line.finish, finish),
                    in_baseline=True,
                )
        for group in data['groups']:
            if not group['project']:
                for row in group['rows']:
                    row.update(baseline_start=False, baseline_finish=False, baseline_duration=False,
                               start_variance=None, finish_variance=None, in_baseline=False)
        self._linkdot_extend_range(data, extra_dates)
        return data

    @api.model
    def _linkdot_extend_range(self, data, days):
        """Widen the timeline when baseline dates fall outside of it."""
        if not days:
            return
        start = fields.Date.to_date(data['range']['start'])
        end = fields.Date.to_date(data['range']['end'])
        low, high = min(days), max(days)
        if low >= start and high <= end:
            return
        start = min(start, date(low.year - 1, 1, 1))
        end = max(end, date(high.year + 1, 12, 31))
        single = self.env['project.project'].browse(data.get('single_project_id') or [])
        calendar = single._get_working_calendar()
        data['range'] = {'start': _iso(start), 'end': _iso(end)}
        data['non_working_days'] = [_iso(day) for day in calendar.non_working_days(start, end)]
