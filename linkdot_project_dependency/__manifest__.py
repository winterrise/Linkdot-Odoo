{
    'name': 'Project Gantt Dependencies',
    'version': '20.0.1.1.0',
    'category': 'Services/Project',
    'summary': 'Finish-to-start, start-to-start, finish-to-finish and start-to-finish links with lag on the Project Gantt chart',
    'description': """
Task dependencies for the Project Gantt chart (linkdot_project_gantt):

* the four link types (FS, SS, FF, SF) and a lag or lead in working days, stored on top of
  the native task dependencies ("Blocked By"), which keep working as before;
* dependency arrows on the timeline, drawn in red when a link is not respected;
* create a link by dragging from the end of a bar to another bar, edit or remove it by
  clicking the arrow;
* when a task moves later, the dependent tasks that would no longer respect their links are
  moved later too, following the working schedule (tasks are never moved earlier).

Only for projects with both the Gantt chart and task dependencies enabled.
""",
    'author': 'Linkdot',
    'license': 'LGPL-3',
    'depends': ['linkdot_project_gantt'],
    'data': [
        'security/ir.access.csv',
    ],
    'demo': [
        'demo/dependency_demo.xml',
    ],
    'assets': {
        'web.assets_backend_lazy': [
            'linkdot_project_dependency/static/src/**/*',
        ],
    },
    'installable': True,
    'application': False,
}
