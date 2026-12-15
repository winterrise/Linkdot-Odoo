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
from bisect import bisect_left, bisect_right
from datetime import timedelta

FS, SS, FF, SF = 'fs', 'ss', 'ff', 'sf'
LINK_TYPES = (FS, SS, FF, SF)
ONE_DAY = timedelta(days=1)


WORKING_DAY_MARGIN = 400  # calendar days indexed beyond the dates asked for


class WorkingDayIndex:
    """Sorted working days of a ``WorkingCalendar``, for working-day arithmetic in
    O(log n) instead of walking day by day.  Same API as the calendar for the
    methods used here; the indexed range grows on demand."""

    def __init__(self, calendar):
        self.calendar = calendar
        self._lo = self._hi = None  # indexed range [_lo, _hi]
        self._days = []

    def _ensure(self, day):
        if self._lo is None:
            self._lo, self._hi = day, day - ONE_DAY
        if day < self._lo:
            lo = day - timedelta(days=WORKING_DAY_MARGIN)
            self._days = self._collect(lo, self._lo - ONE_DAY) + self._days
            self._lo = lo
        if day > self._hi:
            hi = day + timedelta(days=WORKING_DAY_MARGIN)
            self._days += self._collect(self._hi + ONE_DAY, hi)
            self._hi = hi

    def _collect(self, start, stop):
        days = []
        day = start
        while day <= stop:
            if self.calendar.is_working_day(day):
                days.append(day)
            day += ONE_DAY
        return days

    def _next_index(self, day):
        self._ensure(day)
        index = bisect_left(self._days, day)
        if index == len(self._days):
            self._ensure(self._hi + timedelta(days=WORKING_DAY_MARGIN))
            index = bisect_left(self._days, day)
            if index == len(self._days):
                self.calendar.next_working_day(day)  # raises: no working day
        return index

    def _prev_index(self, day):
        self._ensure(day)
        index = bisect_right(self._days, day) - 1
        if index < 0:
            self._ensure(self._lo - timedelta(days=WORKING_DAY_MARGIN))
            index = bisect_right(self._days, day) - 1
            if index < 0:
                self.calendar.previous_working_day(day)  # raises: no working day
        return index

    def _at(self, index):
        while index < 0:
            count = len(self._days)
            self._ensure(self._lo - timedelta(days=WORKING_DAY_MARGIN))
            index += len(self._days) - count
        while index >= len(self._days):
            self._ensure(self._hi + timedelta(days=WORKING_DAY_MARGIN))
        return self._days[index]

    def shift(self, day, offset):
        """Same as ``shift_working_days``."""
        return self._at(self._next_index(day) + offset)

    def is_working_day(self, day):
        return self.calendar.is_working_day(day)

    def next_working_day(self, day):
        return self._days[self._next_index(day)]

    def previous_working_day(self, day):
        return self._days[self._prev_index(day)]

    def count_working_days(self, start, finish):
        if not start or not finish or finish < start:
            return 0
        # extend first: growing the index backwards shifts the positions
        self._ensure(start)
        self._ensure(finish)
        return max(self._prev_index(finish) - self._next_index(start) + 1, 0)

    def add_working_days(self, start, duration):
        return self.shift(start, max(int(duration), 1) - 1)

    def subtract_working_days(self, finish, duration):
        index = self._prev_index(finish)
        return self._at(index - (max(int(duration), 1) - 1))


def shift_working_days(calendar, day, offset):
    """``day`` moved by ``offset`` working days (later if positive, earlier if negative).

    With ``offset == 0`` the day is snapped to the next working day.
    """
    offset = int(offset or 0)
    if isinstance(calendar, WorkingDayIndex):
        return calendar.shift(day, offset)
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


# ----------------------------------------------------------------------
# Critical path
# ----------------------------------------------------------------------
MAX_FLOAT_STEPS = 1000


def working_day_offset(calendar, day, target):
    """Signed number of working days to move from ``day`` to ``target`` (0 when equal)."""
    if target >= day:
        return calendar.count_working_days(day + ONE_DAY, target)
    return -calendar.count_working_days(target + ONE_DAY, day)


def _shifted(calendar, node, offset):
    """(start, finish) of ``node`` moved by ``offset`` working days, its duration kept."""
    start = shift_working_days(calendar, node['start'], offset)
    return start, calendar.add_working_days(start, max(int(node['duration'] or 1), 1))


def _latest_shift(pred, pred_calendar, succ, succ_calendar, succ_float, link_type, lag):
    """How many working days ``pred`` can move later while the link still lets ``succ``
    start on its late start (its start moved by ``succ_float`` working days).
    Negative when the link already forces ``succ`` later than that."""
    late_start = shift_working_days(succ_calendar, succ['start'], succ_float)

    def earliest(offset):
        start, finish = _shifted(pred_calendar, pred, offset)
        return earliest_start(succ_calendar, link_type, lag, start, finish, succ['duration'])

    # exact when both tasks use the same calendar, then corrected step by step
    offset = working_day_offset(succ_calendar, earliest(0), late_start)
    steps = 0
    if earliest(offset) <= late_start:
        while steps < MAX_FLOAT_STEPS and earliest(offset + 1) <= late_start:
            offset += 1
            steps += 1
    else:
        while steps < MAX_FLOAT_STEPS and earliest(offset) > late_start:
            offset -= 1
            steps += 1
    return offset


def total_float(nodes, edges, calendar_for):
    """Total float of every node of a network, in working days (critical path method).

    The current dates are the early dates (tasks are scheduled as soon as their
    links allow, or later by choice).  The late dates come from a backward pass
    from the finish of the project: a node can move later until it would delay a
    successor beyond its own late start, or finish after the project.

    :param dict nodes: ``{key: {'start', 'finish', 'duration', 'project_finish'}}``,
        scheduled nodes only
    :param list edges: ``[(pred_key, succ_key, link_type, lag, link_key)]``;
        ``link_key`` is ``None`` for internal edges
    :param calendar_for: ``callable(node_key) -> WorkingCalendar``
    :return: ``(floats, link_slacks)``: ``{node_key: int or None}`` (``None`` for the
        nodes in a cycle) and ``{link_key: int}``, how far the predecessor can move
        later because of that link alone
    """
    successors = {key: [] for key in nodes}
    indegree = dict.fromkeys(nodes, 0)
    for pred, succ, link_type, lag, link_key in edges:
        if pred in nodes and succ in nodes and pred != succ:
            successors[pred].append((succ, link_type, lag, link_key))
            indegree[succ] += 1
    queue = sorted((key for key, degree in indegree.items() if not degree), key=str)
    order = []
    while queue:
        key = queue.pop()
        order.append(key)
        for succ, _type, _lag, _link in successors[key]:
            indegree[succ] -= 1
            if not indegree[succ]:
                queue.append(succ)

    floats = dict.fromkeys(nodes)
    link_slacks = {}
    for key in reversed(order):
        node = nodes[key]
        calendar = calendar_for(key)
        value = working_day_offset(calendar, node['finish'], node['project_finish'])
        for succ, link_type, lag, link_key in successors[key]:
            if floats[succ] is None:
                continue
            slack = _latest_shift(node, calendar, nodes[succ], calendar_for(succ), floats[succ], link_type, lag)
            if link_key is not None:
                link_slacks[link_key] = slack
            value = min(value, slack)
        floats[key] = value
    return floats, link_slacks
