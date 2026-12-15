# Project Gantt Baselines (linkdot_project_baseline)

Named baselines for the Project Gantt chart (`linkdot_project_gantt`) on **Odoo 20 Community**.
No Enterprise code, no CDN, no core change. Does not need `linkdot_project_dependency`.

## Features

- **Save a baseline** of a project from the Gantt toolbar (Baseline → Save a baseline...): a named
  snapshot of the planned start, finish, duration and completion of every task of the project
  (summary tasks keep their roll-up). As many baselines as needed per project.
- **Compare**: the Baseline menu shows the latest baseline (default), a chosen one, or none. The
  choice is kept in the browser. The chosen baseline is drawn as a thin grey bar under each task
  (darker under summary tasks), and the tooltip shows the baseline dates and the finish variance.
- Optional columns: **Baseline Start**, **Baseline Finish**, **Finish Variance (days)**, in
  working days of the project's schedule (`+5` = finishes 5 working days later than the baseline).
  Tasks created after the baseline have no baseline values.
- **Manage**: the menu, the "Baselines" button of the project form and Project → Configuration →
  Baselines open the list of baselines: rename, add a note, see the saved tasks, delete.
- The timeline widens when a baseline lies outside of it.

## Access rights

- Saving and deleting a baseline: project administrators (`project.group_project_manager`) who
  can modify the project, on projects with the Gantt chart enabled.
- Every user who can open the chart sees the baselines of its projects (through the chart only);
  the baseline records themselves are only accessible to project administrators. A baseline
  covers the whole project, whoever saves it.
- Multi-company: a baseline follows the company of its project.

## Server API (`project.task`, model methods)

| Method | Arguments | Returns |
|---|---|---|
| `linkdot_baseline_create` | project id, name | id of the new baseline |
| `linkdot_baseline_delete` | baseline id | `True` |

`linkdot_gantt_load` reads the context key `linkdot_baseline` (`'latest'`, `'none'` or a baseline
id) and adds, per project, `baselines`, `baseline_id` and `can_baseline`, and on each task row
`baseline_start`, `baseline_finish`, `baseline_duration`, `start_variance`, `finish_variance` and
`in_baseline`.

## Tests

```
odoo -d <test db> -i linkdot_project_baseline --test-tags /linkdot_project_baseline --stop-after-init
```

9 tests: snapshot (summary roll-up, author), latest / chosen / no baseline, baseline of another
project ignored, working-day variances (later and earlier), tasks added after the baseline, access
rights (simple user, empty name, project without Gantt), cascades when a task or the project is
deleted, timeline widened, counter and action of the project. The frontend was tested in a browser.

## License

LGPL-3. Author: Linkdot.
