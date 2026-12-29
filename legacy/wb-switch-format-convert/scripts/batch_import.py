#!/usr/bin/env python3
"""批量账号导入工具：解析/校验/转换 wb-switch 批量账号格式。

支持格式：
  D1 简化 JSON 数组（推荐）
  D2 CSV（便于表格编辑）

输出：wb-switch B 格式扁平数组 + 导入报告（JSON）。
"""
import argparse
import base64
import csv
import json
import os
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

# ---------- 常量 ----------

# 批量导入格式 D1：必填 + 可选字段
D1_REQUIRED = {"uid", "accessToken", "expiresAt"}
D1_OPTIONAL = {
    "refreshToken": "",
    "domain": "www.workbuddy.cn",
    "nickname": "",
    "group": "",
    "enterpriseId": "",
}

# wb-switch B 格式键序（与 convert_pool_to_wbswitch.py 一致）
WB_SWITCH_KEY_ORDER = [
    "accessToken", "access_token", "domain", "enterpriseId",
    "expiresAt", "expires_at", "group", "id", "nickname",
    "refreshExpiresAt", "refreshToken", "refresh_token", "refreshedAt", "uid",
]

# 时间戳合理性范围（秒）
MIN_EXPIRES_AT = int(datetime(2020, 1, 1, tzinfo=timezone.utc).timestamp())   # 1577836800
MAX_EXPIRES_AT = int(datetime(2100, 1, 1, tzinfo=timezone.utc).timestamp())   # 4102444800

UUID4_RE = re.compile(
    r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$',
    re.IGNORECASE
)

# ---------- JWT 工具 ----------

def jwt_claims(token: str) -> dict:
    """解码 JWT payload（不验签）。"""
    try:
        part = token.split(".")[1]
        part += "=" * (-len(part) % 4)
        return json.loads(base64.urlsafe_b64decode(part))
    except Exception:
        return {}


def is_jwt(token: str) -> bool:
    """宽松判断 JWT 三段式结构。"""
    return bool(token) and len(token.split(".")) == 3


# ---------- 校验 ----------

class ValidationError(Exception):
    def __init__(self, row: int, field: str, message: str):
        self.row = row
        self.field = field
        self.message = message
        super().__init__(f"行 {row} | 字段 [{field}] {message}")


def validate_record(rec: dict, row: int, seen_uids: set) -> None:
    """校验单条记录，不通过抛 ValidationError。"""
    # 必填
    missing = D1_REQUIRED - rec.keys()
    if missing:
        raise ValidationError(row, "必填", f"缺失字段: {sorted(missing)}")

    # uid
    uid = rec.get("uid", "")
    if not UUID4_RE.match(str(uid)):
        raise ValidationError(row, "uid", f"UUID v4 格式错误: {uid}")

    # accessToken
    at = rec.get("accessToken", "")
    if not is_jwt(str(at)):
        raise ValidationError(row, "accessToken", "非 JWT 三段式结构")
    # 进一步：payload 里应含 exp/iat
    claims = jwt_claims(at)
    if not claims.get("exp"):
        raise ValidationError(row, "accessToken", "JWT payload 缺失 exp")

    # refreshToken（可选，非空时校验结构）
    rt = rec.get("refreshToken", "")
    if rt and not is_jwt(str(rt)):
        raise ValidationError(row, "refreshToken", "非 JWT 三段式结构")

    # expiresAt（秒）
    try:
        exp_sec = int(rec.get("expiresAt", 0))
    except (TypeError, ValueError):
        raise ValidationError(row, "expiresAt", f"非整数: {rec.get('expiresAt')}")
    if not (MIN_EXPIRES_AT <= exp_sec <= MAX_EXPIRES_AT):
        raise ValidationError(row, "expiresAt", f"超出合理范围: {exp_sec}")

    # domain（可选）
    domain = rec.get("domain", "www.workbuddy.cn")
    if domain and not re.match(r'^[a-zA-Z0-9][a-zA-Z0-9\-\.]*[a-zA-Z0-9]$', domain):
        raise ValidationError(row, "domain", f"域名格式异常: {domain}")

    # 重复 uid
    if uid in seen_uids:
        raise ValidationError(row, "uid", f"本批次内重复: {uid}")
    seen_uids.add(uid)


# ---------- 解析 ----------

def parse_json_array(path: str) -> list:
    """解析 D1 简化 JSON 数组。"""
    try:
        data = json.load(open(path, encoding="utf-8"))
    except json.JSONDecodeError as e:
        sys.exit(f"ERROR: JSON 解析失败: {e}")
    if not isinstance(data, list):
        sys.exit("ERROR: 批量导入 JSON 顶层应为数组")
    return data


def parse_csv(path: str) -> list:
    """解析 D2 CSV，表头映射到 D1 字段。"""
    required_headers = {"uid", "accessToken", "expiresAt"}
    try:
        f = open(path, encoding="utf-8-sig", newline="")
        reader = csv.DictReader(f)
        headers = set(reader.fieldnames or [])
        missing = required_headers - headers
        if missing:
            sys.exit(f"ERROR: CSV 缺失必要表头: {sorted(missing)}")
        return list(reader)
    except Exception as e:
        sys.exit(f"ERROR: CSV 解析失败: {e}")


def normalize_record(rec: dict) -> dict:
    """把 D1/D2 记录规范化为带默认值的完整记录。"""
    out = dict(D1_OPTIONAL)
    out.update(rec)
    # expiresAt 转 int（CSV 读到的是字符串）
    try:
        out["expiresAt"] = int(out.get("expiresAt", 0))
    except (TypeError, ValueError):
        pass
    # domain 空串回退
    if not out.get("domain"):
        out["domain"] = "www.workbuddy.cn"
    return out


# ---------- 转换到 B 格式 ----------

def convert_to_wb_switch(rec: dict) -> dict:
    """把规范化记录转为 wb-switch B 格式（与 convert_pool_to_wbswitch.py 一致）。"""
    at = str(rec["accessToken"])
    rt = str(rec.get("refreshToken", "") or "")
    at_cl = jwt_claims(at)
    rt_exp = jwt_claims(rt).get("exp") if rt else None
    at_exp_sec = at_cl.get("exp") or int(rec.get("expiresAt", 0))
    refreshed_at_ms = int((at_cl.get("iat") or 0)) * 1000

    return {
        "accessToken": at,
        "access_token": at,
        "domain": rec.get("domain") or "www.workbuddy.cn",
        "enterpriseId": str(rec.get("enterpriseId", "") or ""),
        "expiresAt": int(at_exp_sec) * 1000,
        "expires_at": int(rec.get("expiresAt", 0) or at_exp_sec),
        "group": str(rec.get("group", "") or ""),
        "id": str(uuid.uuid5(
            uuid.uuid5(uuid.NAMESPACE_URL, "wb-switch-accounts-export"),
            str(rec["uid"])
        )),
        "nickname": str(rec.get("nickname", "") or ""),
        "refreshExpiresAt": int(rt_exp or 0) * 1000,
        "refreshToken": rt,
        "refresh_token": rt,
        "refreshedAt": refreshed_at_ms,
        "uid": str(rec["uid"]),
    }


# ---------- 主流程 ----------

def detect_format(path: str) -> str:
    """根据扩展名/内容自动检测格式。"""
    ext = Path(path).suffix.lower()
    if ext == ".csv":
        return "csv"
    if ext == ".json":
        return "json"
    # 尝试按 JSON 解析，失败则按 CSV
    try:
        data = json.load(open(path, encoding="utf-8"))
        if isinstance(data, list):
            return "json"
    except Exception:
        pass
    return "csv"


def main() -> int:
    ap = argparse.ArgumentParser(
        description="批量账号导入：解析 D1(JSON)/D2(CSV)，校验后输出 wb-switch B 格式 + 报告"
    )
    ap.add_argument("--in", dest="src", required=True, help="批量导入文件（JSON/CSV）")
    ap.add_argument("--out", required=True, help="输出 wb-switch B 格式文件")
    ap.add_argument("--format", choices=["auto", "json", "csv"], default="auto",
                    help="输入格式，默认自动检测")
    ap.add_argument("--report", help="导入报告 JSON 输出路径（默认 <out>.report.json）")
    ap.add_argument("--indent", type=int, default=2, help="输出 JSON 缩进（默认 2）")
    args = ap.parse_args()

    fmt = args.format
    if fmt == "auto":
        fmt = detect_format(args.src)

    if fmt == "json":
        raw_records = parse_json_array(args.src)
    else:
        raw_records = parse_csv(args.src)

    print(f"读取 {len(raw_records)} 条记录（格式: {fmt}）")

    ok_records = []
    errors = []
    seen_uids = set()

    for idx, raw in enumerate(raw_records):
        row = idx + 1  # 人类可读行号（JSON 从 1 开始；CSV 含表头行单独计数，这里按数据行）
        try:
            rec = normalize_record(raw)
            validate_record(rec, row, seen_uids)
            ok_records.append(convert_to_wb_switch(rec))
        except ValidationError as e:
            errors.append({
                "row": row,
                "field": e.field,
                "message": e.message,
                "raw": raw,
            })

    # 写出 B 格式
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="") as f:
        json.dump(ok_records, f, ensure_ascii=False, indent=args.indent)

    # 报告
    report = {
        "source": args.src,
        "format": fmt,
        "total": len(raw_records),
        "success": len(ok_records),
        "failed": len(errors),
        "errors": errors,
        "output": args.out,
        "generated_at": int(datetime.now(timezone.utc).timestamp()),
    }
    report_path = args.report or f"{args.out}.report.json"
    with open(report_path, "w", encoding="utf-8", newline="") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    # 控制台摘要
    print(f"校验完成: 成功 {len(ok_records)} / 失败 {len(errors)} / 总计 {len(raw_records)}")
    if errors:
        print("失败明细:")
        for e in errors[:20]:
            print(f"  行 {e['row']} [{e['field']}] {e['message']}")
        if len(errors) > 20:
            print(f"  ... 还有 {len(errors) - 20} 条，详见 {report_path}")
    print(f"输出 -> {args.out}")
    print(f"报告 -> {report_path}")
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
