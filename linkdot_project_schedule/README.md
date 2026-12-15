# Project Scheduling (linkdot_project_schedule)

Scheduling data for **Odoo 20 Community** project tasks. It is used by the Project Gantt chart
(`linkdot_project_gantt`) and also works on its own.

## Fields

| Model | Field | Meaning |
|---|---|---|
| project.project | `allow_gantt` | enable the Gantt chart for the project |
| | `schedule_calendar_id` | working schedule for durations (defaults to the company schedule) |
| | `schedule_duration_unit` | `day` (working days) in version 1 |
| | `gantt_default_scale` | day / week / month / quarter / year |
| project.task | `schedule_start`, `schedule_finish` | planned dates (Date, finish included), separate from the deadline |
| | `schedule_duration` | working days between the dates, both included |
| | `physical_progress` | completion 0–100 %, separate from timesheets |
| | `wbs_sequence`, `wbs_code` | WBS order (separate from the kanban order) and code |
| | `is_summary_task`, `summary_*` | roll-up of the sub-tasks (computed, not stored) |

## Rules

- Start, finish and duration always agree. Dates snap to working days: a start moves forward,
  a finish moves backward.
- Working days come from the working schedule (attendances minus company-wide time off);
  weekends are not hard-coded.
- Summary tasks show the roll-up of their leaf sub-tasks. Cancelled leaves are ignored, and
  completion is weighted by duration. The summary task's own planned dates are kept.
- Moving a task never changes its deadline or its kanban order.
- Installing the module creates no dates; the WBS order starts from the current task order.

Tests: `--test-tags /linkdot_project_schedule` (50 tests).

License: LGPL-3. Author: Linkdot.
