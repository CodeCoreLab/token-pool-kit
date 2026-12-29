# -*- coding: utf-8 -*-
"""
账号池 JSON → A2A v2 导入格式转换器（可扩展多供应商）

范围: 把各类账号池导出 JSON 转成 Agent2API (A2A) 可识别的导入信封
     {"version":2, "exportedAt":ms, "customProviders":[], "accounts":[...]}

已支持分支:
- workbuddy   : Switch2api 导出 / TWA workbuddy_accounts_export / 官方逐账号导出
- trae        : TWA accounts_export_raw（cloudIdeJwt + refreshToken + userId）

扩展新供应商步骤:
1. 读 A2A 源码 identity.rs 的 stable() 分支确认身份键（uid/userId/variant 组合等）
2. 读 normalize.rs 的 normalize_imported() 确认字段白名单与剥离规则
3. 读 account_transfer.rs 的 import_one_item() 确认必需凭据字段（CREDENTIAL_KEYS）
4. 在下方 PROVIDERS 注册: 身份字段/凭据字段/variant 判定/expiresAt 单位
5. 写 convert_<provider>_item() 映射函数，跑通单条样例再全量

关键契约（源码实证）:
- 导入幂等: INSERT OR IGNORE 按 id 主键；身份判重按 stable(provider, fields)
- uid 缺失整条拒（workbuddy/trae/catpaw 系）；trae 身份 = "{variant}:{uid}"，variant 缺省 solo
- 凭据缺失 400（accessToken/refreshToken/apiKey/modelAppKey 任一非空即可）
- expiresAt 毫秒（秒值历史上也被接受过，统一写毫秒最稳）
- Trae JWT 带前缀必须剥离（A2A 只收裸 JWT）
- customProviders: 自定义家需在 accounts 同文件带定义段，否则导入孤儿拒收

供应商注册表（新增家在此登记）:
"""
import json, base64, time, os

# ── 供应商分支注册（扩展点）─────────────────────────────────────────
PROVIDERS = {
    "workbuddy": {
        "identity": ["uid"],                 # 身份字段链（依次取第一个非空）
        "credentials": ["accessToken", "refreshToken"],
        "variant": None,                     # 无 variant 概念，用 edition 判 region
        "region_fn": "workbuddy_region",     # domain 含 workbuddy.ai → intl
        "expires_unit": "ms",                # 源数据秒/毫秒/ISO 混存，norm_ms 归一
    },
    "trae": {
        "identity": ["uid"],                 # 导出 userId → uid
        "credentials": ["accessToken", "refreshToken"],
        "variant": "cn",                     # 全池走 cn 域；solo 池另判
        "expires_unit": "ms",                # JWT exp 秒 → ×1000
        "jwt_prefix_strip": "Cloud-IDE-JWT ",
        "device_fields": [],                 # 导出不带 deviceId，A2A Legacy refresh 不校验
    },
    # 预留分支（按 A2A identity.rs stable() 分支填）:
    # "qoder":      {"identity": ["userId","user_id","uid"], "region": cn/intl 按 provider id},
    # "codearts":   {"identity": ["domainId+userId 组合"],   "credentials": ["access_key_id","refresh_token"]},
    # "catpaw":     {"identity": ["uid","loginName"]},
    # "officeace":  {"identity": ["modelAppKey"],            "credentials": ["modelAppKey","modelAppSecret"]},
}


def norm_ms(value):
    """时间归一到毫秒：秒(≤1e12)×1000，ISO 字符串解析，其他返 None"""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value * 1000) if value <= 1e12 else int(value)
    if isinstance(value, str):
        try:
            v = float(value)
            return int(v * 1000) if v <= 1e12 else int(v)
        except ValueError:
            try:
                from datetime import datetime
                dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
                return int(dt.timestamp() * 1000)
            except Exception:
                return None
    return None


def jwt_exp_ms(jwt: str) -> int:
    """解析 JWT exp → 毫秒；失败返 0"""
    try:
        p = jwt.split(".")[1]
        p += "=" * (-len(p) % 4)
        return int(json.loads(base64.urlsafe_b64decode(p)).get("exp", 0)) * 1000
    except Exception:
        return 0


def workbuddy_region(domain: str) -> str:
    """domain 含 workbuddy.ai → workbuddy-intl；否则 workbuddy（国内版）"""
    return "workbuddy-intl" if "workbuddy.ai" in (domain or "") else "workbuddy"


# ── 分支映射函数（扩展点）───────────────────────────────────────────
def convert_workbuddy_item(raw: dict) -> dict | None:
    """WorkBuddy 账号条目转换。兼容三种来源字段拼写"""
    cred = raw.get("credential") or {}
    uid = str(raw.get("uid") or cred.get("uid") or "").strip()
    at = str(raw.get("accessToken") or raw.get("access_token") or cred.get("access_token") or "").strip()
    rt = str(raw.get("refreshToken") or raw.get("refresh_token") or cred.get("refresh_token") or "").strip()
    if not uid or not at or not rt:
        return None
    domain = str(raw.get("domain") or cred.get("domain") or "").strip()
    exp_ms = norm_ms(raw.get("expiresAt") or raw.get("expires_at") or cred.get("expires_at_ms"))
    item = {
        "id": uid,
        "provider": workbuddy_region(domain),
        "uid": uid,
        "accessToken": at,
        "refreshToken": rt,
        "proxy": None,
        "nickname": str(raw.get("nickname") or raw.get("name") or uid),
        "expiresAt": exp_ms if exp_ms else int(time.time() * 1000),
    }
    if domain:
        item["domain"] = domain
    return item


def convert_trae_item(raw: dict) -> dict | None:
    """Trae 账号条目转换（accounts_export_raw 形状）"""
    uid = str(raw.get("userId") or "").strip()
    jwt = str(raw.get("cloudIdeJwt") or "").strip()
    rt = str(raw.get("refreshToken") or "").strip()
    if not uid or not jwt:
        return None
    prefix = PROVIDERS["trae"]["jwt_prefix_strip"]
    if jwt.startswith(prefix):
        jwt = jwt[len(prefix):]
    exp_ms = jwt_exp_ms(jwt)
    # 无 refreshToken 一律丢弃：A2A 无法续期，JWT 存活窗口耗尽即变死条目
    if not rt:
        return None
    return {
        "id": f"trae-{PROVIDERS['trae']['variant']}-{uid}",
        "provider": "trae",
        "uid": uid,
        "variant": PROVIDERS["trae"]["variant"],
        "accessToken": jwt,
        "refreshToken": rt,
        "expiresAt": exp_ms if exp_ms else int(time.time() * 1000),
        "name": str(raw.get("name") or uid),
        "enabled": True,
    }


CONVERTERS = {
    "workbuddy": convert_workbuddy_item,
    "trae": convert_trae_item,
}


# ── 主流程 ──────────────────────────────────────────────────────────
def detect_source(accounts_sample: list) -> str:
    """按首条字段特征自动判来源分支"""
    if not accounts_sample:
        raise ValueError("空数组，无法判分支")
    a = accounts_sample[0]
    if "cloudIdeJwt" in a:
        return "trae"
    if "uid" in a or "access_token" in a or "credential" in a:
        return "workbuddy"
    raise ValueError(f"未知来源字段集: {sorted(a.keys())[:8]}")


def convert_file(src_path: str, provider: str | None = None, dst_path: str | None = None):
    with open(src_path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        accounts = data
    elif isinstance(data, dict):
        accounts = data.get("data", {}).get("accounts") or data.get("accounts") or []
    else:
        raise ValueError("输入既非数组也非对象")
    if not provider:
        provider = detect_source(accounts)
    conv = CONVERTERS.get(provider)
    if not conv:
        raise ValueError(f"未注册的供应商分支: {provider}，现有: {list(CONVERTERS)}")

    items, dedup = [], set()
    stats = {"in": len(accounts), "ok": 0, "skip": 0, "dedup": 0}
    for raw in accounts:
        item = conv(raw)
        if item is None:
            stats["skip"] += 1
            continue
        key = item["id"]
        if key in dedup:
            stats["dedup"] += 1
            continue
        dedup.add(key)
        items.append(item)
        stats["ok"] += 1

    envelope = {
        "version": 2,
        "exportedAt": int(time.time() * 1000),
        "customProviders": [],
        "accounts": items,
    }
    if not dst_path:
        base = os.path.splitext(os.path.basename(src_path))[0]
        dst_path = os.path.join(os.path.dirname(src_path) or ".", f"a2a-{provider}-import.json")
    with open(dst_path, "w", encoding="utf-8") as f:
        json.dump(envelope, f, ensure_ascii=False, indent=2)
    print(f"[{provider}] 输入 {stats['in']} → 输出 {stats['ok']}（跳过 {stats['skip']}，去重 {stats['dedup']}）")
    print(f"输出: {dst_path}")
    return dst_path


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("用法: python convert_to_a2a.py <src.json> [provider] [dst.json]")
        print(f"已注册供应商: {list(CONVERTERS)}")
        sys.exit(1)
    convert_file(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None,
                 sys.argv[3] if len(sys.argv) > 3 else None)