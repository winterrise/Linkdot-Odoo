from odoo import fields, models


class ProjectProject(models.Model):
    _inherit = 'project.project'

    linkdot_baseline_ids = fields.One2many('linkdot.project.baseline', 'project_id', string='Baselines')
    linkdot_baseline_count = fields.Integer(compute='_compute_linkdot_baseline_count', string='Baseline Count')

    def _compute_linkdot_baseline_count(self):
        counts = dict(self.env['linkdot.project.baseline'].sudo()._read_group(
            [('project_id', 'in', self.ids)], ['project_id'], ['__count']))
        for project in self:
            project.linkdot_baseline_count = counts.get(project, 0)

    def _linkdot_can_baseline(self):
        """Project administrators who can modify the project save and delete its baselines."""
        self.ensure_one()
        return bool(self.env.user.has_group('project.group_project_manager')
                    and self.allow_gantt and self.has_access('write'))

    def action_linkdot_baselines(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Baselines'),
            'res_model': 'linkdot.project.baseline',
            'view_mode': 'list,form',
            'views': [(False, 'list'), (False, 'form')],
            'domain': [('project_id', '=', self.id)],
            'context': {'default_project_id': self.id},
        }
