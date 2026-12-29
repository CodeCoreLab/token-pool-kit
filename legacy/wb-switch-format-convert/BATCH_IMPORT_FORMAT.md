# 批量账号导入格式规范

> 2026-11-05 新增。本规范定义「批量账号导入」的输入格式、校验规则与错误处理策略。
> 输出目标：wb-switch B 格式扁平数组（已由 `convert_pool_to_wbswitch.py` 支持）。

---

## 1. 格式总览

| 格式 | 扩展名 | 适用场景 | 说明 |
|------|--------|----------|------|
| D1 简化 JSON 数组 | `.json` | 程序生成/API 输出 | 字段自描述，支持嵌套/注释扩展 |
| D2 CSV | `.csv` | 表格编辑/Excel 导出 | 表头即字段名，便于批量编辑 |

两种格式共享同一套字段定义与校验规则，转换脚本 `batch_import.py` 自动检测格式。

---

## 2. 字段定义

### 2.1 必填字段

| 字段 | 类型 | 说明 |
|------|------|------|
| `uid` | UUID v4 字符串 | 账号唯一标识，小写，如 `c73a5757-ab70-5bb0-a0be-fe2317b45c9d` |
| `accessToken` | JWT 字符串 | CodeBuddy access token，三段式结构 |
| `expiresAt` | 整数（秒时间戳） | access token 过期时间，UTC 秒级时间戳，如 `1796466918` |

### 2.2 可选字段

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `refreshToken` | JWT 字符串 | `""` | refresh token，可为空 |
| `domain` | 字符串 | `www.workbuddy.cn` | 账号归属域，常见值：`www.workbuddy.cn` / `www.codebuddy.cn` |
| `nickname` | 字符串 | `""` | 显示昵称，支持掩码名如 `demo-****05` |
| `group` | 字符串 | `""` | 分组标签，当前无统一语义，留空 |
| `enterpriseId` | 字符串 | `""` | 企业 ID，当前留空 |

### 2.3 字段约束速查

| 字段 | 约束 | 失败策略 |
|------|------|----------|
| `uid` | UUID v4 格式，小写 | 跳过 |
| `accessToken` | 非空 + JWT 三段式 + payload 含 `exp` | 跳过 |
| `refreshToken` | 非空时需 JWT 三段式 | 跳过 |
| `expiresAt` | 整数，范围 2020-01-01 ~ 2100-01-01 | 跳过 |
| `domain` | 非空，合法域名格式 | 跳过（空串自动回退默认值） |
| `nickname` | 任意字符串 | 不校验 |
| `group` | 任意字符串 | 不校验 |
| `enterpriseId` | 任意字符串 | 不校验 |

---

## 3. D1 简化 JSON 数组

### 3.1 结构

顶层为 JSON 数组，每个元素是一个账号对象：

```json
[
  {
    "uid": "c73a5757-ab70-5bb0-a0be-fe2317b45c9d",
    "accessToken": "eyJhbGciOiJSUzI1NiIs...",
    "refreshToken": "eyJhbGciOiJSUzI1NiIs...",
    "expiresAt": 1796466918,
    "domain": "www.workbuddy.cn",
    "nickname": "demo-user-01",
    "group": "",
    "enterpriseId": ""
  }
]
```

### 3.2 字段顺序

JSON 对象字段顺序不限，转换脚本会按规范重排。

### 3.3 空值处理

- `refreshToken` 为空串 `""` 或缺失 → 输出为空串
- `domain` 为空串或缺失 → 回退 `www.workbuddy.cn`
- `nickname` / `group` / `enterpriseId` 缺失 → 输出空串

---

## 4. D2 CSV 格式

### 4.1 结构

UTF-8 编码，表头行必填，数据行顺序无影响。

```csv
uid,accessToken,refreshToken,expiresAt,domain,nickname,group,enterpriseId
00000000-...-0001,eyJhbGciOiJSUzI1NiIs...,eyJhbGciOiJSUzI1NiIs...,1796466918,www.workbuddy.cn,demo-user-01,,
00000000-...-0002,eyJhbGciOiJSUzI1NiIs...,eyJhbGciOiJSUzI1NiIs...,1796296046,www.codebuddy.cn,demo-****05,,
```

### 4.2 注意事项

- CSV 字段中的 JWT 包含 `.` 和 `-`，正常写入即可，无需额外转义
- `expiresAt` 列必须为纯数字（秒时间戳）
- 表头名称必须与字段定义完全一致（大小写敏感）
- 允许省略可选列，缺失列按默认值处理

---

## 5. 校验规则

逐条校验，**跳过错误行**，不中断整体流程。

### 5.1 uid

- 非空
- 符合 UUID 基本格式：`xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx`（8-4-4-4-12 十六进制字符）
- 本批次内唯一（重复 uid 视为错误）

### 5.2 accessToken

- 非空
- JWT 三段式：`header.payload.signature`，用 `.` 分割为 3 段
- payload 经 Base64URL 解码后含 `exp` 字段

### 5.3 refreshToken

- 可选，缺失/空串视为无 refresh token
- 非空时需符合 JWT 三段式结构

### 5.4 expiresAt

- 整数类型
- 范围：`2020-01-01T00:00:00Z`（1577836800） ≤ value ≤ `2100-01-01T00:00:00Z`（4102444800）

### 5.5 domain

- 非空
- 符合域名格式：以字母/数字开头，以字母/数字结尾，中间可含 `-` 和 `.`

---

## 6. 错误处理策略

### 6.1 跳过原则

单条记录校验失败 → **跳过该条**，记录错误信息，继续处理下一条。

### 6.2 错误记录

每条错误包含：

```json
{
  "row": 3,
  "field": "uid",
  "message": "UUID v4 格式错误: not-a-uuid",
  "raw": { ... }  // 原始记录原文
}
```

- `row`：数据行号（JSON 数组索引 +1；CSV 数据行序号，表头不计）
- `field`：首个校验失败的字段名，或 `"必填"`（缺失必填字段）
- `message`：具体错误原因
- `raw`：原始记录原文（用于回溯）

### 6.3 统计报告

导入完成后输出报告文件（JSON），包含：

```json
{
  "source": "batch.json",
  "format": "json",
  "total": 100,
  "success": 95,
  "failed": 5,
  "errors": [ ... ],
  "output": "wb-switch-output.json",
  "generated_at": 1730812800
}
```

- `success`：成功转换并写入输出的记录数
- `failed`：校验失败跳过的记录数
- `errors`：失败明细数组（最多展示 100 条，避免报告过大）

### 6.4 退出码

- `0`：全部成功（`failed == 0`）
- `1`：存在失败记录（`failed > 0`），但仍输出成功部分

---

## 7. 使用示例

```bash
# 自动检测格式，输出 B 格式 + 报告
python batch_import.py --in batch.json --out wb-switch.json

# 指定 CSV 格式
python batch_import.py --in batch.csv --out wb-switch.json --format csv

# 自定义报告路径
python batch_import.py --in batch.json --out wb-switch.json --report report.json
```

---

## 8. 与现有格式的关系

| 格式 | 角色 | 说明 |
|------|------|------|
| B 格式（wb-switch 扁平数组） | **标准交换格式** | 已有转换脚本，被 wb-switch 工具直接消费 |
| C 格式（桌面单账号导入） | **桌面端导入格式** | 已有 `--per-account` 支持 |
| D1/D2（批量导入格式） | **批量导入输入格式** | 本规范新增，简化字段，适合大批量录入 |

**数据流**：

```
D1/D2（批量导入） --batch_import.py--> B 格式 --convert_pool_to_wbswitch.py--> C 格式（桌面）
```

---

_2026-11-05 新增_
