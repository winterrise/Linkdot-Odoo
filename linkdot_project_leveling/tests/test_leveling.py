from datetime import date, timedelta

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.linkdot_project_dependency.services.dependency_rules import FS, WorkingDayIndex
from odoo.addons.linkdot_project_leveling.services import leveling
from odoo.addons.linkdot_project_schedule.tests.common import ScheduleCase


class WeekDays:
    """Monday to Friday."""

    def is_working_day(self, day):
        return day.weekday() < 5

    def next_working_day(self, day):
        while not self.is_working_day(day):
            day += timedelta(days=1)
        return day

    def previous_working_day(self, day):
        while not self.is_working_day(day):
            day -= timedelta(days=1)
        return day


def d(value):
    return date.fromisoformat(value)


@tagged('post_install', '-at_install', 'linkdot_project_leveling')
class TestLevelingRules(TransactionCase):

    def setUp(self):
        super().setUp()
        self.calendar = WorkingDayIndex(WeekDays())
        # one person, 8 h every working day of March-May 2027
        day, self.capacity = d('2027-03-01'), {}
        while day <= d('2027-06-30'):
            if day.weekday() < 5:
                self.capacity[day] = 8.0
            day += timedelta(days=1)

    def task(self, start, duration, key, users=(1,), movable=True, hours=None):
        start = d(start)
        finish = self.calendar.add_working_days(start, duration)
        return {'start': start, 'finish': finish, 'duration': duration,
                'hours': hours if hours is not None else 8.0 * duration,
                'users': list(users), 'movable': movable, 'key': key}

    def run_level(self, tasks, links=(), background=None):
        return leveling.level(tasks, list(links), self.calendar, {1: self.capacity, 2: self.capacity},
                              background or {}, {1, 2})

    def test_overlap_moves_later_task(self):
        tasks = {1: self.task('2027-03-01', 3, (d('2027-03-01'), 1)),
                 2: self.task('2027-03-02', 2, (d('2027-03-02'), 2))}
        placed, reasons, unresolved = self.run_level(tasks)
        self.assertEqual(placed[1], (d('2027-03-01'), d('2027-03-03')))
        self.assertEqual(placed[2], (d('2027-03-04'), d('2027-03-05')))
        self.assertEqual(reasons, {2: leveling.RESOURCE})
        self.assertFalse(unresolved)

    def test_no_overload_no_move(self):
        tasks = {1: self.task('2027-03-01', 3, (1,)), 2: self.task('2027-03-02', 2, (2,), users=(2,))}
        placed, reasons, _unresolved = self.run_level(tasks)
        self.assertEqual(placed[2], (tasks[2]['start'], tasks[2]['finish']))
        self.assertFalse(reasons)
        # half-time tasks share a day
        tasks = {1: self.task('2027-03-01', 2, (1,), hours=8), 2: self.task('2027-03-01', 2, (2,), hours=8)}
        self.assertFalse(self.run_level(tasks)[1])

    def test_priority_key_and_fixed_tasks(self):
        # the task with the smaller key keeps its dates; a fixed task never moves
        tasks = {1: self.task('2027-03-01', 2, (2,)), 2: self.task('2027-03-01', 2, (1,))}
        placed = self.run_level(tasks)[0]
        self.assertEqual(placed[2][0], d('2027-03-01'))
        self.assertEqual(placed[1][0], d('2027-03-03'))
        tasks = {1: self.task('2027-03-01', 2, (1,)), 2: self.task('2027-03-01', 2, (0,), movable=False)}
        background = {1: {d('2027-03-01'): 8.0, d('2027-03-02'): 8.0}}  # load of the fixed task
        placed = self.run_level(tasks, background=background)[0]
        self.assertEqual(placed[2][0], d('2027-03-01'))
        self.assertEqual(placed[1], (d('2027-03-03'), d('2027-03-04')))

    def test_links_follow(self):
        # 2 moves for the resources, its successor 3 (other person) follows
        tasks = {1: self.task('2027-03-01', 2, (1,)), 2: self.task('2027-03-01', 2, (2,)),
                 3: self.task('2027-03-03', 1, (3,), users=(2,))}
        placed, reasons, _u = self.run_level(tasks, [((2,), (3,), FS, 0)])
        self.assertEqual(placed[2], (d('2027-03-03'), d('2027-03-04')))
        self.assertEqual(placed[3], (d('2027-03-05'), d('2027-03-05')))
        self.assertEqual(reasons[3], leveling.DEPENDENCY)
        # summary predecessor: the successor waits for the last leaf
        tasks = {1: self.task('2027-03-01', 2, (1,), users=()), 2: self.task('2027-03-01', 4, (2,), users=()),
                 3: self.task('2027-03-03', 1, (3,), users=())}
        placed = self.run_level(tasks, [((1, 2), (3,), FS, 0)])[0]
        self.assertEqual(placed[3][0], d('2027-03-05'))

    def test_time_off_and_oversized(self):
        capacity = dict(self.capacity)
        del capacity[d('2027-03-01')]  # day off
        tasks = {1: self.task('2027-03-01', 1, (1,))}
        placed = leveling.level(tasks, [], self.calendar, {1: capacity}, {}, {1})[0]
        self.assertEqual(placed[1][0], d('2027-03-02'))
        # 12 h a day can never fit in 8 h: it only waits for a free day
        tasks = {1: self.task('2027-03-01', 1, (1,), hours=12), 2: self.task('2027-03-01', 1, (2,), hours=4)}
        placed, _r, unresolved = self.run_level(tasks)
        self.assertEqual(placed[2][0], d('2027-03-02'))
        self.assertFalse(unresolved)

    def test_unresolved(self):
        background = {1: {day: 8.0 for day in self.capacity}}
        tasks = {1: self.task('2027-03-01', 1, (1,))}
        placed, _r, unresolved = leveling.level(tasks, [], self.calendar, {1: self.capacity}, background, {1},
                                               max_shift=5)
        self.assertEqual(placed[1][0], d('2027-03-01'))
        self.assertEqual(unresolved, {1})

    def test_overloaded_days(self):
        load = {1: {d('2027-03-01'): 9.0, d('2027-03-02'): 8.0, d('2027-03-06'): 1.0}}
        self.assertEqual(leveling.overloaded_days(load, {1: self.capacity}, {1}, d('2027-03-01'), d('2027-03-31')), 2)


@tagged('post_install', '-at_install', 'linkdot_project_leveling')
class TestLeveling(ScheduleCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = new_test_user(cls.env, 'lv_user', groups='project.group_project_user', name='Leveling User',
                                 tz='Asia/Taipei')
        cls.user.resource_ids.calendar_id = cls.calendar
        cls.project.allow_task_dependencies = True
        # 2.1 (03-15, 5 d) and 2.2 (03-17, 8 d) overlap for the same person
        (cls.tasks['2.1'] | cls.tasks['2.2'] | cls.tasks['2.3.1']).write({'user_ids': [(6, 0, cls.user.ids)]})
        cls.tasks['2.3.1'].write({'depend_on_ids': [(4, cls.tasks['2.2'].id)]})
        cls.Task = cls.env['project.task'].with_user(cls.user)

    def test_plan_and_apply(self):
        plan = self.Task._linkdot_leveling_plan(self.project, date(2027, 3, 1))
        moves = {move['task_id']: move for move in plan['moves']}
        # 2.2 overlaps 2.1 (same person); 2.3.1 follows 2.2; tasks without assignee stay
        self.assertEqual(set(moves), {self.tasks['2.2'].id, self.tasks['2.3.1'].id})
        move = moves[self.tasks['2.2'].id]
        self.assertEqual((move['old_start'], move['new_start'], move['new_finish']),
                         (date(2027, 3, 17), date(2027, 3, 22), date(2027, 3, 31)))
        self.assertEqual((move['reason'], move['shift']), ('resource', 3))
        self.assertEqual(moves[self.tasks['2.3.1'].id]['new_start'], date(2027, 4, 1))
        self.assertGreater(plan['overloads_before'], 0)
        self.assertEqual(plan['overloads_after'], 0)
        self.assertEqual(self.tasks['2.2'].schedule_start, date(2027, 3, 17))  # only proposed

        plan, applied = self.Task._linkdot_leveling_apply(self.project, date(2027, 3, 1), None, plan['fingerprint'])
        self.assertTrue(applied)
        task = self.tasks['2.2']
        self.assertEqual((task.schedule_start, task.schedule_finish, task.schedule_duration),
                         (date(2027, 3, 22), date(2027, 3, 31), 8))
        self.assertEqual(self.tasks['2.3.1'].schedule_start, date(2027, 4, 1))
        self.assertEqual(self.tasks['2.1'].schedule_start, date(2027, 3, 15))
        self.assertFalse(self.Task._linkdot_leveling_plan(self.project, date(2027, 3, 1))['moves'])

    def test_stale_plan_and_scope(self):
        plan = self.Task._linkdot_leveling_plan(self.project, date(2027, 3, 1))
        self.tasks['2.1'].schedule_duration = 6  # changed meanwhile
        new_plan, applied = self.Task._linkdot_leveling_apply(self.project, date(2027, 3, 1), None,
                                                              plan['fingerprint'])
        self.assertFalse(applied)
        self.assertNotEqual(new_plan['fingerprint'], plan['fingerprint'])
        self.assertEqual(self.tasks['2.2'].schedule_start, date(2027, 3, 17))
        # tasks starting before the date do not move; nor done tasks
        self.assertFalse(self.Task._linkdot_leveling_plan(self.project, date(2027, 3, 18))['moves'])
        self.tasks['2.2'].state = '1_done'
        self.assertFalse(self.Task._linkdot_leveling_plan(self.project, date(2027, 3, 1))['moves'])

    def test_other_project_load_and_people(self):
        other = self.env['project.project'].create({'name': 'Other', 'allow_gantt': True,
                                                    'schedule_calendar_id': self.calendar.id})
        self.env['project.task'].create({'name': 'Elsewhere', 'project_id': other.id, 'user_ids': self.user.ids,
                                         'schedule_start': '2027-03-15', 'schedule_duration': 5})
        plan = self.Task._linkdot_leveling_plan(self.project, date(2027, 3, 1))
        starts = {move['task_id']: move['new_start'] for move in plan['moves']}
        self.assertEqual(starts[self.tasks['2.1'].id], date(2027, 3, 22))  # after the other project's task
        # leveling somebody else only: nothing to move
        demo = new_test_user(self.env, 'lv_other', groups='project.group_project_user')
        self.assertFalse(self.Task._linkdot_leveling_plan(self.project, date(2027, 3, 1), demo.ids)['moves'])

    def test_rights_and_checks(self):
        reader = new_test_user(self.env, 'lv_reader', groups='project.group_project_user')
        self.project.privacy_visibility = 'followers'
        self.project.message_subscribe(partner_ids=reader.partner_id.ids)
        tasks = self.env['project.task'].with_user(reader)
        # the reader cannot modify the tasks (not followers of the tasks): nothing moves
        moves = tasks._linkdot_leveling_plan(self.project, date(2027, 3, 1))['moves']
        self.assertTrue(all(self.env['project.task'].browse(m['task_id']).with_user(reader).has_access('write')
                            for m in moves))
        self.project.allow_gantt = False
        with self.assertRaises(UserError):
            self.Task._linkdot_leveling_plan(self.project, date(2027, 3, 1))

    def test_wizard(self):
        wizard = self.env['linkdot.gantt.leveling.wizard'].with_user(self.user).create({
            'project_id': self.project.id, 'level_from': '2027-03-01'})
        action = wizard.action_compute()
        self.assertEqual(action['res_id'], wizard.id)
        self.assertEqual(wizard.state, 'computed')
        self.assertGreater(wizard.move_count, 0)
        self.assertEqual(len(wizard.line_ids), wizard.move_count)
        self.assertEqual(wizard.overloads_after, 0)
        self.assertGreater(wizard.finish_after, wizard.finish_before - timedelta(days=1))
        action = wizard.action_apply()
        self.assertEqual(action['tag'], 'display_notification')
        self.assertEqual(self.tasks['2.2'].schedule_start, date(2027, 3, 22))
