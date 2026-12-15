from odoo import models

from ..terms import apply_db_terms


class IrModuleModule(models.Model):
    _inherit = 'ir.module.module'

    def _load_module_terms(self, modules, langs, overwrite=False):
        """ 載入翻譯檔會把台灣用語蓋回 Odoo 原本的說法，載完再換一次。 """
        result = super()._load_module_terms(modules, langs, overwrite=overwrite)
        if 'zh_TW' in langs and not self.env.context.get('linkdot_tw_terms_off'):
            apply_db_terms(self.env)
        return result
