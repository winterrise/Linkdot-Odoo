from . import models
from .terms import apply_db_terms, patch_code_translations, restore_code_translations

patch_code_translations()


def post_init_hook(env):
    apply_db_terms(env)


def uninstall_hook(env):
    """ Put Odoo's own zh_TW wording back. """
    restore_code_translations()
    if env['res.lang']._lang_get('zh_TW'):
        installed = env['ir.module.module'].search([('state', '=', 'installed')]).mapped('name')
        env['ir.module.module'].with_context(linkdot_tw_terms_off=True)._load_module_terms(
            installed, ['zh_TW'], overwrite=True)
