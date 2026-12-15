from odoo import http
from odoo.http import request
from odoo.http.stream import content_disposition


class GanttExcelController(http.Controller):

    @http.route('/linkdot_project_gantt_excel/export', type='http', auth='user', methods=['POST'])
    def export(self, project_id, **kwargs):
        project = request.env['project.project'].browse(int(project_id)).exists()
        if not project:
            raise request.not_found()
        content = request.env['project.task']._linkdot_excel_export(project)
        filename = request.env._('%s - tasks.xlsx', project.display_name)
        return request.make_response(content, headers=[
            ('Content-Type', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
            ('Content-Disposition', content_disposition(filename)),
        ])
