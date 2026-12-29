# Many-Mouth 管理 API 契约

来源：`taylorpelisse/Many-Mouth` 官方源码（2026-12-29 检索），与当前安装版接口一致时再执行写操作。

| 功能 | 路径（前缀 `/admin/api/`） |
|---|---|
| 账号列表 | `GET {provider}/accounts` |
| 原生导出 | `POST {provider}/accounts/export`，`{account_ids, disable:false}` |
| Trae / Xhx 原生导入 | `POST {provider}/accounts/import/json`，`{accounts}` |
| Buddy 原生导入 | `POST buddy/auth/import`，`{accounts}` |
| 临期批量刷新 | `POST {provider}/accounts/refresh-all` |
| Xhx 单账号续期（允许密码重登） | `POST xhx/accounts/{uid}/renew` |
| Trae / Buddy 单账号刷新 | `POST {provider}/accounts/{id}/refresh` |
| Xhx 领取状态 | `GET xhx/daily-claim/status[?uid=]` |
| Xhx 准备领取 | `POST xhx/accounts/{uid}/daily-claim-prepare` |
| Xhx 提交领取 | `POST xhx/accounts/{uid}/daily-claim`，`{claim_token, captcha_param}` |
| Trae / Buddy 单账号签到 | `POST {provider}/activity/checkin/account`，`{account_id}` |

官方网关 `-export-accounts <zip>` 产出三份 `<provider>-accounts.json`，本工具的 zip 导入按文件名分流。

管理员会话：`POST /admin/api/login` 提交 `{username,password}`，保留 `tm_session` cookie，后续写操作同时发送响应的 CSRF 值到 `X-CSRF-Token`。CLI 在首次 API 请求时登录，密码不明文回显。

管理 token 为 `tma_` 前缀，`Authorization: Bearer …`。导入/导出等 session-only 接口必须使用管理员会话；403 时停止，不改鉴权、不绕过。
