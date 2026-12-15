from . import models


def uninstall_hook(env):
    """Remove the Gantt view from the task actions so they keep working."""
    actions = env['ir.actions.act_window'].search([('view_mode', 'like', 'linkdot_gantt')])
    for action in actions:
        action.view_mode = ','.join(mode for mode in action.view_mode.split(',') if mode != 'linkdot_gantt')
