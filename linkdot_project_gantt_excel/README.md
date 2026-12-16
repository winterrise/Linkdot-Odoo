# Project Gantt Excel (linkdot_project_gantt_excel)

Export the tasks of a project to Excel and import them back, from the Project Gantt chart
(`linkdot_project_gantt`) on **Odoo 20 Community**. No Enterprise code, no CDN, no core change.
Uses `xlsxwriter` (export) and `openpyxl` (import), both shipped with the Odoo image.

## Features

- Toolbar menu **Excel** (shown when the chart shows one project):
  - **Export to Excel**: every task of the project the user can read, in WBS order, with
    columns Task ID, WBS, Task Name, Start, Duration (days), Finish, Completion (%), Assignees,
    Predecessors. Summary rows in bold, names indented by level, frozen header, filters, and an
    Instructions sheet. Headers follow the user's language.
  - **Import from Excel**: upload the file, **Check the File**, then **Import**.
- Import rules:
  - rows with a task ID update that task; rows without an ID create a task;
    tasks missing from the file are not changed, **never deleted**;
  - the WBS sets the structure (`2.3.1` goes under `2.3`, ordered by the last number); a parent
    can be another row of the file or an existing task of the project;
  - leaf tasks: start + duration (or start + finish, or start alone, or duration alone on a
    scheduled task), completion; summary tasks are computed from their sub-tasks;
  - assignees by user name or login (internal users), separated by commas;
  - predecessors by WBS: `1.2, 2.1SS, 2.3FS+2` (types and lags need
    `linkdot_project_dependency`; the project must allow task dependencies). Successors are not
    moved automatically during the import;
  - headers are recognised in English and Chinese, columns in any order; only WBS and Task Name
    are required, missing columns are left unchanged.
- Re-importing an unchanged row writes nothing: only the values that differ are written, so an
  export imported back is checked and applied quickly (about 1 s for 2000 rows).
- The check lists every row (new / update / error with the reason) and runs the whole import in a
  savepoint that is rolled back, so errors raised by the schedule (dependency cycles, ...) show up
  before anything is written. Nothing is imported while the file has errors.
- At most 5000 rows per file. The task must belong to the project and be writable by the user.

## Technical notes

- `services/sheet.py` and `services/predecessors.py`: pure parsing (headers, dates, numbers,
  WBS, predecessor lists).
- `models/project_task.py`: `_linkdot_excel_export(project)` and
  `_linkdot_excel_import(project, content, apply=False)`; the export reuses `linkdot_gantt_load`,
  so it shows exactly the chart's data.
- Odoo 20 binary fields hold raw bytes (`BinaryValue`): the wizard reads `bytes(self.file)`.
- Route `POST /linkdot_project_gantt_excel/export` (auth user, CSRF) returns the xlsx.

## Tests

```
odoo -d <test db> -i linkdot_project_gantt_excel --test-tags /linkdot_project_gantt_excel --stop-after-init
```

11 tests: predecessor and cell parsing, translated headers, export, round trip (check without
writing, then import: rename, duration, new task under a parent, assignees, predecessors, no push),
partial file and moving a task to another parent, row errors, dependency cycle rolled back,
summary rows and file checks, the wizard, dependency types and lags.
