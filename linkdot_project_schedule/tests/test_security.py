from datetime import date

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

from .common import ScheduleCase


@tagged('post_install', '-at_install', 'linkdot_project_schedule')
class TestScheduleService(ScheduleCase):
    """linkdot_schedule_apply: the batch service used by the Gantt chart."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.project_user = new_test_user(cls.env, 'gantt_user', groups='project.group_project_user')
        cls.employee = new_test_user(cls.env, 'gantt_reader', groups='base.group_user')

    def apply(self, updates, user=None):
        Task = self.env['project.task']
        if user:
            Task = Task.with_user(user)
        return Task.linkdot_schedule_apply(updates)

    def test_batch_update(self):
        t1, t2 = self.tasks['1.1'], self.tasks['1.2']
        self.apply([
            {'id': t1.id, 'values': {'schedule_start': '2027-03-02'}},
            {'id': t2.id, 'values': {'schedule_finish': '2027-03-12', 'physical_progress': 40,
                                     'name': '預算編列（修訂）', 'user_ids': [self.project_user.id]}},
        ], user=self.project_user)
        self.assertEqual((t1.schedule_start, t1.schedule_finish), (date(2027, 3, 2), date(2027, 3, 4)))
        self.assertEqual(t2.schedule_duration, 7)
        self.assertEqual(t2.physical_progress, 40)
        self.assertEqual(t2.name, '預算編列（修訂）')
        self.assertEqual(t2.user_ids, self.project_user)

    def test_failed_batch_is_rolled_back(self):
        t1, t2 = self.tasks['1.1'], self.tasks['1.2']
        before = (t1.schedule_start, t1.schedule_finish)
        with self.assertRaises(Exception):
            self.apply([
                {'id': t1.id, 'values': {'schedule_start': '2027-04-01'}},
                {'id': t2.id, 'values': {'physical_progress': 150}},
            ])
        t1.invalidate_recordset()
        self.assertEqual((t1.schedule_start, t1.schedule_finish), before)

    def test_refuses_unknown_fields_and_summary_tasks(self):
        with self.assertRaises(UserError):
            self.apply([{'id': self.tasks['1.1'].id, 'values': {'date_deadline': '2027-01-01'}}])
        with self.assertRaises(UserError):
            self.apply([{'id': self.tasks['1'].id, 'values': {'schedule_start': '2027-03-01'}}])
        # renaming a summary task is fine
        self.apply([{'id': self.tasks['1'].id, 'values': {'name': '規劃'}}])
        self.assertEqual(self.tasks['1'].name, '規劃')

    def test_refuses_projects_without_gantt(self):
        project = self.env['project.project'].create({'name': 'No Gantt'})
        task = self.env['project.task'].create({'name': 'T', 'project_id': project.id})
        with self.assertRaises(UserError):
            self.apply([{'id': task.id, 'values': {'schedule_start': '2027-03-01'}}])
        with self.assertRaises(UserError):
            task.linkdot_schedule_move('down')
        with self.assertRaises(UserError):
            self.env['project.task'].linkdot_schedule_create(project.id, 'New')
        # the native ORM keeps working on such projects
        task.schedule_start = date(2027, 3, 1)
        self.assertEqual(task.schedule_finish, date(2027, 3, 1))

    def test_stale_data_is_not_overwritten(self):
        task = self.tasks['1.1']
        loaded = fields.Datetime.to_string(task.write_date)
        self.env.cr.execute("UPDATE project_task SET write_date = write_date + interval '1 second' WHERE id = %s",
                            [task.id])
        task.invalidate_recordset(['write_date'])
        with self.assertRaises(UserError):
            self.apply([{'id': task.id, 'write_date': loaded, 'values': {'schedule_start': '2027-03-02'}}])
        current = fields.Datetime.to_string(task.write_date)
        self.apply([{'id': task.id, 'write_date': current, 'values': {'schedule_start': '2027-03-02'}}])

    def test_read_only_user_cannot_change_schedule(self):
        task = self.tasks['1.1']
        self.assertTrue(task.with_user(self.employee).schedule_start)  # can read
        with self.assertRaises(AccessError):
            self.apply([{'id': task.id, 'values': {'schedule_start': '2027-03-02'}}], user=self.employee)
        with self.assertRaises(AccessError):
            task.with_user(self.employee).linkdot_schedule_move('down')

    def test_followers_only_project_is_hidden(self):
        project = self.env['project.project'].create({
            'name': 'Secret', 'allow_gantt': True, 'privacy_visibility': 'followers',
        })
        secret = self.env['project.task'].create({'name': 'Secret task', 'project_id': project.id})
        with self.assertRaises(AccessError):
            self.apply([{'id': secret.id, 'values': {'schedule_start': '2027-03-02'}}], user=self.project_user)
        # the WBS and the roll-up only see readable tasks
        hidden_child = self.env['project.task'].create({
            'name': 'Hidden', 'project_id': project.id, 'parent_id': secret.id,
            'schedule_start': '2027-03-01', 'schedule_duration': 2,
        })
        self.assertTrue(secret.is_summary_task)
        self.assertEqual(secret.summary_start, date(2027, 3, 1))
        # the user follows the parent task only: the child stays invisible to them
        secret.message_subscribe(partner_ids=self.project_user.partner_id.ids)
        visible_secret = secret.with_user(self.project_user)
        self.assertEqual(visible_secret.wbs_code, '1')
        self.assertFalse(visible_secret.is_summary_task)   # nothing reveals the hidden child
        self.assertFalse(visible_secret.summary_start)
        with self.assertRaises(AccessError):
            hidden_child.with_user(self.project_user).read(['name'])

    def test_multi_company(self):
        company_b = self.env['res.company'].create({'name': 'Company B'})
        project_b = self.env['project.project'].create({
            'name': 'B project', 'allow_gantt': True, 'company_id': company_b.id,
        })
        task_b = self.env['project.task'].create({'name': 'B task', 'project_id': project_b.id,
                                                  'company_id': company_b.id})
        self.assertEqual(project_b.schedule_calendar_id, company_b.resource_calendar_id)
        with self.assertRaises(AccessError):
            self.apply([{'id': task_b.id, 'values': {'schedule_start': '2027-03-02'}}], user=self.project_user)
