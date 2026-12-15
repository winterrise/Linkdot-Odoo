from odoo import models


class ProjectProject(models.Model):
    _inherit = 'project.project'

    def action_view_tasks(self):
        """Offer the Gantt view only on projects that use it."""
        action = super().action_view_tasks()
        if not self.allow_gantt and action.get('views'):
            action['views'] = [(view_id, view_type) for view_id, view_type in action['views']
                               if view_type != 'linkdot_gantt']
        return action
