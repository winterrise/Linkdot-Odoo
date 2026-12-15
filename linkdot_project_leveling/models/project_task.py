import hashlib
import json
from collections import defaultdict
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from odoo.addons.linkdot_project_dependency.services.dependency_rules import WorkingDayIndex
from odoo.addons.linkdot_project_resource.services import load as load_rules
from odoo.addons.linkdot_project_schedule.services.schedule_rules import FINISH, START
from odoo.addons.project.models.project_task import CLOSED_STATES

from ..services import leveling

MAX_TASKS = 2000
HORIZON_DAYS = 366  # days searched after the last planned finish


class ProjectTask(models.Model):
    _inherit = 'project.task'

    @api.model
    def _linkdot_leveling_plan(self, project, level_from, user_ids=None):
        """Leveling proposal for ``project``: open leaf tasks starting on or after
        ``level_from`` that the user can modify may be moved later.

        :param user_ids: only level the load of these people (default: every
            internal assignee of the tasks that may move)
        :return: ``{'moves': [...], 'unresolved': [ids], 'overloads_before',
                  'overloads_after', 'finish_before', 'finish_after', 'users': [ids],
                  'fingerprint'}``
        """
        project.ensure_one()
        if not project.allow_gantt:
            raise UserError(self.env._('Enable the Gantt chart on the project "%s" to level its resources.',
                                       project.display_name))
        if not self.env.user._is_internal():
            raise AccessError(self.env._('Only internal users can level resources.'))
        project.check_access('read')
        level_from = fields.Date.to_date(level_from)

        Task = self.sudo().with_context(active_test=True)
        all_tasks = Task.search([('project_id', '=', project.id)])
        if len(all_tasks) > MAX_TASKS:
            raise UserError(self.env._('Level at most %s tasks at once.', MAX_TASKS))
        children = defaultdict(list)
        for task in all_tasks:
            if task.parent_id and task.parent_id in all_tasks:
                children[task.parent_id.id].append(task.id)
        leaves = all_tasks.filtered(
            lambda t: not children.get(t.id) and t.schedule_start and t.schedule_finish)
        writable = set(self.browse(leaves.ids)._filtered_access('write').ids)
        movable = leaves.filtered(lambda t: (
            t.id in writable and t.state not in CLOSED_STATES and t.schedule_start >= level_from))

        def leaves_of(task_id):
            if task_id not in children:
                return [task_id]
            return [leaf for child in children[task_id] for leaf in leaves_of(child)]

        leaf_ids = set(leaves.ids)
        links = []
        if project.allow_task_dependencies:
            project_ids = set(all_tasks.ids)
            for pred, succ, link_type, lag in self._dependency_links(all_tasks.ids):
                if pred in project_ids and succ in project_ids:
                    pred_leaves = tuple(i for i in leaves_of(pred) if i in leaf_ids)
                    succ_leaves = tuple(i for i in leaves_of(succ) if i in leaf_ids)
                    if pred_leaves and succ_leaves:
                        links.append((pred_leaves, succ_leaves, link_type, lag))

        assignees = {task.id: task.user_ids.filtered(lambda u: not u.share).ids for task in leaves}
        people = {user for task in movable for user in assignees[task.id]}
        if user_ids:
            people &= set(user_ids)

        working_calendar = project._get_working_calendar()
        schedule_calendar = project._get_schedule_calendar()
        hours_per_day = schedule_calendar.hours_per_day if schedule_calendar else 8.0
        calendar = WorkingDayIndex(working_calendar)
        floats = self._critical_path(project)[0] if project.allow_task_dependencies else {}

        def hours_of(task):
            days = working_calendar.count_working_days(task.schedule_start, task.schedule_finish)
            return load_rules.task_hours(task.allocated_hours, days, hours_per_day)

        def wbs_key(task):
            return tuple(int(part) for part in (task.wbs_code or '0').split('.') if part.isdigit())

        tasks = {}
        movable_ids = set(movable.ids)
        for task in leaves:
            total_float, critical = floats.get(task.id, (None, False))
            tasks[task.id] = {
                'start': task.schedule_start,
                'finish': task.schedule_finish,
                'duration': task.schedule_duration or 1,
                'hours': hours_of(task),
                'users': assignees[task.id],
                'movable': task.id in movable_ids,
                'key': (task.schedule_start, not critical, total_float if total_float is not None else 10 ** 6,
                        -int(task.priority or 0), wbs_key(task), task.id),
            }

        last_finish = max((task.schedule_finish for task in movable), default=level_from)
        horizon_end = max(last_finish, level_from) + timedelta(days=HORIZON_DAYS)
        capacity, background = {}, {}
        if people and movable:
            data = self.linkdot_resource_load(sorted(people), fields.Date.to_string(level_from),
                                              fields.Date.to_string(horizon_end))
            for entry in data['users']:
                user = entry['id']
                capacity[user] = {fields.Date.to_date(d): h for d, h in entry['capacity'].items()}
                user_load = {fields.Date.to_date(d): h for d, h in entry['load'].items()}
                for item in entry['tasks']:
                    if item['id'] in movable_ids:
                        for day, hours in item['days'].items():
                            day = fields.Date.to_date(day)
                            user_load[day] = user_load.get(day, 0.0) - hours
                background[user] = user_load

        placed, reasons, unresolved = leveling.level(tasks, links, calendar, capacity, background, people)

        before = {user: dict(load) for user, load in background.items()}
        after = {user: dict(load) for user, load in background.items()}
        for task_id in movable_ids:
            task = tasks[task_id]
            checked = [user for user in task['users'] if user in people]
            spread = lambda begin, end: load_rules.spread(  # noqa: E731
                begin, end, calendar.is_working_day, task['hours'], len(task['users']))
            leveling.add_load(before, checked, spread(task['start'], task['finish']))
            leveling.add_load(after, checked, spread(*placed[task_id]))

        records = self.browse(list(movable_ids))
        moves = []
        for task in records.sorted(lambda t: (placed[t.id][0], t.id)):
            old = (tasks[task.id]['start'], tasks[task.id]['finish'])
            new = placed[task.id]
            if new == old:
                continue
            moves.append({
                'task_id': task.id,
                'name': task.name,
                'wbs': task.wbs_code or '',
                'users': ', '.join(task.user_ids.mapped('name')),
                'old_start': old[0], 'old_finish': old[1],
                'new_start': new[0], 'new_finish': new[1],
                'shift': calendar.count_working_days(old[0], new[0]) - 1 if new[0] > old[0] else 0,
                'reason': reasons.get(task.id, leveling.RESOURCE),
                'unresolved': task.id in unresolved,
            })
        still = [task_id for task_id in unresolved if task_id not in {m['task_id'] for m in moves}]
        finish_before = max((t['finish'] for t in tasks.values()), default=False)
        finish_after = max((placed[i][1] for i in tasks), default=False)
        fingerprint = hashlib.sha1(json.dumps(
            [[m['task_id'], str(m['old_start']), str(m['new_start']), str(m['new_finish'])] for m in moves]
        ).encode()).hexdigest()
        return {
            'moves': moves,
            'unresolved': sorted(set(still) | {m['task_id'] for m in moves if m['unresolved']}),
            'overloads_before': leveling.overloaded_days(before, capacity, people, level_from, horizon_end),
            'overloads_after': leveling.overloaded_days(after, capacity, people, level_from, horizon_end),
            'finish_before': finish_before,
            'finish_after': finish_after,
            'users': sorted(people),
            'fingerprint': fingerprint,
        }

    @api.model
    def _linkdot_leveling_apply(self, project, level_from, user_ids=None, fingerprint=None):
        """Compute the plan again and write it when it is still the plan shown
        (``fingerprint``).  :return: ``(plan, applied)``"""
        plan = self._linkdot_leveling_plan(project, level_from, user_ids)
        if fingerprint and plan['fingerprint'] != fingerprint:
            return plan, False
        for move in plan['moves']:
            # the successors that are not leveled follow (dependency push)
            self.browse(move['task_id']).with_context(linkdot_schedule_raw=True).write({
                START: move['new_start'], FINISH: move['new_finish']})
        return plan, True
