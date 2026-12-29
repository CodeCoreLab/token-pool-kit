#!/usr/bin/env python3
"""Convert aiwork-workbuddy-pool JSON to wb-switch flat format (or desktop per-account files).

Sources: workbuddy_accounts_*.json (kind=aiwork-workbuddy-pool)
Targets:
  1. wb-switch flat array  (default)  -- wb-switch 工具账号库格式
  2. desktop per-account   (--per-account --out-dir) -- 桌面端「导入账号」对话框格式

Mapping rules are pinned to the 2026-11-04 validated session; see SKILL.md.
"""
import argparse
import base64
import json
import os
import sys
import uuid

# Deterministic namespace so re-runs produce the same record id for the same uid.
UUID_NS = uuid.uuid5(uuid.NAMESPACE_URL, "wb-switch-accounts-export")

WB_SWITCH_KEY_ORDER = [
    "accessToken", "access_token", "domain", "enterpriseId",
    "expiresAt", "expires_at", "group", "id", "nickname",
    "refreshExpiresAt", "refreshToken", "refresh_token", "refreshedAt", "uid",
]

PER_ACCOUNT_TOP_ORDER = ["account", "auth"]
PER_ACCOUNT_ACCT_ORDER = ["uid", "enterpriseId", "nickname"]
PER_ACCOUNT_AUTH_ORDER = ["accessToken", "refreshToken", "expiresAt", "domain"]


def jwt_claims(token: str) -> dict:
    """Decode JWT payload (no signature verification)."""
    part = token.split(".")[1]
    part += "=" * (-len(part) % 4)
    return json.loads(base64.urlsafe_b64decode(part))


def convert_record(acct: dict) -> dict:
    cred = acct["credential"]
    at = cred["access_token"]
    rt = cred.get("refresh_token") or ""
    at_cl = jwt_claims(at)
    rt_exp = jwt_claims(rt).get("exp") if rt else None
    at_exp_sec = at_cl.get("exp") or acct.get("access_token_expires_at")
    rec = {
        "accessToken": at,
        "access_token": at,
        "domain": cred.get("domain") or "www.workbuddy.cn",
        "enterpriseId": "",
        "expiresAt": int(at_exp_sec) * 1000,
        "expires_at": int(acct.get("access_token_expires_at") or at_exp_sec),
        "group": "",
        "id": str(uuid.uuid5(UUID_NS, acct["uid"])),
        "nickname": acct.get("nickname") or "",
        "refreshExpiresAt": int(rt_exp or acct.get("refresh_token_expires_at") or 0) * 1000,
        "refreshToken": rt,
        "refresh_token": rt,
        "refreshedAt": int(at_cl.get("iat") or 0) * 1000,
        "uid": acct["uid"],
    }
    assert list(rec.keys()) == WB_SWITCH_KEY_ORDER
    return rec


def convert_per_account(acct: dict) -> dict:
    cred = acct["credential"]
    doc = {
        "account": {
            "uid": acct["uid"],
            "enterpriseId": "",
            "nickname": acct.get("nickname") or "",
        },
        "auth": {
            "accessToken": cred["access_token"],
            "refreshToken": cred.get("refresh_token") or "",
            "expiresAt": int(acct.get("access_token_expires_at")
                             or jwt_claims(cred["access_token"]).get("exp") or 0),
            "domain": cred.get("domain") or "www.workbuddy.cn",
        },
    }
    assert list(doc.keys()) == PER_ACCOUNT_TOP_ORDER
    assert list(doc["account"].keys()) == PER_ACCOUNT_ACCT_ORDER
    assert list(doc["auth"].keys()) == PER_ACCOUNT_AUTH_ORDER
    return doc


def select_accounts(accts: list, ids: list, exclude: list) -> list:
    if ids:
        picked = [a for a in accts if a.get("nickname") in ids]
        missing = [i for i in ids if i not in {a.get("nickname") for a in picked}]
        if missing:
            sys.exit(f"ERROR: nicknames not found in pool file: {missing}")
        accts = picked
    if exclude:
        accts = [a for a in accts if a.get("nickname") not in exclude]
    if not accts:
        sys.exit("ERROR: selection is empty")
    return accts


def write_json(path: str, doc, indent: int) -> None:
    # Byte conventions learned from real samples: UTF-8, no BOM, no trailing newline.
    open(path, "w", encoding="utf-8", newline="").write(
        json.dumps(doc, ensure_ascii=False, indent=indent))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--in", dest="src", required=True, help="pool JSON (kind=aiwork-workbuddy-pool)")
    ap.add_argument("--out", help="output file (wb-switch array mode)")
    ap.add_argument("--per-account", action="store_true",
                    help="emit workbuddy-<uid>.json files instead of one array file")
    ap.add_argument("--out-dir", help="output dir for --per-account mode")
    ap.add_argument("--ids", nargs="*", default=[], help="nickname allowlist (masked ok)")
    ap.add_argument("--exclude", nargs="*", default=[], help="nickname denylist")
    ap.add_argument("--verify-ref", help="wb-switch reference file to cross-check field mapping")
    ap.add_argument("--indent", type=int, default=2, help="JSON indent (wb-switch=2, per-account=1)")
    args = ap.parse_args()

    pool = json.load(open(args.src, encoding="utf-8"))
    if pool.get("kind") != "aiwork-workbuddy-pool":
        print("WARN: input lacks kind=aiwork-workbuddy-pool, converting anyway")
    accts = select_accounts(pool["accounts"], set(args.ids), set(args.exclude))
    print(f"selected {len(accts)} account(s) of {len(pool['accounts'])}")

    if args.per_account:
        out_dir = args.out_dir or os.path.join(
            os.path.dirname(os.path.abspath(args.src)), "workbuddy-import")
        os.makedirs(out_dir, exist_ok=True)
        for acct in accts:
            path = os.path.join(out_dir, f"workbuddy-{acct['uid']}.json")
            write_json(path, convert_per_account(acct), indent=1)
            print(path, "|", acct.get("nickname"))
        return 0

    if not args.out:
        sys.exit("ERROR: --out required (or use --per-account --out-dir)")
    records = [convert_record(a) for a in accts]
    write_json(args.out, records, indent=args.indent)

    # Round-trip + cross-check against reference record with same uid.
    chk = json.load(open(args.out, encoding="utf-8"))
    assert len(chk) == len(records)
    if args.verify_ref:
        ref = json.load(open(args.verify_ref, encoding="utf-8"))
        for r in ref:
            m = next((x for x in chk if x["uid"] == r["uid"]), None)
            if not m:
                print(f"  ref uid {r['uid'][:8]} not in output (ok if not selected)")
                continue
            for k in ("accessToken", "refreshToken", "expires_at", "domain", "nickname"):
                if r.get(k) != m.get(k):
                    sys.exit(f"ERROR: field {k} mismatch vs reference for uid {r['uid'][:8]}")
            assert list(r.keys()) == list(m.keys()), "key order mismatch vs reference"
            print(f"  cross-checked uid {r['uid'][:8]}: fields + key order match")
    print(f"OK -> {args.out} ({len(chk)} records)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
