{
    'name': 'Project Gantt Baselines',
    'version': '20.0.1.0.0',
    'category': 'Services/Project',
    'summary': 'Save named baselines of a project and compare the plan with them on the Project Gantt chart',
    'description': """
Baselines for the Project Gantt chart (linkdot_project_gantt):

* save as many named baselines of a project as needed (a snapshot of the planned dates,
  durations and completion of every task);
* show one of them on the timeline as a grey bar under each task;
* optional columns: baseline start, baseline finish and finish variance in working days;
* manage the baselines (rename, delete) from the project.

Saving or deleting a baseline is reserved to project administrators.
""",
    'author': 'Linkdot',
    'license': 'LGPL-3',
    'depends': ['linkdot_project_gantt'],
    'data': [
        'security/ir.access.csv',
        'views/project_baseline_views.xml',
    ],
    'demo': [
        'demo/baseline_demo.xml',
    ],
    'assets': {
        'web.assets_backend_lazy': [
            'linkdot_project_baseline/static/src/**/*',
        ],
    },
    'installable': True,
    'application': False,
}
