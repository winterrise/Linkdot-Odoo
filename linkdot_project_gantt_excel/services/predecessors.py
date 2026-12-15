"""Text form of the predecessors of a task, as in the usual planning tools.

``1.2`` (finish-to-start), ``1.2SS``, ``1.2FS+2``, ``2.3.1FF-1``; several
predecessors separated by commas or semicolons.
"""

import re

LINK_TYPES = ('fs', 'ss', 'ff', 'sf')
ITEM = re.compile(r'^(\d+(?:\.\d+)*)\s*(FS|SS|FF|SF)?\s*(?:([+-])\s*(\d+)\s*(?:d|days?|天|日)?)?$', re.IGNORECASE)
SEPARATORS = re.compile(r'[,;，；、]')


def format_item(wbs, link_type='fs', lag=0):
    text = wbs
    if link_type != 'fs' or lag:
        text += link_type.upper()
    if lag:
        text += f'{lag:+d}'
    return text


def format_list(items):
    return ', '.join(format_item(*item) for item in items)


def parse_list(text):
    """``[(wbs, link_type, lag)]``; raises ``ValueError`` with the bad item."""
    result = []
    for raw in SEPARATORS.split(str(text or '')):
        item = raw.strip()
        if not item:
            continue
        match = ITEM.match(item)
        if not match:
            raise ValueError(item)
        wbs, link_type, sign, lag = match.groups()
        lag = int(lag) * (-1 if sign == '-' else 1) if lag else 0
        result.append((wbs, (link_type or 'fs').lower(), lag))
    return result
