from odoo import api, fields, models


class LinkdotGanttLevelingWizard(models.TransientModel):
    _name = 'linkdot.gantt.leveling.wizard'
    _description = 'Resource Leveling'

    project_id = fields.Many2one('project.project', 'Project', required=True, readonly=True)
    level_from = fields.Date('Move Tasks From', required=True, default=fields.Date.context_today,
                             help='Only the tasks starting on or after this day may be moved.')
    user_ids = fields.Many2many('res.users', string='Only These People', domain=[('share', '=', False)],
                                help='Leave empty to level every assignee of the project.')
    state = fields.Selection([('draft', 'Draft'), ('computed', 'Computed')], default='draft')
    line_ids = fields.One2many('linkdot.gantt.leveling.line', 'wizard_id', 'Moves')
    move_count = fields.Integer('Tasks Moved', readonly=True)
    unresolved_count = fields.Integer('Still Overloaded', readonly=True)
    overloads_before = fields.Integer('Overloaded Days Before', readonly=True)
    overloads_after = fields.Integer('Overloaded Days After', readonly=True)
    finish_before = fields.Date('Project Finish Before', readonly=True)
    finish_after = fields.Date('Project Finish After', readonly=True)
    changed = fields.Boolean(readonly=True)
    fingerprint = fields.Char(readonly=True)

    @api.onchange('level_from', 'user_ids')
    def _onchange_parameters(self):
        self.state = 'draft'
        self.line_ids = [fields.Command.clear()]

    def _show(self, plan, changed=False):
        self.line_ids = [fields.Command.clear()] + [fields.Command.create({
            'task_id': move['task_id'],
            'wbs': move['wbs'],
            'users': move['users'],
            'old_start': move['old_start'],
            'old_finish': move['old_finish'],
            'new_start': move['new_start'],
            'new_finish': move['new_finish'],
            'shift': move['shift'],
            'reason': move['reason'],
            'unresolved': move['unresolved'],
        }) for move in plan['moves']]
        self.write({
            'state': 'computed',
            'move_count': len(plan['moves']),
            'unresolved_count': len(plan['unresolved']),
            'overloads_before': plan['overloads_before'],
            'overloads_after': plan['overloads_after'],
            'finish_before': plan['finish_before'],
            'finish_after': plan['finish_after'],
            'fingerprint': plan['fingerprint'],
            'changed': changed,
        })

    def _reopen(self):
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'views': [(False, 'form')],
            'target': 'new',
            'name': self.env._('Level Resources'),
        }

    def action_compute(self):
        self.ensure_one()
        plan = self.env['project.task']._linkdot_leveling_plan(self.project_id, self.level_from, self.user_ids.ids)
        self._show(plan)
        return self._reopen()

    def action_apply(self):
        self.ensure_one()
        plan, applied = self.env['project.task']._linkdot_leveling_apply(
            self.project_id, self.level_from, self.user_ids.ids, self.fingerprint)
        if not applied:
            self._show(plan, changed=True)
            return self._reopen()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': self.env._('%s tasks moved.', len(plan['moves'])),
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }


class LinkdotGanttLevelingLine(models.TransientModel):
    _name = 'linkdot.gantt.leveling.line'
    _description = 'Task Moved by the Resource Leveling'
    _order = 'new_start, id'

    wizard_id = fields.Many2one('linkdot.gantt.leveling.wizard', required=True, ondelete='cascade')
    task_id = fields.Many2one('project.task', 'Task', ondelete='cascade')
    wbs = fields.Char('WBS')
    users = fields.Char('Assignees')
    old_start = fields.Date('Start')
    old_finish = fields.Date('Finish')
    new_start = fields.Date('New Start')
    new_finish = fields.Date('New Finish')
    shift = fields.Integer('Moved (working days)')
    reason = fields.Selection([('resource', 'Overload'), ('dependency', 'Predecessor moved')], 'Reason')
    unresolved = fields.Boolean('Still Overloaded')
