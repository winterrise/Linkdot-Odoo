# Project Gantt Dependencies (linkdot_project_dependency)

Task dependencies for the Project Gantt chart (`linkdot_project_gantt`) on **Odoo 20 Community**.
No Enterprise code, no CDN, no core change.

## Features

- Four link types: finish-to-start (FS), start-to-start (SS), finish-to-finish (FF) and
  start-to-finish (SF), with a lag in working days (negative = lead).
- Arrows on the timeline. A link the dates do not respect is drawn as a red dashed arrow.
- Drag from the small circle at the end of a bar to another task for an FS link, or from the
  circle at the start for an SS link. Escape cancels.
- Click an arrow to change its type and lag, or to remove it. Read-only users see the details only.
- "Predecessors" column in the task table (for example `1.2`, `2.1SS+3`, `3.1FF-2`).
- Automatic scheduling forward: when a task moves (in the Gantt, the form, the list or by RPC),
  the dependent tasks that would start too early are moved later, keeping their working-day
  duration and following each project's working schedule. Tasks are **never moved earlier**.
  One notification tells how many tasks were moved.
- Not moved: summary tasks (their dates come from their children), closed tasks (done or
  cancelled), unscheduled tasks, and tasks in projects without the Gantt or the dependencies.
  If a task to move cannot be modified by the user, the whole change is refused.
- **Critical path** (toolbar button): the tasks that would delay the end of the project if they
  slipped get a red ring, the links that drive them are red, and their WBS is marked in red.
  Optional "Total Float (days)" column. See below.

## Critical path

Computed by the server on every load, on the whole network of each displayed project (all the
tasks the user can read, whatever the search filters), with the critical path method on working days:

- The current dates are the early dates; the late dates come from a backward pass from the end of
  the project (the latest finish of its tasks). The total float is the number of working days a
  task can slip without delaying that end, following its links (types and lags) and each project's
  working schedule.
- Critical: total float of 0 or less. Negative float means a link is already not respected.
- Done tasks stay in the network but are never critical; cancelled and unscheduled tasks are left out.
- A summary task is two nodes (its start and its finish) tied to its sub-tasks, so links to or from
  summary tasks count; a summary task shows the smallest float of its sub-tasks and is critical when
  one of them is.
- A link is critical when both tasks are critical and it is the one that holds the successor.
- Project milestones and deadlines are not used as the end of the project.
- 1,000 tasks and 890 links: about 0.26 s for the critical path, 0.54 s for the whole Gantt load.

`linkdot_gantt_load` returns `total_float` and `critical` on each task row and `critical` on each link.

## Data model

The pair of tasks is the native `project.task.depend_on_ids` (table `task_dependencies_rel`),
so the native "Blocked By" tab, the native cycle check and the native features keep working.
The type and the lag are stored in `linkdot.task.dependency`, one row per link that is not a
plain FS link with no lag. A native link without a row is FS with 0 lag. Rows are removed when
the native link is removed.

Only system administrators read that model directly; users change links through the Gantt RPC
methods, which check the access rights of both tasks (read on both, write on the successor).

## Configuration

1. Settings → Project → enable **Task Dependencies** (zh_TW: 任務依賴).
2. In each project: enable the Gantt chart (Scheduling) and **Task Dependencies**.

## Server API (`project.task`, model methods)

| Method | Arguments | Returns |
|---|---|---|
| `linkdot_dependency_create` | predecessor id, successor id, type (`fs`/`ss`/`ff`/`sf`), lag | ids of the moved tasks |
| `linkdot_dependency_update` | predecessor id, successor id, type, lag | ids of the moved tasks |
| `linkdot_dependency_delete` | predecessor id, successor id | `True` |

`linkdot_gantt_load` also returns `links` (between displayed rows) and
`project.allow_dependencies` for each group.

## Tests

```
odoo -d <test db> -i linkdot_project_dependency --test-tags /linkdot_project_dependency --stop-after-init
```

37 tests: working-day rules for each link type, forward pushing (chains, summary
predecessors, closed / summary / unscheduled successors, other projects), RPC validation
(invalid type or lag, self link, duplicate, reverse link, cycle), access rights (read-only
user, successor the user cannot modify), Gantt data, critical path (float of chains, lead, SS,
summary predecessor, negative float, done and cancelled tasks, filtered load, 1,000-task timing). The frontend was tested in a browser.

## License

LGPL-3. Author: Linkdot.
