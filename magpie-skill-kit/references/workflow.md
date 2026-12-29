# Magpie 导入与分发契约

工作流：输入目录/zip → 单 skill 结构校验 → Library 导入 → 可选 `magpie library sync` → 目标 agent 分发核对。

- 输入：单个命名 skill 目录，必须含 `SKILL.md` 与 YAML frontmatter `name`。
- 输出：`~/.config/magpie/library/skills/<name>/`。
- 合格标准：结构可复核，重复导入安全，覆盖需显式确认，失败自动回滚。
- 信息不足：缺少输入路径、有效 frontmatter 或 Library 写入条件时直接报错，不推测安装目标。

Magpie 原生 `library skill take-over` 用于从已安装 agent 收编；本工具用于本地目录/zip 入库，两者输入不同，不互相替代。
