import base64
import io
from datetime import date, datetime

import openpyxl

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.linkdot_project_gantt_excel.services import predecessors, sheet
from odoo.addons.linkdot_project_schedule.tests.common import ScheduleCase


@tagged('post_install', '-at_install', 'linkdot_project_gantt_excel')
class TestExcelRules(TransactionCase):

    def test_predecessors(self):
        self.assertEqual(predecessors.parse_list('1.2, 2.1SS; 2.3fs+2，3FF-1'),
                         [('1.2', 'fs', 0), ('2.1', 'ss', 0), ('2.3', 'fs', 2), ('3', 'ff', -1)])
        self.assertEqual(predecessors.parse_list(''), [])
        self.assertEqual(predecessors.parse_list('1.2 FS + 3 days'), [('1.2', 'fs', 3)])
        with self.assertRaises(ValueError):
            predecessors.parse_list('1.2, task')
        self.assertEqual(predecessors.format_list([('1.2', 'fs', 0), ('2.1', 'ss', 0), ('2.3', 'fs', 2)]),
                         '1.2, 2.1SS, 2.3FS+2')

    def test_translated_headers(self):
        """The zh_TW headers of an export are read back."""
        headers = ['任務 ID', 'WBS', '任務名稱', '開始', '工期（天）', '完成', '完成率（%）', '負責人', '前置任務']
        self.assertEqual(sheet.map_headers(headers), {key: index for index, (key, _a) in enumerate(sheet.COLUMNS)})

    def test_sheet_values(self):
        self.assertEqual(sheet.map_headers(['任務 ID', 'WBS', '任務名稱', '工期（天）', '完成率（%）', 'Predecessors']),
                         {'id': 0, 'wbs': 1, 'name': 2, 'duration': 3, 'progress': 4, 'predecessors': 5})
        self.assertEqual(sheet.parse_date(datetime(2027, 3, 1, 0, 0)), date(2027, 3, 1))
        self.assertEqual(sheet.parse_date('2027/3/4'), date(2027, 3, 4))
        self.assertIsNone(sheet.parse_date(''))
        with self.assertRaises(ValueError):
            sheet.parse_date('next week')
        self.assertEqual(sheet.parse_int(5.0), 5)
        with self.assertRaises(ValueError):
            sheet.parse_int(2.5)
        self.assertEqual(sheet.parse_progress('60%'), 60)
        with self.assertRaises(ValueError):
            sheet.parse_progress(120)
        self.assertEqual(sheet.parse_wbs('2.3.1'), '2.3.1')
        self.assertEqual(sheet.parse_wbs(1.2), '1.2')
        self.assertEqual(sheet.parse_wbs(3), '3')
        with self.assertRaises(ValueError):
            sheet.parse_wbs('2.a')


@tagged('post_install', '-at_install', 'linkdot_project_gantt_excel')
class TestGanttExcel(ScheduleCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = new_test_user(cls.env, 'gx_user', groups='project.group_project_user', name='Excel User')
        cls.project.allow_task_dependencies = True
        cls.tasks['1.2'].write({'depend_on_ids': [(4, cls.tasks['1.1'].id)], 'user_ids': [(6, 0, cls.user.ids)]})
        cls.Task = cls.env['project.task'].with_user(cls.user)

    def export(self):
        content = self.Task._linkdot_excel_export(self.project)
        return openpyxl.load_workbook(io.BytesIO(content))

    def to_bytes(self, workbook):
        output = io.BytesIO()
        workbook.save(output)
        return output.getvalue()

    def rows_by_wbs(self, worksheet):
        return {row[1].value: row for row in worksheet.iter_rows(min_row=2)}

    def test_export(self):
        workbook = self.export()
        worksheet = workbook.worksheets[0]
        headers = [cell.value for cell in worksheet[1]]
        self.assertEqual(headers, ['Task ID', 'WBS', 'Task Name', 'Start', 'Duration (days)', 'Finish',
                                   'Completion (%)', 'Assignees', 'Predecessors'])
        self.assertEqual(worksheet.max_row, len(self.tasks) + 1)
        rows = self.rows_by_wbs(worksheet)
        row = rows['1.2']
        self.assertEqual(row[0].value, self.tasks['1.2'].id)
        self.assertEqual(row[2].value, '預算編列')
        self.assertEqual(row[3].value.date(), date(2027, 3, 4))
        self.assertEqual(row[4].value, 5)
        self.assertEqual(row[5].value.date(), date(2027, 3, 10))
        self.assertEqual(row[7].value, 'Excel User')
        self.assertEqual(row[8].value, '1.1')
        self.assertEqual(rows['1'][3].value.date(), date(2027, 3, 1))  # summary roll-up
        self.assertEqual(len(workbook.worksheets), 2)  # instructions

    def test_round_trip(self):
        workbook = self.export()
        worksheet = workbook.worksheets[0]
        rows = self.rows_by_wbs(worksheet)
        rows['1.2'][2].value = '預算編列（修正）'
        rows['1.2'][4].value = 3
        rows['2.1'][8].value = '1.2, 1.4'
        worksheet.append([None, '1.4', '新增：簽核', datetime(2027, 3, 15), 2, None, 0, 'gx_user', '1.3'])
        content = self.to_bytes(workbook)

        result = self.Task._linkdot_excel_import(self.project, content)
        self.assertEqual(result['errors'], 0, result['lines'])
        self.assertEqual((result['created'], result['updated']), (1, len(self.tasks)))
        self.assertEqual([line for line in result['lines'] if line['message']], [])  # summaries unchanged: no note
        self.assertEqual(self.tasks['1.2'].schedule_duration, 5)  # only checked
        self.assertFalse(self.env['project.task'].search([('name', '=', '新增：簽核')]))

        result = self.Task._linkdot_excel_import(self.project, content, apply=True)
        self.assertEqual(result['errors'], 0, result['lines'])
        task = self.tasks['1.2']
        self.assertEqual((task.name, task.schedule_duration, task.schedule_finish),
                         ('預算編列（修正）', 3, date(2027, 3, 8)))
        new = self.env['project.task'].search([('name', '=', '新增：簽核')])
        self.assertEqual(new.parent_id, self.tasks['1'])
        self.assertEqual(new.project_id, self.project)
        self.assertEqual((new.schedule_start, new.schedule_duration), (date(2027, 3, 15), 2))
        self.assertEqual(new.user_ids, self.user)
        self.assertEqual(new.depend_on_ids, self.tasks['1.3'])
        self.assertEqual(self.tasks['2.1'].depend_on_ids, self.tasks['1.2'] | new)
        self.assertEqual(new.wbs_code, '1.4')
        # dates of the other tasks did not move (no automatic push while importing)
        self.assertEqual(self.tasks['2.1'].schedule_start, date(2027, 3, 15))

    def test_partial_file_and_move(self):
        workbook = openpyxl.Workbook()
        worksheet = workbook.active
        worksheet.append(['WBS', '任務名稱', '開始', '工期（天）', '任務 ID'])
        worksheet.append(['1.4', '網頁設計', '2027-03-15', 4, self.tasks['2.3.1'].id])
        result = self.Task._linkdot_excel_import(self.project, self.to_bytes(workbook), apply=True)
        self.assertEqual(result['errors'], 0, result['lines'])
        task = self.tasks['2.3.1']
        self.assertEqual(task.parent_id, self.tasks['1'])
        self.assertEqual(task.wbs_code, '1.4')
        self.assertEqual(task.schedule_duration, 4)
        self.assertEqual(self.tasks['1.2'].name, '預算編列')  # not in the file: unchanged

    def test_errors(self):
        other = self.env['project.project'].create({'name': 'Other', 'allow_gantt': True})
        foreign = self.env['project.task'].create({'name': 'Foreign', 'project_id': other.id})
        workbook = openpyxl.Workbook()
        worksheet = workbook.active
        worksheet.append(['Task ID', 'WBS', 'Task Name', 'Start', 'Duration', 'Completion', 'Assignees', 'Predecessors'])
        worksheet.append([foreign.id, '5', 'Foreign', None, None, None, None, None])
        worksheet.append([None, '6', 'Bad values', 'soon', 0, 150, 'Nobody', '9.9'])
        worksheet.append([None, '6', 'Same WBS', None, None, None, None, None])
        worksheet.append([None, '7.1', 'No parent', None, None, None, None, None])
        worksheet.append([None, '8', '', None, None, None, None, '8'])
        result = self.Task._linkdot_excel_import(self.project, self.to_bytes(workbook), apply=True)
        messages = {line['row']: line['message'] for line in result['lines']}
        self.assertIn('is not a task of this project', messages[2])
        for text in ('Invalid start date', 'at least 1 day', 'between 0 and 100', 'Unknown user "Nobody"',
                     'Unknown predecessor 9.9'):
            self.assertIn(text, messages[3])
        self.assertIn('also on row 3', messages[4])
        self.assertIn('No task has the WBS 7', messages[5])
        self.assertIn('name is missing', messages[6])
        self.assertIn('cannot depend on itself', messages[6])
        self.assertEqual(result['errors'], 5)
        self.assertFalse(self.env['project.task'].search([('name', 'in', ['Bad values', 'No parent'])]))

    def test_cycle_rolls_back(self):
        workbook = openpyxl.Workbook()
        worksheet = workbook.active
        worksheet.append(['Task ID', 'WBS', 'Task Name', 'Predecessors'])
        worksheet.append([self.tasks['1.1'].id, '1.1', '需求確認（改）', '1.2'])
        worksheet.append([self.tasks['1.2'].id, '1.2', '預算編列', '1.1'])
        result = self.Task._linkdot_excel_import(self.project, self.to_bytes(workbook), apply=True)
        self.assertEqual(result['errors'], 1)
        self.assertEqual(result['lines'][0]['row'], 0)
        self.assertEqual(self.tasks['1.1'].name, '需求確認')  # nothing written

    def test_summary_and_file_checks(self):
        workbook = openpyxl.Workbook()
        worksheet = workbook.active
        worksheet.append(['Task ID', 'WBS', 'Task Name', 'Start', 'Duration'])
        worksheet.append([self.tasks['1'].id, '1', '前期規劃', '2028-01-03', 3])
        result = self.Task._linkdot_excel_import(self.project, self.to_bytes(workbook), apply=True)
        self.assertEqual(result['errors'], 0)
        self.assertIn('Summary task', result['lines'][0]['message'])
        self.assertEqual(self.tasks['1.1'].schedule_start, date(2027, 3, 1))
        with self.assertRaises(UserError):
            self.Task._linkdot_excel_import(self.project, b'not an excel file')
        workbook = openpyxl.Workbook()
        workbook.active.append(['Name only'])
        with self.assertRaises(UserError):
            self.Task._linkdot_excel_import(self.project, self.to_bytes(workbook))
        self.project.allow_gantt = False
        with self.assertRaises(UserError):
            self.Task._linkdot_excel_import(self.project, self.to_bytes(workbook))

    def test_wizard(self):
        workbook = self.export()
        self.rows_by_wbs(workbook.worksheets[0])['2.1'][2].value = '文案撰寫 v2'
        wizard = self.env['linkdot.gantt.excel.import'].with_user(self.user).create({
            'project_id': self.project.id,
            'file': base64.b64encode(self.to_bytes(workbook)).decode(),
            'filename': 'tasks.xlsx',
        })
        action = wizard.action_check()
        self.assertEqual(action['res_id'], wizard.id)
        self.assertEqual((wizard.state, wizard.error_count, wizard.update_count), ('checked', 0, len(self.tasks)))
        self.assertEqual(len(wizard.line_ids), len(self.tasks))
        action = wizard.action_import()
        self.assertEqual(action['tag'], 'display_notification')
        self.assertEqual(self.tasks['2.1'].name, '文案撰寫 v2')


    def test_link_types_and_lags(self):
        if 'linkdot.task.dependency' not in self.env:
            self.skipTest('needs linkdot_project_dependency')
        Details = self.env['linkdot.task.dependency'].sudo()
        Details.create({'task_id': self.tasks['1.2'].id, 'depends_on_id': self.tasks['1.1'].id,
                        'link_type': 'fs', 'lag': 2})
        rows = self.rows_by_wbs(self.export().worksheets[0])
        self.assertEqual(rows['1.2'][8].value, '1.1FS+2')
        workbook = openpyxl.Workbook()
        worksheet = workbook.active
        worksheet.append(['Task ID', 'WBS', 'Task Name', 'Predecessors'])
        worksheet.append([self.tasks['2.2'].id, '2.2', '視覺設計', '2.1SS+1'])
        result = self.Task._linkdot_excel_import(self.project, self.to_bytes(workbook), apply=True)
        self.assertEqual(result['errors'], 0, result['lines'])
        detail = Details.search([('task_id', '=', self.tasks['2.2'].id)])
        self.assertEqual((detail.depends_on_id, detail.link_type, detail.lag), (self.tasks['2.1'], 'ss', 1))
