# many-mouth 多 Token 池工具

> v1.0.1 ｜ 2026-12-29 ｜ MIT ｜ 管理 API：`taylorpelisse/Many-Mouth`（Apache-2.0）

统一管理 Trae / 小浣熊（Xhx）/ Buddy（WorkBuddy、CodeBuddy）账号池。支持原生 JSON/zip 导入导出、wb-switch JSON/CSV 转 Buddy、Token 刷新、小浣熊签到。仅调用管理 API，不分发网关。

## 安装位置

- Windows：`%USERPROFILE%\.workbuddy\skills\`
- macOS / Linux：`~/.workbuddy/skills/`

解压后把内层 `many-mouth/` 复制到上述目录。仅依赖 Python 3.8+ 标准库。

## 首次配置

```bash
export MANY_MOUTH_ADMIN_USER='<管理员用户名>'
# 密码推荐交互输入；自动化可设置 MANY_MOUTH_ADMIN_PASSWORD
export MANY_MOUTH_ADMIN_PASSWORD='<管理员密码>'
export MANY_MOUTH_URL='http://127.0.0.1:18792'
```

导入/导出必须管理员会话。刷新/签到可用管理员 scope 的 `MANY_MOUTH_ADMIN_TOKEN`。不要将凭据写进命令、脚本或提交。

## 文件清单

- `SKILL.md`：适用边界、五步流程与安全检查。
- `scripts/many_mouth.py`：统一 CLI。
- `references/api-contract.md`：官方管理接口对照。
- `tests/test_many_mouth.py`：离线测试。

## 更新日志

### v1.0.1 — 2026-12-29

修复上游以 HTTP 200 返回业务失败时 CLI 误报成功：导入存在失败条目或签到未确认时退出码改为 2；新增对应回归测试。

### v1.0.0 — 2026-12-29

首个独立版本：三后端原生导入导出、Buddy 格式转换、管理员会话与 CSRF、显式写入确认、Token 刷新、小浣熊 prepare/claim 两阶段领取与结果复核。导出拒绝覆盖，终端输出掩蔽凭据。
