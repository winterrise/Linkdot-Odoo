from odoo import models


class ProjectTask(models.Model):
    _inherit = 'project.task'

    def copy(self, default=None):
        copied = super().copy(default=default)
        mapping = self.env.context.get('linkdot_copy_mapping')
        if mapping is not None:
            # original task id -> copy id, sub-tasks included
            task_mapping, _dependencies = self._create_task_mapping(copied)
            mapping.update({original: copy.id for original, copy in task_mapping.items()})
        return copied
