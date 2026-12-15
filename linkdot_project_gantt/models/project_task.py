from datetime import date, timedelta

from odoo import api, fields, models
from odoo.addons.linkdot_project_schedule.services import rollup, wbs
from odoo.addons.project.models.project_task import CLOSED_STATES

# safety limit of the tasks matching the search that the chart loads at once
GANTT_TASK_LIMIT = 5000

ROW_SPEC = {
    'name': {},
    'project_id': {'fields': {'display_name': {}}},
    'parent_id': {'fields': {}},
    'user_ids': {'fields': {'display_name': {}}},
    'stage_id': {'fields': {'display_name': {}}},
    'tag_ids': {'fields': {'display_name': {}, 'color': {}}},
    'milestone_id': {'fields': {'display_name': {}}},
    'priority': {},
    'state': {},
    'date_deadline': {},
    'write_date': {},
    'schedule_start': {},
    'schedule_finish': {},
    'schedule_duration': {},
    'physical_progress': {},
}


def _iso(value):
    return fields.Date.to_string(value) if value else False


class ProjectTask(models.Model):
    _inherit = 'project.task'

    @api.model
    def linkdot_gantt_load(self, domain, default_scale=False):
        """Everything the Gantt view needs, in one call.

        * the tasks matching ``domain`` (the search of the view), plus their
          readable ancestors so that the structure stays visible -- those are
          flagged ``context_only``;
        * per project: WBS codes and summary roll-ups computed on **all** the
          readable tasks of the project, so a filter never renumbers the WBS
          nor rolls up a partial set of sub-tasks;
        * milestones, non-working days, the date range of the timeline and the
          permissions of the user.

        Every read goes through the access rights of the current user.
        """
        matched = self.search(domain, limit=GANTT_TASK_LIMIT + 1)
        truncated = len(matched) > GANTT_TASK_LIMIT
        matched = matched[:GANTT_TASK_LIMIT]
        projects = matched.project_id
        Project = self.env['project.project']
        today = fields.Date.context_today(self)

        nodes_per_project = self._schedule_project_nodes(projects)
        structure = {}
        display_ids = set(matched.ids)
        for project in projects:
            nodes = nodes_per_project[project.id]
            by_id = {node['id']: node for node in nodes}
            codes, order, depth = wbs.compute_wbs(nodes)
            _roots, children = wbs.build_tree(nodes)
            calendar = project._get_working_calendar()
            summaries = rollup.compute_rollup(by_id, children, lambda _node_id, c=calendar: c)
            structure[project.id] = (by_id, codes, order, depth, children, summaries)
            # keep the ancestors of the matched tasks
            for task_id in list(display_ids & by_id.keys()):
                parent = by_id[task_id]['parent_id']
                while parent and parent in by_id and parent not in display_ids:
                    display_ids.add(parent)
                    parent = by_id[parent]['parent_id']

        displayed = self.browse(display_ids)
        rows_data = {row['id']: row for row in displayed.web_read(ROW_SPEC)}
        writable = set(displayed._filtered_access('write').ids)
        matched_ids = set(matched.ids)

        def make_row(task_id, project_id):
            data = rows_data[task_id]
            by_id, codes, _order, depth, children, summaries = structure.get(
                project_id, ({}, {}, [], {}, {}, {}))
            summary = summaries.get(task_id)
            parent_id = by_id.get(task_id, {}).get('parent_id')
            start = data['schedule_start']
            finish = data['schedule_finish']
            duration = data['schedule_duration']
            progress = data['physical_progress']
            if summary:
                start, finish = _iso(summary['start']), _iso(summary['finish'])
                duration, progress = summary['duration'], summary['progress']
            deadline = False
            if data['date_deadline']:
                deadline = fields.Datetime.context_timestamp(
                    self, fields.Datetime.to_datetime(data['date_deadline'])).date()
            is_closed = data['state'] in CLOSED_STATES
            finish_date = fields.Date.to_date(finish) if finish else None
            return {
                'id': task_id,
                'name': data['name'],
                'wbs': codes.get(task_id, ''),
                'depth': depth.get(task_id, 0),
                'parent_id': parent_id if parent_id in by_id else False,
                'has_children': bool(children.get(task_id)),
                'is_summary': bool(summary),
                'context_only': task_id not in matched_ids,
                'start': start or False,
                'finish': finish or False,
                'duration': duration or 0,
                'progress': progress or 0.0,
                'unscheduled_children': summary['unscheduled_count'] if summary else 0,
                'user_ids': [[user['id'], user['display_name']] for user in data['user_ids']],
                'stage': data['stage_id'] and data['stage_id']['display_name'] or '',
                'tags': [[tag['id'], tag['display_name'], tag['color']] for tag in data['tag_ids']],
                'milestone': data['milestone_id'] and data['milestone_id']['display_name'] or '',
                'priority': data['priority'],
                'state': data['state'],
                'is_closed': is_closed,
                'is_done': data['state'] == '1_done' or (progress or 0) >= 100,
                'overdue': bool(not is_closed and finish_date and finish_date < today and (progress or 0) < 100),
                'deadline': _iso(deadline),
                'deadline_passed': bool(deadline and not is_closed and deadline < today),
                'write_date': fields.Datetime.to_string(fields.Datetime.to_datetime(data['write_date'])),
                'can_write': task_id in writable,
            }

        groups = []
        dates = [today]
        milestone_group = self.env.user.has_group('project.group_project_milestone')
        milestones_per_project = {}
        if milestone_group and projects:
            for milestone in self.env['project.milestone'].search_read(
                    [('project_id', 'in', projects.filtered('allow_milestones').ids)],
                    ['name', 'deadline', 'is_reached', 'project_id'], order='deadline, id', load=None):
                milestones_per_project.setdefault(milestone['project_id'], []).append({
                    'id': milestone['id'],
                    'name': milestone['name'],
                    'deadline': _iso(milestone['deadline']),
                    'is_reached': milestone['is_reached'],
                })
                if milestone['deadline']:
                    dates.append(milestone['deadline'])

        for project in projects.sorted(lambda p: (p.sequence, p.name or '', p.id)):
            _by_id, _codes, order, *_rest = structure[project.id]
            rows = [make_row(task_id, project.id) for task_id in order if task_id in display_ids]
            dates.extend(d for d in (project.date_start, project.date) if d)
            groups.append({
                'project': {
                    'id': project.id,
                    'name': project.display_name,
                    'allow_gantt': project.allow_gantt,
                    'default_scale': project.gantt_default_scale,
                    'allow_milestones': project.allow_milestones,
                },
                'rows': rows,
                'milestones': milestones_per_project.get(project.id, []),
            })
        private = matched.filtered(lambda t: not t.project_id)
        if private:
            groups.append({
                'project': False,
                'rows': [make_row(task.id, False) for task in private],
                'milestones': [],
            })

        for group in groups:
            for row in group['rows']:
                dates.extend(fields.Date.to_date(row[key]) for key in ('start', 'finish', 'deadline') if row[key])

        dates = [fields.Date.to_date(d) for d in dates]
        range_start = date(min(dates).year - 1, 1, 1)
        range_end = date(max(dates).year + 1, 12, 31)

        single = projects if len(projects) == 1 else Project
        calendar_project = single
        working_calendar = calendar_project._get_working_calendar()
        non_working = working_calendar.non_working_days(range_start, range_end)

        scale = (single.gantt_default_scale if single else False) or default_scale or 'week'
        return {
            'today': _iso(today),
            'range': {'start': _iso(range_start), 'end': _iso(range_end)},
            'non_working_days': [_iso(day) for day in non_working],
            'default_scale': scale,
            'groups': groups,
            'truncated': truncated,
            'limit': GANTT_TASK_LIMIT,
            'can_create': bool(single and single.allow_gantt and self.has_access('create')),
            'single_project_id': single.id if single else False,
        }

    @api.model
    def linkdot_gantt_users(self, search='', limit=50):
        """Internal users that can be assigned, for the assignee editor of the chart."""
        users = self.env['res.users'].search(
            [('share', '=', False), ('name', 'ilike', search or '')], limit=limit, order='name')
        return [[user.id, user.display_name] for user in users]
