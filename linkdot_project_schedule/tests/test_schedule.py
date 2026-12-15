from datetime import date

from freezegun import freeze_time

from odoo.exceptions import ValidationError
from odoo.tests import tagged

from ..services.schedule_rules import DURATION, FINISH, START, resolve_schedule
from ..services.working_calendar import WorkingCalendar
from .common import ScheduleCase


@tagged('post_install', '-at_install', 'linkdot_project_schedule')
class TestScheduleRules(ScheduleCase):
    """The pure consistency rules (see services/schedule_rules.py)."""

    def resolve(self, current, vals):
        return resolve_schedule(self.env, WorkingCalendar(self.calendar), current, vals)

    def test_same_day_task_lasts_one_day(self):
        res = self.resolve({}, {START: date(2027, 3, 3), FINISH: date(2027, 3, 3)})
        self.assertEqual(res, {START: date(2027, 3, 3), FINISH: date(2027, 3, 3), DURATION: 1})

    def test_start_and_finish_win_over_duration(self):
        res = self.resolve({}, {START: date(2027, 3, 1), FINISH: date(2027, 3, 12), DURATION: 99})
        self.assertEqual(res[DURATION], 10)  # two working weeks

    def test_start_and_duration_compute_finish_across_weekend(self):
        res = self.resolve({}, {START: date(2027, 3, 4), DURATION: 5})
        self.assertEqual(res[FINISH], date(2027, 3, 10))  # Thu, Fri, Mon, Tue, Wed

    def test_finish_and_duration_compute_start(self):
        res = self.resolve({}, {FINISH: date(2027, 3, 10), DURATION: 5})
        self.assertEqual(res[START], date(2027, 3, 4))

    def test_move_start_keeps_duration(self):
        current = {START: date(2027, 3, 1), FINISH: date(2027, 3, 5), DURATION: 5}
        res = self.resolve(current, {START: date(2027, 3, 10)})
        self.assertEqual(res, {START: date(2027, 3, 10), FINISH: date(2027, 3, 16), DURATION: 5})

    def test_change_finish_recomputes_duration(self):
        current = {START: date(2027, 3, 1), FINISH: date(2027, 3, 5), DURATION: 5}
        res = self.resolve(current, {FINISH: date(2027, 3, 9)})
        self.assertEqual(res, {START: date(2027, 3, 1), FINISH: date(2027, 3, 9), DURATION: 7})

    def test_change_duration_recomputes_finish(self):
        current = {START: date(2027, 3, 1), FINISH: date(2027, 3, 5), DURATION: 5}
        res = self.resolve(current, {DURATION: 2})
        self.assertEqual(res[FINISH], date(2027, 3, 2))

    def test_finish_only_on_unscheduled_task_uses_planned_duration(self):
        res = self.resolve({DURATION: 3}, {FINISH: date(2027, 3, 10)})
        self.assertEqual(res, {START: date(2027, 3, 8), FINISH: date(2027, 3, 10), DURATION: 3})

    def test_duration_only_on_unscheduled_task_invents_no_date(self):
        res = self.resolve({}, {DURATION: 4})
        self.assertEqual(res, {START: False, FINISH: False, DURATION: 4})

    def test_dates_snap_to_working_days(self):
        # start on Saturday -> Monday; finish on Sunday -> Friday
        res = self.resolve({}, {START: date(2027, 3, 6), FINISH: date(2027, 3, 14)})
        self.assertEqual(res, {START: date(2027, 3, 8), FINISH: date(2027, 3, 12), DURATION: 5})
        # both dates in the same weekend: one working day, the next Monday
        res = self.resolve({}, {START: date(2027, 3, 6), FINISH: date(2027, 3, 7)})
        self.assertEqual(res, {START: date(2027, 3, 8), FINISH: date(2027, 3, 8), DURATION: 1})

    def test_clearing_a_date_unschedules(self):
        current = {START: date(2027, 3, 1), FINISH: date(2027, 3, 5), DURATION: 5}
        self.assertEqual(self.resolve(current, {START: False}), {START: False, FINISH: False, DURATION: 5})

    def test_invalid_values(self):
        with self.assertRaises(ValidationError):
            self.resolve({}, {START: date(2027, 3, 5), FINISH: date(2027, 3, 1)})
        with self.assertRaises(ValidationError):
            self.resolve({}, {START: date(2027, 3, 5), DURATION: 0})
        with self.assertRaises(ValidationError):
            self.resolve({}, {DURATION: -1})
        with self.assertRaises(ValidationError):
            self.resolve({}, {DURATION: 1.5})


@tagged('post_install', '-at_install', 'linkdot_project_schedule')
class TestTaskSchedule(ScheduleCase):
    """The rules applied through the ORM."""

    def test_reference_project_is_consistent(self):
        task = self.tasks['1.2']  # 2027-03-04 + 5 working days
        self.assertEqual(task.schedule_start, date(2027, 3, 4))
        self.assertEqual(task.schedule_finish, date(2027, 3, 10))
        self.assertEqual(task.schedule_duration, 5)

    def test_write_start_keeps_duration(self):
        task = self.tasks['1.1']
        task.schedule_start = date(2027, 3, 3)
        self.assertEqual((task.schedule_finish, task.schedule_duration), (date(2027, 3, 5), 3))

    def test_write_finish_recomputes_duration(self):
        task = self.tasks['1.1']
        task.schedule_finish = date(2027, 3, 8)
        self.assertEqual(task.schedule_duration, 6)

    def test_write_on_several_tasks(self):
        tasks = self.tasks['1.1'] | self.tasks['1.2']
        tasks.write({'schedule_start': date(2027, 6, 7)})
        self.assertEqual(self.tasks['1.1'].schedule_finish, date(2027, 6, 9))   # 3 days
        self.assertEqual(self.tasks['1.2'].schedule_finish, date(2027, 6, 11))  # 5 days

    def test_deadline_is_never_touched(self):
        task = self.tasks['1.1']
        task.date_deadline = '2027-03-31 09:00:00'
        task.schedule_start = date(2027, 4, 20)
        self.assertEqual(str(task.date_deadline), '2027-03-31 09:00:00')

    def test_constraints(self):
        task = self.tasks['1.1']
        with self.assertRaises(ValidationError):
            task.physical_progress = 101
        with self.assertRaises(ValidationError):
            task.physical_progress = -1
        task.physical_progress = 100
        task.physical_progress = 0
        with self.assertRaises(ValidationError):
            task.with_context(linkdot_schedule_raw=True).write({'schedule_finish': False})
        with self.assertRaises(ValidationError):
            task.with_context(linkdot_schedule_raw=True).write({'schedule_finish': date(2027, 2, 1)})

    def test_unscheduled_tasks_stay_unscheduled(self):
        task = self.env['project.task'].create({'name': 'Later', 'project_id': self.project.id})
        self.assertFalse(task.schedule_start)
        self.assertFalse(task.schedule_finish)
        task.name = 'Renamed'
        self.assertFalse(task.schedule_start)
        # the install hook only orders tasks, it does not invent dates
        from ..hooks import post_init_hook
        post_init_hook(self.env)
        self.assertFalse(task.schedule_start)
        self.assertTrue(task.wbs_sequence)

    def test_form_onchange(self):
        from odoo.tests import Form
        with Form(self.tasks['1.1']) as form:
            form.schedule_duration = 5
            self.assertEqual(form.schedule_finish, date(2027, 3, 5))
            form.schedule_start = date(2027, 3, 8)
            self.assertEqual(form.schedule_finish, date(2027, 3, 12))
            form.schedule_finish = date(2027, 3, 9)
            self.assertEqual(form.schedule_duration, 2)
        task = self.tasks['1.1']
        self.assertEqual((task.schedule_start, task.schedule_finish, task.schedule_duration),
                         (date(2027, 3, 8), date(2027, 3, 9), 2))

    def test_calendar_change_recomputes_durations(self):
        six_days = self.calendar.copy({'name': 'Six days (test)'})
        six_days.attendance_ids = [(0, 0, {'dayofweek': '5', 'hour_from': 9, 'hour_to': 12})]
        task = self.tasks['1.2']  # Thu 03-04 .. Wed 03-10, 5 days on Mon-Fri
        self.project.schedule_calendar_id = six_days
        self.assertEqual((task.schedule_start, task.schedule_finish), (date(2027, 3, 4), date(2027, 3, 10)))
        self.assertEqual(task.schedule_duration, 6)  # Saturday now counts

    def test_project_defaults(self):
        project = self.env['project.project'].create({'name': 'Defaults'})
        self.assertFalse(project.allow_gantt)
        self.assertEqual(project.schedule_calendar_id, self.env.company.resource_calendar_id)
        self.assertEqual(project.schedule_duration_unit, 'day')
        self.assertEqual(project.gantt_default_scale, 'week')

    def test_timesheet_progress_is_not_completion(self):
        """Without hr_timesheet there is no 'progress' field; with it, the time-based
        progress never feeds the physical completion."""
        task = self.tasks['1.1']
        if 'progress' not in task._fields:
            self.assertFalse(self.env['ir.module.module'].search_count(
                [('name', '=', 'hr_timesheet'), ('state', '=', 'installed')]))
        task.allocated_hours = 10
        self.assertEqual(task.physical_progress, 0)

    @freeze_time('2027-03-10 17:00:00')  # 2027-03-11 01:00 in Taipei
    def test_behind_schedule_filter_uses_user_timezone(self):
        task = self.tasks['1.2']  # finishes 2027-03-10
        domain = [('schedule_finish', '<', 'today'), ('is_closed', '=', False), ('id', '=', task.id)]
        Task = self.env['project.task']
        self.assertFalse(Task.with_context(tz='UTC').search(domain))          # still 03-10 in UTC
        self.assertEqual(Task.with_context(tz='Asia/Taipei').search(domain), task)  # 03-11 in Taipei
