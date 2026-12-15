"""Resource leveling (pure functions, no ORM).

Serial schedule: the tasks are placed one after the other, in the order of
their links (a task after all its predecessors) and, among the tasks ready,
by their sort key (original start, critical first, ...).  A task keeps its
duration and is never moved earlier: it starts on the first working day, at or
after its planned start and the start its links allow, when none of its
checked assignees is overloaded on any of its days.

Loads follow linkdot_project_resource: the hours of a task are spread evenly
over its working days and shared evenly between its assignees.
"""
import heapq
from collections import defaultdict

from odoo.addons.linkdot_project_dependency.services.dependency_rules import earliest_start
from odoo.addons.linkdot_project_resource.services.load import EPSILON, spread

MAX_SHIFT = 260  # working days a task may be moved for the resources (about a year)
RESOURCE, DEPENDENCY = 'resource', 'dependency'


def level(tasks, links, calendar, capacity, background, users, max_shift=MAX_SHIFT):
    """Place the tasks.

    :param tasks: ``{id: {'start', 'finish', 'duration', 'hours', 'users': [ids],
        'movable': bool, 'key': sortable}}`` (leaf tasks with dates)
    :param links: ``[(pred_ids, succ_ids, link_type, lag)]``: the predecessor is
        the group ``pred_ids`` (several leaves for a summary task, its roll-up),
        the link applies to every task of ``succ_ids``
    :param calendar: working days of the project (``WorkingDayIndex``)
    :param capacity: ``{user: {day: hours}}``
    :param background: ``{user: {day: hours}}``: load of everything that is not
        a movable task (copied, not changed)
    :param users: the users whose load is checked
    :return: ``(placed, reasons, unresolved)``: ``{id: (start, finish)}`` for every
        task, ``{id: RESOURCE|DEPENDENCY}`` for the moved tasks, and the ids of the
        tasks still overloaded at the end of the search
    """
    load = {user: dict(background.get(user, {})) for user in users}
    largest = {user: max(capacity.get(user, {}).values(), default=0.0) for user in users}
    preds_of = defaultdict(list)  # succ -> links
    successors = defaultdict(set)
    blocking = defaultdict(set)
    for link in links:
        pred_ids, succ_ids = link[0], link[1]
        for succ in succ_ids:
            if succ not in tasks:
                continue
            preds_of[succ].append(link)
            for pred in pred_ids:
                if pred in tasks and pred != succ:
                    successors[pred].add(succ)
                    blocking[succ].add(pred)

    placed, reasons, unresolved = {}, {}, set()
    waiting = {task_id: set(preds) for task_id, preds in blocking.items()}
    ready = [(tasks[i]['key'], i) for i in tasks if not waiting.get(i)]
    heapq.heapify(ready)
    remaining = set(tasks)
    while remaining:
        if not ready:  # cycle (should not happen): take the first task left
            task_id = min(remaining, key=lambda i: tasks[i]['key'])
        else:
            task_id = heapq.heappop(ready)[1]
            if task_id not in remaining:
                continue
        remaining.discard(task_id)
        task = tasks[task_id]
        if task['movable']:
            placed[task_id] = _place(task_id, task, preds_of[task_id], placed, tasks, calendar,
                                     capacity, load, largest, users, max_shift, reasons, unresolved)
        else:
            placed[task_id] = (task['start'], task['finish'])
        for succ in successors[task_id]:
            pending = waiting.get(succ)
            if pending is not None:
                pending.discard(task_id)
                if not pending and succ in remaining:
                    heapq.heappush(ready, (tasks[succ]['key'], succ))
    return placed, reasons, unresolved


def _place(task_id, task, links, placed, tasks, calendar, capacity, load, largest, users,
           max_shift, reasons, unresolved):
    start, finish, duration = task['start'], task['finish'], max(int(task['duration'] or 1), 1)
    earliest = start
    for pred_ids, _succ_ids, link_type, lag in links:
        dates = [placed[p] for p in pred_ids if p in placed]
        if not dates:
            continue
        allowed = earliest_start(calendar, link_type, lag,
                                 min(d[0] for d in dates), max(d[1] for d in dates), duration)
        earliest = max(earliest, allowed)
    if earliest > start:
        earliest = calendar.next_working_day(earliest)
        reasons[task_id] = DEPENDENCY
    checked = [user for user in task['users'] if user in users]
    assignees = len(task['users'])

    def dates_at(offset):
        begin = calendar.shift(earliest, offset) if offset else earliest
        if begin == start:
            return start, finish
        return begin, calendar.add_working_days(begin, duration)

    def days_of(begin, end):
        return spread(begin, end, calendar.is_working_day, task['hours'], assignees)

    def fits(days):
        for user in checked:
            user_load, user_capacity = load[user], capacity.get(user, {})
            oversized = any(share > largest[user] + EPSILON for share in days.values())
            for day, share in days.items():
                before = user_load.get(day, 0.0)
                if oversized:
                    if before > EPSILON:
                        return False
                elif before + share > user_capacity.get(day, 0.0) + EPSILON:
                    return False
        return True

    begin, end = dates_at(0)
    days = days_of(begin, end)
    if checked and days and not fits(days):
        for offset in range(1, max_shift + 1):
            candidate = dates_at(offset)
            candidate_days = days_of(*candidate)
            if fits(candidate_days):
                begin, end, days = candidate[0], candidate[1], candidate_days
                reasons[task_id] = RESOURCE
                break
        else:
            unresolved.add(task_id)
    for user in checked:
        for day, share in days.items():
            load[user][day] = load[user].get(day, 0.0) + share
    return begin, end


def overloaded_days(load, capacity, users, start, end):
    """Number of (person, day) in ``[start, end]`` where the load exceeds the capacity."""
    count = 0
    for user in users:
        user_capacity = capacity.get(user, {})
        for day, hours in load.get(user, {}).items():
            if start <= day <= end and hours > user_capacity.get(day, 0.0) + EPSILON:
                count += 1
    return count


def add_load(load, users, days):
    """Add ``{day: hours}`` of one assignee to the load of ``users``."""
    for user in users:
        user_load = load.setdefault(user, {})
        for day, hours in days.items():
            user_load[day] = user_load.get(day, 0.0) + hours
