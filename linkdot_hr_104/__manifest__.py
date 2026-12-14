{
    'name': '104 HRM Employee Sync',
    'version': '20.0.1.0.0',
    'category': 'Human Resources/Employees',
    'summary': 'Import departments, employees and managers from 104 企業大師 (104 HRM Pro) through its API, '
               'and optionally create the matching user accounts',
    'author': 'Linkdot',
    'license': 'LGPL-3',
    'depends': ['hr'],
    'data': [
        'security/ir.access.csv',
        'views/linkdot_hr104_sync_log_views.xml',
        'views/hr_employee_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'installable': True,
    'application': False,
}
