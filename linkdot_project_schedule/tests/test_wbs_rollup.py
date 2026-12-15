from datetime import date

from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common import ScheduleCase


@tagged('post_install', '-at_install', 'linkdot_project_schedule')
class TestWbs(ScheduleCase):

    def codes(self):
        self.env.invalidate_all()
        return {code: task.wbs_code for code, task in self.tasks.items()}

    def test_wbs_numbering(self):
        codes = self.codes()
        self.assertEqual(codes, {code: code for code in self.tasks})

    def test_kanban_sequence_does_not_change_wbs(self):
        # dragging cards in the kanban view rewrites the native sequence only
        self.tasks['1.3'].sequence = 1
        self.tasks['1.1'].sequence = 99
        self.assertEqual(self.codes()['1.1'], '1.1')
        self.assertEqual(self.codes()['1.3'], '1.3')

    def test_move_up_down(self):
        self.tasks['1.3'].linkdot_schedule_move('up')
        codes = self.codes()
        self.assertEqual((codes['1.2'], codes['1.3']), ('1.3', '1.2'))
        self.tasks['1.3'].linkdot_schedule_move('down')
        self.assertEqual(self.codes()['1.3'], '1.3')
        with self.assertRaises(UserError):
            self.tasks['1.1'].linkdot_schedule_move('up')

    def test_indent_and_outdent(self):
        task = self.tasks['1.2']
        task.linkdot_schedule_move('indent')
        self.assertEqual(task.parent_id, self.tasks['1.1'])
        codes = self.codes()
        self.assertEqual((codes['1.2'], codes['1.3']), ('1.1.1', '1.2'))
        self.assertTrue(self.tasks['1.1'].is_summary_task)
        task.linkdot_schedule_move('outdent')
        self.assertEqual(task.parent_id, self.tasks['1'])
        self.assertEqual(self.codes(), {code: code for code in self.tasks})
        with self.assertRaises(UserError):
            self.tasks['1.1'].linkdot_schedule_move('indent')  # first child: nothing above
        with self.assertRaises(UserError):
            self.tasks['1'].linkdot_schedule_move('outdent')   # already top level

    def test_move_before_after_child(self):
        self.tasks['4.3'].linkdot_schedule_move('before', self.tasks['4.1'].id)
        self.assertEqual(self.codes()['4.3'], '4.1')
        self.tasks['3.3'].linkdot_schedule_move('after', self.tasks['4'].id)
        codes = self.codes()
        self.assertEqual(codes['3.3'], '5')
        self.assertFalse(self.tasks['3.3'].parent_id)
        self.tasks['3.3'].linkdot_schedule_move('child', self.tasks['2.3'].id)
        self.assertEqual(self.codes()['3.3'], '2.3.4')

    def test_no_cycle_and_no_cross_project_move(self):
        with self.assertRaises(UserError):
            self.tasks['2'].linkdot_schedule_move('child', self.tasks['2.3.1'].id)
        with self.assertRaises(UserError):
            self.tasks['2'].linkdot_schedule_move('child', self.tasks['2'].id)
        with self.assertRaises(ValidationError):
            self.tasks['2'].parent_id = self.tasks['2.3.1']  # native protection too
        other = self.env['project.project'].create({'name': 'Other', 'allow_gantt': True})
        foreign = self.env['project.task'].create({'name': 'Foreign', 'project_id': other.id})
        with self.assertRaises(UserError):
            self.tasks['2.1'].linkdot_schedule_move('child', foreign.id)

    def test_create_in_wbs(self):
        new_id = self.env['project.task'].linkdot_schedule_create(
            self.project.id, '預算追加', parent_id=self.tasks['1'].id, after_id=self.tasks['1.1'].id)
        new = self.env['project.task'].browse(new_id)
        self.assertEqual(new.parent_id, self.tasks['1'])
        self.assertEqual(self.codes()['1.2'], '1.3')
        self.assertEqual(new.wbs_code, '1.2')
        self.assertFalse(new.schedule_start)
        with self.assertRaises(UserError):
            self.env['project.task'].linkdot_schedule_create(self.project.id, '   ')


@tagged('post_install', '-at_install', 'linkdot_project_schedule')
class TestRollup(ScheduleCase):

    def test_summary_dates_and_duration(self):
        summary = self.tasks['2.3']   # 2.3.1 03-22 (5d) .. 2.3.3 04-12 (4d) -> 03-22 .. 04-15
        self.assertTrue(summary.is_summary_task)
        self.assertEqual(summary.summary_start, date(2027, 3, 22))
        self.assertEqual(summary.summary_finish, date(2027, 4, 15))
        self.assertEqual(summary.summary_duration, 19)
        top = self.tasks['2']         # 2.1 starts 03-15 -> 03-15 .. 04-15
        self.assertEqual((top.summary_start, top.summary_finish), (date(2027, 3, 15), date(2027, 4, 15)))
        self.assertFalse(self.tasks['2.1'].is_summary_task)

    def test_progress_weighted_by_leaf_duration_without_double_counting(self):
        self.tasks['2.1'].physical_progress = 100   # 5 days
        self.tasks['2.3.1'].physical_progress = 50  # 5 days
        # leaves of 2: 2.1 (5d,100), 2.2 (8d,0), 2.3.1 (5d,50), 2.3.2 (10d,0), 2.3.3 (4d,0)
        expected = round((5 * 100 + 5 * 50) / (5 + 8 + 5 + 10 + 4), 2)
        self.assertAlmostEqual(self.tasks['2'].summary_progress, expected, places=2)
        self.assertAlmostEqual(self.tasks['2.3'].summary_progress, round(5 * 50 / 19, 2), places=2)

    def test_partially_and_fully_unscheduled_children(self):
        self.tasks['4.2'].schedule_start = False
        summary = self.tasks['4']
        self.assertEqual(summary.summary_unscheduled_count, 1)
        self.assertEqual(summary.summary_start, date(2027, 5, 17))   # from 4.1 only
        (self.tasks['4.1'] | self.tasks['4.3']).write({'schedule_start': False})
        summary.invalidate_recordset()
        self.assertEqual(summary.summary_unscheduled_count, 3)
        self.assertFalse(summary.summary_start)
        self.assertFalse(summary.summary_finish)
        self.assertEqual(summary.summary_duration, 0)

    def test_cancelled_leaves_are_ignored(self):
        self.tasks['4.3'].state = '1_canceled'
        self.assertEqual(self.tasks['4'].summary_finish, date(2027, 5, 28))  # 4.2: 05-17 + 10 days

    def test_summary_keeps_its_own_dates(self):
        parent = self.tasks['1.3']
        own = (parent.schedule_start, parent.schedule_finish)
        child = self.env['project.task'].create({
            'name': '附件準備', 'project_id': self.project.id, 'parent_id': parent.id,
            'schedule_start': '2027-06-01', 'schedule_duration': 2,
        })
        self.assertTrue(parent.is_summary_task)
        self.assertEqual(parent.summary_start, date(2027, 6, 1))
        self.assertEqual((parent.schedule_start, parent.schedule_finish), own)  # nothing lost
        child.unlink()
        parent.invalidate_recordset()
        self.assertFalse(parent.is_summary_task)
        self.assertEqual(parent.summary_start, own[0])
