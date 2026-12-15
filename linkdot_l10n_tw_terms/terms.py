""" 台灣用語：把 Odoo 正體中文（zh_TW）的用語換成台灣習慣的說法。

兩種翻譯都要換：
- 資料庫裡的翻譯（欄位名稱、畫面、選單、範本…，jsonb 的 zh_TW 值）：Odoo 每次載入翻譯檔
  （安裝、升級模組、重新載入語言）之後由 ir.module.module._load_module_terms 再換一次。
- 程式碼翻譯（Python 的 _()、網頁的 _t()）：Odoo 從各模組的 po 檔讀進 code_translations 快取，
  這裡包住讀取的函式，讀進來就換。這是整個 Odoo 程序共用的：同一台伺服器上的其他資料庫
  只要也裝了本模組就會一樣；沒裝的資料庫，程式碼翻譯也會換（db 翻譯不會）。
"""
import logging
import re

from odoo.tools import frozendict
from odoo.tools.translate import CodeTranslations, code_translations

_logger = logging.getLogger(__name__)

LANG = 'zh_TW'
# 依序替換；較長的寫在前面
TERMS = [
    ('稅務編號/統一編號', '統編'),
    ('稅務編號', '統編'),
    ('短訊', '簡訊'),
]
_PATTERN = re.compile('|'.join(re.escape(old) for old, _new in TERMS))
_MAP = dict(TERMS)


def apply_terms(text):
    if not text or not isinstance(text, str):
        return text
    return _PATTERN.sub(lambda m: _MAP[m.group(0)], text)


def apply_db_terms(env):
    """ 把所有可翻譯欄位（jsonb）的 zh_TW 值換成台灣用語。回傳改了幾筆。 """
    cr = env.cr
    cr.execute("""
        SELECT c.table_name, c.column_name
          FROM information_schema.columns c
          JOIN information_schema.tables t
            ON t.table_schema = c.table_schema AND t.table_name = c.table_name AND t.table_type = 'BASE TABLE'
         WHERE c.table_schema = current_schema() AND c.data_type = 'jsonb'
    """)
    likes = ['%' + old + '%' for old, _new in TERMS]
    total = 0
    for table, column in cr.fetchall():
        expr = f'"{column}"->>%s'
        for old, new in TERMS:
            expr = f'replace({expr}, %s, %s)'
        params = [LANG] + [v for pair in TERMS for v in pair]
        cr.execute(f"""
            UPDATE "{table}"
               SET "{column}" = jsonb_set("{column}", %s, to_jsonb({expr}))
             WHERE jsonb_typeof("{column}") = 'object' AND "{column}"->>%s LIKE ANY(%s)
        """, [[LANG]] + params + [LANG, likes])
        total += cr.rowcount
    if total:
        env.invalidate_all()
        env.transaction.invalidate_ormcache()
        env.transaction.invalidate_ormcache('templates')
        _logger.info('Taiwan terms: rewrote %d zh_TW translations', total)
    return total


_original = {}


def patch_code_translations():
    if _original:
        return
    _original['python'] = CodeTranslations._load_python_translations
    _original['web'] = CodeTranslations._load_web_translations

    def _load_python_translations(self, module_name, lang):
        _original['python'](self, module_name, lang)
        if lang == LANG:
            loaded = self.python_translations[module_name, lang]
            self.python_translations[module_name, lang] = frozendict(
                {src: apply_terms(value) for src, value in loaded.items()})

    def _load_web_translations(self, module_name, lang):
        _original['web'](self, module_name, lang)
        if lang == LANG:
            loaded = self.web_translations[module_name, lang]
            self.web_translations[module_name, lang] = frozendict(loaded, messages=tuple(
                frozendict(message, string=apply_terms(message['string']))
                for message in loaded.get('messages', ())))

    CodeTranslations._load_python_translations = _load_python_translations
    CodeTranslations._load_web_translations = _load_web_translations
    _forget_loaded()


def restore_code_translations():
    if not _original:
        return
    CodeTranslations._load_python_translations = _original.pop('python')
    CodeTranslations._load_web_translations = _original.pop('web')
    _forget_loaded()


def _forget_loaded():
    """ 已經讀進快取的 zh_TW 程式碼翻譯丟掉，下次用到時重讀（就會經過替換）。 """
    for cache in (code_translations.python_translations, code_translations.web_translations):
        for key in [k for k in cache if k[1] == LANG]:
            cache.pop(key, None)
