import json
from datetime import date

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.linkdot_project_gantt_print.services import gantt_svg
from odoo.addons.linkdot_project_schedule.tests.common import ScheduleCase


@tagged('post_install', '-at_install', 'linkdot_project_gantt_print')
class TestGanttSvg(TransactionCase):

    def test_text_fitting(self):
        self.assertEqual(gantt_svg.fit_text('abc', 50, 2.6), 'abc')
        cut = gantt_svg.fit_text('環境保育募款活動網站前端開發', 10, 2.6)
        self.assertTrue(cut.endswith('…'))
        self.assertLessEqual(gantt_svg.text_width(cut, 2.6), 10)
        self.assertEqual(gantt_svg.fit_text('環境', 0.5, 2.6), '')

    def test_units_and_scale(self):
        self.assertEqual(gantt_svg.choose_units(5), ('month', 'day'))
        self.assertEqual(gantt_svg.choose_units(1), ('month', 'week'))
        self.assertEqual(gantt_svg.choose_units(0.3), ('year', 'month'))
        self.assertEqual(gantt_svg.choose_units(0.05), ('year', 'quarter'))
        scale = gantt_svg.Scale(date(2027, 3, 1), date(2027, 3, 31), 100, 155)
        self.assertEqual(scale.mm_per_day, 5)
        self.assertEqual(scale.x(date(2027, 3, 2)), 105)
        self.assertEqual(scale.x(date(2027, 2, 1)), 100)  # clamped
        self.assertEqual(scale.x(date(2027, 5, 1)), 255)
        weeks = scale.cells('week')
        self.assertEqual(weeks[0][0], date(2027, 3, 1))  # a Monday
        self.assertEqual(len(weeks), 5)

    def test_pagination(self):
        per_page = gantt_svg.rows_per_page(193)
        self.assertEqual(per_page, 28)
        rows = [{'type': 'task', 'id': i} for i in range(60)]
        pages = gantt_svg.paginate(rows, 193)
        self.assertEqual([len(p) for p in pages], [28, 28, 4])
        self.assertEqual(gantt_svg.paginate([], 193), [[]])

    def test_default_period(self):
        rows = [{'start': date(2027, 3, 1), 'finish': date(2027, 5, 31)}, {'start': None}]
        first, last = gantt_svg.default_period(rows)
        self.assertEqual((first, last), (date(2027, 2, 26), date(2027, 6, 3)))
        first, last = gantt_svg.default_period([], today=date(2027, 3, 4))
        self.assertEqual((first, last), (date(2027, 3, 1), date(2027, 3, 28)))


@tagged('post_install', '-at_install', 'linkdot_project_gantt_print')
class TestGanttPrint(ScheduleCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = new_test_user(cls.env, 'gp_user', groups='project.group_project_user')
        cls.tasks['2.3.2'].name = '前端開發 <script>'

    def wizard(self, **values):
        Wizard = self.env['linkdot.gantt.print.wizard'].with_user(self.user).with_context(
            linkdot_print_domain=json.dumps([('project_id', '=', self.project.id)]),
            linkdot_print_project_id=self.project.id,
        )
        return Wizard.create(values)

    def test_defaults(self):
        wizard = self.wizard()
        self.assertEqual(wizard.title, self.project.display_name)
        self.assertEqual(wizard.task_count, len(self.tasks))
        # project from 2027-03-01 to 2027-06-04, with a margin
        self.assertLess(wizard.date_from, date(2027, 3, 1))
        self.assertGreater(wizard.date_to, date(2027, 6, 4))
        self.assertEqual((wizard.paper, wizard.orientation), ('a4', 'landscape'))

    def test_pages(self):
        wizard = self.wizard(col_users=True, col_progress=True)
        pages = wizard._print_pages()
        self.assertEqual(len(pages), 1)
        svg = str(pages[0])
        self.assertTrue(svg.startswith('<svg xmlns="http://www.w3.org/2000/svg" width="276mm" height="193mm" style="display:block;max-width:none;width:276mm;height:193mm"'))
        self.assertIn('2027 年度環境保育募款活動', svg)
        self.assertIn('>1.2<', svg)
        self.assertIn('前端開發 &lt;script&gt;', svg)  # escaped
        self.assertNotIn('<script>', svg)
        self.assertIn('Page 1 / 1', svg)
        # portrait A3 has more rows per page, many tasks continue on the next pages
        self.env['project.task'].create([
            {'name': f'Extra {i}', 'project_id': self.project.id, 'schedule_start': '2027-03-01', 'schedule_duration': 2}
            for i in range(40)
        ])
        self.assertEqual(len(self.wizard()._print_pages()), 3)  # 59 rows, 28 per A4 landscape page
        self.assertEqual(len(self.wizard(paper='a3', orientation='portrait')._print_pages()), 1)

    def test_period_checks(self):
        wizard = self.wizard()
        wizard.date_to = date(2027, 1, 1)
        wizard.date_from = date(2027, 2, 1)
        with self.assertRaises(UserError):
            wizard.action_print()
        wizard.date_from = date(2010, 1, 1)
        with self.assertRaises(UserError):
            wizard._print_pages()
        with self.assertRaises(UserError):
            self.env['linkdot.gantt.print.wizard'].with_context(linkdot_print_domain='{"a": 1}').create({})

    def test_report_action_and_pdf(self):
        wizard = self.wizard(paper='a3', orientation='portrait')
        action = wizard.action_print()
        self.assertEqual(action['report_name'], 'linkdot_project_gantt_print.gantt_pdf_a3_portrait')
        report = self.env.ref('linkdot_project_gantt_print.report_gantt_a3_portrait')
        html = report.with_user(self.user)._render_qweb_html(report.report_name, wizard.ids)[0]
        self.assertIn(b'<svg', html)
        self.assertIn('前端開發'.encode(), html)

    def test_only_readable_tasks(self):
        secret = self.env['project.project'].create({'name': 'Secret', 'privacy_visibility': 'followers'})
        self.env['project.task'].create({'name': 'Hidden task', 'project_id': secret.id,
                                         'schedule_start': '2027-03-01', 'schedule_duration': 1})
        Wizard = self.env['linkdot.gantt.print.wizard'].with_user(self.user).with_context(
            linkdot_print_domain=json.dumps([('schedule_start', '!=', False)]))
        svg = ''.join(str(p) for p in Wizard.create({})._print_pages())
        self.assertNotIn('Hidden task', svg)
        self.assertIn('需求確認', svg)
