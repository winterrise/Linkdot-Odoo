from datetime import timedelta

from odoo import api, fields, models


class ProjectBaseline(models.Model):
    """A named snapshot of the plan of a project."""
    _name = 'linkdot.project.baseline'
    _description = 'Project Baseline'
    _order = 'project_id, create_date desc, id desc'

    name = fields.Char(required=True)
    project_id = fields.Many2one('project.project', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='project_id.company_id')
    line_ids = fields.One2many('linkdot.project.baseline.line', 'baseline_id', string='Tasks')
    task_count = fields.Integer(compute='_compute_task_count', string='Tasks Saved')
    note = fields.Text()

    @api.depends('line_ids')
    def _compute_task_count(self):
        counts = dict(self.env['linkdot.project.baseline.line']._read_group(
            [('baseline_id', 'in', self.ids)], ['baseline_id'], ['__count']))
        for baseline in self:
            baseline.task_count = counts.get(baseline, 0)

    @api.model
    def _snapshot(self, project, name):
        """Save the current plan of every task of ``project`` (as superuser: a
        baseline covers the whole project, whoever saves it)."""
        tasks = self.env['project.task'].sudo().with_context(active_test=True).search(
            [('project_id', '=', project.id)])
        lines = []
        for task in tasks:
            if task.is_summary_task:
                start, finish = task.summary_start, task.summary_finish
                duration, progress = task.summary_duration, task.summary_progress
            else:
                start, finish = task.schedule_start, task.schedule_finish
                duration, progress = task.schedule_duration, task.physical_progress
            lines.append(fields.Command.create({
                'task_id': task.id,
                'start': start or False,
                'finish': finish or False,
                'duration': duration or 0,
                'progress': progress or 0.0,
                'is_summary': task.is_summary_task,
            }))
        return self.sudo().create({'name': name, 'project_id': project.id, 'line_ids': lines})


class ProjectBaselineLine(models.Model):
    _name = 'linkdot.project.baseline.line'
    _description = 'Project Baseline Task'
    _order = 'baseline_id, id'

    baseline_id = fields.Many2one('linkdot.project.baseline', required=True, ondelete='cascade', index=True)
    task_id = fields.Many2one('project.task', required=True, ondelete='cascade', index=True)
    start = fields.Date()
    finish = fields.Date()
    duration = fields.Integer()
    progress = fields.Float()
    is_summary = fields.Boolean()

    _baseline_task_unique = models.Constraint(
        'UNIQUE(baseline_id, task_id)', 'A task is saved only once in a baseline.')


class ProjectBaselineDemo(models.Model):
    _inherit = 'linkdot.project.baseline'

    @api.model
    def _demo_original_plan(self, project_id, earlier_task_ids, name):
        """Demo data: a baseline in which some tasks were planned one week earlier."""
        project = self.env['project.project'].browse(project_id)
        baseline = self._snapshot(project, name)
        week = timedelta(days=7)
        for line in baseline.line_ids.filtered(lambda l: l.task_id.id in earlier_task_ids and l.start):
            line.write({'start': line.start - week, 'finish': line.finish - week})
        # the summary tasks above them finished earlier too (deepest first)
        def depth(line):
            task, level = line.task_id, 0
            while task.parent_id:
                task, level = task.parent_id, level + 1
            return level

        summaries = baseline.line_ids.filtered(lambda l: l.is_summary and l.finish)
        for line in sorted(summaries, key=depth, reverse=True):
            children = baseline.line_ids.filtered(
                lambda c, t=line.task_id: c.task_id.parent_id == t and c.finish)
            if children:
                line.write({'start': min(children.mapped('start')), 'finish': max(children.mapped('finish'))})
        return baseline.id
