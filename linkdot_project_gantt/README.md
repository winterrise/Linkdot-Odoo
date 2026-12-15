# Project Gantt (linkdot_project_gantt)

Interactive Gantt chart for **Odoo 20 Community** project tasks. It adds a new view
type, `linkdot_gantt`, and uses no Enterprise code, no CDN and no commercial library.

Depends on `linkdot_project_schedule` (the scheduling fields and rules).

## Features

- Split view: task table (WBS, name, duration, start, finish, % complete, assignees,
  plus optional deadline / stage / priority / tags / project / milestone columns) and a timeline.
- Inline editing in the table: double-click a cell (or click a cell of the selected task), then Enter
  or Tab to save and Escape to cancel. F2 or Enter edits the name of the selected task, Up/Down
  change the selection, and double-clicking the name opens the native task form.
- Timeline: day / week / month / quarter / year zoom, non-working days from the project's
  working schedule, today line, summary bars, milestones (diamonds), tooltips, labels.
- Drag a bar to move it (the working-day duration is kept), drag its edges to change the
  start or finish, drag the small triangle to change the completion, and drag across the row
  of an unscheduled task to schedule it. Escape cancels the drag. Nothing is saved before
  the mouse is released.
- Toolbar: new task, new sub-task, indent / outdent, move up / down, expand / collapse all,
  today, zoom to fit, columns, labels, full screen.
- Native search, filters and favorites. Filtered tasks keep their WBS numbers and are shown with
  their ancestors (in grey).
- Access rights: the server checks every change (`check_access`, Gantt enabled on the project,
  concurrent changes detected with `write_date`). Read-only users and projects without the Gantt
  get a read-only chart.
- Virtual scrolling: only the visible rows are rendered (1,000 tasks render 37 rows).

## Configuration

1. Open the project settings and enable **Gantt Chart** (Schedule Management section).
2. Optionally choose the scheduling calendar (defaults to the company working schedule) and
   the default timeline scale.
3. Open the project's tasks and choose the Gantt view (timeline icon).

Projects without the Gantt enabled do not offer the view and keep their original behaviour.

## Technical notes

- View registration follows `web_hierarchy`: `ir.ui.view.type` / `view_mode` selection_add,
  `_validate_tag_linkdot_gantt`, `registry.category("views")`, assets in `web.assets_backend_lazy`.
- Data: one RPC `project.task.linkdot_gantt_load(domain)` returns the rows with WBS, roll-up and
  access flags. Changes go through `linkdot_schedule_apply` / `linkdot_schedule_move` /
  `linkdot_schedule_create` (module `linkdot_project_schedule`).
- The uninstall hook removes `linkdot_gantt` from the task actions.

## Not in version 1

Dependencies, lag, automatic scheduling, critical path, baselines, resource load, import/export, printing.

License: LGPL-3. Author: Linkdot.
