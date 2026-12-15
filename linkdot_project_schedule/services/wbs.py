"""WBS (work breakdown structure) helpers.

The hierarchy is the native ``project.task.parent_id``.  The order of the
siblings is ``wbs_sequence`` then ``id``; it is independent from the native
``sequence`` that the kanban view rewrites when cards are dragged.

WBS codes ("1", "1.2", "1.2.3") are display values computed on the fly from
the tasks of one project.  They are never stored and never used to identify a
record: relations always use record ids.
"""


def sibling_key(node):
    return (node['wbs_sequence'] or 0, node['id'])


def build_tree(nodes):
    """Index ``nodes`` (dicts with ``id``, ``parent_id``, ``wbs_sequence``).

    A node whose parent is not part of ``nodes`` (no parent, parent in another
    project, parent not readable by the user) is a root.

    :return: ``(roots, children)`` where ``roots`` is the ordered list of root
        ids and ``children`` maps an id to the ordered list of its children ids.
    """
    by_id = {node['id']: node for node in nodes}
    children = {node['id']: [] for node in nodes}
    roots = []
    for node in nodes:
        parent = node['parent_id']
        if parent and parent in by_id and parent != node['id']:
            children[parent].append(node)
        else:
            roots.append(node)
    roots.sort(key=sibling_key)
    for kids in children.values():
        kids.sort(key=sibling_key)
    return [n['id'] for n in roots], {k: [n['id'] for n in v] for k, v in children.items()}


def compute_wbs(nodes):
    """Return ``(codes, order, depth)``.

    * ``codes``: ``{id: "1.2.3"}``
    * ``order``: ids in pre-order (the row order of the Gantt chart)
    * ``depth``: ``{id: level}`` with 0 for the roots
    """
    roots, children = build_tree(nodes)
    codes, order, depth = {}, [], {}
    stack = [(node_id, str(index + 1), 0) for index, node_id in enumerate(roots)][::-1]
    seen = set()
    while stack:
        node_id, code, level = stack.pop()
        if node_id in seen:  # defensive: corrupted data with a cycle
            continue
        seen.add(node_id)
        codes[node_id] = code
        depth[node_id] = level
        order.append(node_id)
        kids = children.get(node_id, [])
        stack.extend((kid, f'{code}.{index + 1}', level + 1) for index, kid in reversed(list(enumerate(kids))))
    return codes, order, depth


def descendants(children, node_id):
    """All descendant ids of ``node_id`` (not included)."""
    result = []
    stack = list(children.get(node_id, []))
    while stack:
        current = stack.pop()
        result.append(current)
        stack.extend(children.get(current, []))
    return result


def renumber(ordered_ids, step=10):
    """``{id: wbs_sequence}`` giving ``ordered_ids`` the sequences step, 2*step, ..."""
    return {task_id: (index + 1) * step for index, task_id in enumerate(ordered_ids)}
