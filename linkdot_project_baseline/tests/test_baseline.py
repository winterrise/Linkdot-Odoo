from odoo.exceptions import AccessError, UserError
from odoo.service.model import call_kw
from odoo.tests import new_test_user, tagged

from odoo.addons.linkdot_project_schedule.tests.common import ScheduleCase


@tagged('post_install', '-at_install', 'linkdot_project_baseline')
class TestBaseline(ScheduleCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.manager = new_test_user(cls.env, 'bl_manager', groups='project.group_project_manager')
        cls.user = new_test_user(cls.env, 'bl_user', groups='project.group_project_user')

    def save(self, name='Original plan', user=None):
        Task = self.env['project.task'].with_user(user or self.manager)
        return call_kw(Task, 'linkdot_baseline_create', [self.project.id, name], {})

    def load(self, choice=None, user=None, domain=None):
        Task = self.env['project.task'].with_user(user or self.user)
        kwargs = {'context': {'linkdot_baseline': choice}} if choice is not None else {}
        data = call_kw(Task, 'linkdot_gantt_load', [domain or [('project_id', '=', self.project.id)]], kwargs)
        rows = {row['id']: row for group in data['groups'] for row in group['rows']}
        return data, {code: rows.get(task.id) for code, task in self.tasks.items()}

    def test_snapshot(self):
        baseline = self.env['linkdot.project.baseline'].browse(self.save())
        self.assertEqual(baseline.name, 'Original plan')
        self.assertEqual(baseline.task_count, len(self.tasks))
        lines = {line.task_id: line for line in baseline.line_ids}
        line = lines[self.tasks['1.2']]
        self.assertEqual((line.start, line.finish, line.duration), (self.d('2027-03-04'), self.d('2027-03-10'), 5))
        # summary tasks keep their roll-up
        summary = lines[self.tasks['1']]
        self.assertTrue(summary.is_summary)
        self.assertEqual((summary.start, summary.finish), (self.d('2027-03-01'), self.d('2027-03-12')))
        self.assertEqual(baseline.create_uid, self.manager)

    def test_load_latest_and_variance(self):
        self.save('First')
        self.tasks['1.2'].write({'schedule_start': '2027-03-08'})   # 5 days: Mon 03-08 to Fri 03-12
        second = self.save('Second')
        self.tasks['1.3'].write({'schedule_start': '2027-03-15'})   # 2 days later than planned
        data, rows = self.load()
        project = data['groups'][0]['project']
        self.assertEqual([b['name'] for b in project['baselines']], ['Second', 'First'])
        self.assertEqual(project['baseline_id'], second)          # latest by default
        self.assertEqual(rows['1.2']['baseline_start'], '2027-03-08')
        self.assertEqual(rows['1.2']['finish_variance'], 0)
        self.assertEqual(rows['1.3']['baseline_start'], '2027-03-11')
        self.assertEqual(rows['1.3']['start_variance'], 2)        # working days (Fri 03-12, Mon 03-15)
        self.assertEqual(rows['1.3']['finish_variance'], 2)
        self.assertFalse(project['can_baseline'])                 # simple user

    def test_choose_baseline(self):
        first = self.save('First')
        self.tasks['1.2'].write({'schedule_start': '2027-03-08'})
        self.save('Second')
        _data, rows = self.load(first)
        self.assertEqual(rows['1.2']['baseline_start'], '2027-03-04')
        self.assertEqual(rows['1.2']['start_variance'], 2)
        data, rows = self.load('none')
        self.assertFalse(data['groups'][0]['project']['baseline_id'])
        self.assertFalse(rows['1.2']['baseline_start'])
        # a baseline of another project is ignored
        other = self.env['project.project'].create({'name': 'Other', 'allow_gantt': True})
        foreign = self.env['linkdot.project.baseline']._snapshot(other, 'X').id
        data, rows = self.load(foreign)
        self.assertFalse(data['groups'][0]['project']['baseline_id'])

    def test_new_and_earlier_tasks(self):
        self.save()
        new = self.env['project.task'].create({'name': 'New', 'project_id': self.project.id,
                                               'schedule_start': '2027-03-01', 'schedule_duration': 1})
        self.tasks['2.1'].write({'schedule_start': '2027-03-11'})  # 2 working days earlier
        data, rows = self.load()
        new_row = next(r for r in data['groups'][0]['rows'] if r['id'] == new.id)
        self.assertFalse(new_row['in_baseline'])
        self.assertIsNone(new_row['finish_variance'])
        self.assertEqual(rows['2.1']['start_variance'], -2)

    def test_access(self):
        with self.assertRaises(AccessError):
            self.save(user=self.user)
        with self.assertRaises(UserError):
            self.save('  ')
        baseline_id = self.save()
        with self.assertRaises(AccessError):
            call_kw(self.env['project.task'].with_user(self.user), 'linkdot_baseline_delete', [baseline_id], {})
        # simple users read the baselines only through the chart
        with self.assertRaises(AccessError):
            self.env['linkdot.project.baseline'].with_user(self.user).browse(baseline_id).read(['name'])
        _data, rows = self.load(user=self.user)
        self.assertEqual(rows['1.1']['baseline_start'], '2027-03-01')
        data, _rows = self.load(user=self.manager)
        self.assertTrue(data['groups'][0]['project']['can_baseline'])
        self.assertTrue(call_kw(self.env['project.task'].with_user(self.manager), 'linkdot_baseline_delete', [baseline_id], {}))
        self.assertFalse(self.env['linkdot.project.baseline'].browse(baseline_id).exists())

    def test_project_without_gantt(self):
        self.project.allow_gantt = False
        with self.assertRaises(AccessError):
            self.save()

    def test_task_deleted_and_project_deleted(self):
        baseline = self.env['linkdot.project.baseline'].browse(self.save())
        count = baseline.task_count
        self.tasks['4.3'].unlink()
        self.assertEqual(baseline.task_count, count - 1)
        project = self.env['project.project'].create({'name': 'Tmp', 'allow_gantt': True})
        tmp = self.env['linkdot.project.baseline']._snapshot(project, 'Tmp')
        project.unlink()
        self.assertFalse(tmp.exists())

    def test_range_extended(self):
        baseline = self.env['linkdot.project.baseline'].browse(self.save())
        line = baseline.line_ids.filtered(lambda l: l.task_id == self.tasks['1.1'])
        line.write({'start': '2020-01-06', 'finish': '2020-01-08'})
        data, _rows = self.load()
        self.assertEqual(data['range']['start'], '2019-01-01')
        self.assertIn('2020-01-04', data['non_working_days'])  # a Saturday

    def test_project_counter_and_action(self):
        self.save()
        self.save('Again')
        self.assertEqual(self.project.linkdot_baseline_count, 2)
        action = self.project.action_linkdot_baselines()
        self.assertEqual(action['views'], [(False, 'list'), (False, 'form')])  # opened from the chart
        self.assertEqual(self.env[action['res_model']].search(action['domain']).mapped('name'), ['Again', 'Original plan'])
