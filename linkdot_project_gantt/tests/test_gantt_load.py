from odoo.exceptions import ValidationError
from odoo.tests import new_test_user, tagged

from odoo.addons.linkdot_project_schedule.tests.common import ScheduleCase


@tagged('post_install', '-at_install', 'linkdot_project_gantt')
class TestGanttLoad(ScheduleCase):

    def load(self, domain=None, user=None):
        Task = self.env['project.task']
        if user:
            Task = Task.with_user(user)
        return Task.linkdot_gantt_load(domain or [('project_id', '=', self.project.id)])

    def rows_by_name(self, data):
        return {row['name']: row for group in data['groups'] for row in group['rows']}

    def test_full_project(self):
        data = self.load()
        self.assertEqual(len(data['groups']), 1)
        rows = data['groups'][0]['rows']
        self.assertEqual([r['wbs'] for r in rows][:4], ['1', '1.1', '1.2', '1.3'])
        self.assertEqual(len(rows), len(self.tasks))
        by_name = self.rows_by_name(data)
        summary = by_name['活動網站']
        self.assertTrue(summary['is_summary'])
        self.assertEqual((summary['start'], summary['finish'], summary['duration']), ('2027-03-22', '2027-04-15', 19))
        self.assertEqual(by_name['網頁設計']['depth'], 2)
        self.assertTrue(all(r['can_write'] for r in rows))
        self.assertEqual(data['default_scale'], 'week')
        self.assertTrue(data['can_create'])
        # non-working days come from the project calendar (Saturday 2027-03-06)
        self.assertIn('2027-03-06', data['non_working_days'])
        self.assertNotIn('2027-03-05', data['non_working_days'])
        self.assertLessEqual(data['range']['start'], '2027-01-01')
        self.assertGreaterEqual(data['range']['end'], '2027-12-31')

    def test_filter_keeps_structure_and_wbs(self):
        data = self.load([('project_id', '=', self.project.id), ('name', '=', '前端開發')])
        rows = data['groups'][0]['rows']
        self.assertEqual([r['name'] for r in rows], ['宣傳製作', '活動網站', '前端開發'])
        self.assertEqual([r['context_only'] for r in rows], [True, True, False])
        self.assertEqual([r['wbs'] for r in rows], ['2', '2.3', '2.3.2'])  # not renumbered
        # the summary still rolls up all its sub-tasks, not only the filtered one
        self.assertEqual(rows[1]['start'], '2027-03-22')
        self.assertEqual(rows[1]['finish'], '2027-04-15')

    def test_several_projects_are_separate(self):
        other = self.env['project.project'].create({'name': 'Other', 'allow_gantt': False})
        self.env['project.task'].create({'name': 'Other task', 'project_id': other.id})
        data = self.load([('project_id', 'in', (self.project | other).ids)])
        self.assertEqual(len(data['groups']), 2)
        other_group = next(g for g in data['groups'] if g['project']['id'] == other.id)
        self.assertFalse(other_group['project']['allow_gantt'])
        self.assertEqual(other_group['rows'][0]['wbs'], '1')
        self.assertFalse(data['can_create'])

    def test_milestones_and_flags(self):
        self.project.allow_milestones = True
        self.env.user.group_ids |= self.env.ref('project.group_project_milestone')
        self.env['project.milestone'].create({'name': '上線', 'project_id': self.project.id, 'deadline': '2027-04-20'})
        self.tasks['1.1'].write({'date_deadline': '2027-03-02 10:00:00', 'state': '1_done'})
        data = self.load()
        self.assertEqual(data['groups'][0]['milestones'][0]['deadline'], '2027-04-20')
        row = self.rows_by_name(data)['需求確認']
        self.assertTrue(row['is_closed'])
        self.assertTrue(row['is_done'])
        self.assertEqual(row['deadline'], '2027-03-02')  # in the user's timezone

    def test_read_only_user(self):
        reader = new_test_user(self.env, 'gantt_viewer', groups='base.group_user')
        data = self.load(user=reader)
        rows = data['groups'][0]['rows']
        self.assertTrue(rows)
        self.assertFalse(any(r['can_write'] for r in rows))

    def test_private_tasks(self):
        task = self.env['project.task'].create({'name': 'Private', 'user_ids': [(4, self.env.uid)]})
        data = self.load([('id', '=', task.id)])
        self.assertFalse(data['groups'][0]['project'])
        self.assertEqual(data['groups'][0]['rows'][0]['wbs'], '')

    def test_action_offers_gantt_only_when_enabled(self):
        views = [view_type for _id, view_type in self.project.action_view_tasks()['views']]
        self.assertIn('linkdot_gantt', views)
        self.assertLess(views.index('list'), views.index('linkdot_gantt'))
        self.project.allow_gantt = False
        views = [view_type for _id, view_type in self.project.action_view_tasks()['views']]
        self.assertNotIn('linkdot_gantt', views)
        self.assertIn('kanban', views)

    def test_view_validation(self):
        View = self.env['ir.ui.view']
        View.create({'name': 'ok', 'model': 'project.task', 'arch': '<linkdot_gantt default_scale="month"/>'})
        with self.assertRaises(ValidationError):
            View.create({'name': 'bad', 'model': 'project.task', 'arch': '<linkdot_gantt foo="1"/>'})
        with self.assertRaises(ValidationError):
            View.create({'name': 'bad', 'model': 'project.task', 'arch': '<linkdot_gantt default_scale="hour"/>'})

    def test_uninstall_hook_cleans_actions(self):
        from .. import uninstall_hook
        action = self.env.ref('project.act_project_project_2_project_task_all')
        self.assertIn('linkdot_gantt', action.view_mode)
        uninstall_hook(self.env)
        self.assertNotIn('linkdot_gantt', action.view_mode)
        self.assertIn('kanban', action.view_mode)

    def test_query_count_does_not_grow_with_tasks(self):
        """Batch reads: loading twice as many tasks must not double the queries."""
        self.load()  # warm caches
        self.env.invalidate_all()
        with self.assertQueryCount(200):
            self.load()
        big = self.env['project.project'].create({'name': 'Big', 'allow_gantt': True,
                                                  'schedule_calendar_id': self.calendar.id})
        self.create_wbs(big, [(f'{i}', f'T{i}', ('2027-03-01', 2)) for i in range(1, 201)])
        self.env.invalidate_all()
        with self.assertQueryCount(200):
            self.load([('project_id', '=', big.id)])
