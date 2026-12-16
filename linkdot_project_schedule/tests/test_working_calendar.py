from datetime import date, datetime

from odoo.tests import tagged

from ..services.working_calendar import WorkingCalendar
from .common import ScheduleCase


@tagged('post_install', '-at_install', 'linkdot_project_schedule')
class TestWorkingCalendar(ScheduleCase):

    def test_weekend_comes_from_the_calendar(self):
        wc = WorkingCalendar(self.calendar)
        self.assertTrue(wc.is_working_day(date(2027, 3, 5)))       # Friday
        self.assertFalse(wc.is_working_day(date(2027, 3, 6)))      # Saturday
        self.assertFalse(wc.is_working_day(date(2027, 3, 7)))      # Sunday
        # a calendar working on Saturday makes Saturday a working day: nothing is hard-coded
        six_days = self.calendar.copy({'name': 'Six days (test)'})
        six_days.attendance_ids = [(0, 0, {'dayofweek': '5', 'hour_from': 9, 'hour_to': 12})]
        wc6 = WorkingCalendar(six_days)
        self.assertTrue(wc6.is_working_day(date(2027, 3, 6)))
        self.assertFalse(wc6.is_working_day(date(2027, 3, 7)))

    def test_no_calendar_means_every_day_works(self):
        wc = WorkingCalendar(self.env['resource.calendar'])
        self.assertTrue(wc.is_working_day(date(2027, 3, 6)))
        self.assertEqual(wc.count_working_days(date(2027, 3, 1), date(2027, 3, 7)), 7)

    def test_company_time_off_is_non_working(self):
        # 2027-04-05 (Monday): Tomb-Sweeping Day, a company-wide leave in Taipei time
        self.env['resource.calendar.leaves'].create({
            'name': '清明節 (test)',
            'calendar_id': self.calendar.id,
            'date_from': datetime(2027, 4, 4, 16, 0),   # 2027-04-05 00:00 Asia/Taipei, stored in UTC
            'date_to': datetime(2027, 4, 5, 15, 59, 59),
        })
        wc = WorkingCalendar(self.calendar)
        self.assertFalse(wc.is_working_day(date(2027, 4, 5)))
        self.assertTrue(wc.is_working_day(date(2027, 4, 2)))
        self.assertTrue(wc.is_working_day(date(2027, 4, 6)))
        # Friday + (weekend + holiday) + Tuesday = 2 working days
        self.assertEqual(wc.count_working_days(date(2027, 4, 2), date(2027, 4, 6)), 2)
        self.assertEqual(wc.add_working_days(date(2027, 4, 2), 2), date(2027, 4, 6))

    def test_taipei_timezone_day_boundaries(self):
        """A leave covering 2027-01-01 in Taipei starts on 2026-12-31 in UTC: only the
        Taipei date must become non-working."""
        self.env['resource.calendar.leaves'].create({
            'name': '開國紀念日 (test)',
            'calendar_id': self.calendar.id,
            'date_from': datetime(2026, 12, 31, 16, 0),
            'date_to': datetime(2027, 1, 1, 15, 59, 59),
        })
        wc = WorkingCalendar(self.calendar)
        self.assertTrue(wc.is_working_day(date(2026, 12, 31)))     # Thursday, still working
        self.assertFalse(wc.is_working_day(date(2027, 1, 1)))      # Friday, holiday

    def test_cross_month_cross_year_and_leap_year(self):
        wc = WorkingCalendar(self.calendar)
        # 2027-12-30 (Thu) + 3 working days -> 2028-01-03 (Mon), across the new year
        self.assertEqual(wc.add_working_days(date(2027, 12, 30), 3), date(2028, 1, 3))
        self.assertEqual(wc.count_working_days(date(2027, 12, 30), date(2028, 1, 3)), 3)
        # 2028 is a leap year: 2028-02-29 is a Tuesday and a working day
        self.assertTrue(wc.is_working_day(date(2028, 2, 29)))
        self.assertEqual(wc.add_working_days(date(2028, 2, 28), 2), date(2028, 2, 29))
        self.assertEqual(wc.count_working_days(date(2028, 2, 1), date(2028, 2, 29)), 21)
        # backwards across a month boundary
        self.assertEqual(wc.subtract_working_days(date(2027, 3, 2), 3), date(2027, 2, 26))

    def test_snapping_and_listing(self):
        wc = WorkingCalendar(self.calendar)
        self.assertEqual(wc.next_working_day(date(2027, 3, 6)), date(2027, 3, 8))
        self.assertEqual(wc.previous_working_day(date(2027, 3, 7)), date(2027, 3, 5))
        self.assertEqual(wc.non_working_days(date(2027, 3, 1), date(2027, 3, 14)),
                         [date(2027, 3, 6), date(2027, 3, 7), date(2027, 3, 13), date(2027, 3, 14)])
        self.assertEqual(wc.count_working_days(date(2027, 3, 8), date(2027, 3, 8)), 1)
        self.assertEqual(wc.count_working_days(date(2027, 3, 9), date(2027, 3, 8)), 0)

    def test_shared_cache_sees_new_leaves(self):
        """Working days are cached per transaction, but a leave added (or removed)
        meanwhile is taken into account by the next calendar built."""
        day = date(2027, 6, 14)  # Monday
        self.assertTrue(WorkingCalendar(self.calendar).is_working_day(day))
        leave = self.env['resource.calendar.leaves'].create({
            'name': 'Cache (test)',
            'calendar_id': self.calendar.id,
            'date_from': datetime(2027, 6, 13, 16, 0),
            'date_to': datetime(2027, 6, 14, 15, 59, 59),
        })
        self.assertFalse(WorkingCalendar(self.calendar).is_working_day(day))
        leave.unlink()
        self.assertTrue(WorkingCalendar(self.calendar).is_working_day(day))
        # instances share the computed year
        first, second = WorkingCalendar(self.calendar), WorkingCalendar(self.calendar)
        first.is_working_day(day)
        second.is_working_day(day)
        self.assertIs(first._years[2027], second._years[2027])
