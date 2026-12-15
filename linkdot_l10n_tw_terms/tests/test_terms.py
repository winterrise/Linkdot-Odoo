from odoo.tests import TransactionCase, tagged
from odoo.tools.translate import code_translations

from ..terms import apply_terms


@tagged('post_install', '-at_install')
class TestTaiwanTerms(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['res.lang']._activate_lang('zh_TW')
        cls.env['ir.module.module']._load_module_terms(['base'], ['zh_TW'], overwrite=True)
        cls.env.company.country_id = False

    def test_apply_terms(self):
        self.assertEqual(apply_terms('具有相同稅務編號的合作夥伴'), '具有相同統編的合作夥伴')
        self.assertEqual(apply_terms('名稱、稅務編號/統一編號、電郵'), '名稱、統編、電郵')
        self.assertEqual(apply_terms('發送短訊'), '發送簡訊')
        self.assertEqual(apply_terms(None), None)

    def test_db_translations_after_reload(self):
        """ 重新載入 base 的翻譯（會先蓋回「稅務編號」）之後，仍然是台灣用語。 """
        field = self.env['ir.model.fields']._get('res.partner', 'vat')
        self.assertEqual(field.with_context(lang='zh_TW').field_description, '統編')
        self.assertEqual(field.with_context(lang='en_US').field_description, 'Tax ID')
        same = self.env['ir.model.fields']._get('res.partner', 'same_vat_partner_id')
        self.assertEqual(same.with_context(lang='zh_TW').field_description, '具有相同統編的合作夥伴')
        self.env.cr.execute("SELECT count(*) FROM ir_model_fields WHERE field_description->>'zh_TW' ~ '稅務編號|短訊'")
        self.assertEqual(self.env.cr.fetchone()[0], 0)

    def test_code_translations(self):
        # base 的 _("Tax ID")：公司國家沒有自己的稅號名稱時，聯絡人表單用它當欄位標籤
        Partner = self.env['res.partner'].with_context(lang='zh_TW')
        self.assertEqual(Partner.fields_get(['vat'])['vat']['string'], '統編')
        self.assertEqual(Partner.new({}).vat_label, '統編')
        for module in ('base', 'web', 'mail'):
            python = code_translations.get_python_translations(module, 'zh_TW')
            self.assertFalse([v for v in python.values() if '短訊' in v or '稅務編號' in v], module)
            web = code_translations.get_web_translations(module, 'zh_TW')
            self.assertFalse([m for m in web['messages'] if '短訊' in m['string']], module)

    def test_english_untouched(self):
        self.assertEqual(self.env['res.partner'].with_context(lang='en_US').fields_get(['vat'])['vat']['string'],
                         'Tax ID')
