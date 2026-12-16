import io
import re
from collections import defaultdict

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from ..services import predecessors as pred_rules
from ..services import sheet

# context key of linkdot_project_dependency: do not move the successors while importing
NO_PUSH = 'linkdot_dependency_no_push'
MAX_ROWS = 5000
WBS_STEP = 10
USER_SEPARATORS = re.compile(r'[,;，；、\n]')


class DryRun(Exception):
    """Raised to roll back the savepoint of a check."""


class ProjectTask(models.Model):
    _inherit = 'project.task'

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------
    @api.model
    def _linkdot_excel_headers(self):
        _ = self.env._
        return {
            'id': _('Task ID'),
            'wbs': _('WBS'),
            'name': _('Task Name'),
            'start': _('Start'),
            'duration': _('Duration (days)'),
            'finish': _('Finish'),
            'progress': _('Completion (%)'),
            'users': _('Assignees'),
            'predecessors': _('Predecessors'),
        }

    @api.model
    def _linkdot_excel_rows(self, project):
        """Rows of the project, in WBS order, as exported (readable tasks only)."""
        data = self.linkdot_gantt_load([('project_id', '=', project.id)])
        rows = [row for group in data['groups'] for row in group['rows']]
        wbs_of = {row['id']: row['wbs'] for row in rows}
        tasks = self.browse(list(wbs_of))
        details = {}
        if 'linkdot.task.dependency' in self.env:
            for detail in self.env['linkdot.task.dependency'].sudo().search([('task_id', 'in', tasks.ids)]):
                details[(detail.task_id.id, detail.depends_on_id.id)] = (detail.link_type, detail.lag)
        predecessors = {}
        for task in tasks:
            items = []
            for predecessor in task.depend_on_ids:
                if predecessor.id in wbs_of:
                    link_type, lag = details.get((task.id, predecessor.id), ('fs', 0))
                    items.append((wbs_of[predecessor.id], link_type, lag))
            items.sort(key=lambda item: [int(part) for part in item[0].split('.')])
            predecessors[task.id] = pred_rules.format_list(items)
        for row in rows:
            row['predecessors'] = predecessors.get(row['id'], '')
        return rows

    @api.model
    def _linkdot_excel_export(self, project):
        """Content of the xlsx file of ``project``."""
        import xlsxwriter

        project.check_access('read')
        rows = self._linkdot_excel_rows(project)
        headers = self._linkdot_excel_headers()
        keys = [key for key, _aliases in sheet.COLUMNS]
        output = io.BytesIO()
        workbook = xlsxwriter.Workbook(output, {'in_memory': True})
        workbook.set_properties({'title': project.display_name, 'author': self.env.user.name})
        header_format = workbook.add_format({'bold': True, 'bg_color': '#DDEBF7', 'border': 1, 'valign': 'vcenter'})
        id_format = workbook.add_format({'font_color': '#808080'})
        text_format = workbook.add_format({'num_format': '@'})
        date_format = workbook.add_format({'num_format': 'yyyy-mm-dd'})
        bold_date_format = workbook.add_format({'num_format': 'yyyy-mm-dd', 'bold': True})
        number_format = workbook.add_format({'num_format': '0'})
        bold_number_format = workbook.add_format({'num_format': '0', 'bold': True})
        name_formats = {}

        def name_format(depth, bold):
            key = (min(depth, 15), bold)
            if key not in name_formats:
                name_formats[key] = workbook.add_format({'indent': key[0], 'bold': bold})
            return name_formats[key]

        worksheet = workbook.add_worksheet(self.env._('Tasks')[:31])
        widths = {'id': 9, 'wbs': 9, 'name': 40, 'start': 12, 'duration': 10, 'finish': 12,
                  'progress': 12, 'users': 24, 'predecessors': 18}
        for column, key in enumerate(keys):
            worksheet.write(0, column, headers[key], header_format)
            worksheet.set_column(column, column, widths[key])
        worksheet.write_comment(0, 0, self.env._(
            'Do not change: the ID links the row to its task. Leave it empty on new rows.'))
        worksheet.write_comment(0, keys.index('predecessors'), self.env._(
            'WBS of the predecessors, separated by commas, e.g. 1.2, 2.1SS, 2.3FS+2'))
        for index, row in enumerate(rows, start=1):
            bold = row['is_summary']
            worksheet.write_number(index, 0, row['id'], id_format)
            worksheet.write_string(index, 1, row['wbs'], text_format)
            worksheet.write_string(index, 2, row['name'] or '', name_format(row['depth'], bold))
            if row['start']:
                worksheet.write_datetime(index, 3, fields.Datetime.to_datetime(row['start']),
                                         bold_date_format if bold else date_format)
                worksheet.write_number(index, 4, row['duration'] or 0, bold_number_format if bold else number_format)
            if row['finish']:
                worksheet.write_datetime(index, 5, fields.Datetime.to_datetime(row['finish']),
                                         bold_date_format if bold else date_format)
            worksheet.write_number(index, 6, round(row['progress'] or 0, 2), bold_number_format if bold else number_format)
            worksheet.write_string(index, 7, ', '.join(user[1] for user in row['user_ids']))
            worksheet.write_string(index, 8, row['predecessors'])
        worksheet.freeze_panes(1, 3)
        worksheet.autofilter(0, 0, max(len(rows), 1), len(keys) - 1)
        worksheet.data_validation(1, 6, MAX_ROWS, 6, {'validate': 'decimal', 'criteria': 'between',
                                                      'minimum': 0, 'maximum': 100})

        help_sheet = workbook.add_worksheet(self.env._('Instructions')[:31])
        help_sheet.set_column(0, 0, 110)
        for line, text in enumerate(self._linkdot_excel_instructions()):
            help_sheet.write(line, 0, text, header_format if line == 0 else None)
        workbook.close()
        return output.getvalue()

    @api.model
    def _linkdot_excel_instructions(self):
        _ = self.env._
        return [
            _('Import this file back from the Gantt chart of the project (Excel > Import).'),
            _('Rows with a task ID update that task; rows without an ID create a new task. Tasks missing from the file are not changed nor deleted.'),
            _('The WBS sets the structure: 2.3.1 is placed under 2.3, in the order of the last number.'),
            _('Start, duration and finish: give the start and the duration (or the finish). Summary tasks are computed from their sub-tasks.'),
            _('Duration in working days of the project calendar; completion from 0 to 100.'),
            _('Assignees: user names or logins, separated by commas.'),
            _('Predecessors: WBS separated by commas, e.g. 1.2, 2.1SS, 2.3FS+2 (types and lags need the task dependency module).'),
            _('The file is checked before the import: nothing is written while it contains errors.'),
        ]

    # ------------------------------------------------------------------
    # Import
    # ------------------------------------------------------------------
    @api.model
    def _linkdot_excel_import(self, project, content, apply=False):
        """Check (and with ``apply``, import) an xlsx file into ``project``.

        :return: ``{'lines': [{row, wbs, name, action, message}], 'errors': int,
                  'created': int, 'updated': int}``; ``action`` is 'create',
                  'update' or 'error' (row 0: problem of the whole file)
        """
        import openpyxl

        project.ensure_one()
        if not project.allow_gantt:
            raise UserError(self.env._('Enable the Gantt chart on the project "%s" to import tasks.', project.display_name))
        if not self.has_access('create') or not project.has_access('read'):
            raise AccessError(self.env._('You are not allowed to create tasks in this project.'))
        try:
            workbook = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        except Exception:  # noqa: BLE001 - any unreadable file
            raise UserError(self.env._('This file is not an Excel workbook (.xlsx).')) from None
        worksheet = workbook.worksheets[0]
        raw_rows = []
        for values in worksheet.iter_rows(values_only=True):
            raw_rows.append(values)
            if len(raw_rows) > MAX_ROWS + 1:
                raise UserError(self.env._('Import at most %s tasks at once.', MAX_ROWS))
        workbook.close()
        if not raw_rows:
            raise UserError(self.env._('The file is empty.'))
        columns = sheet.map_headers(raw_rows[0])
        missing = [label for key, label in self._linkdot_excel_headers().items()
                   if key in ('wbs', 'name') and key not in columns]
        if missing:
            raise UserError(self.env._('Columns missing in the first row of the first sheet: %s', ', '.join(missing)))

        records = self._linkdot_excel_parse(project, raw_rows[1:], columns)
        lines = [{'row': rec['row'], 'wbs': rec.get('wbs') or '', 'name': rec.get('name') or '',
                  'action': 'error' if rec['errors'] else ('update' if rec.get('task') else 'create'),
                  'message': '\n'.join(rec['errors'] or rec['notes'])} for rec in records]
        errors = sum(1 for line in lines if line['action'] == 'error')
        result = {'lines': lines, 'errors': errors,
                  'created': sum(1 for line in lines if line['action'] == 'create'),
                  'updated': sum(1 for line in lines if line['action'] == 'update')}
        if not records and not errors:
            raise UserError(self.env._('The file has no task.'))
        if errors:
            return result
        try:
            with self.env.cr.savepoint():
                self._linkdot_excel_apply(project, records, columns)
                if not apply:
                    raise DryRun()
        except DryRun:
            self.env.invalidate_all()
        except (UserError, ValidationError, AccessError) as error:
            self.env.invalidate_all()
            result['lines'].insert(0, {'row': 0, 'wbs': '', 'name': '', 'action': 'error',
                                       'message': error.args[0] if error.args else str(error)})
            result['errors'] += 1
        return result

    @api.model
    def _linkdot_excel_parse(self, project, raw_rows, columns):
        _ = self.env._
        existing = self.search([('project_id', '=', project.id)])
        writable = set(existing._filtered_access('write').ids)
        current = {row['id']: row for row in self._linkdot_excel_rows(project)}
        # archived internal users too (e.g. OdooBot), as they may be exported as assignees
        users = self.env['res.users'].with_context(active_test=False).search([('share', '=', False)])
        by_name = defaultdict(list)
        for user in users:
            by_name[(user.name or '').strip().lower()].append(user)
            by_name[(user.login or '').strip().lower()].append(user)
        has_details = 'linkdot.task.dependency' in self.env

        def cell(values, key):
            index = columns.get(key)
            return values[index] if index is not None and index < len(values) else None

        records = []
        for number, values in enumerate(raw_rows, start=2):
            values = values or ()
            if all(value in (None, '') for value in values):
                continue
            rec = {'row': number, 'errors': [], 'notes': [], 'task': None}
            records.append(rec)
            errors = rec['errors']
            # task ID
            try:
                task_id = sheet.parse_int(cell(values, 'id'))
            except ValueError:
                task_id = None
                errors.append(_('Invalid task ID.'))
            if task_id is not None:
                if task_id not in current:
                    errors.append(_('Task ID %s is not a task of this project.', task_id))
                elif task_id not in writable:
                    errors.append(_('You are not allowed to modify the task %s.', task_id))
                else:
                    rec['task'] = self.browse(task_id)
            rec['name'] = sheet.text(cell(values, 'name'))
            if not rec['name']:
                errors.append(_('The task name is missing.'))
            try:
                rec['wbs'] = sheet.parse_wbs(cell(values, 'wbs'))
            except ValueError:
                rec['wbs'] = sheet.text(cell(values, 'wbs'))
                errors.append(_('Invalid WBS "%s": numbers separated by dots, e.g. 2.3.1.', rec['wbs']))
            for key, parser, message in (
                ('start', sheet.parse_date, _('Invalid start date.')),
                ('finish', sheet.parse_date, _('Invalid finish date.')),
                ('duration', sheet.parse_int, _('The duration must be a whole number of days.')),
                ('progress', sheet.parse_progress, _('The completion must be between 0 and 100.')),
            ):
                try:
                    rec[key] = parser(cell(values, key))
                except ValueError:
                    rec[key] = None
                    errors.append(message)
            if rec['duration'] is not None and rec['duration'] < 1:
                errors.append(_('The duration must be at least 1 day.'))
            if rec['start'] and rec['finish'] and rec['finish'] < rec['start'] and rec['duration'] is None:
                errors.append(_('The finish is before the start.'))
            rec['user_ids'] = None
            if 'users' in columns:
                rec['user_ids'] = []
                for name in USER_SEPARATORS.split(sheet.text(cell(values, 'users'))):
                    name = name.strip()
                    if not name:
                        continue
                    matches = {user.id for user in by_name.get(name.lower(), [])}
                    if len(matches) == 1:
                        rec['user_ids'].append(matches.pop())
                    elif matches:
                        errors.append(_('Several users are named "%s": use their login.', name))
                    else:
                        errors.append(_('Unknown user "%s".', name))
            rec['predecessors'] = None
            if 'predecessors' in columns:
                try:
                    rec['predecessors'] = pred_rules.parse_list(cell(values, 'predecessors'))
                except ValueError as error:
                    errors.append(_('Invalid predecessor "%s": use the WBS, e.g. 1.2, 2.1SS, 2.3FS+2.', error.args[0]))

        # duplicates
        seen_ids, seen_codes = {}, {}
        for rec in records:
            if rec['task'] and rec['task'].id in seen_ids:
                rec['errors'].append(_('The task ID %(id)s is also on row %(row)s.',
                                       id=rec['task'].id, row=seen_ids[rec['task'].id]))
            elif rec['task']:
                seen_ids[rec['task'].id] = rec['row']
            if rec['wbs'] in seen_codes:
                rec['errors'].append(_('The WBS %(wbs)s is also on row %(row)s.', wbs=rec['wbs'], row=seen_codes[rec['wbs']]))
            elif rec['wbs']:
                seen_codes[rec['wbs']] = rec['row']

        # structure: parent of every row, from the WBS of the file, else the current WBS
        in_file = {rec['task'].id for rec in records if rec['task']}
        by_code = {rec['wbs']: rec for rec in records if rec['wbs']}
        current_code = {row['wbs']: task_id for task_id, row in current.items() if task_id not in in_file}
        for rec in records:
            rec['parent'] = None  # record of the file
            rec['parent_id'] = False  # existing task outside of the file
            code = sheet.parent_code(rec['wbs'] or '')
            if not code or not sheet.WBS_PATTERN.match(rec['wbs'] or ''):
                continue
            if code in by_code:
                rec['parent'] = by_code[code]
            elif code in current_code:
                rec['parent_id'] = current_code[code]
            else:
                rec['errors'].append(_('No task has the WBS %s: add its row above.', code))
        parents = {id(rec['parent']) for rec in records if rec['parent']}
        for rec in records:
            children_outside = rec['task'] and any(
                row['parent_id'] == rec['task'].id for task_id, row in current.items() if task_id not in in_file)
            rec['is_summary'] = id(rec) in parents or bool(children_outside)
            if rec['is_summary'] and self._linkdot_excel_schedule_changed(rec, current):
                rec['notes'].append(_('Summary task: its dates and completion are computed from its sub-tasks.'))

        # predecessors
        allow_links = project.allow_task_dependencies
        for rec in records:
            rec['links'] = None
            if rec['predecessors'] is None:
                continue
            if rec['predecessors'] and not allow_links:
                rec['errors'].append(_('Enable the task dependencies in the settings of the project to import predecessors.'))
                continue
            links = []
            for code, link_type, lag in rec['predecessors']:
                if code == rec['wbs']:
                    rec['errors'].append(_('A task cannot depend on itself.'))
                elif code in by_code:
                    links.append((by_code[code], link_type, lag))
                elif code in current_code:
                    links.append((self.browse(current_code[code]), link_type, lag))
                else:
                    rec['errors'].append(_('Unknown predecessor %s.', code))
                if (link_type != 'fs' or lag) and not has_details:
                    rec['errors'].append(_('Dependency types and lags (%s) need the task dependency module.', code))
            rec['links'] = links
        return records

    @api.model
    def _linkdot_excel_schedule_changed(self, rec, current):
        """Whether the row gives dates or completion different from the task's (as exported)."""
        given = {key: rec[key] for key in ('start', 'duration', 'finish', 'progress') if rec[key] is not None}
        if not given:
            return False
        row = current.get(rec['task'].id) if rec['task'] else None
        if not row:
            return True
        exported = {
            'start': fields.Date.to_date(row['start']) if row['start'] else None,
            'finish': fields.Date.to_date(row['finish']) if row['finish'] else None,
            'duration': row['duration'],
            'progress': round(row['progress'] or 0, 2),
        }
        return any(
            round(value, 2) != exported[key] if key == 'progress' else value != exported[key]
            for key, value in given.items()
        )

    @api.model
    def _linkdot_excel_changes(self, task, vals):
        """``vals`` without the values ``task`` already has (an unchanged row writes nothing)."""
        changes = {}
        for name in ('name', 'wbs_sequence'):
            if name in vals and vals[name] != task[name]:
                changes[name] = vals[name]
        if 'parent_id' in vals and (vals['parent_id'] or False) != (task.parent_id.id or False):
            changes['parent_id'] = vals['parent_id']
        if 'user_ids' in vals and set(vals['user_ids'][0][2]) != set(task.user_ids.ids):
            changes['user_ids'] = vals['user_ids']
        schedule = {name: vals[name] for name in ('schedule_start', 'schedule_duration', 'schedule_finish')
                    if name in vals}
        if any(value != task[name] for name, value in schedule.items()):
            changes.update(schedule)
        if 'physical_progress' in vals and round(vals['physical_progress'], 2) != round(task.physical_progress or 0, 2):
            changes['physical_progress'] = vals['physical_progress']
        return changes

    @api.model
    def _linkdot_excel_apply(self, project, records, columns):
        Task = self.with_context(**{NO_PUSH: True})
        depth = lambda rec: rec['wbs'].count('.')  # noqa: E731
        for rec in sorted(records, key=depth):
            parent = rec['parent']['task'].id if rec['parent'] else rec['parent_id']
            vals = {
                'name': rec['name'],
                'parent_id': parent or False,
                'wbs_sequence': int(rec['wbs'].rpartition('.')[2]) * WBS_STEP,
            }
            if rec['user_ids'] is not None:
                vals['user_ids'] = [fields.Command.set(rec['user_ids'])]
            if not rec['is_summary']:
                start, duration, finish = rec['start'], rec['duration'], rec['finish']
                if start and duration:
                    vals.update(schedule_start=start, schedule_duration=duration)
                elif start and finish:
                    vals.update(schedule_start=start, schedule_finish=finish)
                elif start:
                    vals['schedule_start'] = start
                elif duration and rec['task'] and rec['task'].schedule_start:
                    vals['schedule_duration'] = duration
                if rec['progress'] is not None:
                    vals['physical_progress'] = rec['progress']
            try:
                if rec['task']:
                    changes = self._linkdot_excel_changes(rec['task'], vals)
                    if changes:
                        rec['task'].with_context(**{NO_PUSH: True}).write(changes)
                else:
                    rec['task'] = Task.create({**vals, 'project_id': project.id})
            except (UserError, ValidationError) as error:
                raise UserError(self.env._('Row %(row)s: %(error)s', row=rec['row'], error=error.args[0])) from error
        has_details = hasattr(Task, '_dependency_set_details')
        details = {}
        if has_details:
            existing = [rec['task'].id for rec in records if rec['links'] is not None]
            for detail in self.env['linkdot.task.dependency'].sudo().search([('task_id', 'in', existing)]):
                details[(detail.task_id.id, detail.depends_on_id.id)] = (detail.link_type, detail.lag)
        for rec in records:
            if rec['links'] is None:
                continue
            task = rec['task']
            predecessors = [(item['task'] if isinstance(item, dict) else item, link_type, lag)
                            for item, link_type, lag in rec['links']]
            wanted = {p.id: (link_type, lag) for p, link_type, lag in predecessors}
            current = {p.id: details.get((task.id, p.id), ('fs', 0)) for p in task.depend_on_ids}
            if wanted == current:
                continue
            try:
                if set(wanted) != set(current):
                    task.with_context(**{NO_PUSH: True}).write({
                        'depend_on_ids': [fields.Command.set(list(wanted))]})
                if has_details:
                    for predecessor, link_type, lag in predecessors:
                        if current.get(predecessor.id) != (link_type, lag):
                            Task._dependency_set_details(predecessor, task, link_type, lag)
            except (UserError, ValidationError) as error:
                raise UserError(self.env._('Row %(row)s: %(error)s', row=rec['row'], error=error.args[0])) from error
