"""Summary task roll-up.

A task with children is a *summary task*.  Its displayed schedule is derived
from its descendant **leaves** (tasks without children), never from the
intermediate summary tasks, so nested summaries are not counted twice:

* start    = earliest start of the scheduled leaves;
* finish   = latest finish of the scheduled leaves;
* duration = working days between those two dates (summary span);
* progress = average of the leaves' progress weighted by their duration;
  leaves without duration weigh nothing, unless no leaf has a duration, in
  which case the plain average is used.

Cancelled leaves are ignored.  Unscheduled leaves never invent dates: they
are only counted in ``unscheduled_count`` so the UI can warn about them.
When no leaf is scheduled the summary has no dates.

The summary task keeps its own stored ``schedule_*`` values untouched: the
roll-up is computed, not written, so turning a summary back into a leaf (by
removing its children) restores its own dates.
"""

CANCELLED_STATE = '1_canceled'


def compute_rollup(nodes, children, calendar_for):
    """Roll the leaves up into their ancestors.

    :param dict nodes: ``{id: node}``; node keys: ``start``, ``finish``,
        ``duration``, ``progress``, ``state``
    :param dict children: ``{id: [child ids]}`` (see :func:`.wbs.build_tree`)
    :param calendar_for: ``callable(node_id) -> WorkingCalendar`` used for the
        summary duration
    :return: ``{id: {start, finish, duration, progress, unscheduled_count,
        leaf_count}}`` for every node that has children
    """
    leaves_of = {}

    def leaves(node_id, trail=()):
        if node_id in leaves_of:
            return leaves_of[node_id]
        kids = children.get(node_id) or []
        if not kids:
            result = [node_id]
        else:
            result = []
            for kid in kids:
                if kid in trail:  # defensive against cycles
                    continue
                result.extend(leaves(kid, trail + (node_id,)))
        leaves_of[node_id] = result
        return result

    result = {}
    for node_id, kids in children.items():
        if not kids:
            continue
        effective = [nodes[leaf] for leaf in leaves(node_id)
                     if leaf != node_id and nodes[leaf]['state'] != CANCELLED_STATE]
        scheduled = [leaf for leaf in effective if leaf['start'] and leaf['finish']]
        start = min((leaf['start'] for leaf in scheduled), default=False)
        finish = max((leaf['finish'] for leaf in scheduled), default=False)
        duration = calendar_for(node_id).count_working_days(start, finish) if start else 0
        progress = None
        if effective:
            total_weight = sum(leaf['duration'] or 0 for leaf in effective)
            if total_weight:
                progress = sum((leaf['progress'] or 0.0) * (leaf['duration'] or 0) for leaf in effective) / total_weight
            else:
                progress = sum(leaf['progress'] or 0.0 for leaf in effective) / len(effective)
        result[node_id] = {
            'start': start,
            'finish': finish,
            'duration': duration,
            'progress': round(progress, 2) if progress is not None else 0.0,
            'unscheduled_count': len(effective) - len(scheduled),
            'leaf_count': len(effective),
        }
    return result
