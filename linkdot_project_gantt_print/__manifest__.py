{
    'name': 'Project Gantt PDF',
    'version': '20.0.1.0.0',
    'category': 'Services/Project',
    'summary': 'Print the Project Gantt chart to PDF',
    'description': """
Print the Project Gantt chart to PDF: task table (WBS, names, dates...) and
timeline on A4 or A3 paper, landscape or portrait, for a chosen period, with
summary tasks, milestones, progress, and -- when the modules are installed --
baselines, dependency links and the critical path. Long projects continue on
the following pages.
""",
    'author': 'Linkdot',
    'license': 'LGPL-3',
    'depends': ['linkdot_project_gantt', 'web'],
    'data': [
        'security/ir.access.csv',
        'data/report_data.xml',
        'report/gantt_report_templates.xml',
        'wizard/print_wizard_views.xml',
    ],
    'assets': {
        'web.assets_backend_lazy': [
            'linkdot_project_gantt_print/static/src/**/*',
        ],
    },
    'installable': True,
    'application': False,
}
