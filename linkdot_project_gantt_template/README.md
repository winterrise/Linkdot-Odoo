# Project Gantt Templates (linkdot_project_gantt_template)

Makes Odoo's own project templates keep the Project Gantt plan, on **Odoo 20 Community**.
No Enterprise code, no core change.

## Features

- **Duplicate a project** or **save it as a template** (native actions): the tasks keep their
  planned start, finish and duration, and the task dependencies keep their type and lag
  (`linkdot_project_dependency`, when installed). Odoo's copy leaves them out.
- **Create a project from a template** (native New ▸ template): the dialog gets a
  **Schedule Start** date and shows the **Estimated Finish**. The whole plan moves so that the
  first task starts on that day (or the next working day); every task keeps its working days after
  the first one and its duration, in the working calendar of the project. WBS, hierarchy,
  assignees and dependencies come from Odoo's copy.
  - When the template has project dates and none are chosen, the project dates follow the
    schedule start (same span as the template) instead of today.
  - Without the dialog (e.g. by code), the plan starts on the project's start date, else today.
- Tasks without planned dates stay without dates.

## Technical notes

- `project.task.copy` records the original → copy mapping (Odoo's `_create_task_mapping`, sub-tasks
  included) in a context dictionary; `project.project.copy` then writes the plan of the copies
  (raw schedule write, no dependency push) and copies the dependency details.
- `project.template.create.wizard` passes the schedule start in the context.

## Tests

```
odoo -d <test db> -i linkdot_project_gantt_template --test-tags /linkdot_project_gantt_template --stop-after-init
```

5 tests: template keeps the plan (dates, links, type/lag, WBS), duplicate keeps the plan, create
from a template moves the plan (weekend start, offsets, durations, roll-up, links), default start
and unplanned tasks, the wizard (estimated finish, project dates, template without plan).
