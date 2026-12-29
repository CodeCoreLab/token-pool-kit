# Token Pool Kit

Token 池工具箱：按运行平台拆分两个独立 skill 包，同时保留原四个独立 CLI 工具。

## 包边界

| 包 | 职责 | 入口 |
|---|---|---|
| `magpie-skill-kit/` | Magpie Library 目录/zip 校验、导入、替换回滚、可选 agent 分发 | `magpie-skill-kit/scripts/magpie_skill.py` |
| `many-mouth/` | Trae / 小浣熊 / Buddy 原生 JSON/zip 导入导出，wb-switch JSON/CSV 转 Buddy，Token 刷新，小浣熊签到 | `many-mouth/scripts/many_mouth.py` |
| `legacy/` | 原四个独立工具：Trae JWT 刷新、WorkBuddy 字节级导出、Switch2api 转换、A2A 转换导出 | 各原 skill 目录 |

## 快速开始

```bash
# Magpie skill 导入（先验证不写盘）
python magpie-skill-kit/scripts/magpie_skill.py ./my-skill --dry-run
python magpie-skill-kit/scripts/magpie_skill.py ./my-skill

# many-mouth：管理员会话，导入先 dry-run
export MANY_MOUTH_ADMIN_USER='<管理员用户名>'
python many-mouth/scripts/many_mouth.py import --input ./backup.zip
python many-mouth/scripts/many_mouth.py import --input ./backup.zip --yes

# 刷新 / 小浣熊状态与领取
python many-mouth/scripts/many_mouth.py refresh --provider xhx --all --yes
python many-mouth/scripts/many_mouth.py checkin --provider xhx --status
python many-mouth/scripts/many_mouth.py checkin --provider xhx --account '<uid>' --yes
```

many-mouth 密码交互输入；自动化可用 `MANY_MOUTH_ADMIN_PASSWORD`。管理员 scope 的 `MANY_MOUTH_ADMIN_TOKEN` 可用于刷新/签到，但导入/导出必须管理员会话。详见两个包的 `SKILL.md`。

## 原工具兼容

原两个顶层目录迁入 `legacy/`；`wb-switch-format-convert`、`account-pool-to-a2a` 从已发布包恢复原目录。已安装到 skills 的路径不变，已发布四个 zip 不改内容。

## 测试

```bash
python -m unittest discover -s magpie-skill-kit/tests -v
python -m unittest discover -s many-mouth/tests -v
python legacy/trae-jwt-refresh/scripts/test_refresh_trae_jwt.py
python legacy/trae-jwt-refresh/scripts/test_secure_file.py
python legacy/trae-jwt-refresh/scripts/test_trae_get_token.py
```

## 来源

- 本工具箱新增 Magpie 导入与 many-mouth CLI：本仓库维护，MIT。
- 管理接口及数据格式：`taylorpelisse/Many-Mouth`（Apache-2.0），仅调用，不分发其二进制。
- 原四个工具保持其各自文档、作者与许可。

## License

MIT — 见 [LICENSE](LICENSE)。
