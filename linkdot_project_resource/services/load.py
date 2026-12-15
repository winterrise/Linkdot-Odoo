"""Workload of people from the planned tasks (pure functions, no ORM).

A task needs ``hours`` of work in total; they are spread evenly over its
working days and shared evenly between its assignees.
"""

from datetime import timedelta

EPSILON = 0.005


def task_hours(allocated_hours, working_days, hours_per_day):
    """Total hours of a task: its allocated time, else one working day of the
    calendar for every working day of the task."""
    if allocated_hours and allocated_hours > 0:
        return allocated_hours
    return working_days * (hours_per_day or 0.0)


def spread(start, finish, is_working_day, hours, assignees):
    """``{day: hours of one assignee}`` for the working days of ``[start, finish]``.

    A task planned on non-working days only spreads its hours over all its days,
    so that the work is never lost.
    """
    days = []
    day = start
    while day <= finish:
        days.append(day)
        day += timedelta(days=1)
    working = [d for d in days if is_working_day(d)] or days
    if not working or not assignees or hours <= 0:
        return {}
    share = hours / len(working) / assignees
    return {d: share for d in working}


def is_overloaded(load, capacity):
    return load > capacity + EPSILON
