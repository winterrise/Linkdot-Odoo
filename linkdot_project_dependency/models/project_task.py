from collections import defaultdict

from odoo import api, fields, models
from odoo.exceptions import UserError

from odoo.addons.linkdot_project_schedule.services.schedule_rules import FINISH, SCHEDULE_FIELDS, START
from odoo.addons.project.models.project_task import CLOSED_STATES

from ..services import dependency_rules
from ..services.dependency_rules import FS, LINK_TYPES

MAX_PUSH_ROUNDS = 50
NO_PUSH = 'linkdot_dependency_no_push'
MAX_LAG = 3650


class ProjectTask(models.Model):
    _inherit = 'project.task'

    # ------------------------------------------------------------------
    # Links (native relation + type/lag)
    # ------------------------------------------------------------------
    @api.model
    def _dependency_links(self, task_ids):
        """``[(pred_id, succ_id, link_type, lag)]`` of the native dependencies touching ``task_ids``.

        Reads the relation as superuser: callers only expose links between tasks
        the user can read.
        """
        if not task_ids:
            return []
        self.env['project.task'].flush_model(['depend_on_ids'])
        self.env['linkdot.task.dependency'].flush_model()
        self.env.cr.execute("""
            SELECT rel.depends_on_id, rel.task_id, COALESCE(d.link_type, %s), COALESCE(d.lag, 0)
              FROM task_dependencies_rel rel
         LEFT JOIN linkdot_task_dependency d
                ON d.task_id = rel.task_id AND d.depends_on_id = rel.depends_on_id
             WHERE rel.task_id = ANY(%s) OR rel.depends_on_id = ANY(%s)
        """, [FS, list(task_ids), list(task_ids)])
        return [tuple(row) for row in self.env.cr.fetchall()]

    @api.model
    def _dependency_cleanup(self):
        """Remove the type/lag rows of the dependencies removed from the native relation."""
        self.env['linkdot.task.dependency'].flush_model()
        self.env.cr.execute("""
            DELETE FROM linkdot_task_dependency d
             WHERE NOT EXISTS (SELECT 1 FROM task_dependencies_rel rel
                                WHERE rel.task_id = d.task_id AND rel.depends_on_id = d.depends_on_id)
        """)
        if self.env.cr.rowcount:
            self.env['linkdot.task.dependency'].invalidate_model()

    def _dependency_active(self):
        """Tasks whose dependencies are scheduled by the Gantt chart."""
        return self.filtered(lambda t: t.project_id.allow_gantt and t.project_id.allow_task_dependencies)

    # ------------------------------------------------------------------
    # Pushing the successors
    # ------------------------------------------------------------------
    def _dependency_dates(self):
        """Current planned dates; summary tasks use the roll-up of their sub-tasks."""
        result = {}
        for task in self:
            if task.is_summary_task:
                result[task.id] = (task.summary_start or None, task.summary_finish or None,
                                   task.summary_duration or 0)
            else:
                result[task.id] = (task.schedule_start or None, task.schedule_finish or None,
                                   task.schedule_duration or 0)
        return result

    def _dependency_push(self):
        """Move later the tasks after ``self`` that no longer respect their links.

        Runs again when a moved task changes the roll-up of a summary task that is
        itself a predecessor.  Writes with the access rights of the user: a task
        that would have to move but cannot be modified raises an error and the
        whole change is rolled back.
        :return: the moved tasks
        """
        moved = self.browse()
        changed = set(self.ids)
        calendars = {}
        Task = self.sudo()
        for _round in range(MAX_PUSH_ROUNDS):
            if not changed:
                break
            # a change of dates also changes the roll-up of the ancestors
            for task in Task.browse(list(changed)):
                parent = task.parent_id
                while parent:
                    changed.add(parent.id)
                    parent = parent.parent_id
            links = []
            # follow the chain downstream to know every task involved
            involved = set(changed)
            frontier = set(changed)
            while frontier:
                links_here = self._dependency_links(frontier)
                new = {succ for pred, succ, _t, _l in links_here if pred in frontier} - involved
                links.extend(links_here)
                involved |= new
                frontier = new
            links = list(set(links))
            involved |= {pred for pred, _s, _t, _l in links}
            tasks = Task.browse(list(involved))
            tasks.invalidate_recordset()
            dates = tasks._dependency_dates()
            active = set(tasks._dependency_active().ids)
            nodes = {}
            for task in tasks:
                start, finish, duration = dates[task.id]
                nodes[task.id] = {
                    'start': start, 'finish': finish, 'duration': duration,
                    'movable': (task.id in active and not task.is_summary_task
                                and task.state not in CLOSED_STATES),
                }

            def calendar_for(task_id):
                project = Task.browse(task_id).project_id
                if project.id not in calendars:
                    calendars[project.id] = project._get_working_calendar()
                return calendars[project.id]

            moves = dependency_rules.push_successors(nodes, links, changed, calendar_for)
            if not moves:
                break
            to_move = self.browse(list(moves))
            forbidden = to_move - to_move._filtered_access('write')
            if forbidden:
                raise UserError(self.env._(
                    'This change would move the dependent task "%s", which you are not allowed to modify.',
                    forbidden[0].sudo().display_name))
            # group the tasks moved to the same dates
            groups = defaultdict(list)
            for task_id, (start, finish) in moves.items():
                groups[(start, finish)].append(task_id)
            for (start, finish), ids in groups.items():
                self.browse(ids).with_context(linkdot_schedule_raw=True, **{NO_PUSH: True}).write(
                    {START: start, FINISH: finish})
            moved |= to_move
            changed = set(moves)
        return moved

    # ------------------------------------------------------------------
    # ORM hooks
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        tasks = super().create(vals_list)
        if not self.env.context.get(NO_PUSH):
            with_links = tasks.filtered('depend_on_ids')
            if with_links:
                (with_links.depend_on_ids | tasks.filtered(lambda t: t.dependent_ids))._dependency_push()
        return tasks

    def write(self, vals):
        links_changed = 'depend_on_ids' in vals or 'dependent_ids' in vals
        predecessors_before = self.depend_on_ids if 'depend_on_ids' in vals else self.browse()
        result = super().write(vals)
        if links_changed:
            self._dependency_cleanup()
        if self.env.context.get(NO_PUSH):
            return result
        trigger = self.browse()
        if set(SCHEDULE_FIELDS) & set(vals) or 'parent_id' in vals or 'project_id' in vals:
            trigger |= self
        if 'depend_on_ids' in vals:
            # new predecessors may now constrain these tasks
            trigger |= (self.depend_on_ids - predecessors_before)
        if 'dependent_ids' in vals:
            trigger |= self
        if trigger:
            trigger._dependency_push()
        return result

    # ------------------------------------------------------------------
    # Services for the Gantt chart
    # ------------------------------------------------------------------
    @api.model
    def _dependency_validate(self, link_type, lag):
        if link_type not in LINK_TYPES:
            raise UserError(self.env._('Unknown dependency type.'))
        if not isinstance(lag, int) or isinstance(lag, bool) or abs(lag) > MAX_LAG:
            raise UserError(self.env._('The lag must be a whole number of working days.'))

    @api.model
    def _dependency_pair(self, predecessor_id, successor_id):
        if not all(isinstance(i, int) for i in (predecessor_id, successor_id)):
            raise UserError(self.env._('Invalid dependency.'))
        pair = self.browse([predecessor_id, successor_id]).exists()
        if len(pair) != 2:
            raise UserError(self.env._('Some tasks no longer exist. Please reload the chart.'))
        predecessor, successor = self.browse(predecessor_id), self.browse(successor_id)
        (predecessor | successor).check_access('read')
        successor.check_access('write')
        if not successor._dependency_active():
            raise UserError(self.env._(
                'Enable the Gantt chart and the task dependencies in the settings of the project "%s" '
                'to link its tasks.', successor.project_id.display_name or successor.display_name))
        return predecessor, successor

    @api.model
    def linkdot_dependency_create(self, predecessor_id, successor_id, link_type=FS, lag=0):
        """Create the link ``predecessor -> successor`` and push the tasks after it.

        :return: ids of the tasks moved
        """
        self._dependency_validate(link_type, lag)
        predecessor, successor = self._dependency_pair(predecessor_id, successor_id)
        if predecessor == successor:
            raise UserError(self.env._('A task cannot depend on itself.'))
        if predecessor in successor.depend_on_ids:
            raise UserError(self.env._('These tasks are already linked.'))
        if successor in predecessor.depend_on_ids:
            raise UserError(self.env._('These tasks are already linked in the other direction.'))
        with self.env.cr.savepoint():
            successor.with_context(**{NO_PUSH: True}).write({'depend_on_ids': [fields.Command.link(predecessor.id)]})
            self._dependency_set_details(predecessor, successor, link_type, lag)
            moved = predecessor._dependency_push()
        return moved.ids

    @api.model
    def linkdot_dependency_update(self, predecessor_id, successor_id, link_type, lag):
        """Change the type and the lag of a link, then push the tasks after it.

        :return: ids of the tasks moved
        """
        self._dependency_validate(link_type, lag)
        predecessor, successor = self._dependency_pair(predecessor_id, successor_id)
        if predecessor not in successor.depend_on_ids:
            raise UserError(self.env._('This dependency no longer exists. Please reload the chart.'))
        with self.env.cr.savepoint():
            self._dependency_set_details(predecessor, successor, link_type, lag)
            moved = predecessor._dependency_push()
        return moved.ids

    @api.model
    def linkdot_dependency_delete(self, predecessor_id, successor_id):
        """Remove a link (nothing moves)."""
        predecessor, successor = self._dependency_pair(predecessor_id, successor_id)
        successor.with_context(**{NO_PUSH: True}).write({'depend_on_ids': [fields.Command.unlink(predecessor.id)]})
        return True

    @api.model
    def _dependency_set_details(self, predecessor, successor, link_type, lag):
        Details = self.env['linkdot.task.dependency'].sudo()
        details = Details.search([('task_id', '=', successor.id), ('depends_on_id', '=', predecessor.id)])
        if link_type == FS and not lag:
            details.unlink()
        elif details:
            details.write({'link_type': link_type, 'lag': lag})
        else:
            Details.create({'task_id': successor.id, 'depends_on_id': predecessor.id,
                            'link_type': link_type, 'lag': lag})

    # ------------------------------------------------------------------
    # Gantt data
    # ------------------------------------------------------------------
    @api.model
    def linkdot_gantt_load(self, domain, default_scale=False):
        data = super().linkdot_gantt_load(domain, default_scale=default_scale)
        rows = {}
        project_ids = set()
        for group in data['groups']:
            if group['project']:
                project_ids.add(group['project']['id'])
            for row in group['rows']:
                rows[row['id']] = row
        projects = self.env['project.project'].browse(project_ids)
        allowed = {p.id: p.allow_task_dependencies for p in projects}
        for group in data['groups']:
            if group['project']:
                group['project']['allow_dependencies'] = allowed.get(group['project']['id'], False)
        # links between displayed tasks (all readable by the user)
        calendars = {}
        task_project = {}
        if rows:
            for task in self.browse(list(rows)):
                task_project[task.id] = task.project_id
        links = []
        for pred, succ, link_type, lag in self._dependency_links(list(rows)):
            if pred not in rows or succ not in rows:
                continue
            project = task_project[succ]
            if project.id not in calendars:
                calendars[project.id] = project._get_working_calendar()
            p, s = rows[pred], rows[succ]
            respected = dependency_rules.is_respected(
                calendars[project.id], link_type, lag,
                fields.Date.to_date(p['start']) if p['start'] else None,
                fields.Date.to_date(p['finish']) if p['finish'] else None,
                fields.Date.to_date(s['start']) if s['start'] else None,
                s['duration'])
            links.append({
                'key': f'{pred}-{succ}',
                'pred': pred,
                'succ': succ,
                'type': link_type,
                'lag': lag,
                'violated': not respected,
                'can_write': bool(s['can_write'] and allowed.get(project.id) and project.allow_gantt),
            })
        data['links'] = links
        return data
