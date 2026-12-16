"""Day-level working calendar built on ``resource.calendar``.

The Gantt chart schedules whole days in V1.  A day is a *working day* when the
calendar has at least one effective work interval on that date, i.e. an
attendance that is not entirely covered by a company-wide leave
(``resource.calendar.leaves`` without resource).  Nothing about weekends is
hard-coded: Saturdays are non-working only because the calendar says so.

Dates are plain :class:`datetime.date` objects, interpreted in the timezone of
the company (``res.company.tz``; Odoo 20 calendars have no timezone of their
own), so a task starting "2027-03-01" means
the first of March in Taipei for a company in ``Asia/Taipei``.

Conventions used everywhere in the schedule module:

* the finish date is **inclusive** -- a task that starts and finishes on the
  same working day lasts 1 day;
* the duration is the number of working days in ``[start, finish]``.
"""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from odoo.exceptions import UserError

# Safety net against calendars without any working day (bad configuration):
# never look further than this many days for the next working day.
MAX_SEARCH_DAYS = 3 * 366


class WorkingCalendar:
    """Answer day-level questions about a ``resource.calendar``.

    An empty ``calendar`` recordset means "no calendar": every day works.
    Working days are computed one calendar year at a time and cached on the
    instance, so create one instance per batch operation.
    """

    def __init__(self, calendar, tz=None):
        """
        :param calendar: ``resource.calendar`` record (may be empty)
        :param str tz: timezone of the dates; defaults to the calendar's company
            timezone, then the current company's
        """
        self.calendar = calendar
        self.tz = tz or (calendar.company_id.tz if calendar else False) or calendar.env.company.tz or 'UTC'
        self._years = {}

    # ------------------------------------------------------------------
    # Low level
    # ------------------------------------------------------------------
    def _working_dates_of_year(self, year):
        if year not in self._years:
            cache, key = self._shared_cache(year)
            if cache is None:
                self._years[year] = self._compute_year(year)
            else:
                if key not in cache:
                    cache[key] = self._compute_year(year)
                self._years[year] = cache[key]
        return self._years[year]

    def _shared_cache(self, year):
        """Cache of the years computed in this transaction (cursor), shared by the
        instances: a batch creating or writing many tasks builds one instance per
        record.  The key holds a signature of the calendar, its attendances and
        the leaves, so a change of them in the transaction is taken into account."""
        calendar = self.calendar
        if not calendar or not isinstance(calendar.id, int):
            return None, None
        if getattr(self, '_signature', None) is None:
            env = calendar.env
            for model in ('resource.calendar', 'resource.calendar.attendance', 'resource.calendar.leaves'):
                env[model].flush_model()
            env.cr.execute("""
                SELECT (SELECT write_date FROM resource_calendar WHERE id = %(id)s),
                       (SELECT ROW(COUNT(*), MAX(id), MAX(write_date))::text
                          FROM resource_calendar_attendance WHERE calendar_id = %(id)s),
                       (SELECT ROW(COUNT(*), MAX(id), MAX(write_date))::text
                          FROM resource_calendar_leaves
                         WHERE resource_id IS NULL AND (calendar_id = %(id)s OR calendar_id IS NULL))
            """, {'id': calendar.id})
            self._signature = tuple(str(value) for value in env.cr.fetchone())
        cache = calendar.env.cr.cache.setdefault('linkdot_working_years', {})
        return cache, (calendar.id, self.tz, year, self._signature)

    def _compute_year(self, year):
        calendar = self.calendar
        if not calendar:
            return None  # every day works
        tz = ZoneInfo(self.tz)
        start = datetime.combine(date(year, 1, 1), time.min, tzinfo=tz)
        stop = datetime.combine(date(year + 1, 1, 1), time.min, tzinfo=tz)
        intervals = calendar._work_intervals_batch(start, stop)[False]
        working = set()
        for begin, end, _records in intervals:
            if end <= begin:
                continue
            begin = begin.astimezone(tz)
            # the interval [begin, end[ covers the dates up to end - 1 microsecond
            last = (end.astimezone(tz) - timedelta(microseconds=1)).date()
            day = begin.date()
            while day <= last:
                if day.year == year:
                    working.add(day)
                day += timedelta(days=1)
        return working

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def is_working_day(self, day):
        working = self._working_dates_of_year(day.year)
        return True if working is None else day in working

    def next_working_day(self, day):
        """The first working day on or after ``day``."""
        for offset in range(MAX_SEARCH_DAYS):
            candidate = day + timedelta(days=offset)
            if self.is_working_day(candidate):
                return candidate
        raise UserError(self.calendar.env._(
            'The working schedule "%(calendar)s" has no working day around %(day)s.',
            calendar=self.calendar.display_name, day=day,
        ))

    def previous_working_day(self, day):
        """The last working day on or before ``day``."""
        for offset in range(MAX_SEARCH_DAYS):
            candidate = day - timedelta(days=offset)
            if self.is_working_day(candidate):
                return candidate
        raise UserError(self.calendar.env._(
            'The working schedule "%(calendar)s" has no working day around %(day)s.',
            calendar=self.calendar.display_name, day=day,
        ))

    def count_working_days(self, start, finish):
        """Number of working days in ``[start, finish]`` (both inclusive)."""
        if not start or not finish or finish < start:
            return 0
        count = 0
        day = start
        while day <= finish:
            if self.is_working_day(day):
                count += 1
            day += timedelta(days=1)
        return count

    def add_working_days(self, start, duration):
        """Finish date of a task starting on ``start`` lasting ``duration`` working days.

        ``start`` is first moved to a working day.  ``duration`` must be >= 1.
        """
        day = self.next_working_day(start)
        remaining = max(int(duration), 1) - 1
        while remaining > 0:
            day = self.next_working_day(day + timedelta(days=1))
            remaining -= 1
        return day

    def subtract_working_days(self, finish, duration):
        """Start date of a task finishing on ``finish`` lasting ``duration`` working days."""
        day = self.previous_working_day(finish)
        remaining = max(int(duration), 1) - 1
        while remaining > 0:
            day = self.previous_working_day(day - timedelta(days=1))
            remaining -= 1
        return day

    def non_working_days(self, start, finish):
        """Sorted list of the non-working days in ``[start, finish]``."""
        result = []
        day = start
        while day <= finish:
            if not self.is_working_day(day):
                result.append(day)
            day += timedelta(days=1)
        return result
