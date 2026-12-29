---
name: account-pool-to-a2a
display_name: "A2A 账号池转换与导出"
display_name_en: "A2A Account Pool Convert & Export"
description: "Agent2API (A2A) 账号池的双向工具集。(1) 导入方向：把各类账号池导出 JSON（WorkBuddy/Trae/未来供应商）转成 A2A v2 导入信封，支持自动判源、去重、JWT 前缀剥离、时间归一；(2) 导出方向：从运行中的 A2A 按 provider 分组导出明文 v2 备份，用于迁移前备份、换机恢复、审计对账。触发词：convert_to_a2a、账号池转换、A2A 导入、A2A 导出、导出账号备份、Trae 池备份、WorkBuddy 池备份、export_a2a、provider 转换。"
description_zh: "A2A 账号池双向工具：导入方向把账号池 JSON 转 v2 信封（workbuddy/trae 分支）；导出方向按 provider 分组导出明文备份，仅支持管理员会话登录。"
description_en: "Bidirectional A2A account pool toolkit: convert provider pool JSON into v2 import envelope (workbuddy/trae), and export per-provider plaintext backups from a running A2A via admin session login."
version: 1.1.0
author: "小助手"
metadata:
  workbuddy:
    agent_created: "true"
---

# account-pool-to-a2a — A2A 账号池转换与导出

## 用途

两个方向，共用同一套 v2 信封格式：

| 方向 | 脚本 | 输入 | 输出 |
|------|------|------|------|
| **导入** | `convert_to_a2a.py` | 各家账号池导出 JSON | A2A v2 导入信封 |
| **导出** | `export_a2a_accounts.py` | 运行中的 A2A（API 拉取） | 按 provider 分组的明文 v2 备份 |

信封格式：
```json
{"version":2, "exportedAt":ms, "customProviders":[], "accounts":[...]}
```

## 与相邻 skill 的边界

| 场景 | 用哪个 |
|------|--------|
| 从**运行中的 A2A** 拉账号 → 分组明文备份 | **本 skill** `export_a2a_accounts.py` |
| 各家账号池 JSON → A2A 导入信封 | **本 skill** `convert_to_a2a.py` |
| 手工装配 WorkBuddy 导出 JSON（`aiwork-workbuddy-pool v1`，键序/编码字节级一致） | `workbuddy-account-pool-export` |
| 凭据加解密 | `credential-encrypt-aesgcm` |

关键区别：本 skill 面向 **A2A v2 信封**（`version:2` + `customProviders`）；
`workbuddy-account-pool-export` 面向 **TWA 系 v1 导出格式**。两者输出结构不同，不可混用。

## 前置条件

- Python 3.9+（`dict | None` 类型注解需 3.10+，低版本去掉注解即可）
- 无第三方依赖（纯标准库）
- 导出方向额外要求：目标 A2A 可达，且持有**面板管理员账号密码**

## 已支持供应商

| 供应商 | 身份字段 | 凭据字段 | 特殊处理 |
|--------|---------|---------|---------|
| workbuddy | uid | accessToken/refreshToken | domain → region 判定 |
| trae | userId→uid | cloudIdeJwt→accessToken, refreshToken | JWT 前缀剥离, no_rt 丢弃 |

---

## 一、导入：账号池 JSON → A2A 信封

```bash
# 自动判源
python convert_to_a2a.py <src.json>

# 指定供应商
python convert_to_a2a.py <src.json> workbuddy

# 指定输出路径
python convert_to_a2a.py <src.json> trae <dst.json>
```

### 导入契约

- 导入幂等：`INSERT OR IGNORE` 按 `id` 主键；身份判重按 `stable(provider, fields)`
- `uid` 缺失整条拒（workbuddy/trae/catpaw 系）
- trae 身份 = `"{variant}:{uid}"`，variant 缺省 `solo`（cn 池须显式写 `cn`）
- 凭据缺失 400（accessToken/refreshToken/apiKey 任一非空即可）
- `expiresAt` 毫秒（秒值历史上也被接受过，统一写毫秒最稳）
- Trae JWT 带前缀必须剥离（A2A 只收裸 JWT）
- 无 refreshToken 一律丢弃（A2A 无法续期，JWT 存活窗口耗尽即死条目）

### 扩展新供应商

1. 读 A2A 源码 `identity.rs` 的 `stable()` 分支确认身份键
2. 读 `normalize.rs` 的 `normalize_imported()` 确认字段白名单
3. 读 `account_transfer.rs` 的 `import_one_item()` 确认必需凭据字段
4. 在 `PROVIDERS` 注册身份字段/凭据字段/variant/expiresAt 单位
5. 写 `convert_<provider>_item()` 映射函数，跑通单条样例再全量

---

## 二、导出：A2A → 分组明文备份

```bash
# 容器部署（面板分端口，推荐）：登录打面板端口（示例 3066），导出也走面板端口
python export_a2a_accounts.py \
  --panel-user <管理员账号> --panel-pass '<密码>' \
  --panel-url http://127.0.0.1:3066 \
  --out-dir ./backups \
  --split trae,workbuddy

# 同端口部署（面板与网关同端口，示例 3065）：省略 --panel-url
python export_a2a_accounts.py \
  --panel-user <管理员账号> --panel-pass '<密码>' \
  --out-dir ./backups --split trae,workbuddy
```

> 端口 3065 / 3066 是 A2A 官方镜像的默认网关与面板端口，按实际部署填写。

### ⚠️ 两条硬约束（2026-12-15 实测）

**1. 只能用管理员会话登录，API Key 一律拒绝**
A2A 对受限 API Key 访问管理接口返回 `403 management_access_denied`：
> "受限 API Key 不能访问管理接口，请使用管理员会话登录"

`/v1/models` 用 API Key 是 200，`/api/accounts/export` 是 403 —— 网关面和管
理面鉴权是两套。脚本检测到 `--api-key` 直接 fail-fast 报错，不静默降级。

**2. 容器部署面板分端口时，登录与导出都必须打面板端口**
（A2A 官方镜像默认：网关 3065、面板 3066）

| 请求 | 端口 | 结果 |
|------|------|------|
| `POST /api/panel/login` | 面板端口 | 200 |
| `POST /api/panel/login` | 网关端口 | 401 |
| `GET /api/accounts/export` + Bearer | 面板端口 | 200 |
| `GET /api/accounts/export` + Bearer | 网关端口 | 404 |

只给一个 `--base-url` 会让登录分支必然失败，故单独提供 `--panel-url`。

### 导出参数

| 参数 | 说明 |
|------|------|
| `--panel-user` / `--panel-pass` | 面板管理员凭据（必需） |
| `--panel-url` | 面板地址；分端口部署填 `:3066`，同端口可省略 |
| `--out-dir` | 输出目录，不存在自动创建 |
| `--split` | 逗号分隔 provider 前缀，按前缀各出一份；缺省=全量单文件 |
| `--prefix` | 文件名前缀，默认 `a2a-backup` |
| `--no-timestamp` | 文件名不带时间戳（覆盖写，慎用） |

### 输出

文件名 `{prefix}-{group}-{%Y%m%d-%H%M%S}.json`，同时打印每份的凭据完整性：

```
拉取 57 条，provider: ['trae', 'workbuddy']
  /path/a2a-backup-trae-20261215-202405.json
    条数=50 at=50 rt=50 双全=50 无凭据=0
  /path/a2a-backup-workbuddy-20261215-202405.json
    条数=7 at=7 rt=7 双全=7 无凭据=0
共写出 2 个文件
⚠️ 文件含明文凭据，勿上传云端或共享目录
```

`双全` = accessToken 与 refreshToken 都在，是判断备份是否有恢复价值的核心指标。

### 失败分支（均非零退出，不产生半截文件）

| 场景 | 退出码 | 行为 |
|------|:---:|------|
| 缺凭据 / 传了 `--api-key` | 1 | 报错并说明正确用法 |
| 401 密码错 / 不可达 | 1 | 原样抛出 HTTP/URLError |
| 账号池为空 | 2 | 不写空文件 |
| 写盘失败 | 3 | 临时文件 `.tmp` 不 rename，原文件不受影响 |

写盘走「先写 `.tmp` 再 `os.replace`」，中途失败不会留下半截备份。

### 未命中分组不静默丢弃

`--split trae,workbuddy` 时，`raccoon` 等未命中前缀的账号会打印残留提示，
不会混进任何文件、也不会被默默吞掉。

### 恢复

导出的文件就是标准 v2 信封，可直接导回：
```bash
curl -X POST -H 'x-api-key: <网关Key>' -H 'Content-Type: application/json' \
  --data @a2a-backup-trae-20261215-202405.json \
  http://127.0.0.1:3065/api/accounts/import
```
（3065 = 网关端口，按实际部署填写）

## 输出格式示例

```json
{
  "version": 2,
  "exportedAt": 1797335178311,
  "customProviders": [],
  "accounts": [
    {
      "id": "trae-cn-2398496840757595",
      "provider": "trae",
      "uid": "2398496840757595",
      "variant": "cn",
      "accessToken": "eyJ...",
      "refreshToken": "FsKz...",
      "expiresAt": 1797325867025,
      "name": "auto_23984968",
      "enabled": true
    }
  ]
}
```