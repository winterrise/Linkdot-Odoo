from collections import defaultdict

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from ..services import rollup, wbs
from ..services.schedule_rules import DURATION, FINISH, SCHEDULE_FIELDS, START, resolve_schedule

NODE_FIELDS = [
    'parent_id', 'project_id', 'wbs_sequence', 'schedule_start', 'schedule_finish',
    'schedule_duration', 'physical_progress', 'state',
]
# fields the schedule services accept from the Gantt chart
EDITABLE_FIELDS = {START, FINISH, DURATION, 'physical_progress', 'name', 'user_ids'}
# fields that cannot be changed on a summary task (they are rolled up)
ROLLED_UP_FIELDS = {START, FINISH, DURATION, 'physical_progress'}
WBS_STEP = 10


class ProjectTask(models.Model):
    _inherit = 'project.task'

    # ------------------------------------------------------------------
    # Fields
    # ------------------------------------------------------------------
    schedule_start = fields.Date(
        'Planned Start', copy=False, index=True,
        help='First planned working day of the task.')
    schedule_finish = fields.Date(
        'Planned Finish', copy=False, index=True,
        help='Last planned working day of the task (inclusive). Unlike the deadline, this is '
             'the date the work is planned to end; moving the task in the Gantt chart never '
             'changes the deadline.')
    schedule_duration = fields.Integer(
        'Duration', copy=True,
        help='Number of working days between the planned start and the planned finish, both '
             'included, according to the working schedule of the project.')
    physical_progress = fields.Float(
        'Completion (%)', copy=False, aggregator='avg', digits=(5, 2),
        help='Physical percentage of completion of the work, entered by the team (0 to 100). '
             'It is independent from the time spent.')
    wbs_sequence = fields.Integer(
        'WBS Sequence', default=0, copy=True, index=True,
        help='Order of the task among its siblings in the work breakdown structure. '
             'Independent from the kanban order.')
    wbs_code = fields.Char('WBS', compute='_compute_wbs_code', compute_sudo=False)
    is_summary_task = fields.Boolean(
        'Summary Task', compute='_compute_schedule_summary', compute_sudo=False,
        help='The task has sub-tasks in the same project: its schedule and completion are '
             'computed from them.')
    summary_start = fields.Date('Summary Start', compute='_compute_schedule_summary', compute_sudo=False)
    summary_finish = fields.Date('Summary Finish', compute='_compute_schedule_summary', compute_sudo=False)
    summary_duration = fields.Integer('Summary Duration', compute='_compute_schedule_summary', compute_sudo=False)
    summary_progress = fields.Float(
        'Summary Completion (%)', compute='_compute_schedule_summary', compute_sudo=False, digits=(5, 2))
    summary_unscheduled_count = fields.Integer(
        'Unscheduled Sub-tasks', compute='_compute_schedule_summary', compute_sudo=False)
    project_allow_gantt = fields.Boolean(related='project_id.allow_gantt', string='Project Uses Gantt')

    _physical_progress_range = models.Constraint(
        'CHECK(physical_progress >= 0 AND physical_progress <= 100)',
        'The completion percentage must be between 0 and 100.',
    )
    _schedule_duration_positive = models.Constraint(
        'CHECK(schedule_duration >= 0)',
        'The duration cannot be negative.',
    )

    @api.constrains('physical_progress')
    def _check_physical_progress(self):
        for task in self:
            if not 0 <= task.physical_progress <= 100:
                raise ValidationError(self.env._('The completion percentage must be between 0 and 100.'))

    @api.constrains('schedule_start', 'schedule_finish', 'schedule_duration')
    def _check_schedule_dates(self):
        for task in self:
            if bool(task.schedule_start) != bool(task.schedule_finish):
                raise ValidationError(self.env._(
                    'Task "%s": set both the planned start and the planned finish, or neither.', task.name))
            if task.schedule_start and task.schedule_finish < task.schedule_start:
                raise ValidationError(self.env._(
                    'Task "%s": the planned start cannot be after the planned finish.', task.name))
            if task.schedule_start and task.schedule_duration < 1:
                raise ValidationError(self.env._(
                    'Task "%s": a scheduled task lasts at least one working day.', task.name))

    # ------------------------------------------------------------------
    # Tree helpers
    # ------------------------------------------------------------------
    @api.model
    def _schedule_task_domain(self, projects):
        return [('project_id', 'in', projects.ids), ('has_template_ancestor', '=', False)]

    @api.model
    def _schedule_project_nodes(self, projects):
        """Schedule data of all the tasks of ``projects`` readable by the user.

        Uses the access rights of the current user (no sudo): what a user cannot
        read is not part of the tree, so neither the WBS nor the roll-up can
        reveal it.

        :return: ``{project_id: [node, ...]}``
        """
        result = defaultdict(list)
        if not projects:
            return result
        tasks = self.search(self._schedule_task_domain(projects))
        for row in tasks.read(NODE_FIELDS, load=None):
            result[row['project_id']].append({
                'id': row['id'],
                'parent_id': row['parent_id'] or False,
                'wbs_sequence': row['wbs_sequence'],
                'start': row['schedule_start'],
                'finish': row['schedule_finish'],
                'duration': row['schedule_duration'],
                'progress': row['physical_progress'],
                'state': row['state'],
            })
        return result

    @api.model
    def _schedule_project_structure(self, project):
        """``(nodes_by_id, roots, children)`` of the tasks of one project."""
        nodes = self._schedule_project_nodes(project)[project.id]
        roots, children = wbs.build_tree(nodes)
        return {node['id']: node for node in nodes}, roots, children

    # ------------------------------------------------------------------
    # Computes
    # ------------------------------------------------------------------
    @api.depends('parent_id', 'project_id', 'wbs_sequence')
    @api.depends_context('uid')
    def _compute_wbs_code(self):
        nodes_per_project = self._schedule_project_nodes(self.project_id)
        codes = {}
        for nodes in nodes_per_project.values():
            codes.update(wbs.compute_wbs(nodes)[0])
        for task in self:
            task.wbs_code = codes.get(task._origin.id or task.id, False)

    @api.depends('child_ids', 'child_ids.schedule_start', 'child_ids.schedule_finish',
                 'child_ids.schedule_duration', 'child_ids.physical_progress', 'child_ids.state',
                 'schedule_start', 'schedule_finish', 'schedule_duration', 'physical_progress')
    @api.depends_context('uid')
    def _compute_schedule_summary(self):
        projects = self.project_id
        nodes_per_project = self._schedule_project_nodes(projects)
        summaries = {}
        for project in projects:
            nodes = nodes_per_project[project.id]
            _roots, children = wbs.build_tree(nodes)
            calendar = project._get_working_calendar()
            summaries.update(rollup.compute_rollup(
                {node['id']: node for node in nodes}, children, lambda _node_id, c=calendar: c))
        for task in self:
            summary = summaries.get(task._origin.id or task.id)
            if summary:
                task.is_summary_task = True
                task.summary_start = summary['start']
                task.summary_finish = summary['finish']
                task.summary_duration = summary['duration']
                task.summary_progress = summary['progress']
                task.summary_unscheduled_count = summary['unscheduled_count']
            else:
                task.is_summary_task = False
                task.summary_start = task.schedule_start
                task.summary_finish = task.schedule_finish
                task.summary_duration = task.schedule_duration
                task.summary_progress = task.physical_progress
                task.summary_unscheduled_count = 0

    # ------------------------------------------------------------------
    # Schedule consistency (create / write / onchange)
    # ------------------------------------------------------------------
    def _schedule_current_values(self):
        self.ensure_one()
        return {START: self.schedule_start, FINISH: self.schedule_finish, DURATION: self.schedule_duration}

    @api.model
    def _schedule_working_calendar(self, project, cache=None):
        cache = {} if cache is None else cache
        if project.id not in cache:
            cache[project.id] = project._get_working_calendar()
        return cache[project.id]

    @api.model
    def _schedule_project_of_vals(self, vals):
        Project = self.env['project.project']
        if vals.get('project_id'):
            return Project.browse(vals['project_id'])
        if vals.get('parent_id'):
            return self.browse(vals['parent_id']).project_id
        return Project.browse(self.env.context.get('default_project_id') or [])

    @api.model_create_multi
    def create(self, vals_list):
        calendars = {}
        next_sequence = {}
        for vals in vals_list:
            project = self._schedule_project_of_vals(vals)
            if any(field in vals for field in SCHEDULE_FIELDS):
                vals.update(resolve_schedule(
                    self.env, self._schedule_working_calendar(project, calendars), {}, vals))
            if 'wbs_sequence' not in vals and project:
                key = (project.id, vals.get('parent_id') or False)
                if key not in next_sequence:
                    next_sequence[key] = self._schedule_max_sequence(project, key[1])
                next_sequence[key] += WBS_STEP
                vals['wbs_sequence'] = next_sequence[key]
        return super().create(vals_list)

    @api.model
    def _schedule_max_sequence(self, project, parent_id):
        domain = [('project_id', '=', project.id), ('parent_id', '=', parent_id)]
        [[maximum]] = self.sudo()._read_group(domain, aggregates=['wbs_sequence:max'])
        return maximum or 0

    def write(self, vals):
        if self.env.context.get('linkdot_schedule_raw') or not any(field in vals for field in SCHEDULE_FIELDS):
            return super().write(vals)
        calendars = {}
        groups = defaultdict(lambda: self.browse())
        for task in self:
            calendar = self._schedule_working_calendar(task.project_id, calendars)
            resolved = resolve_schedule(self.env, calendar, task._schedule_current_values(), vals)
            groups[(resolved[START], resolved[FINISH], resolved[DURATION])] |= task
        for (start, finish, duration), tasks in groups.items():
            super(ProjectTask, tasks).write({**vals, START: start, FINISH: finish, DURATION: duration})
        return True

    def _schedule_onchange(self, field_name):
        for task in self:
            calendar = task.project_id._get_working_calendar()
            current = task._schedule_current_values()
            try:
                resolved = resolve_schedule(self.env, calendar, current, {field_name: task[field_name]})
            except ValidationError as error:
                origin = task._origin
                task[field_name] = origin[field_name] if origin else False
                return {'warning': {'title': self.env._('Invalid schedule'), 'message': error.args[0]}}
            task.update(resolved)
        return None

    @api.onchange('schedule_start')
    def _onchange_schedule_start(self):
        return self._schedule_onchange(START)

    @api.onchange('schedule_finish')
    def _onchange_schedule_finish(self):
        return self._schedule_onchange(FINISH)

    @api.onchange('schedule_duration')
    def _onchange_schedule_duration(self):
        return self._schedule_onchange(DURATION)

    # ------------------------------------------------------------------
    # Batch update service (used by the Gantt chart)
    # ------------------------------------------------------------------
    def _schedule_check_gantt_enabled(self):
        for project in self.project_id:
            if not project.allow_gantt:
                raise UserError(self.env._(
                    'The Gantt chart is not enabled on the project "%s": its schedule cannot be '
                    'changed from the Gantt chart.', project.display_name))
        if any(not task.project_id for task in self):
            raise UserError(self.env._('Private tasks cannot be scheduled from the Gantt chart.'))

    def _schedule_check_not_stale(self, write_dates):
        """Refuse to overwrite a task changed by someone else since it was loaded."""
        for task in self:
            expected = write_dates.get(task.id)
            if expected and fields.Datetime.to_string(task.write_date) != expected:
                raise UserError(self.env._(
                    'The task "%s" was modified by someone else in the meantime. '
                    'The chart has been reloaded, please apply your change again.', task.display_name))

    @api.model
    def linkdot_schedule_apply(self, updates):
        """Apply a batch of changes atomically.

        :param list updates: ``[{'id': int, 'values': dict, 'write_date': str|None}]``.
            ``values`` may contain the planned dates, the duration, the
            completion, the name and ``user_ids`` (list of user ids).
        :return: the ids of the updated tasks
        :raise UserError/AccessError/ValidationError: nothing is written
        """
        if not isinstance(updates, list) or not updates:
            raise UserError(self.env._('Nothing to update.'))
        ids = []
        for update in updates:
            if not isinstance(update, dict) or not isinstance(update.get('id'), int):
                raise UserError(self.env._('Invalid update request.'))
            ids.append(update['id'])
        tasks = self.browse(ids).exists()
        if len(tasks) != len(set(ids)):
            raise UserError(self.env._('Some tasks no longer exist. Please reload the chart.'))
        tasks.check_access('write')
        tasks._schedule_check_gantt_enabled()
        tasks._schedule_check_not_stale({u['id']: u.get('write_date') for u in updates})
        summary_ids = {task.id for task in tasks if task.is_summary_task}
        with self.env.cr.savepoint():
            for update in updates:
                values = dict(update.get('values') or {})
                unknown = set(values) - EDITABLE_FIELDS
                if unknown:
                    raise UserError(self.env._('These fields cannot be changed from the Gantt chart: %s',
                                               ', '.join(sorted(unknown))))
                if update['id'] in summary_ids and ROLLED_UP_FIELDS & set(values):
                    raise UserError(self.env._(
                        'The schedule and completion of a summary task are computed from its '
                        'sub-tasks and cannot be changed directly.'))
                for date_field in (START, FINISH):
                    if values.get(date_field):
                        values[date_field] = fields.Date.to_date(values[date_field])
                if 'user_ids' in values:
                    user_ids = values['user_ids'] or []
                    if not all(isinstance(uid, int) for uid in user_ids):
                        raise UserError(self.env._('Invalid assignees.'))
                    values['user_ids'] = [fields.Command.set(user_ids)]
                if 'name' in values and not (values['name'] or '').strip():
                    raise UserError(self.env._('The task name cannot be empty.'))
                self.browse(update['id']).write(values)
        return tasks.ids

    # ------------------------------------------------------------------
    # Hierarchy service (WBS)
    # ------------------------------------------------------------------
    def _schedule_renumber(self, ordered_ids, nodes):
        """Give ``ordered_ids`` consecutive wbs sequences, writing only what changes."""
        for task_id, sequence in wbs.renumber(ordered_ids, WBS_STEP).items():
            if nodes[task_id]['wbs_sequence'] != sequence:
                self.browse(task_id).write({'wbs_sequence': sequence})
                nodes[task_id]['wbs_sequence'] = sequence

    def linkdot_schedule_move(self, action, target_id=False, write_date=False):
        """Move this task in the WBS of its project.

        :param str action: ``indent``, ``outdent``, ``up``, ``down``, ``before``,
            ``after`` (relative to ``target_id``) or ``child`` (last child of
            ``target_id``)
        :param int target_id: reference task for ``before``, ``after`` and ``child``
        :param str write_date: write date of the task when it was loaded
        """
        self.ensure_one()
        task = self
        task.check_access('write')
        task._schedule_check_gantt_enabled()
        if write_date:
            task._schedule_check_not_stale({task.id: write_date})
        nodes, roots, children = self._schedule_project_structure(task.project_id)
        if task.id not in nodes:
            raise UserError(self.env._('This task cannot be moved.'))

        def parent_of(task_id):
            parent = nodes[task_id]['parent_id']
            return parent if parent in nodes else False

        def siblings_of(task_id):
            parent = parent_of(task_id)
            return list(children[parent]) if parent else list(roots)

        target = False
        if action in ('before', 'after', 'child'):
            if not target_id or target_id not in nodes:
                raise UserError(self.env._('Tasks can only be moved within the same project.'))
            if target_id == task.id or target_id in wbs.descendants(children, task.id):
                raise UserError(self.env._('A task cannot be moved under itself or one of its sub-tasks.'))
            target = target_id

        siblings = siblings_of(task.id)
        position = siblings.index(task.id)
        new_parent = parent_of(task.id)
        if action == 'indent':
            if position == 0:
                raise UserError(self.env._('There is no task above at the same level to indent under.'))
            new_parent = siblings[position - 1]
            new_siblings = [kid for kid in children[new_parent] if kid != task.id] + [task.id]
        elif action == 'outdent':
            old_parent = parent_of(task.id)
            if not old_parent:
                raise UserError(self.env._('This task is already at the top level.'))
            new_parent = parent_of(old_parent)
            new_siblings = [kid for kid in siblings_of(old_parent) if kid != task.id]
            new_siblings.insert(new_siblings.index(old_parent) + 1, task.id)
        elif action in ('up', 'down'):
            offset = -1 if action == 'up' else 1
            if not 0 <= position + offset < len(siblings):
                raise UserError(self.env._('The task cannot be moved further.'))
            new_siblings = list(siblings)
            new_siblings[position], new_siblings[position + offset] = siblings[position + offset], task.id
        elif action in ('before', 'after'):
            new_parent = parent_of(target)
            new_siblings = [kid for kid in siblings_of(target) if kid != task.id]
            index = new_siblings.index(target) + (1 if action == 'after' else 0)
            new_siblings.insert(index, task.id)
        elif action == 'child':
            new_parent = target
            new_siblings = [kid for kid in children[target] if kid != task.id] + [task.id]
        else:
            raise UserError(self.env._('Unknown move.'))

        with self.env.cr.savepoint():
            if (new_parent or False) != parent_of(task.id):
                task.write({'parent_id': new_parent or False})
            self._schedule_renumber(new_siblings, nodes)
        return True

    @api.model
    def linkdot_schedule_create(self, project_id, name, parent_id=False, after_id=False):
        """Create a task in the WBS of a project.

        :param int parent_id: parent task (False: top level)
        :param int after_id: sibling after which to insert (False: last)
        :return: id of the new task
        """
        project = self.env['project.project'].browse(project_id).exists()
        if not project:
            raise UserError(self.env._('The project no longer exists.'))
        if not project.allow_gantt:
            raise UserError(self.env._(
                'The Gantt chart is not enabled on the project "%s".', project.display_name))
        name = (name or '').strip()
        if not name:
            raise UserError(self.env._('The task name cannot be empty.'))
        with self.env.cr.savepoint():
            parent = self.browse(parent_id).exists() if parent_id else self.browse()
            if parent and parent.project_id != project:
                raise UserError(self.env._('Tasks can only be moved within the same project.'))
            task = self.create({'name': name, 'project_id': project.id, 'parent_id': parent.id or False})
            if after_id:
                task.linkdot_schedule_move('after', after_id)
        return task.id

    # ------------------------------------------------------------------
    # Project calendar change
    # ------------------------------------------------------------------
    def _schedule_recompute_durations(self):
        """Keep the planned dates, recompute the durations (e.g. after a calendar change)."""
        for task in self.filtered('schedule_start'):
            task.write({START: task.schedule_start, FINISH: task.schedule_finish})
