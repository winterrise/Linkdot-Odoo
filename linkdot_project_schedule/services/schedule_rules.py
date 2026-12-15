"""Consistency rules between planned start, planned finish and duration.

One pure function, :func:`resolve_schedule`, decides the three stored values
from the current values of a task and the values being written.  The ORM
(``project.task.create/write``), the form onchanges and the Gantt batch
service all go through it, so there is a single source of truth and no
compute/inverse loop.

Rules (V1, day granularity, finish inclusive):

* A task is either *scheduled* (start and finish both set) or *unscheduled*
  (both empty).  An unscheduled task may still carry a planned duration.
* Dates are snapped to the working calendar: the start moves forward to the
  next working day, the finish backward to the previous working day.
* The duration is the number of working days in ``[start, finish]`` and is at
  least 1 for a scheduled task.

When several fields are written together the priority is:

1. clearing the start or the finish unschedules the task (the duration is kept);
2. start + finish  -> both dates win, the duration is recomputed
   (a duration sent along is ignored);
3. start + duration -> finish recomputed;
4. finish + duration -> start recomputed backwards;
5. start only       -> the current duration is kept (1 if none), finish recomputed;
6. finish only      -> with a current start, the duration is recomputed;
                       without one, the start is computed backwards from the
                       current duration (1 if none);
7. duration only    -> with a current start, the finish is recomputed;
                       otherwise only the planned duration is stored.
"""

from odoo import fields
from odoo.exceptions import ValidationError

START, FINISH, DURATION = 'schedule_start', 'schedule_finish', 'schedule_duration'
SCHEDULE_FIELDS = (START, FINISH, DURATION)


def _check_duration(env, duration):
    if duration < 0 or int(duration) != duration:
        raise ValidationError(env._('The duration must be a whole number of working days.'))


def resolve_schedule(env, calendar, current, vals):
    """Return the ``{start, finish, duration}`` values to store.

    :param env: environment (translations)
    :param calendar: :class:`~.working_calendar.WorkingCalendar`
    :param dict current: current values ``{START: date|False, FINISH: ..., DURATION: int}``
    :param dict vals: the values being written; only the keys present count
    :return: dict with the three keys
    """
    cur_start = fields.Date.to_date(current.get(START)) or False
    cur_finish = fields.Date.to_date(current.get(FINISH)) or False
    cur_duration = int(current.get(DURATION) or 0)

    has_start, has_finish, has_duration = START in vals, FINISH in vals, DURATION in vals
    start = fields.Date.to_date(vals.get(START)) or False
    finish = fields.Date.to_date(vals.get(FINISH)) or False
    duration = vals.get(DURATION)
    if has_duration:
        duration = duration or 0
        _check_duration(env, duration)
        duration = int(duration)

    # 1. unscheduling
    if (has_start and not start) or (has_finish and not finish):
        return {START: False, FINISH: False, DURATION: duration if has_duration else cur_duration}

    def schedule_from_start(start, duration):
        if duration < 1:
            raise ValidationError(env._('A scheduled task lasts at least one working day.'))
        start = calendar.next_working_day(start)
        return {START: start, FINISH: calendar.add_working_days(start, duration), DURATION: duration}

    def schedule_between(start, finish):
        if finish < start:
            raise ValidationError(env._('The planned start cannot be after the planned finish.'))
        snapped_start = calendar.next_working_day(start)
        snapped_finish = calendar.previous_working_day(finish)
        if snapped_finish < snapped_start:
            # both dates fall in the same non-working gap (e.g. Saturday-Sunday)
            snapped_finish = snapped_start
        return {
            START: snapped_start,
            FINISH: snapped_finish,
            DURATION: calendar.count_working_days(snapped_start, snapped_finish),
        }

    def schedule_from_finish(finish, duration):
        if duration < 1:
            raise ValidationError(env._('A scheduled task lasts at least one working day.'))
        finish = calendar.previous_working_day(finish)
        return {START: calendar.subtract_working_days(finish, duration), FINISH: finish, DURATION: duration}

    if has_start and has_finish:                       # 2.
        return schedule_between(start, finish)
    if has_start and has_duration:                     # 3.
        return schedule_from_start(start, duration)
    if has_finish and has_duration:                    # 4.
        return schedule_from_finish(finish, duration)
    if has_start:                                      # 5.
        return schedule_from_start(start, cur_duration or 1)
    if has_finish:                                     # 6.
        if cur_start:
            return schedule_between(cur_start, finish)
        return schedule_from_finish(finish, cur_duration or 1)
    if has_duration:                                   # 7.
        if cur_start:
            return schedule_from_start(cur_start, duration)
        return {START: False, FINISH: False, DURATION: duration}
    return {START: cur_start, FINISH: cur_finish, DURATION: cur_duration}
