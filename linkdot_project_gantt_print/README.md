# Project Gantt PDF (linkdot_project_gantt_print)

Print the Project Gantt chart (`linkdot_project_gantt`) to PDF on **Odoo 20 Community**.
No Enterprise code, no CDN, no core change. Uses Odoo's own PDF engine (wkhtmltopdf,
`base_report_wkhtmltox`) and the Noto Sans CJK fonts of the image.

## Features

- Toolbar button (printer icon) opens the print options with the search of the chart:
  - title (the project by default), paper **A4 / A3**, **landscape / portrait**;
  - period (by default the dates of the tasks, with a small margin);
  - columns: duration, start and finish, assignees, completion (WBS and name always);
  - baseline, dependency links, critical path (offered only when those modules are installed;
    the baseline printed is the one shown on the chart).
- The PDF shows the task table and the timeline: summary tasks, progress, done tasks, milestones,
  non-working days (day/week headers), today, baselines, links and the critical path.
- The whole period fits the width of the page; the header units follow the density (days, weeks,
  months, quarters). Rows continue on the following pages, with the headers repeated.
  Several projects are printed one after the other, with a group line each.
- Only the tasks the user can read are printed (same data as the chart).

## Technical notes

- `services/gantt_svg.py` draws each page as one SVG in millimetres (pure functions, tested
  without the ORM). Text is cut with an ellipsis from an estimated width (CJK glyphs are square).
- One report action per paper format (`gantt_pdf_a4_landscape`, ...): a report has one paper
  format. Margins 7 mm, smart shrinking off, 96 dpi; the drawing area leaves room for the padding
  of Odoo's PDF layout.
- wkhtmltopdf's WebKit cannot resolve `clip-path="url(#...)"` under the `<base>` of the report and
  collapses `height:auto` SVG: the drawing clamps its coordinates and has a fixed size.

## Tests

```
odoo -d <test db> -i linkdot_project_gantt_print --test-tags /linkdot_project_gantt_print --stop-after-init
```

9 tests: text fitting, header units and scale, pagination, default period, wizard defaults,
pages (escaping, page count on A4/A3), period checks and invalid filters, report action and HTML,
only readable tasks. The PDF itself was checked in a browser (A4 landscape, A3 portrait,
multi-page with several projects).

## License

LGPL-3. Author: Linkdot.
