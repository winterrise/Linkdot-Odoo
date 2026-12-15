{
    'name': 'Taiwan Terms',
    'version': '20.0.1.0.0',
    'category': 'Localization',
    'summary': 'Traditional Chinese wording used in Taiwan: 統編 instead of 稅務編號, 簡訊 instead of 短訊',
    'description': 'Rewrites Odoo zh_TW wording with the terms people in Taiwan use. See README.md.',
    'author': 'Linkdot',
    'license': 'LGPL-3',
    'depends': ['base'],
    'post_init_hook': 'post_init_hook',
    'uninstall_hook': 'uninstall_hook',
    'installable': True,
    'auto_install': False,
}
