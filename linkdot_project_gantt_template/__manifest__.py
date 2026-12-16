{
    'name': 'Project Gantt Templates',
    'version': '20.0.1.0.0',
    'category': 'Services/Project',
    'summary': 'Keep the Gantt plan when copying a project, and reschedule it when creating a project from a template',
    'description': """
Builds on Odoo's project templates: duplicating a project or saving it as a
template keeps the planned dates of the tasks and the types and lags of the
task dependencies; creating a project from a template moves the whole plan to
the start date chosen, keeping the working-day offsets and the durations
(working calendar of the project).
""",
    'author': 'Linkdot',
    'license': 'LGPL-3',
    'depends': ['linkdot_project_gantt'],
    'data': [
        'wizard/project_template_create_wizard_views.xml',
    ],
    'installable': True,
    'application': False,
}
