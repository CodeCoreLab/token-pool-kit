---
name: magpie-skill-kit
description: "Magpie Library 的本地 skill 导入与 agent 分发。当用户说“导入 Magpie skill”“Magpie 安装技能”“把 skill 包同步给 agent”“校验 skill zip”时使用。覆盖：目录/zip 校验、幂等导入、替换回滚、library sync 与分发。不适用：many-mouth 账号池导入导出、Token 刷新或小浣熊签到 → many-mouth skill。"
metadata:
  invocation: model-invoked
  workbuddy:
    agent_created: "true"
    date: "2026-12-29"
---

# magpie-skill-kit — Magpie skill 导入

## 何时用

把**一个**含 `SKILL.md` 的目录或 zip 导入 Magpie Library；不负责 Magpie 插件安装，也不处理账号池凭据。

## 不适用（边界）

- many-mouth / Trae / 小浣熊 / Buddy 账号池操作 → `many-mouth` skill。
- `magpie plugin add`、Claude 插件导入 → 使用 Magpie 原生命令，不在本包内。

## 核心事实

| 事实 | 后果 |
|---|---|
| 目录名必须与 frontmatter `name` 一致 | 不一致直接拒绝，避免路由找不到 |
| 已有同名 skill 不默认覆盖 | 只有 `--replace` 才替换，失败自动回滚 |
| 符号链接目标不自动替换 | 保护链接指向的原始目录 |
| `library sync` 会改 agent 配置 | 只在用户明确要求分发时加 `--sync` |

## 标准流程

1. 校验输入，不写盘：

   ```bash
   python scripts/magpie_skill.py ./my-skill --dry-run
   ```

   **退出条件**：exit 0，JSON 含 `dry_run:true`、`name` 与目标路径；目标目录没有新增内容。

2. 导入到 Library：

   ```bash
   python scripts/magpie_skill.py ./my-skill
   # 已有同名 skill，经确认需要替换时：
   python scripts/magpie_skill.py ./my-skill --replace
   ```

   **退出条件**：exit 0，且 `<library>/<name>/SKILL.md` 可读、name 与目录一致。

3. 需要同步到已配置 agent 时：

   ```bash
   python scripts/magpie_skill.py ./my-skill --sync
   magpie library check skill <name> --json
   ```

   **退出条件**：sync exit 0；`library check` 能找到刚导入的 skill。

## 防合理化表

| 借口 | 事实 |
|---|---|
| “zip 能解压就能导入” | 结构、name、路径遍历都需先校验 |
| “覆盖一下最省事” | 同名目录可能已有本地修改，必须显式 `--replace` |
| “复制成功就等于各 agent 可用” | 还需显式 sync，并核对目标 agent 的分发状态 |

## 自检清单

- [ ] `python -m unittest discover -s tests -v` 全部通过。
- [ ] dry-run 未写 Library，真实导入只新增一个命名目录。
- [ ] 替换失败保留原目录；zip 路径遍历、重复 skill、无 frontmatter 均拒绝。
- [ ] 输入不含账号 token、私钥、`.env` 等运行时凭据。

## 边界/安全

默认 Library 为 `~/.config/magpie/library/skills`，可用 `--library` 指定测试目录。`--sync` 是配置写入操作，不与 dry-run 同时执行。只导入用户提供的可信 skill，导入不等于认可其中脚本的安全性。
