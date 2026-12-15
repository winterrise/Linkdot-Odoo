"""Columns of the Excel file and conversion of the cell values (no ORM)."""

import re
from datetime import date, datetime

WBS_PATTERN = re.compile(r'^\d+(\.\d+)*$')

# key, header aliases (normalized: lower case, without spaces, brackets and %)
COLUMNS = [
    ('id', {'taskid', 'id', '任務id', '任務編號'}),
    ('wbs', {'wbs'}),
    ('name', {'taskname', 'name', 'task', '任務名稱', '名稱', '任務'}),
    ('start', {'start', 'plannedstart', '開始', '開始日', '預計開始'}),
    ('duration', {'duration', 'durationdays', 'days', '工期', '工期天', '天數'}),
    ('finish', {'finish', 'plannedfinish', '完成', '完成日', '預計完成'}),
    ('progress', {'completion', 'progress', '完成率', '進度'}),
    ('users', {'assignees', 'assignee', 'users', '負責人', '指派'}),
    ('predecessors', {'predecessors', 'predecessor', '前置任務', '前置'}),
]


def normalize_header(value):
    return re.sub(r'[\s()（）%％]', '', str(value or '')).lower()


def map_headers(header_row):
    """``{key: column index}`` of the recognized headers."""
    mapping = {}
    for index, value in enumerate(header_row):
        normalized = normalize_header(value)
        for key, aliases in COLUMNS:
            if normalized in aliases and key not in mapping:
                mapping[key] = index
                break
    return mapping


def text(value):
    if value is None:
        return ''
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def parse_date(value):
    if value in (None, ''):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = text(value)
    match = re.match(r'^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$', raw)
    if not match:
        raise ValueError(raw)
    return date(*map(int, match.groups()))


def parse_int(value):
    if value in (None, ''):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if float(value) != int(value):
            raise ValueError(value)
        return int(value)
    raw = text(value)
    if not re.match(r'^-?\d+$', raw):
        raise ValueError(raw)
    return int(raw)


def parse_progress(value):
    if value in (None, ''):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
    else:
        raw = text(value).rstrip('%％').strip()
        number = float(raw)
    if not 0 <= number <= 100:
        raise ValueError(value)
    return number


def parse_wbs(value):
    raw = text(value)
    if isinstance(value, float) and not value.is_integer():
        raw = repr(value)  # 1.2 typed as a number
    if not WBS_PATTERN.match(raw):
        raise ValueError(raw)
    return raw


def parent_code(wbs):
    return wbs.rpartition('.')[0]
