---
name: many-mouth
description: "many-mouth（原 trae-mouth）多 Token 池管理。当用户说“many-mouth 导入账号”“Trae/小浣熊/Buddy 格式转换”“导出 Token 池”“刷新 many-mouth Token”“小浣熊签到/领取积分”时使用。覆盖：原生 JSON/zip 导入导出、wb-switch JSON/CSV 转 Buddy、Trae 与 Xhx/Buddy Token 刷新、小浣熊签到状态与领取。不适用：Magpie Library skill 导入 → magpie-skill-kit；网关安装升级 → many-mouth 原生部署流程。"
metadata:
  invocation: model-invoked
  workbuddy:
    agent_created: "true"
    date: "2026-12-29"
---

# many-mouth — 多 Token 池工具

## 何时用

通过 Many-Mouth 官方管理 API 操作 **Trae / Xhx（小浣熊）/ Buddy（WorkBuddy、CodeBuddy）** 账号池。只使用 Python 标准库，不直接读 SQLite、不复制主密钥。

## 不适用（边界）

- Magpie 的 skill/插件安装 → `magpie-skill-kit` / Magpie 原生命令。
- 本机旧 JSON 的 Trae JWT 独立刷新、WorkBuddy 导出规范、Switch2api/A2A 转换 → `token-pool-kit/legacy/` 原独立工具。
- 小浣熊领取涉及官方验证码；不绕过、不伪造验证码结果。

## 核心事实

| 事实 | 后果 |
|---|---|
| 管理 token 只从 `MANY_MOUTH_ADMIN_TOKEN` 读取 | 不把 token 放命令行、日志或提交 |
| 导入/刷新/领取都是写入 | 必须显式 `--yes`；缺输入直接报错 |
| 导出含明文凭据 | 不覆盖已有文件，原子写入，禁止分发 |
| 小浣熊自动签到不等同 300 积分领取 | 领取需 `daily-claim-prepare` + 官方验证码票据 + 结果复核 |
| Trae / Xhx / Buddy 原生导入契约不同 | 不凭空做字段映射；Buddy wb-switch 转换单独走 `convert` |

## 标准流程

1. 配置：

   ```bash
   export MANY_MOUTH_ADMIN_USER='<管理员用户名>'
   # 密码推荐交互输入；自动化可用环境变量，勿写进脚本或命令行
   export MANY_MOUTH_ADMIN_PASSWORD='<管理员密码>'
   # 可选：默认 http://127.0.0.1:18792
   export MANY_MOUTH_URL='http://127.0.0.1:18792'
   # 刷新/签到也可用管理员 scope 的 tma_ token，但导入/导出必须管理员会话
   export MANY_MOUTH_ADMIN_TOKEN='<管理员 scope 的 tma_ token>'
   ```

   **退出条件**：凭据不写入文件；服务健康检查可访问，登录返回 CSRF token。

2. 导入（先 dry-run，后写入）：

   ```bash
   python scripts/many_mouth.py import --input ./backup.zip
   python scripts/many_mouth.py import --input ./backup.zip --yes
   # 单后端原生 JSON 必须指定来源：
   python scripts/many_mouth.py import --provider xhx --input ./xhx-accounts.json --yes
   ```

   **退出条件**：返回 created/updated/failed；失败条目不得算作导入成功。zip 只接受 `trae-accounts.json`、`xhx-accounts.json`、`buddy-accounts.json`。

3. 格式转换与导出：

   ```bash
   # wb-switch JSON / CSV → Buddy 原生导入信封；有坏行则整批不写输出
   python scripts/many_mouth.py convert --provider buddy --input ./accounts.csv --output ./buddy-import.json

   # 原生明文导出；已有同名文件时拒绝覆盖
   python scripts/many_mouth.py export --provider xhx --all --zip --output ./xhx-backup.zip
   python scripts/many_mouth.py export --provider buddy --account '<id>' --output ./buddy-one.json
   ```

   **退出条件**：`zipfile.testzip()` 为 None，JSON 可解析且含所选账号；文件不提交、不共享。

4. Token 刷新：

   ```bash
   # 批量只刷临期账号，Xhx 手动批量允许保存的密码重登
   python scripts/many_mouth.py refresh --provider xhx --all --yes
   # 单账号：Xhx 使用 renew（允许密码重登），Trae/Buddy 使用 refresh
   python scripts/many_mouth.py refresh --provider xhx --account '<uid>' --yes
   ```

   **退出条件**：API 返回成功；批量 started=false 时读 message，不误报“已刷新”。

5. 小浣熊签到：

   ```bash
   python scripts/many_mouth.py checkin --provider xhx --status
   python scripts/many_mouth.py checkin --provider xhx --account '<uid>' --yes
   # 然后交互输入 captcha_param（不回显）；也可显式 --captcha-param 但可能暴露在进程表
   ```

   **退出条件**：`already/claimed` 或 `verified:true` 才算已领；需要验证码而未提供时不提交、不标成功。

## 防合理化表

| 借口 | 事实 |
|---|---|
| “有管理员 token 就能直接写库” | 直写绕过校验与加密，必须走官方管理 API |
| “started=true 就是全部刷新成功” | 它只是后台轮次已启动，须读后续账号状态 |
| “签到接口 200 就是领取成功” | 只有已领状态或回查 verified 才能确认 |
| “转换时跳过坏行更方便” | 静默丢账号会破坏迁移，本工具整批拒绝并报告行号 |

## 自检清单

- [ ] `python -m unittest discover -s tests -v` 通过。
- [ ] `--yes` 缺失时导入/刷新/领取不发请求。
- [ ] 导出不会覆盖已有文件；CLI 输出掩蔽 token/password。
- [ ] 小浣熊已领、待验证码、失败三态如实输出。

## 边界/安全

`MANY_MOUTH_ADMIN_USER` / `MANY_MOUTH_ADMIN_PASSWORD` 用于管理员会话；刷新/签到可改用管理员 scope 的 `MANY_MOUTH_ADMIN_TOKEN`。导入/导出等 session-only 接口遇到 403 应如实停止，不尝试绕过。所有上游变更前先备份；本包不自动导出或删除生产账号。
