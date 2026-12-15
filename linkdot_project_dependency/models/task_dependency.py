from odoo import fields, models

from ..services.dependency_rules import FF, FS, SF, SS


class LinkdotTaskDependency(models.Model):
    """Type and lag of a native task dependency (``project.task.depend_on_ids``).

    The pair itself lives in the native relation ``task_dependencies_rel``: a
    dependency without a row here is a finish-to-start link without lag.  Rows
    whose pair no longer exists in the native relation are ignored and removed.
    Only reached through the methods of ``project.task`` (sudo, after the access
    checks on the tasks).
    """
    _name = 'linkdot.task.dependency'
    _description = 'Task Dependency Details'
    _rec_name = 'task_id'

    task_id = fields.Many2one('project.task', 'Task', required=True, index=True, ondelete='cascade')
    depends_on_id = fields.Many2one('project.task', 'Depends On', required=True, index=True, ondelete='cascade')
    link_type = fields.Selection([
        (FS, 'Finish-to-Start (FS)'),
        (SS, 'Start-to-Start (SS)'),
        (FF, 'Finish-to-Finish (FF)'),
        (SF, 'Start-to-Finish (SF)'),
    ], string='Type', required=True, default=FS)
    lag = fields.Integer('Lag (working days)', default=0,
                         help='Working days between the two tasks; negative for a lead (overlap).')

    _pair_unique = models.Constraint(
        'UNIQUE(task_id, depends_on_id)',
        'A task can depend only once on the same task.',
    )
    _no_self = models.Constraint(
        'CHECK(task_id != depends_on_id)',
        'A task cannot depend on itself.',
    )
