{
    'name': 'Project Scheduling',
    'version': '20.0.1.0.0',
    'category': 'Services/Project',
    'summary': 'Planned start, finish, working-day duration, completion and WBS for project tasks',
    'description': """
Scheduling data for project tasks, used by the Project Gantt chart
(linkdot_project_gantt) and usable on its own:

* per project: enable the Gantt chart, working schedule, duration unit, default timeline scale;
* per task: planned start / finish (distinct from the deadline), duration in working days,
  physical completion (0-100 %, distinct from timesheets), WBS order and code;
* summary tasks roll up their sub-tasks;
* durations follow the project's working schedule (resource.calendar) and company time off.
""",
    'author': 'Linkdot',
    'license': 'LGPL-3',
    'depends': ['project', 'resource'],
    'data': [
        'views/project_project_views.xml',
        'views/project_task_views.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
}
