{
    'name': 'Project Gantt',
    'version': '20.0.1.0.0',
    'category': 'Services/Project',
    'summary': 'Interactive Gantt chart with WBS for project tasks (Community)',
    'description': """
Interactive Gantt chart for Odoo Community projects, inspired by Microsoft Project:

* task table (WBS, name, duration, dates, completion, assignees) with inline editing;
* timeline with day / week / month / quarter / year zoom, working calendar shading,
  today line, milestones and summary bars;
* drag to move, resize, change the completion or schedule a task;
* indent / outdent / reorder / expand / collapse;
* native search, filters, access rights and task form.

It does not use nor require the Enterprise Gantt view.
""",
    'author': 'Linkdot',
    'license': 'LGPL-3',
    'depends': ['web', 'project', 'linkdot_project_schedule'],
    'data': [
        'views/project_task_views.xml',
    ],
    'demo': [
        'demo/project_gantt_demo.xml',
    ],
    'assets': {
        'web.assets_backend_lazy': [
            'linkdot_project_gantt/static/src/**/*',
        ],
    },
    'uninstall_hook': 'uninstall_hook',
    'installable': True,
    'application': False,
}
