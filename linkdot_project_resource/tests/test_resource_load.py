from datetime import date

from odoo.exceptions import AccessError, UserError
from odoo.service.model import call_kw
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.linkdot_project_resource.services import load as load_rules
from odoo.addons.linkdot_project_schedule.tests.common import ScheduleCase


@tagged('post_install', '-at_install', 'linkdot_project_resource')
class TestLoadRules(TransactionCase):

    def test_task_hours(self):
        self.assertEqual(load_rules.task_hours(20, 5, 8), 20)
        self.assertEqual(load_rules.task_hours(0, 5, 8), 40)
        self.assertEqual(load_rules.task_hours(False, 3, 7.5), 22.5)

    def test_spread(self):
        weekday = lambda d: d.weekday() < 5  # noqa: E731
        # Thursday to Wednesday: 5 working days
        days = load_rules.spread(date(2027, 3, 4), date(2027, 3, 10), weekday, 20, 2)
        self.assertEqual(len(days), 5)
        self.assertNotIn(date(2027, 3, 6), days)
        self.assertAlmostEqual(days[date(2027, 3, 4)], 2.0)
        # planned on a weekend only: the hours are kept
        days = load_rules.spread(date(2027, 3, 6), date(2027, 3, 7), weekday, 8, 1)
        self.assertEqual(days, {date(2027, 3, 6): 4.0, date(2027, 3, 7): 4.0})
        self.assertEqual(load_rules.spread(date(2027, 3, 4), date(2027, 3, 4), weekday, 8, 0), {})
        self.assertTrue(load_rules.is_overloaded(8.01, 8))
        self.assertFalse(load_rules.is_overloaded(8.001, 8))


@tagged('post_install', '-at_install', 'linkdot_project_resource')
class TestResourceLoad(ScheduleCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.alice = new_test_user(cls.env, 'rl_alice', groups='project.group_project_user', name='Alice')
        cls.bob = new_test_user(cls.env, 'rl_bob', groups='project.group_project_user', name='Bob')
        cls.viewer = new_test_user(cls.env, 'rl_viewer', groups='project.group_project_user', name='Viewer')
        # personal working schedule of Alice: the 40h calendar of the tests
        cls.alice_resource = cls.env['resource.resource'].create({
            'name': 'Alice', 'user_id': cls.alice.id, 'calendar_id': cls.calendar.id,
            'tz': 'Asia/Taipei', 'company_id': cls.company.id,
        })
        cls.company.resource_calendar_id = cls.calendar

    def load(self, users, start='2027-03-01', end='2027-03-31', user=None):
        Task = self.env['project.task'].with_user(user or self.viewer)
        data = call_kw(Task, 'linkdot_resource_load', [[u.id for u in users], start, end], {})
        return {entry['id']: entry for entry in data['users']}

    def test_capacity_and_default_hours(self):
        # 1.2 預算編列: 2027-03-04 (Thu) .. 2027-03-10 (Wed), 5 working days, no allocated time
        self.tasks['1.2'].user_ids = self.alice
        alice = self.load([self.alice])[self.alice.id]
        self.assertEqual(alice['name'], 'Alice')
        self.assertEqual(alice['capacity']['2027-03-04'], 8.0)
        self.assertNotIn('2027-03-06', alice['capacity'])  # Saturday
        self.assertEqual(len(alice['capacity']), 23)  # working days of March 2027
        self.assertEqual(sorted(alice['load']), ['2027-03-04', '2027-03-05', '2027-03-08', '2027-03-09', '2027-03-10'])
        self.assertEqual(alice['load']['2027-03-08'], 8.0)  # a full working day
        self.assertEqual(alice['tasks'][0]['name'], '預算編列')
        self.assertEqual(alice['tasks'][0]['hours'], 40.0)

    def test_allocated_hours_shared_between_assignees(self):
        task = self.tasks['1.2']
        task.write({'user_ids': [(6, 0, (self.alice | self.bob).ids)], 'allocated_hours': 20})
        data = self.load([self.alice, self.bob])
        self.assertEqual(list(data), [self.alice.id, self.bob.id])  # sorted by name
        for entry in data.values():
            self.assertEqual(entry['load']['2027-03-04'], 2.0)
            self.assertEqual(entry['tasks'][0]['hours'], 10.0)
        # Bob has no personal schedule: the company calendar
        self.assertEqual(data[self.bob.id]['capacity']['2027-03-04'], 8.0)

    def test_across_projects_and_overload(self):
        self.tasks['1.2'].user_ids = self.alice
        other = self.env['project.project'].create({'name': 'Other', 'privacy_visibility': 'employees'})
        self.env['project.task'].create({
            'name': 'Other work', 'project_id': other.id, 'user_ids': [(6, 0, self.alice.ids)],
            'schedule_start': '2027-03-08', 'schedule_duration': 1, 'allocated_hours': 4,
        })
        alice = self.load([self.alice])[self.alice.id]
        self.assertEqual(alice['load']['2027-03-08'], 12.0)
        self.assertTrue(load_rules.is_overloaded(alice['load']['2027-03-08'], alice['capacity']['2027-03-08']))
        self.assertEqual(alice['load']['2027-03-09'], 8.0)
        self.assertEqual({t['project'] for t in alice['tasks']}, {self.project.display_name, 'Other'})

    def test_summary_and_closed_tasks_left_out(self):
        self.tasks['1'].user_ids = self.alice  # summary task
        self.tasks['1.1'].write({'user_ids': [(6, 0, self.alice.ids)], 'state': '1_done'})
        self.tasks['2.1'].write({'user_ids': [(6, 0, self.alice.ids)], 'state': '1_canceled'})
        alice = self.load([self.alice])[self.alice.id]
        self.assertEqual(alice['load'], {})
        self.assertEqual(alice['tasks'], [])

    def test_private_project_counted_without_name(self):
        secret = self.env['project.project'].create({'name': 'Secret', 'privacy_visibility': 'followers'})
        self.env['project.task'].create({
            'name': 'Secret task', 'project_id': secret.id, 'user_ids': [(6, 0, self.alice.ids)],
            'schedule_start': '2027-03-08', 'schedule_duration': 2, 'allocated_hours': 6,
        })
        alice = self.load([self.alice])[self.alice.id]
        self.assertEqual(alice['load']['2027-03-08'], 3.0)
        self.assertEqual(alice['hidden']['2027-03-08'], 3.0)
        self.assertEqual(alice['tasks'], [])
        # Alice herself can read it
        alice = self.load([self.alice], user=self.alice)[self.alice.id]
        self.assertEqual(alice['hidden'], {})
        self.assertEqual(alice['tasks'][0]['name'], 'Secret task')

    def test_time_off_reduces_capacity(self):
        self.env['resource.calendar.leaves'].create({
            'name': 'Day off', 'resource_id': self.alice_resource.id, 'calendar_id': self.calendar.id,
            'date_from': '2027-03-04 00:00:00', 'date_to': '2027-03-04 23:59:59',  # UTC: 08:00 -> next day
        })
        alice = self.load([self.alice])[self.alice.id]
        self.assertNotIn('2027-03-04', alice['capacity'])
        self.assertEqual(alice['capacity']['2027-03-05'], 8.0)

    def test_period_clipped(self):
        self.tasks['1.2'].user_ids = self.alice
        alice = self.load([self.alice], start='2027-03-08', end='2027-03-09')[self.alice.id]
        self.assertEqual(sorted(alice['load']), ['2027-03-08', '2027-03-09'])
        self.assertEqual(sorted(alice['tasks'][0]['days']), ['2027-03-08', '2027-03-09'])
        self.assertEqual(sorted(alice['capacity']), ['2027-03-08', '2027-03-09'])

    def test_invalid_requests(self):
        with self.assertRaises(UserError):
            self.load([self.alice], start='2027-03-31', end='2027-03-01')
        with self.assertRaises(UserError):
            self.load([self.alice], start='not a date')
        Task = self.env['project.task'].with_user(self.viewer)
        with self.assertRaises(UserError):
            call_kw(Task, 'linkdot_resource_load', [['x'], '2027-03-01', '2027-03-31'], {})
        portal = new_test_user(self.env, 'rl_portal', groups='base.group_portal')
        with self.assertRaises(AccessError):
            self.load([self.alice], user=portal)
        # unknown and portal people are ignored
        self.assertEqual(self.load([portal]), {})
