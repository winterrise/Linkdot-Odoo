# Project Gantt Resource Load (linkdot_project_resource)

Workload panel under the Project Gantt chart (`linkdot_project_gantt`) on **Odoo 20 Community**.
No Enterprise code, no CDN, no core change, no new table. Does not need the dependency or baseline
modules.

## Features

- Toolbar button **Resources** opens a panel under the chart (the choice is kept in the browser):
  one line per assignee of the tasks of the chart, one cell per column of the timeline (day, week,
  month, quarter).
- Each cell shows the load of the person as a percentage of their working time; green under 80%,
  yellow 80–100%, red when overloaded. Hours are shown when the person has no working time in the
  period (e.g. a weekend). The cell tooltip lists the tasks and their hours.
- The load counts the **open tasks of every project** (not only the chart), so a person busy on
  another project shows as busy here too. Tasks the user cannot read are counted without their
  name ("Tasks you cannot see").
- The panel follows the horizontal scroll and zoom of the timeline, and is reloaded with the chart
  after every change.

## Calculation

- Hours of a task: its **Allocated Time**; without it, one working day of the project's calendar
  (`hours_per_day`) for each working day of the task.
- The hours are spread evenly over the working days of the task (project calendar) and shared
  evenly between its internal assignees.
- Left out: done and cancelled tasks, summary tasks (their sub-tasks carry the work), unplanned
  tasks, archived tasks, tasks of companies not selected.
- Working time of a person: the working schedule of their resource (the employee's with `hr`),
  minus their time off and public holidays; the company calendar when they have none or a flexible
  one.

## Access rights

Internal users only. Workload totals of the people are visible to every internal user who opens the
chart; task names only when the user can read the task.

## Server API

`project.task.linkdot_resource_load(user_ids, start, end)` returns, per person, `capacity` and
`load` (hours per day), `tasks` (readable tasks with their hours per day) and `hidden` (hours of the
other tasks per day).

## Tests

```
odoo -d <test db> -i linkdot_project_resource --test-tags /linkdot_project_resource --stop-after-init
```

10 tests: hour and spreading rules, capacity and default hours, allocated time shared between
assignees, load across projects and overload, summary/done/cancelled tasks left out, tasks of a
private project counted without name, time off, period clipping, invalid requests and portal users.
The panel was tested in a browser.

## License

LGPL-3. Author: Linkdot.
