from odoo import api, models


class ReportLinkdotGantt(models.AbstractModel):
    _name = 'report.linkdot_project_gantt_print.report_gantt'
    _description = 'Gantt Chart PDF'

    @api.model
    def _get_report_values(self, docids, data=None):
        wizards = self.env['linkdot.gantt.print.wizard'].browse(docids)
        return {
            'doc_ids': docids,
            'doc_model': 'linkdot.gantt.print.wizard',
            'docs': wizards,
            'pages_per_doc': [wizard._print_pages() for wizard in wizards],
            'lang': self.env.lang,
        }


class ReportLinkdotGanttA4Landscape(models.AbstractModel):
    _name = 'report.linkdot_project_gantt_print.gantt_pdf_a4_landscape'
    _inherit = 'report.linkdot_project_gantt_print.report_gantt'
    _description = 'Gantt Chart PDF (A4 landscape)'


class ReportLinkdotGanttA4Portrait(models.AbstractModel):
    _name = 'report.linkdot_project_gantt_print.gantt_pdf_a4_portrait'
    _inherit = 'report.linkdot_project_gantt_print.report_gantt'
    _description = 'Gantt Chart PDF (A4 portrait)'


class ReportLinkdotGanttA3Landscape(models.AbstractModel):
    _name = 'report.linkdot_project_gantt_print.gantt_pdf_a3_landscape'
    _inherit = 'report.linkdot_project_gantt_print.report_gantt'
    _description = 'Gantt Chart PDF (A3 landscape)'


class ReportLinkdotGanttA3Portrait(models.AbstractModel):
    _name = 'report.linkdot_project_gantt_print.gantt_pdf_a3_portrait'
    _inherit = 'report.linkdot_project_gantt_print.report_gantt'
    _description = 'Gantt Chart PDF (A3 portrait)'
