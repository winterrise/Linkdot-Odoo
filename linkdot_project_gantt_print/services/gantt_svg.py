"""Draw the Gantt chart as printable SVG pages (pure functions, no ORM).

All the coordinates are in millimetres: every page is an ``<svg>`` whose
``viewBox`` is the printable area of the paper.  The whole period fits the
width of the page; the rows continue on the following pages, with the table
and timeline headers repeated.
"""

import math
from dataclasses import dataclass, field
from datetime import date, timedelta

from markupsafe import Markup, escape

FONT = "'Noto Sans CJK TC', 'Noto Sans CJK SC', 'Noto Sans', sans-serif"

TITLE_HEIGHT = 11.0
HEADER_HEIGHT = 10.0
ROW_HEIGHT = 6.0
FONT_SIZE = 2.6
HEADER_FONT_SIZE = 2.4
CELL_PADDING = 1.2
MIN_NAME_WIDTH = 34.0
MAX_NAME_WIDTH = 80.0

COLORS = {
    'text': '#212529',
    'muted': '#6c757d',
    'grid': '#dee2e6',
    'row': '#eef0f2',
    'header': '#f1f3f5',
    'nonworking': '#f3f4f6',
    'group': '#e9ecef',
    'bar': '#a9c5ee',
    'bar_border': '#4a78c2',
    'progress': '#2f5fb3',
    'done': '#5aa469',
    'done_border': '#3d7a4b',
    'critical': '#f2a7a7',
    'critical_border': '#c62828',
    'critical_progress': '#c62828',
    'summary': '#3a3f45',
    'milestone': '#6f42c1',
    'milestone_done': '#5aa469',
    'baseline': '#9aa0a6',
    'link': '#7a828a',
    'link_critical': '#c62828',
    'link_violated': '#e8590c',
    'today': '#d63939',
}


@dataclass
class Column:
    key: str
    label: str
    width: float
    align: str = 'start'


@dataclass
class Options:
    page_width: float
    page_height: float
    date_from: date
    date_to: date
    columns: list
    title: str = ''
    subtitle: str = ''
    page_label: str = 'Page %(page)s / %(pages)s'
    today: date = None
    non_working: set = field(default_factory=set)
    show_baseline: bool = False
    show_links: bool = False
    show_critical: bool = False


# ----------------------------------------------------------------------
# Text helpers
# ----------------------------------------------------------------------

def char_width(char, size):
    """Approximate advance of one character (CJK glyphs are square)."""
    code = ord(char)
    if code >= 0x2E80 or 0xFF00 <= code <= 0xFFEF:
        return size
    if char in 'il.,:;|!\'`':
        return size * 0.28
    if char in 'mwMW@':
        return size * 0.85
    if char.isupper() or char.isdigit():
        return size * 0.62
    return size * 0.52


def text_width(text, size):
    return sum(char_width(c, size) for c in text or '')


def fit_text(text, width, size):
    """``text`` cut with an ellipsis to fit ``width``."""
    text = text or ''
    if text_width(text, size) <= width:
        return text
    ellipsis = '…'
    available = width - char_width(ellipsis, size)
    result = ''
    used = 0.0
    for char in text:
        advance = char_width(char, size)
        if used + advance > available:
            break
        result += char
        used += advance
    return result + ellipsis if result else ''


def _n(value):
    """Short number for SVG attributes."""
    return f'{value:.2f}'.rstrip('0').rstrip('.') if value % 1 else str(int(value))


def _text(x, y, text, size=FONT_SIZE, anchor='start', weight=None, color=None, extra=''):
    attrs = f'x="{_n(x)}" y="{_n(y)}" font-size="{_n(size)}"'
    if anchor != 'start':
        attrs += f' text-anchor="{anchor}"'
    if weight:
        attrs += f' font-weight="{weight}"'
    if color:
        attrs += f' fill="{color}"'
    return f'<text {attrs}{extra}>{escape(text)}</text>'


def _rect(x, y, width, height, fill, stroke=None, radius=0, extra=''):
    attrs = f'x="{_n(x)}" y="{_n(y)}" width="{_n(max(width, 0))}" height="{_n(max(height, 0))}" fill="{fill}"'
    if stroke:
        attrs += f' stroke="{stroke}" stroke-width="0.2"'
    if radius:
        attrs += f' rx="{_n(radius)}"'
    return f'<rect {attrs}{extra}/>'


def _line(x1, y1, x2, y2, color, width=0.15, extra=''):
    return (f'<line x1="{_n(x1)}" y1="{_n(y1)}" x2="{_n(x2)}" y2="{_n(y2)}" '
            f'stroke="{color}" stroke-width="{_n(width)}"{extra}/>')


# ----------------------------------------------------------------------
# Time scale
# ----------------------------------------------------------------------

def _add_months(day, months):
    month = day.month - 1 + months
    return date(day.year + month // 12, month % 12 + 1, 1)


UNIT_START = {
    'day': lambda d: d,
    'week': lambda d: d - timedelta(days=d.weekday()),
    'month': lambda d: d.replace(day=1),
    'quarter': lambda d: date(d.year, 3 * ((d.month - 1) // 3) + 1, 1),
    'year': lambda d: date(d.year, 1, 1),
}

UNIT_NEXT = {
    'day': lambda d: d + timedelta(days=1),
    'week': lambda d: d + timedelta(days=7),
    'month': lambda d: _add_months(d, 1),
    'quarter': lambda d: _add_months(d, 3),
    'year': lambda d: date(d.year + 1, 1, 1),
}


def choose_units(mm_per_day):
    """(top unit, bottom unit) of the timeline header for a density."""
    if mm_per_day >= 3.2:
        return 'month', 'day'
    if mm_per_day >= 0.75:
        return 'month', 'week'
    if mm_per_day >= 0.11:
        return 'year', 'month'
    return 'year', 'quarter'


def unit_label(unit, start, width, compact=False):
    if unit == 'day':
        return str(start.day)
    if unit == 'week':
        return f'{start.month}/{start.day}'
    if unit == 'month':
        if compact:
            return str(start.month)
        return f'{start.year}/{start.month:02d}'
    if unit == 'quarter':
        return f'Q{(start.month - 1) // 3 + 1}' if compact else f'{start.year} Q{(start.month - 1) // 3 + 1}'
    return str(start.year)


class Scale:
    def __init__(self, date_from, date_to, x0, width):
        self.date_from = date_from
        self.date_to = date_to
        self.x0 = x0
        self.width = width
        self.days = (date_to - date_from).days + 1
        self.mm_per_day = width / self.days

    def x(self, day):
        """left of ``day``, clamped to the timeline"""
        offset = (day - self.date_from).days
        return self.x0 + min(max(offset, 0), self.days) * self.mm_per_day

    def raw_x(self, day):
        return self.x0 + (day - self.date_from).days * self.mm_per_day

    def cells(self, unit):
        cells = []
        start = UNIT_START[unit](self.date_from)
        while start <= self.date_to:
            following = UNIT_NEXT[unit](start)
            left = self.x(start)
            right = self.x(following)
            if right > left:
                cells.append((start, left, right - left))
            start = following
        return cells


# ----------------------------------------------------------------------
# Layout
# ----------------------------------------------------------------------

def layout_columns(columns, page_width):
    """Width of the name column so that the table keeps at most 45% of the page."""
    fixed = sum(c.width for c in columns if c.key != 'name')
    name_width = max(MIN_NAME_WIDTH, min(MAX_NAME_WIDTH, page_width * 0.45 - fixed))
    result = []
    for column in columns:
        width = name_width if column.key == 'name' else column.width
        result.append(Column(column.key, column.label, width, column.align))
    return result


def rows_per_page(page_height):
    return max(1, int((page_height - TITLE_HEIGHT - HEADER_HEIGHT) // ROW_HEIGHT))


def paginate(rows, page_height):
    per_page = rows_per_page(page_height)
    if not rows:
        return [[]]
    return [rows[i:i + per_page] for i in range(0, len(rows), per_page)]


def render_pages(rows, links, options):
    """List of SVG documents (``Markup``), one per page.

    :param rows: dicts with ``type`` ('group', 'task' or 'milestone'), ``id``,
        ``name``, ``depth``, ``cells`` (``{column key: text}``), ``start``,
        ``finish`` (``date`` or ``None``), ``progress``, ``is_summary``,
        ``is_done``, ``critical``, ``baseline_start``, ``baseline_finish``
    :param links: dicts with ``pred``, ``succ``, ``type`` ('fs', 'ss', 'ff', 'sf'),
        ``critical`` and ``violated``
    """
    columns = layout_columns(options.columns, options.page_width)
    table_width = sum(c.width for c in columns)
    scale = Scale(options.date_from, options.date_to, table_width, options.page_width - table_width)
    pages = paginate(rows, options.page_height)
    return [
        _render_page(page_rows, links, options, columns, scale, number, len(pages))
        for number, page_rows in enumerate(pages, start=1)
    ]


def _render_page(rows, links, options, columns, scale, number, total):
    width, height = options.page_width, options.page_height
    body_top = TITLE_HEIGHT + HEADER_HEIGHT
    body_bottom = body_top + len(rows) * ROW_HEIGHT
    timeline_right = scale.x0 + scale.width
    top_unit, bottom_unit = choose_units(scale.mm_per_day)
    out = []

    # title band
    out.append(_text(0, 5.2, fit_text(options.title, width * 0.55, 4.0), size=4.0, weight='bold'))
    out.append(_text(width, 4.6, options.subtitle, size=2.6, anchor='end', color=COLORS['muted']))
    out.append(_text(width, 8.6, options.page_label % {'page': number, 'pages': total},
                     size=2.4, anchor='end', color=COLORS['muted']))

    # header backgrounds
    out.append(_rect(0, TITLE_HEIGHT, width, HEADER_HEIGHT, COLORS['header']))

    # non-working days (day and week headers only)
    if bottom_unit in ('day', 'week') and options.non_working:
        for day in sorted(options.non_working):
            if options.date_from <= day <= options.date_to:
                out.append(_rect(scale.x(day), body_top, scale.mm_per_day, body_bottom - body_top,
                                 COLORS['nonworking']))

    # timeline header: top and bottom units, grid lines
    half = HEADER_HEIGHT / 2
    for start, left, cell_width in scale.cells(top_unit):
        out.append(_line(left, TITLE_HEIGHT, left, TITLE_HEIGHT + half, COLORS['grid']))
        label = fit_text(unit_label(top_unit, start, cell_width), cell_width - 1, HEADER_FONT_SIZE)
        if label.endswith('…') and len(label) < 4:
            continue
        out.append(_text(left + 0.8, TITLE_HEIGHT + half - 1.4, label, size=HEADER_FONT_SIZE))
    out.append(_line(scale.x0, TITLE_HEIGHT + half, timeline_right, TITLE_HEIGHT + half, COLORS['grid']))
    for start, left, cell_width in scale.cells(bottom_unit):
        out.append(_line(left, TITLE_HEIGHT + half, left, body_bottom, COLORS['grid'], 0.1))
        label = unit_label(bottom_unit, start, cell_width, compact=True)
        if text_width(label, HEADER_FONT_SIZE * 0.9) <= cell_width - 0.4:
            out.append(_text(left + cell_width / 2, body_top - 1.4, label, size=HEADER_FONT_SIZE * 0.9,
                             anchor='middle'))

    # table header
    x = 0.0
    for column in columns:
        out.append(_line(x, TITLE_HEIGHT, x, body_bottom, COLORS['grid']))
        label = fit_text(column.label, column.width - 2 * CELL_PADDING, HEADER_FONT_SIZE)
        if column.align == 'end':
            out.append(_text(x + column.width - CELL_PADDING, body_top - 3.6, label,
                             size=HEADER_FONT_SIZE, anchor='end', weight='bold'))
        else:
            out.append(_text(x + CELL_PADDING, body_top - 3.6, label, size=HEADER_FONT_SIZE, weight='bold'))
        x += column.width
    out.append(_line(scale.x0, TITLE_HEIGHT, scale.x0, body_bottom, COLORS['text'], 0.25))
    out.append(_line(0, body_top, width, body_top, COLORS['text'], 0.25))

    # rows: backgrounds and table cells
    positions = {}
    for index, row in enumerate(rows):
        top = body_top + index * ROW_HEIGHT
        if row['type'] == 'group':
            out.append(_rect(0, top, width, ROW_HEIGHT, COLORS['group']))
        out.append(_line(0, top + ROW_HEIGHT, width, top + ROW_HEIGHT, COLORS['row'], 0.12))
        if row['type'] in ('task', 'milestone') and row.get('id') is not None:
            positions[(row['type'], row['id'])] = top
        baseline_y = top + ROW_HEIGHT - 1.6
        x = 0.0
        for column in columns:
            text = row.get('cells', {}).get(column.key, '')
            bold = row['type'] == 'group' or (row.get('is_summary') and column.key == 'name')
            if column.key == 'name':
                indent = 1.8 * row.get('depth', 0)
                text = fit_text(text, column.width - 2 * CELL_PADDING - indent, FONT_SIZE)
                out.append(_text(x + CELL_PADDING + indent, baseline_y, text,
                                 weight='bold' if bold else None,
                                 color=COLORS['critical_border'] if options.show_critical and row.get('critical') else None))
            elif text:
                text = fit_text(text, column.width - 2 * CELL_PADDING, FONT_SIZE)
                if column.align == 'end':
                    out.append(_text(x + column.width - CELL_PADDING, baseline_y, text, anchor='end',
                                     weight='bold' if bold else None))
                else:
                    out.append(_text(x + CELL_PADDING, baseline_y, text, weight='bold' if bold else None))
            x += column.width

    # timeline content (coordinates clamped to the period: wkhtmltopdf cannot
    # resolve clip-path references under the <base> of the report)
    out.append('<g>')
    for index, row in enumerate(rows):
        top = body_top + index * ROW_HEIGHT
        out.extend(_draw_row(row, top, scale, options))
    if options.show_links and links:
        out.extend(_draw_links(links, positions, rows, scale, options))
    if options.today and options.date_from <= options.today <= options.date_to:
        today_x = scale.x(options.today) + scale.mm_per_day / 2
        out.append(_line(today_x, TITLE_HEIGHT + half, today_x, body_bottom, COLORS['today'], 0.3,
                         ' stroke-dasharray="1,0.8"'))
    out.append('</g>')
    out.append(_line(0, body_bottom, width, body_bottom, COLORS['grid'], 0.2))

    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{_n(width)}mm" height="{_n(height)}mm" '
           f'style="display:block;max-width:none;width:{_n(width)}mm;height:{_n(height)}mm" '
           f'viewBox="0 0 {_n(width)} {_n(height)}" font-family="{FONT}" fill="{COLORS["text"]}">'
           + ''.join(out) + '</svg>')
    return Markup(svg)


def _bar_box(row, scale):
    start, finish = row.get('start'), row.get('finish')
    if not start or not finish or finish < scale.date_from or start > scale.date_to:
        return None
    left = scale.x(start)
    right = scale.x(finish + timedelta(days=1))
    return left, max(right - left, 0.6)


def _draw_row(row, top, scale, options):
    out = []
    if row['type'] == 'milestone':
        day = row.get('start')
        if day and scale.date_from <= day <= scale.date_to:
            cx = scale.x(day) + scale.mm_per_day / 2
            cy = top + ROW_HEIGHT / 2
            r = 1.7
            color = COLORS['milestone_done'] if row.get('is_done') else COLORS['milestone']
            out.append(f'<path d="M{_n(cx)} {_n(cy - r)} L{_n(cx + r)} {_n(cy)} L{_n(cx)} {_n(cy + r)} '
                       f'L{_n(cx - r)} {_n(cy)} Z" fill="{color}"/>')
        return out
    if row['type'] != 'task':
        return out
    with_baseline = options.show_baseline and row.get('baseline_start') and row.get('baseline_finish')
    bar_top = top + (1.0 if with_baseline or options.show_baseline else 1.5)
    bar_height = 2.8 if options.show_baseline else 3.0
    box = _bar_box(row, scale)
    if box:
        left, bar_width = box
        if row.get('is_summary'):
            y = bar_top + 0.7
            out.append(_rect(left, y, bar_width, 1.4, COLORS['summary']))
            for end_x in (left, left + bar_width - 0.6):
                out.append(_rect(end_x, y, 0.6, 2.4, COLORS['summary']))
        else:
            critical = options.show_critical and row.get('critical')
            if row.get('is_done'):
                fill, stroke, progress_color = COLORS['done'], COLORS['done_border'], COLORS['done_border']
            elif critical:
                fill, stroke, progress_color = COLORS['critical'], COLORS['critical_border'], COLORS['critical_progress']
            else:
                fill, stroke, progress_color = COLORS['bar'], COLORS['bar_border'], COLORS['progress']
            out.append(_rect(left, bar_top, bar_width, bar_height, fill, stroke, 0.5))
            progress = min(max(row.get('progress') or 0, 0), 100)
            if progress and not row.get('is_done'):
                out.append(_rect(left, bar_top, bar_width * progress / 100, bar_height, progress_color, radius=0.5))
            label = f'{progress:.0f}%'
            if text_width(label, 2.0) + 1 <= bar_width:
                color = '#ffffff' if progress >= 50 or row.get('is_done') else COLORS['text']
                out.append(_text(left + 0.6, bar_top + bar_height - 0.75, label, size=2.0, color=color))
    if with_baseline:
        start, finish = row['baseline_start'], row['baseline_finish']
        if not (finish < scale.date_from or start > scale.date_to):
            left = scale.x(start)
            right = scale.x(finish + timedelta(days=1))
            out.append(_rect(left, top + ROW_HEIGHT - 1.7, max(right - left, 0.6), 0.9, COLORS['baseline'], radius=0.3))
    return out


def _draw_links(links, positions, rows, scale, options):
    """Orthogonal arrows between two rows of the same page."""
    out = []
    by_id = {row['id']: row for row in rows if row['type'] == 'task'}
    for link in links:
        pred, succ = by_id.get(link['pred']), by_id.get(link['succ'])
        if not pred or not succ or not _bar_box(pred, scale) or not _bar_box(succ, scale):
            continue
        y1 = positions[('task', pred['id'])] + ROW_HEIGHT / 2 - 0.2
        y2 = positions[('task', succ['id'])] + ROW_HEIGHT / 2 - 0.2
        link_type = link.get('type') or 'fs'
        x1 = scale.raw_x(pred['finish'] + timedelta(days=1)) if link_type in ('fs', 'ff') else scale.raw_x(pred['start'])
        to_end = link_type in ('ff', 'sf')
        x2 = scale.raw_x(succ['finish'] + timedelta(days=1)) if to_end else scale.raw_x(succ['start'])
        if options.show_critical and link.get('critical'):
            color = COLORS['link_critical']
        elif link.get('violated'):
            color = COLORS['link_violated']
        else:
            color = COLORS['link']
        gap = 1.2
        out_x = x1 + gap if link_type in ('fs', 'ff') else x1 - gap
        in_x = x2 + gap if to_end else x2 - gap
        middle_y = y2 - ROW_HEIGHT / 2 + 0.2 if y2 > y1 else y2 + ROW_HEIGHT / 2 - 0.2
        if (not to_end and out_x <= in_x) or (to_end and out_x >= in_x):
            points = [(x1, y1), (out_x, y1), (out_x, y2), (x2, y2)]
        else:
            points = [(x1, y1), (out_x, y1), (out_x, middle_y), (in_x, middle_y), (in_x, y2), (x2, y2)]
        left_limit, right_limit = scale.x0, scale.x0 + scale.width
        points = [(min(max(px, left_limit), right_limit), py) for px, py in points]
        if x2 < left_limit or x2 > right_limit:
            continue
        path = ' '.join(('M' if i == 0 else 'L') + f'{_n(px)} {_n(py)}' for i, (px, py) in enumerate(points))
        out.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="0.22"/>')
        direction = -1 if to_end else 1
        tip = x2
        out.append(f'<path d="M{_n(tip)} {_n(y2)} L{_n(tip - 0.9 * direction)} {_n(y2 - 0.6)} '
                   f'L{_n(tip - 0.9 * direction)} {_n(y2 + 0.6)} Z" fill="{color}"/>')
    return out


def default_period(rows, today=None):
    """(first, last) day covering the dates of ``rows``, with a small margin."""
    days = []
    for row in rows:
        for key in ('start', 'finish', 'baseline_start', 'baseline_finish'):
            if row.get(key):
                days.append(row[key])
    if not days:
        today = today or date.today()
        return today - timedelta(days=today.weekday()), today - timedelta(days=today.weekday()) + timedelta(days=27)
    first, last = min(days), max(days)
    margin = max(1, math.ceil((last - first).days * 0.03))
    return first - timedelta(days=margin), last + timedelta(days=margin)
