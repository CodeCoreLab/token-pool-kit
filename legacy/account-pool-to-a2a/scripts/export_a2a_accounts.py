# -*- coding: utf-8 -*-
"""
A2A 账号池导出器 —— 按 provider 分组导出明文备份

范围: 从运行中的 Agent2API 拉全量账号，按 provider 拆成多份 v2 信封明文 JSON 落盘
     用途 = 迁移前备份 / 换机恢复 / 审计对账

用法:
    # 容器部署（面板分端口）：登录与导出都打面板端口
    python export_a2a_accounts.py --panel-user <管理员账号> --panel-pass '<密码>' \
                                  --panel-url http://127.0.0.1:3066 \
                                  --out-dir ./backups \
                                  --split trae,workbuddy

    # 同端口部署：省略 --panel-url
    python export_a2a_accounts.py --panel-user <管理员账号> --panel-pass '<密码>' \
                                  --out-dir ./backups --split trae,workbuddy

参数:
    --base-url   A2A 网关地址（默认 127.0.0.1:3065）；仅当响应需从网关面读取时才影响结果
    --panel-user 面板管理员用户名（导出唯一可用鉴权方式）
    --panel-pass 面板管理员密码
    --panel-url  面板地址（容器部署面板分端口时填 :3066；同端口部署可省略）
    --api-key    已禁用：A2A 受限 Key 无法访问管理接口，传了会直接报错退出
    --out-dir    输出目录，不存在则创建
    --split      逗号分隔的 provider 前缀，按前缀分组各出一份；缺省 = 全量单文件
    --prefix     文件名前缀，默认 a2a-backup
    --no-timestamp  文件名不带时间戳（覆盖写，慎用）

退出码:
    0 成功    1 参数/连通性错误    2 导出内容为空    3 写盘失败
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request


def fetch_accounts(base_url: str, api_key: str = None,
                   panel_user: str = None, panel_pass: str = None,
                   panel_url: str = None) -> list:
    """拉全量账号。优先 x-api-key；无 key 时走面板登录换 Bearer。

    注意（容器部署实测）: 面板与网关可能分端口。此时登录必须打 panel_url（如 3066），
    而 export 接口在网关端口（如 3065）上是 404、在面板端口上是 200 ——
    因此 Bearer 方式下请求一律发往 panel_url，不能发往 base_url。
    """
    base = base_url.rstrip("/")
    panel = (panel_url or base).rstrip("/")

    headers = {"Accept": "application/json"}
    if api_key:
        # 实测: A2A 的受限 API Key 一律被管理接口拒绝（403 management_access_denied），
        # 导出必须走管理员会话。这里不静默降级，直接说明原因。
        raise RuntimeError(
            "A2A 管理接口不接受受限 API Key（403 management_access_denied）。"
            "导出账号请改用 --panel-user/--panel-pass 走管理员会话登录。")
    elif panel_user and panel_pass:
        # 面板登录：POST /api/panel/login 换 accessToken
        body = json.dumps({"username": panel_user, "password": panel_pass}).encode()
        req = urllib.request.Request(
            f"{panel}/api/panel/login", data=body,
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=15) as resp:
            login = json.load(resp)
        token = (login.get("data") or {}).get("accessToken")
        if not token:
            raise RuntimeError(f"面板登录失败: {login}")
        headers["Authorization"] = f"Bearer {token}"
        target = panel
    else:
        raise RuntimeError("必须提供 --api-key 或 --panel-user/--panel-pass")

    req = urllib.request.Request(f"{target}/api/accounts/export", headers=headers)
    with urllib.request.urlopen(req, timeout=60) as resp:
        payload = json.load(resp)

    # 兼容三种响应形态：{"data":{"accounts":[]}} / {"data":[...]} / [...]
    if isinstance(payload, list):
        return payload
    body = payload.get("data", payload)
    if isinstance(body, list):
        return body
    accounts = body.get("accounts") if isinstance(body, dict) else None
    if accounts is None:
        raise RuntimeError(f"响应里找不到 accounts 数组: keys={list(payload)[:6]}")
    return accounts


def write_envelope(path: str, accounts: list) -> None:
    """落盘 v2 信封（与 A2A 导入端格式一致，可直接 import 恢复）"""
    envelope = {
        "version": 2,
        "exportedAt": int(time.time() * 1000),
        "customProviders": [],
        "accounts": accounts,
    }
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    # 先写临时文件再 rename：避免中途失败留下半截备份
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(envelope, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def credential_stats(accounts: list) -> dict:
    """凭据完整性统计 —— 备份后据此判断是否值得留存"""
    return {
        "total": len(accounts),
        "with_access": sum(1 for a in accounts if a.get("accessToken")),
        "with_refresh": sum(1 for a in accounts if a.get("refreshToken")),
        "both": sum(1 for a in accounts if a.get("accessToken") and a.get("refreshToken")),
        "no_credential": sum(1 for a in accounts
                             if not (a.get("accessToken") or a.get("refreshToken")
                                     or a.get("apiKey"))),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="A2A 账号池分组导出明文备份")
    ap.add_argument("--base-url", default="http://127.0.0.1:3065",
                    help="A2A 网关地址（x-api-key 方式用这个）")
    ap.add_argument("--api-key", default=None)
    ap.add_argument("--panel-user", default=None)
    ap.add_argument("--panel-pass", default=None)
    ap.add_argument("--panel-url", default=None,
                    help="面板地址；容器部署面板分端口时填 http://127.0.0.1:3066。"
                         "缺省 = 与 --base-url 相同（同端口部署）")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--split", default="", help="逗号分隔 provider 前缀，如 trae,workbuddy")
    ap.add_argument("--prefix", default="a2a-backup")
    ap.add_argument("--no-timestamp", action="store_true")
    args = ap.parse_args()

    try:
        accounts = fetch_accounts(args.base_url, args.api_key,
                                  args.panel_user, args.panel_pass,
                                  args.panel_url)
    except (urllib.error.URLError, urllib.error.HTTPError, RuntimeError) as e:
        print(f"[ERROR] 拉取账号失败: {e}", file=sys.stderr)
        return 1
    if not accounts:
        print("[ERROR] 账号池为空，无可导出内容", file=sys.stderr)
        return 2

    providers = sorted({a.get("provider") or "unknown" for a in accounts})
    print(f"拉取 {len(accounts)} 条，provider: {providers}")

    ts = "" if args.no_timestamp else time.strftime("-%Y%m%d-%H%M%S")
    written = []

    # 按前缀分组；未命中任何前缀的 provider 归入 leftover，不静默丢弃
    groups, leftover = {}, list(accounts)
    for pfx in [p.strip() for p in args.split.split(",") if p.strip()]:
        hit = [a for a in accounts
               if (a.get("provider") or "").startswith(pfx)]
        if hit:
            groups[pfx] = hit
            ids = {id(a) for a in hit}
            leftover = [a for a in leftover if id(a) not in ids]

    if not groups:
        groups = {"all": accounts}

    for name, items in groups.items():
        path = os.path.join(args.out_dir, f"{args.prefix}-{name}{ts}.json")
        try:
            write_envelope(path, items)
        except OSError as e:
            print(f"[ERROR] 写盘失败 {path}: {e}", file=sys.stderr)
            return 3
        st = credential_stats(items)
        print(f"  {path}")
        print(f"    条数={st['total']} at={st['with_access']} "
              f"rt={st['with_refresh']} 双全={st['both']} 无凭据={st['no_credential']}")
        written.append(path)

    if leftover:
        names = sorted({a.get("provider") or "unknown" for a in leftover})
        print(f"  [NOTE] 未分组残留 {len(leftover)} 条 provider={names}"
              f"（未被任何 --split 前缀命中，已跳过）")

    print(f"\n共写出 {len(written)} 个文件")
    print("⚠️ 文件含明文凭据，勿上传云端或共享目录")
    return 0


if __name__ == "__main__":
    sys.exit(main())