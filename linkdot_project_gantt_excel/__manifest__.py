{
    'name': 'Project Gantt Excel',
    'version': '20.0.1.0.1',
    'category': 'Services/Project',
    'summary': 'Export the tasks of a project to Excel and import them back',
    'description': """
Export the schedule of a project to an Excel file (task ID, WBS, name, start,
duration, finish, completion, assignees, predecessors) and import such a file:
rows with a task ID update the task, rows without one create a task. The file
is checked first and the changes are listed before anything is written; tasks
are never deleted.
""",
    'author': 'Linkdot',
    'license': 'LGPL-3',
    'depends': ['linkdot_project_gantt'],
    'external_dependencies': {'python': ['openpyxl', 'xlsxwriter']},
    'data': [
        'security/ir.access.csv',
        'wizard/import_wizard_views.xml',
    ],
    'assets': {
        'web.assets_backend_lazy': [
            'linkdot_project_gantt_excel/static/src/**/*',
        ],
    },
    'installable': True,
    'application': False,
}
