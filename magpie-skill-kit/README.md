# Magpie skill 导入工具

> v1.0.0 ｜ 2026-12-29 ｜ MIT

把单个本地 skill 目录或 zip 安全导入 Magpie Library。只做 Magpie skill 导入，不处理 many-mouth 账号池。

## 安装位置

- Windows：`%USERPROFILE%\.workbuddy\skills\`
- macOS / Linux：`~/.workbuddy/skills/`

解压后把内层 `magpie-skill-kit/` 复制到上述目录；本工具只依赖 Python 3.8+ 标准库。

## 首次配置

无需配置。默认导入 `~/.config/magpie/library/skills`，可用 `--library` 指定其他目录。

```bash
python magpie-skill-kit/scripts/magpie_skill.py ./my-skill --dry-run
python magpie-skill-kit/scripts/magpie_skill.py ./my-skill
# 同名替换和同步 agent 均需显式指定：
python magpie-skill-kit/scripts/magpie_skill.py ./my-skill --replace --sync
```

## 文件清单

- `SKILL.md`：适用边界与标准流程。
- `scripts/magpie_skill.py`：校验、导入与回滚。
- `references/workflow.md`：工作流契约。
- `tests/test_magpie_skill.py`：离线测试。

## 更新日志

### v1.0.0 — 2026-12-29

首个独立版本：目录/zip 单 skill 校验、frontmatter name 校验、显式替换、失败回滚、可选 library sync。拒绝 zip 路径遍历和符号链接替换。
