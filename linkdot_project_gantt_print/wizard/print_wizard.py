import json
from datetime import date

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools.misc import format_date

from ..services import gantt_svg

# drawing area (mm) of each paper format: paper minus the 7 mm margins, minus the
# 2 x 12 px padding of the PDF layout (Bootstrap container), minus a safety band
# so that wkhtmltopdf never pushes a page over two sheets
PAPER_SIZES = {
    ('a4', 'landscape'): (276.0, 193.0),
    ('a4', 'portrait'): (189.0, 280.0),
    ('a3', 'landscape'): (399.0, 280.0),
    ('a3', 'portrait'): (276.0, 403.0),
}
MAX_DAYS = 10 * 366


class LinkdotGanttPrintWizard(models.TransientModel):
    _name = 'linkdot.gantt.print.wizard'
    _description = 'Print the Gantt Chart'

    title = fields.Char('Title', required=True, default=lambda self: self._default_title())
    domain = fields.Char('Tasks', default=lambda self: self.env.context.get('linkdot_print_domain') or '[]')
    baseline_choice = fields.Char(default=lambda self: str(self.env.context.get('linkdot_baseline') or 'latest'))
    paper = fields.Selection([('a4', 'A4'), ('a3', 'A3')], 'Paper', required=True, default='a4')
    orientation = fields.Selection(
        [('landscape', 'Landscape'), ('portrait', 'Portrait')], 'Orientation', required=True, default='landscape')
    date_from = fields.Date('From', required=True)
    date_to = fields.Date('To', required=True)
    col_duration = fields.Boolean('Duration', default=True)
    col_dates = fields.Boolean('Start and Finish', default=True)
    col_users = fields.Boolean('Assignees')
    col_progress = fields.Boolean('Completion')
    show_baseline = fields.Boolean('Baseline', default=True,
                                   help='Thin grey bar under each task: the baseline shown on the chart.')
    show_links = fields.Boolean('Dependency links', default=True)
    show_critical = fields.Boolean('Critical path', default=True)
    has_baseline = fields.Boolean(compute='_compute_features')
    has_dependencies = fields.Boolean(compute='_compute_features')
    task_count = fields.Integer('Tasks to print', compute='_compute_task_count')

    @api.model
    def _default_title(self):
        project_id = self.env.context.get('linkdot_print_project_id')
        if project_id:
            project = self.env['project.project'].browse(project_id).exists()
            if project and project.has_access('read'):
                return project.display_name
        return self.env._('Project Gantt Chart')

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        if 'date_from' in fields_list or 'date_to' in fields_list:
            domain = self._parse_domain(values.get('domain') or self.env.context.get('linkdot_print_domain') or '[]')
            rows, _links, _data = self._chart_rows(domain, values.get('baseline_choice'))
            first, last = gantt_svg.default_period(rows, fields.Date.context_today(self))
            values.setdefault('date_from', first)
            values.setdefault('date_to', last)
        return values

    def _compute_features(self):
        Module = self.env['ir.module.module'].sudo()
        installed = set(Module.search([
            ('name', 'in', ['linkdot_project_baseline', 'linkdot_project_dependency']),
            ('state', '=', 'installed'),
        ]).mapped('name'))
        for wizard in self:
            wizard.has_baseline = 'linkdot_project_baseline' in installed
            wizard.has_dependencies = 'linkdot_project_dependency' in installed

    @api.depends('domain')
    def _compute_task_count(self):
        for wizard in self:
            wizard.task_count = self.env['project.task'].search_count(self._parse_domain(wizard.domain))

    @api.model
    def _parse_domain(self, value):
        try:
            domain = json.loads(value) if isinstance(value, str) else value
        except ValueError:
            domain = None
        if not isinstance(domain, list):
            raise UserError(self.env._('Invalid task filter.'))
        return domain

    # ------------------------------------------------------------------
    # Data
    # ------------------------------------------------------------------
    @api.model
    def _chart_rows(self, domain, baseline_choice=None):
        """Rows of the chart (everything expanded) and its links, as printed."""
        context = {}
        if baseline_choice:
            context['linkdot_baseline'] = int(baseline_choice) if str(baseline_choice).isdigit() else baseline_choice
        data = self.env['project.task'].with_context(**context).linkdot_gantt_load(domain)
        to_date = fields.Date.to_date
        multi = len(data['groups']) > 1 or (data['groups'] and not data['groups'][0]['project'])
        rows = []
        for group in data['groups']:
            project = group['project']
            if multi:
                rows.append({
                    'type': 'group', 'id': None, 'depth': 0,
                    'name': project['name'] if project else self.env._('Private tasks'),
                    'cells': {'name': project['name'] if project else self.env._('Private tasks')},
                })
            offset = 1 if multi else 0
            for row in group['rows']:
                rows.append({
                    'type': 'task',
                    'id': row['id'],
                    'name': row['name'],
                    'depth': row['depth'] + offset,
                    'wbs': row['wbs'],
                    'start': to_date(row['start']) if row['start'] else None,
                    'finish': to_date(row['finish']) if row['finish'] else None,
                    'duration': row['duration'],
                    'progress': row['progress'] or 0,
                    'users': ', '.join(user[1] for user in row['user_ids']),
                    'is_summary': row['is_summary'],
                    'is_done': row['is_done'],
                    'critical': row.get('critical', False),
                    'baseline_start': to_date(row['baseline_start']) if row.get('baseline_start') else None,
                    'baseline_finish': to_date(row['baseline_finish']) if row.get('baseline_finish') else None,
                })
            for milestone in group['milestones']:
                deadline = to_date(milestone['deadline']) if milestone['deadline'] else None
                rows.append({
                    'type': 'milestone', 'id': milestone['id'], 'name': milestone['name'],
                    'depth': offset, 'start': deadline, 'finish': deadline,
                    'is_done': milestone['is_reached'],
                })
        return rows, data.get('links', []), data

    def _columns(self):
        _ = self.env._
        columns = [
            gantt_svg.Column('wbs', _('WBS'), 11.0),
            gantt_svg.Column('name', _('Task Name'), 0.0),
        ]
        if self.col_duration:
            columns.append(gantt_svg.Column('duration', _('Days'), 10.0, 'end'))
        if self.col_dates:
            columns += [gantt_svg.Column('start', _('Start'), 20.0), gantt_svg.Column('finish', _('Finish'), 20.0)]
        if self.col_users:
            columns.append(gantt_svg.Column('users', _('Assignees'), 28.0))
        if self.col_progress:
            columns.append(gantt_svg.Column('progress', _('Done'), 11.0, 'end'))
        return columns

    def _print_pages(self):
        """SVG of the pages of this print."""
        self.ensure_one()
        if self.date_to < self.date_from:
            raise UserError(self.env._('The end of the period is before its start.'))
        if (self.date_to - self.date_from).days > MAX_DAYS:
            raise UserError(self.env._('Print at most ten years at once.'))
        rows, links, data = self._chart_rows(self._parse_domain(self.domain), self.baseline_choice)
        short = lambda day: format_date(self.env, day) if day else ''  # noqa: E731
        for row in rows:
            if row['type'] == 'task':
                row['cells'] = {
                    'wbs': row['wbs'],
                    'name': row['name'],
                    'duration': str(row['duration']) if row['start'] else '',
                    'start': short(row['start']),
                    'finish': short(row['finish']),
                    'users': row['users'],
                    'progress': f"{row['progress']:.0f}%",
                }
            elif row['type'] == 'milestone':
                row['cells'] = {'name': '◆ ' + row['name'], 'start': short(row['start'])}
        width, height = PAPER_SIZES[(self.paper, self.orientation)]
        printed = fields.Datetime.context_timestamp(self, fields.Datetime.now())
        options = gantt_svg.Options(
            page_width=width,
            page_height=height,
            date_from=self.date_from,
            date_to=self.date_to,
            columns=self._columns(),
            title=self.title,
            subtitle=self.env._(
                '%(start)s – %(end)s · printed on %(date)s',
                start=short(self.date_from), end=short(self.date_to),
                date=format_date(self.env, printed.date()) + printed.strftime(' %H:%M'),
            ),
            page_label=self.env._('Page %(page)s / %(pages)s'),
            today=fields.Date.to_date(data['today']),
            non_working={fields.Date.to_date(day) for day in data['non_working_days']},
            show_baseline=self.has_baseline and self.show_baseline and any(r.get('baseline_start') for r in rows),
            show_links=self.has_dependencies and self.show_links,
            show_critical=self.has_dependencies and self.show_critical,
        )
        return gantt_svg.render_pages(rows, links, options)

    def _report_file_name(self):
        return self.env._('%(title)s - Gantt', title=self.title)

    def action_print(self):
        self.ensure_one()
        if self.date_to < self.date_from:
            raise UserError(self.env._('The end of the period is before its start.'))
        report = self.env.ref(f'linkdot_project_gantt_print.report_gantt_{self.paper}_{self.orientation}')
        return report.report_action(self)
