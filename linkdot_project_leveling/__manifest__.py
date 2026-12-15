{
    'name': 'Project Gantt Resource Leveling',
    'version': '20.0.1.0.0',
    'category': 'Services/Project',
    'summary': 'Move tasks later to remove the overloads of their assignees, with a preview',
    'description': """
Resource leveling for the Project Gantt chart: proposes to move the open tasks
of a project later so that their assignees are no longer overloaded (load of
every project, working time and time off), keeping the durations and the task
dependencies, critical tasks first. The moves are listed first and written only
after confirmation.
""",
    'author': 'Linkdot',
    'license': 'LGPL-3',
    'depends': ['linkdot_project_resource', 'linkdot_project_dependency'],
    'data': [
        'security/ir.access.csv',
        'wizard/leveling_wizard_views.xml',
    ],
    'assets': {
        'web.assets_backend_lazy': [
            'linkdot_project_leveling/static/src/**/*',
        ],
    },
    'installable': True,
    'application': False,
}
