# Linkdot-Odoo

Linkdot 的 Odoo 18 通用模組（不綁特定客戶；客戶特有的值放各自資料庫的設定）。
授權：[LGPL-3](LICENSE)（同 Odoo 社群版）。
依 CorPaaS 夥伴開發手冊：模組資料夾直接放在 repo 根目錄；分支 `dev-18.0`（開發）、`18.0`（穩定）、`feature/<主題>`。

| 模組 | 用途 |
|---|---|
| `linkdot_health_check` | 員工健康檢查（勞工健康保護規則：體格檢查、一般／特殊健檢、異常追蹤） |
| `linkdot_auth_oauth_email` | OAuth（Google）首次登入以已驗證 Email 綁定既有帳號；可設定登入頁只顯示 OAuth（OAuth Login Only） |
| `linkdot_website_slides_internal` | 網上教學新課程預設只給員工：課程學員可見、邀請制、自動加入所有內部使用者 |
| `sms_flydove` | Odoo 簡訊改走飛信資訊 Flydove（SmartDove）而非 Odoo IAP；說明見 [docs/sms_flydove.md](docs/sms_flydove.md) |
| `mass_mailing_sms_flydove` | 簡訊行銷「測試」鈕也走 Flydove（auto_install 橋接） |
