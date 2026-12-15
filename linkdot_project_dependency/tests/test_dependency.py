from datetime import date

from odoo.exceptions import UserError, ValidationError
from odoo.tests import new_test_user, tagged

from odoo.addons.linkdot_project_schedule.tests.common import ScheduleCase

from ..services import dependency_rules as rules


@tagged('post_install', '-at_install', 'linkdot_project_dependency')
class TestDependencyRules(ScheduleCase):
    """Rules on the Monday-Friday test calendar (2027-03-01 is a Monday)."""

    def setUp(self):
        super().setUp()
        self.cal = self.project._get_working_calendar()

    def es(self, link_type, lag, pred, duration=1):
        return rules.earliest_start(self.cal, link_type, lag, self.d(pred[0]), self.d(pred[1]), duration)

    def test_shift(self):
        self.assertEqual(rules.shift_working_days(self.cal, self.d('2027-03-05'), 1), self.d('2027-03-08'))
        self.assertEqual(rules.shift_working_days(self.cal, self.d('2027-03-08'), -1), self.d('2027-03-05'))
        self.assertEqual(rules.shift_working_days(self.cal, self.d('2027-03-06'), 0), self.d('2027-03-08'))

    def test_finish_to_start(self):
        pred = ('2027-03-01', '2027-03-03')  # Mon-Wed
        self.assertEqual(self.es(rules.FS, 0, pred), self.d('2027-03-04'))
        self.assertEqual(self.es(rules.FS, 2, pred), self.d('2027-03-08'))
        self.assertEqual(self.es(rules.FS, -1, pred), self.d('2027-03-03'))  # lead: overlap one day
        # a Friday finish: the successor starts on Monday
        self.assertEqual(self.es(rules.FS, 0, ('2027-03-01', '2027-03-05')), self.d('2027-03-08'))

    def test_start_to_start(self):
        pred = ('2027-03-01', '2027-03-03')
        self.assertEqual(self.es(rules.SS, 0, pred), self.d('2027-03-01'))
        self.assertEqual(self.es(rules.SS, 3, pred), self.d('2027-03-04'))

    def test_finish_to_finish(self):
        # predecessor finishes Wed 03-10, successor of 2 days finishes at the earliest that day
        self.assertEqual(self.es(rules.FF, 0, ('2027-03-04', '2027-03-10'), duration=2), self.d('2027-03-09'))
        self.assertEqual(self.es(rules.FF, 2, ('2027-03-04', '2027-03-10'), duration=2), self.d('2027-03-11'))

    def test_start_to_finish(self):
        # predecessor starts Monday 03-08: the successor finishes at the earliest on Friday 03-05
        self.assertEqual(self.es(rules.SF, 0, ('2027-03-08', '2027-03-09'), duration=1), self.d('2027-03-05'))
        self.assertEqual(self.es(rules.SF, 0, ('2027-03-08', '2027-03-09'), duration=3), self.d('2027-03-03'))

    def test_unscheduled_respects(self):
        self.assertTrue(rules.is_respected(self.cal, rules.FS, 0, None, None, self.d('2027-03-01'), 1))
        self.assertTrue(rules.is_respected(self.cal, rules.FS, 0, self.d('2027-03-01'), self.d('2027-03-03'), None, 0))


@tagged('post_install', '-at_install', 'linkdot_project_dependency')
class TestDependencyPush(ScheduleCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.project.allow_task_dependencies = True

    def link(self, pred, succ, link_type='fs', lag=0):
        return self.env['project.task'].linkdot_dependency_create(self.tasks[pred].id, self.tasks[succ].id, link_type, lag)

    def dates(self, code):
        task = self.tasks[code]
        task.invalidate_recordset()
        return task.schedule_start, task.schedule_finish, task.schedule_duration

    def test_link_respected_moves_nothing(self):
        self.assertEqual(self.link('1.2', '1.3'), [])
        self.assertEqual(self.dates('1.3'), (self.d('2027-03-11'), self.d('2027-03-12'), 2))
        self.assertIn(self.tasks['1.2'], self.tasks['1.3'].depend_on_ids)  # native relation

    def test_move_predecessor_pushes_successor(self):
        self.link('1.2', '1.3')
        self.tasks['1.2'].write({'schedule_start': '2027-03-08'})  # 5 days -> Fri 03-12
        self.assertEqual(self.dates('1.3'), (self.d('2027-03-15'), self.d('2027-03-16'), 2))

    def test_chain_is_pushed(self):
        self.link('1.1', '1.2')
        self.link('1.2', '1.3')
        self.tasks['1.1'].write({'schedule_duration': 5})  # finishes Fri 03-05
        self.assertEqual(self.dates('1.2'), (self.d('2027-03-08'), self.d('2027-03-12'), 5))
        self.assertEqual(self.dates('1.3'), (self.d('2027-03-15'), self.d('2027-03-16'), 2))

    def test_never_pulled_earlier(self):
        self.link('1.2', '1.3')
        self.tasks['1.2'].write({'schedule_start': '2027-03-01'})
        self.assertEqual(self.dates('1.3'), (self.d('2027-03-11'), self.d('2027-03-12'), 2))

    def test_successor_moved_by_user_is_not_corrected(self):
        self.link('1.2', '1.3')
        self.tasks['1.3'].write({'schedule_start': '2027-03-01'})
        self.assertEqual(self.dates('1.3')[0], self.d('2027-03-01'))
        data = self.env['project.task'].linkdot_gantt_load([('project_id', '=', self.project.id)])
        [link] = data['links']
        self.assertTrue(link['violated'])

    def test_start_to_start_with_lag_and_update(self):
        moved = self.link('2.1', '2.2', 'ss', 3)  # 2.1 starts Mon 03-15 -> 2.2 at the earliest Thu 03-18
        self.assertEqual(moved, [self.tasks['2.2'].id])
        self.assertEqual(self.dates('2.2'), (self.d('2027-03-18'), self.d('2027-03-29'), 8))
        details = self.env['linkdot.task.dependency'].search([('task_id', '=', self.tasks['2.2'].id)])
        self.assertEqual((details.link_type, details.lag), ('ss', 3))
        self.env['project.task'].linkdot_dependency_update(self.tasks['2.1'].id, self.tasks['2.2'].id, 'ss', 5)
        self.assertEqual(self.dates('2.2')[0], self.d('2027-03-22'))
        # back to FS without lag: the details row is not needed any more
        self.env['project.task'].linkdot_dependency_update(self.tasks['2.1'].id, self.tasks['2.2'].id, 'fs', 0)
        self.assertFalse(details.exists())

    def test_delete_and_native_removal_clean_details(self):
        self.link('2.1', '2.2', 'ss', 1)
        Details = self.env['linkdot.task.dependency']
        self.env['project.task'].linkdot_dependency_delete(self.tasks['2.1'].id, self.tasks['2.2'].id)
        self.assertFalse(Details.search([('task_id', '=', self.tasks['2.2'].id)]))
        self.assertNotIn(self.tasks['2.1'], self.tasks['2.2'].depend_on_ids)
        # removed from the native form
        self.link('2.1', '2.2', 'ss', 1)
        self.tasks['2.2'].write({'depend_on_ids': [(3, self.tasks['2.1'].id)]})
        self.assertFalse(Details.search([('task_id', '=', self.tasks['2.2'].id)]))

    def test_native_link_is_finish_to_start(self):
        self.tasks['1.3'].write({'depend_on_ids': [(4, self.tasks['2.1'].id)]})  # 2.1 finishes Fri 03-19
        self.assertEqual(self.dates('1.3'), (self.d('2027-03-22'), self.d('2027-03-23'), 2))

    def test_summary_predecessor(self):
        self.link('1', '2.1')  # summary 1 finishes Fri 03-12, 2.1 starts Mon 03-15: respected
        self.assertEqual(self.dates('2.1')[0], self.d('2027-03-15'))
        self.tasks['1.3'].write({'schedule_start': '2027-03-15'})  # summary 1 now finishes Tue 03-16
        self.assertEqual(self.dates('2.1'), (self.d('2027-03-17'), self.d('2027-03-23'), 5))

    def test_summary_successor_and_closed_task_are_not_moved(self):
        self.link('1.3', '2.3')  # summary successor
        self.tasks['2.1'].write({'state': '1_done'})
        self.link('1.3', '2.1')
        self.tasks['1.3'].write({'schedule_start': '2027-04-26'})
        self.assertEqual(self.dates('2.3.1')[0], self.d('2027-03-22'))
        self.assertEqual(self.dates('2.1')[0], self.d('2027-03-15'))
        data = self.env['project.task'].linkdot_gantt_load([('project_id', '=', self.project.id)])
        self.assertTrue(all(link['violated'] for link in data['links']))

    def test_unscheduled_successor_stays_unscheduled(self):
        task = self.env['project.task'].create({'name': 'Later', 'project_id': self.project.id})
        task.write({'depend_on_ids': [(4, self.tasks['1.3'].id)]})
        self.tasks['1.3'].write({'schedule_start': '2027-04-26'})
        self.assertFalse(task.schedule_start)

    def test_create_with_predecessor(self):
        task = self.env['project.task'].create({
            'name': 'After approval', 'project_id': self.project.id,
            'schedule_start': '2027-03-01', 'schedule_duration': 2,
            'depend_on_ids': [(4, self.tasks['1.3'].id)],
        })
        self.assertEqual((task.schedule_start, task.schedule_finish), (self.d('2027-03-15'), self.d('2027-03-16')))

    def test_project_without_dependencies(self):
        self.project.allow_task_dependencies = False
        with self.assertRaises(UserError):
            self.link('1.2', '1.3')
        self.tasks['1.3'].write({'depend_on_ids': [(4, self.tasks['1.2'].id)]})
        self.tasks['1.2'].write({'schedule_start': '2027-03-08'})
        self.assertEqual(self.dates('1.3')[0], self.d('2027-03-11'))  # not scheduled by the Gantt

    def test_invalid_links(self):
        with self.assertRaises(UserError):
            self.link('1.2', '1.2')
        self.link('1.1', '1.2')
        with self.assertRaises(UserError):
            self.link('1.1', '1.2')
        with self.assertRaises(UserError):
            self.link('1.2', '1.1')
        self.link('1.2', '1.3')
        with self.assertRaises(ValidationError):
            self.link('1.3', '1.1')  # native cycle check
        with self.assertRaises(UserError):
            self.link('2.1', '2.2', 'xx')
        with self.assertRaises(UserError):
            self.link('2.1', '2.2', 'fs', 1.5)

    def test_successor_not_writable_rolls_back(self):
        other = self.env['project.project'].create({
            'name': 'Restricted', 'allow_gantt': True, 'allow_task_dependencies': True,
            'privacy_visibility': 'followers', 'schedule_calendar_id': self.calendar.id,
        })
        hidden = self.env['project.task'].create({
            'name': 'Hidden', 'project_id': other.id, 'schedule_start': '2027-03-15', 'schedule_duration': 1,
        })
        self.env['project.task'].linkdot_dependency_create(self.tasks['1.3'].id, hidden.id, 'fs', 0)
        user = new_test_user(self.env, 'dep_user', groups='project.group_project_user')
        self.project.privacy_visibility = 'employees'
        with self.assertRaises(UserError):
            self.tasks['1.3'].with_user(user).write({'schedule_start': '2027-03-18'})
        self.assertEqual(self.dates('1.3')[0], self.d('2027-03-11'))
        self.assertEqual(hidden.schedule_start, self.d('2027-03-15'))

    def test_load_links(self):
        self.link('2.1', '2.2', 'ss', 3)
        self.link('1.3', '2.1')
        data = self.env['project.task'].linkdot_gantt_load([('project_id', '=', self.project.id)])
        self.assertTrue(data['groups'][0]['project']['allow_dependencies'])
        by_key = {link['key']: link for link in data['links']}
        link = by_key[f"{self.tasks['2.1'].id}-{self.tasks['2.2'].id}"]
        self.assertEqual((link['type'], link['lag'], link['violated'], link['can_write']), ('ss', 3, False, True))
        # filtered out tasks: their links are not sent
        data = self.env['project.task'].linkdot_gantt_load([('id', '=', self.tasks['2.2'].id)])
        self.assertEqual([l['key'] for l in data['links']], [f"{self.tasks['2.1'].id}-{self.tasks['2.2'].id}"] if
                         self.tasks['2.1'].id in {r['id'] for r in data['groups'][0]['rows']} else [])

    def test_read_only_user_cannot_link(self):
        reader = new_test_user(self.env, 'dep_reader', groups='base.group_user')
        with self.assertRaises(Exception):
            self.env['project.task'].with_user(reader).linkdot_dependency_create(
                self.tasks['1.2'].id, self.tasks['1.3'].id, 'fs', 0)
        self.assertFalse(self.tasks['1.3'].depend_on_ids)


@tagged('post_install', '-at_install', 'linkdot_project_dependency')
class TestDependencyRpc(ScheduleCase):
    """Through the RPC dispatcher, as the web client calls them (model methods, no ids)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.project.allow_task_dependencies = True

    def test_rpc_entry_points(self):
        from odoo.service.model import call_kw
        Task = self.env['project.task']
        pred, succ = self.tasks['1.2'].id, self.tasks['1.3'].id
        self.assertEqual(call_kw(Task, 'linkdot_dependency_create', [pred, succ, 'ss', 1], {}), [])
        self.assertEqual(call_kw(Task, 'linkdot_dependency_update', [pred, succ, 'fs', 0], {}), [])
        data = call_kw(Task, 'linkdot_gantt_load', [[('project_id', '=', self.project.id)]], {})
        self.assertEqual(len(data['links']), 1)
        self.assertTrue(call_kw(Task, 'linkdot_dependency_delete', [pred, succ], {}))
        self.assertFalse(self.tasks['1.3'].depend_on_ids)
