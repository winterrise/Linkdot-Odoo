"""Pure scheduling rules of the task dependencies (no ORM).

Dates are calendar days, the finish is included (see linkdot_project_schedule).
``calendar`` is a ``WorkingCalendar``; the lag is a number of working days,
negative for a lead.

For a successor lasting ``duration`` working days, each link gives the earliest
start allowed:

* FS: the first working day after the predecessor's finish, shifted by the lag;
* SS: the predecessor's start, shifted by the lag;
* FF: the successor finishes at the earliest on the predecessor's finish,
  shifted by the lag;
* SF: the successor finishes at the earliest on the last working day before
  the predecessor's start, shifted by the lag.
"""
from datetime import timedelta

FS, SS, FF, SF = 'fs', 'ss', 'ff', 'sf'
LINK_TYPES = (FS, SS, FF, SF)
ONE_DAY = timedelta(days=1)


def shift_working_days(calendar, day, offset):
    """``day`` moved by ``offset`` working days (later if positive, earlier if negative).

    With ``offset == 0`` the day is snapped to the next working day.
    """
    offset = int(offset or 0)
    day = calendar.next_working_day(day)
    for _i in range(abs(offset)):
        if offset > 0:
            day = calendar.next_working_day(day + ONE_DAY)
        else:
            day = calendar.previous_working_day(day - ONE_DAY)
    return day


def earliest_start(calendar, link_type, lag, pred_start, pred_finish, duration):
    """Earliest start of a successor lasting ``duration`` days allowed by one link."""
    duration = max(int(duration or 1), 1)
    if link_type == SS:
        return shift_working_days(calendar, pred_start, lag)
    if link_type == FF:
        finish = shift_working_days(calendar, calendar.previous_working_day(pred_finish), lag)
        return calendar.subtract_working_days(finish, duration)
    if link_type == SF:
        finish = shift_working_days(calendar, calendar.previous_working_day(pred_start - ONE_DAY), lag)
        return calendar.subtract_working_days(finish, duration)
    # FS (default)
    return shift_working_days(calendar, pred_finish + ONE_DAY, lag)


def is_respected(calendar, link_type, lag, pred_start, pred_finish, succ_start, succ_duration):
    """False when the successor starts before the link allows. Unscheduled tasks respect every link."""
    if not (pred_start and pred_finish and succ_start):
        return True
    return succ_start >= earliest_start(calendar, link_type, lag, pred_start, pred_finish, succ_duration)


def push_successors(nodes, links, changed, calendar_for):
    """Move later the successors that no longer respect their links.

    :param dict nodes: ``{id: {'start', 'finish', 'duration', 'movable'}}`` for every
        task involved (predecessors and successors); dates may be ``None``.
    :param list links: ``[(pred_id, succ_id, link_type, lag)]``
    :param set changed: ids of the tasks whose dates were changed by the user:
        they are never moved, only the tasks after them.
    :param calendar_for: ``callable(task_id) -> WorkingCalendar`` (calendar of the successor)
    :return: ``{task_id: (start, finish)}`` for the tasks to move, in an order where
        every task comes after its predecessors.
    """
    successors = {}
    predecessors = {}
    for pred, succ, link_type, lag in links:
        successors.setdefault(pred, []).append(succ)
        predecessors.setdefault(succ, []).append((pred, link_type, lag))

    # tasks reachable from the changed ones
    reachable = set()
    stack = list(changed)
    while stack:
        for succ in successors.get(stack.pop(), ()):
            if succ not in reachable:
                reachable.add(succ)
                stack.append(succ)
    reachable -= set(changed)

    # topological order of the reachable sub-graph (the graph has no cycle)
    indegree = {task: 0 for task in reachable}
    for task in reachable:
        for pred, _type, _lag in predecessors.get(task, ()):
            if pred in reachable:
                indegree[task] += 1
    queue = sorted(task for task, degree in indegree.items() if degree == 0)
    order = []
    while queue:
        task = queue.pop(0)
        order.append(task)
        for succ in successors.get(task, ()):
            if succ in indegree:
                indegree[succ] -= 1
                if indegree[succ] == 0:
                    queue.append(succ)

    dates = {task: (node['start'], node['finish']) for task, node in nodes.items()}
    moves = {}
    for task in order:
        node = nodes.get(task)
        start, finish = dates.get(task, (None, None))
        if not node or not node['movable'] or not start:
            continue
        calendar = calendar_for(task)
        duration = max(int(node['duration'] or 1), 1)
        earliest = None
        for pred, link_type, lag in predecessors.get(task, ()):
            pred_start, pred_finish = dates.get(pred, (None, None))
            if not (pred_start and pred_finish):
                continue
            candidate = earliest_start(calendar, link_type, lag, pred_start, pred_finish, duration)
            earliest = candidate if earliest is None else max(earliest, candidate)
        if earliest and earliest > start:
            new_start = calendar.next_working_day(earliest)
            new_finish = calendar.add_working_days(new_start, duration)
            dates[task] = (new_start, new_finish)
            moves[task] = (new_start, new_finish)
    return moves
