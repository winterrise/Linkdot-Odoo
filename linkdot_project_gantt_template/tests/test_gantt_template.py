from datetime import date

from odoo.tests import tagged

from odoo.addons.linkdot_project_schedule.tests.common import ScheduleCase


@tagged('post_install', '-at_install', 'linkdot_project_gantt_template')
class TestGanttTemplate(ScheduleCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.project.allow_task_dependencies = True
        cls.tasks['1.2'].depend_on_ids = [(4, cls.tasks['1.1'].id)]
        cls.tasks['2.2'].depend_on_ids = [(4, cls.tasks['2.1'].id)]
        cls.has_details = 'linkdot.task.dependency' in cls.env
        if cls.has_details:
            cls.env['project.task']._dependency_set_details(cls.tasks['2.1'], cls.tasks['2.2'], 'ss', 2)

    def by_name(self, project):
        return {task.name: task for task in self.env['project.task'].search([('project_id', '=', project.id)])}

    def make_template(self):
        self.project.action_create_template_from_project()
        return self.env['project.project'].search([('is_template', '=', True), ('name', '=', self.project.name)],
                                                  limit=1)

    def test_template_keeps_plan(self):
        template = self.make_template()
        self.assertTrue(template.allow_gantt)
        tasks = self.by_name(template)
        self.assertEqual(len(tasks), len(self.tasks))
        self.assertEqual((tasks['預算編列'].schedule_start, tasks['預算編列'].schedule_finish),
                         (date(2027, 3, 4), date(2027, 3, 10)))
        self.assertEqual(tasks['預算編列'].depend_on_ids, tasks['需求確認'])
        self.assertEqual(tasks['網頁設計'].wbs_code, '2.3.1')
        if self.has_details:
            detail = self.env['linkdot.task.dependency'].search([('task_id', '=', tasks['視覺設計'].id)])
            self.assertEqual((detail.depends_on_id, detail.link_type, detail.lag), (tasks['文案撰寫'], 'ss', 2))

    def test_duplicate_keeps_plan(self):
        copy = self.project.copy()
        tasks = self.by_name(copy)
        self.assertEqual(tasks['結案報告'].schedule_start, date(2027, 5, 31))
        self.assertEqual(tasks['前期規劃'].summary_start, date(2027, 3, 1))

    def test_create_from_template_moves_plan(self):
        template = self.make_template()
        project = template.with_context(linkdot_template_task_start='2028-01-01').action_create_from_template(
            {'name': '2028 年度募款活動'})
        tasks = self.by_name(project)
        self.assertEqual(len(tasks), len(self.tasks))
        # 2028-01-01 is a Saturday: the plan starts on Monday 2028-01-03
        self.assertEqual(tasks['需求確認'].schedule_start, date(2028, 1, 3))
        # 1.2 started 3 working days after 1.1, and lasts 5 working days
        task = tasks['預算編列']
        self.assertEqual((task.schedule_start, task.schedule_finish, task.schedule_duration),
                         (date(2028, 1, 6), date(2028, 1, 12), 5))
        self.assertEqual(tasks['前期規劃'].summary_start, date(2028, 1, 3))
        self.assertEqual(tasks['預算編列'].depend_on_ids, tasks['需求確認'])
        self.assertEqual(tasks['功能測試'].wbs_code, '2.3.3')
        if self.has_details:
            detail = self.env['linkdot.task.dependency'].search([('task_id', '=', tasks['視覺設計'].id)])
            self.assertEqual((detail.link_type, detail.lag), ('ss', 2))
        # the template is not changed
        self.assertEqual(self.by_name(template)['需求確認'].schedule_start, date(2027, 3, 1))

    def test_default_start_and_unplanned(self):
        self.tasks['4.3'].with_context(linkdot_schedule_raw=True).write(
            {'schedule_start': False, 'schedule_finish': False})
        template = self.make_template()
        template.write({'date_start': date(2027, 3, 1), 'date': date(2027, 6, 30)})
        project = template.action_create_from_template({'name': 'X', 'date_start': date(2029, 3, 5)})
        tasks = self.by_name(project)
        self.assertEqual(tasks['需求確認'].schedule_start, date(2029, 3, 5))
        self.assertFalse(tasks['結案報告'].schedule_start)

    def test_wizard(self):
        template = self.make_template()
        template.write({'date_start': date(2027, 3, 1), 'date': date(2027, 6, 30)})
        wizard = self.env['project.template.create.wizard'].with_context(template_id=template.id).create({
            'name': '2028 年度募款活動', 'linkdot_task_start': date(2028, 1, 3)})
        self.assertTrue(wizard.linkdot_template_planned)
        # last task 4.3: 2027-05-31 + 5 days; 65 working days after 2027-03-01
        self.assertEqual(wizard.linkdot_task_finish, date(2028, 4, 7))
        wizard.create_project_from_template()
        project = self.env['project.project'].search([('name', '=', '2028 年度募款活動')])
        # no project dates chosen: they follow the plan (same span as the template)
        self.assertEqual((project.date_start, project.date), (date(2028, 1, 3), date(2028, 5, 3)))
        tasks = self.by_name(project)
        self.assertEqual(tasks['需求確認'].schedule_start, date(2028, 1, 3))
        self.assertEqual(tasks['結案報告'].schedule_finish, date(2028, 4, 7))
        empty = self.env['project.project'].create({'name': 'Empty', 'is_template': True})
        wizard = self.env['project.template.create.wizard'].with_context(template_id=empty.id).create({'name': 'E'})
        self.assertFalse(wizard.linkdot_template_planned)
