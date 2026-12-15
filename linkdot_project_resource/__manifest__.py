{
    'name': 'Project Gantt Resource Load',
    'version': '20.0.1.0.0',
    'category': 'Services/Project',
    'summary': 'Workload of the assignees, across projects, under the Project Gantt chart',
    'description': """
Resource load panel for the Project Gantt chart: the planned hours of each
task are spread over its working days and shared between its assignees, and
compared with the working time of each person (working schedule and time
off). Overloaded periods are highlighted.
""",
    'author': 'Linkdot',
    'license': 'LGPL-3',
    'depends': ['linkdot_project_gantt'],
    'demo': ['demo/resource_demo.xml'],
    'assets': {
        'web.assets_backend_lazy': [
            'linkdot_project_resource/static/src/**/*',
        ],
    },
    'installable': True,
    'application': False,
}
