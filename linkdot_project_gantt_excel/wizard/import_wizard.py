from odoo import api, fields, models
from odoo.exceptions import UserError


class LinkdotGanttExcelImport(models.TransientModel):
    _name = 'linkdot.gantt.excel.import'
    _description = 'Import Tasks from Excel'

    project_id = fields.Many2one('project.project', 'Project', required=True, readonly=True)
    file = fields.Binary('Excel File', required=True)
    filename = fields.Char('File Name')
    state = fields.Selection([('upload', 'Upload'), ('checked', 'Checked')], default='upload')
    line_ids = fields.One2many('linkdot.gantt.excel.import.line', 'wizard_id', 'Rows')
    create_count = fields.Integer('New Tasks', readonly=True)
    update_count = fields.Integer('Updated Tasks', readonly=True)
    error_count = fields.Integer('Errors', readonly=True)

    @api.onchange('file')
    def _onchange_file(self):
        self.state = 'upload'
        self.line_ids = [fields.Command.clear()]
        self.create_count = self.update_count = self.error_count = 0

    def _run(self, apply):
        self.ensure_one()
        if not self.file:
            raise UserError(self.env._('Choose the Excel file to import.'))
        result = self.env['project.task']._linkdot_excel_import(
            self.project_id, bytes(self.file), apply=apply)
        self.line_ids = [fields.Command.clear()] + [fields.Command.create(line) for line in result['lines']]
        self.write({
            'state': 'checked',
            'create_count': result['created'],
            'update_count': result['updated'],
            'error_count': result['errors'],
        })
        return result

    def _reopen(self):
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'views': [(False, 'form')],
            'target': 'new',
            'name': self.env._('Import Tasks from Excel'),
        }

    def action_check(self):
        self._run(apply=False)
        return self._reopen()

    def action_import(self):
        result = self._run(apply=True)
        if result['errors']:
            return self._reopen()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': self.env._('%(created)s tasks created, %(updated)s tasks updated.',
                                      created=result['created'], updated=result['updated']),
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }


class LinkdotGanttExcelImportLine(models.TransientModel):
    _name = 'linkdot.gantt.excel.import.line'
    _description = 'Row of an Excel Import'
    _order = 'row, id'

    wizard_id = fields.Many2one('linkdot.gantt.excel.import', required=True, ondelete='cascade')
    row = fields.Integer('Row')
    wbs = fields.Char('WBS')
    name = fields.Char('Task Name')
    action = fields.Selection([('create', 'New'), ('update', 'Update'), ('error', 'Error')], 'Result')
    message = fields.Text('Message')
