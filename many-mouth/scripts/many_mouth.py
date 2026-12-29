#!/usr/bin/env python3
"""Many-Mouth account pool CLI. Credentials are read from environment variables."""
import argparse
import csv
import getpass
import http.cookiejar
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

PROVIDERS = ("trae", "xhx", "buddy")
SECRET_KEYS = {"token", "access_token", "accessToken", "at", "refresh_token",
               "refreshToken", "rt", "password", "devicePrivateKey", "private_key"}


class ApiError(RuntimeError):
    pass


class ManyMouth:
    def __init__(self, base_url, token="", username="", password="", timeout=60, opener=None):
        self.base = base_url.rstrip("/")
        self.token = token
        self.username = username
        self.password = password
        self.timeout = timeout
        self.csrf = ""
        self.cookies = http.cookiejar.CookieJar()
        self.opener = opener or urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cookies)).open
        self.authenticated = False

    def login(self):
        if self.authenticated or self.token:
            return
        if not self.password:
            self.password = getpass.getpass("Many-Mouth 管理员密码（输入不回显）: ")
        response = self.opener(urllib.request.Request(
            f"{self.base}/admin/api/login",
            data=json.dumps({"username": self.username or "admin",
                             "password": self.password}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST"), timeout=self.timeout)
        with response:
            result = json.loads(response.read())
        if not result.get("ok"):
            raise ApiError("管理员登录失败")
        self.csrf = result.get("csrf", "")
        if not self.csrf:
            raise ApiError("管理员登录未返回 CSRF token")
        self.authenticated = True
        self.password = ""

    def request(self, provider, path, method="GET", body=None):
        if provider not in PROVIDERS:
            raise ValueError(f"未知 provider: {provider}")
        self.login()
        url = f"{self.base}/admin/api/{provider}/{path.lstrip('/')}"
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        elif method != "GET":
            headers["X-CSRF-Token"] = self.csrf
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        try:
            with self.opener(urllib.request.Request(url, data=data, headers=headers,
                                                   method=method), timeout=self.timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            try:
                detail = json.loads(exc.read()).get("error", {}).get("message", "")
            except Exception:
                detail = ""
            raise ApiError(f"HTTP {exc.code}: {detail or exc.reason}") from exc
        except urllib.error.URLError as exc:
            raise ApiError(f"服务不可达: {exc.reason}") from exc
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ApiError("管理接口返回非 JSON") from exc

    def accounts(self, provider):
        return self.request(provider, "accounts").get("accounts") or []


def secure_write(path, content):
    path = path.expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise ValueError(f"拒绝覆盖已有文件: {path}")
    fd, temp = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        if os.name == "posix":
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    except Exception:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise
    return path


def load_accounts(source):
    """Accept Many-Mouth backup zips, backup JSON, or a single JSON account."""
    source = source.expanduser().resolve()
    if source.suffix.lower() == ".zip":
        files = {}
        with zipfile.ZipFile(source) as archive:
            for info in archive.infolist():
                name = Path(info.filename).name
                if name in {f"{p}-accounts.json" for p in PROVIDERS}:
                    files[name] = json.loads(archive.read(info).decode("utf-8-sig"))
        if not files:
            raise ValueError("zip 不含 trae/xhx/buddy-accounts.json")
        return [(name.split("-", 1)[0], doc) for name, doc in sorted(files.items())]
    return [(None, json.loads(source.read_text(encoding="utf-8-sig")))]


def normalize_import(doc, provider):
    """Route source envelopes to their native import endpoint; no invented conversion."""
    accounts = doc.get("accounts") if isinstance(doc, dict) else doc
    if not isinstance(accounts, list) or not accounts:
        raise ValueError("导入数据必须是非空账号数组或含 accounts 的对象")
    if not all(isinstance(item, dict) for item in accounts):
        raise ValueError("每条账号必须是 JSON 对象")
    if provider == "buddy":
        return "auth/import", {"accounts": accounts}
    return "accounts/import/json", {"accounts": accounts}


def export_accounts(client, provider, account_ids, output, zip_output=False):
    accounts = account_ids or [str(item.get("id") or item.get("uid")) for item in client.accounts(provider)]
    accounts = [item for item in accounts if item and item != "None"]
    if not accounts:
        raise ValueError("没有可导出的账号")
    result = client.request(provider, "accounts/export", "POST",
                            {"account_ids": accounts, "disable": False})
    if not result.get("ok") or result.get("exported") != len(accounts):
        raise ApiError("导出响应不完整；未写出文件")
    payload = {"accounts": result["accounts"]}
    if zip_output:
        path = output.expanduser().resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            raise ValueError(f"拒绝覆盖已有文件: {path}")
        with zipfile.ZipFile(path, "x", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(f"{provider}-accounts.json",
                             json.dumps(payload, ensure_ascii=False, indent=2))
        if os.name != "nt":
            path.chmod(0o600)
        return path, len(accounts)
    path = secure_write(output, json.dumps(payload, ensure_ascii=False, indent=2))
    return path, len(accounts)


def mask(value, key=""):
    if key in SECRET_KEYS and isinstance(value, str) and value:
        return f"<redacted:{len(value)}>"
    if isinstance(value, dict):
        return {k: mask(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [mask(v, key) for v in value]
    return value


def parse_accounts_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        raise ValueError("CSV 没有账号记录")
    return rows


def convert(source, provider, output):
    """Convert wb-switch JSON/CSV to the Many-Mouth Buddy import envelope."""
    if provider != "buddy":
        raise ValueError("wb-switch/CSV 转换只支持 Buddy；小浣熊 JSON 直接用 import --provider xhx")
    doc = json.loads(source.read_text(encoding="utf-8-sig")) if source.suffix.lower() != ".csv" else parse_accounts_csv(source)
    rows = doc.get("accounts") if isinstance(doc, dict) else doc
    if not isinstance(rows, list):
        raise ValueError("输入须为账号数组或含 accounts 的对象")
    converted = []
    errors = []
    for index, raw in enumerate(rows, 1):
        if not isinstance(raw, dict):
            errors.append({"index": index, "error": "不是 JSON 对象"})
            continue
        credential = raw.get("credential") if isinstance(raw.get("credential"), dict) else {}
        auth = raw.get("auth") if isinstance(raw.get("auth"), dict) else {}
        account = raw.get("account") if isinstance(raw.get("account"), dict) else {}
        access = raw.get("accessToken") or raw.get("access_token") or credential.get("access_token") or auth.get("accessToken")
        refresh = raw.get("refreshToken") or raw.get("refresh_token") or credential.get("refresh_token") or auth.get("refreshToken") or ""
        uid = raw.get("uid") or raw.get("user_id") or account.get("uid") or ""
        if not access and not refresh:
            errors.append({"index": index, "error": "缺少 access_token 和 refresh_token"})
            continue
        expires = raw.get("expiresAt") or raw.get("expires_at") or credential.get("expires_at_ms") or auth.get("expiresAt") or 0
        try:
            expires = int(expires)
            if expires > 10**12:
                expires //= 1000
        except (TypeError, ValueError):
            errors.append({"index": index, "error": "expiresAt 不是整数"})
            continue
        converted.append({
            "uid": uid, "nickname": raw.get("nickname") or account.get("nickname") or uid,
            "domain": raw.get("domain") or credential.get("domain") or auth.get("domain") or "www.workbuddy.cn",
            "access_token": access or "", "refresh_token": refresh,
            "expires_in": max(0, expires - int(time.time())),
        })
    if errors:
        raise ValueError(f"{len(errors)} 条记录未通过校验: {json.dumps(errors, ensure_ascii=False)}")
    return secure_write(output, json.dumps({"accounts": converted}, ensure_ascii=False, indent=2)), len(converted)


def checkin(client, args):
    if args.status:
        if args.provider == "xhx":
            result = client.request("xhx", "daily-claim/status" +
                                    (f"?uid={urllib.parse.quote(args.account)}" if args.account else ""))
        else:
            result = client.request(args.provider, "checkin/today")
        return result
    if not args.account:
        raise ValueError("执行签到必须指定 --account；批量签到由网关按调度执行")
    if args.provider == "xhx":
        prepared = client.request("xhx", f"accounts/{urllib.parse.quote(args.account)}/daily-claim-prepare", "POST", {})
        if prepared.get("status") in ("already", "claimed"):
            return prepared
        if not prepared.get("claim_token"):
            return prepared
        ticket = args.captcha_param or getpass.getpass("captcha_param（输入不回显）: ").strip()
        if not ticket:
            raise ValueError("领取需要官方验证码 captcha_param；未提交领取")
        return client.request("xhx", f"accounts/{urllib.parse.quote(args.account)}/daily-claim", "POST",
                              {"claim_token": prepared["claim_token"], "captcha_param": ticket})
    return client.request(args.provider, "activity/checkin/account", "POST", {"account_id": args.account})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=os.environ.get("MANY_MOUTH_URL", "http://127.0.0.1:18792"))
    parser.add_argument("--timeout", type=float, default=60)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("import", "convert", "export", "refresh", "checkin"):
        item = sub.add_parser(command)
        item.add_argument("--provider", choices=PROVIDERS, required=command not in ("import", "convert"))
        item.add_argument("--account", help="账号 id/uid")
        item.add_argument("--input", type=Path)
        item.add_argument("--output", type=Path)
        item.add_argument("--all", action="store_true", help="显式选择全量导出或临期刷新")
        item.add_argument("--zip", action="store_true", help="导出 zip，与 -export-accounts 内层格式一致")
        item.add_argument("--status", action="store_true", help="只读签到状态")
        item.add_argument("--captcha-param", help="官方验证码票据；优先交互输入，避免进程表泄露")
        item.add_argument("--yes", action="store_true", help="确认写入/刷新/签到")
    args = parser.parse_args(argv)
    token = os.environ.get("MANY_MOUTH_ADMIN_TOKEN", "")
    username = os.environ.get("MANY_MOUTH_ADMIN_USER", "")
    password = os.environ.get("MANY_MOUTH_ADMIN_PASSWORD", "")
    if not token and not username:
        parser.error("请设置 MANY_MOUTH_ADMIN_USER；密码用 MANY_MOUTH_ADMIN_PASSWORD 或交互输入。"
                     "tma_ token 可用于刷新/签到，但导入导出需要管理员会话")
    client = ManyMouth(args.base_url, token, username, password, args.timeout)
    try:
        if args.command == "convert":
            if not args.input or not args.output or not args.provider:
                parser.error("convert 需要 --provider --input --output")
            path, count = convert(args.input, args.provider, args.output)
            result = {"ok": True, "output": str(path), "count": count}
        elif args.command == "import":
            if not args.input:
                parser.error("import 需要 --input")
            if not args.yes:
                result = {"ok": True, "dry_run": True,
                          "sources": [provider for provider, _ in load_accounts(args.input)]}
            else:
                results = []
                for source_provider, doc in load_accounts(args.input):
                    provider = args.provider or source_provider
                    if provider not in PROVIDERS:
                        parser.error("单 JSON 导入需显式 --provider trae|xhx|buddy")
                    path, body = normalize_import(doc, provider)
                    results.append({"provider": provider,
                                    "result": client.request(provider, path, "POST", body)})
                result = {"ok": True, "results": results}
                failed = sum(len(item["result"].get("failed") or []) for item in results)
                if failed:
                    raise ApiError(f"{failed} 条账号导入失败；created/updated 见上方原始响应，不计成功")
        elif args.command == "export":
            if not args.output:
                parser.error("export 需要 --output")
            if not args.all and not args.account:
                parser.error("export 需 --all 或 --account")
            ids = [] if args.all else [args.account]
            path, count = export_accounts(client, args.provider, ids, args.output, args.zip)
            result = {"ok": True, "output": str(path), "exported": count}
        elif args.command == "refresh":
            if not args.yes:
                parser.error("Token 刷新会写上游账号状态；加 --yes 才执行")
            if args.all:
                result = client.request(args.provider, "accounts/refresh-all", "POST", {})
            elif args.account:
                action = "renew" if args.provider == "xhx" else "refresh"
                result = client.request(args.provider, f"accounts/{urllib.parse.quote(args.account)}/{action}", "POST", {})
            else:
                parser.error("refresh 需 --all 或 --account")
        else:
            if not args.yes and not args.status:
                parser.error("签到会写上游状态；加 --yes 才执行")
            result = checkin(client, args)
            if not args.status and not (result.get("ok") and
                                        (result.get("status") in ("already", "claimed", "signed") or
                                         result.get("signed") or result.get("verified") or
                                         result.get("skipped"))):
                raise ApiError(f"签到未确认成功: {json.dumps(mask(result), ensure_ascii=False)}")
        print(json.dumps(mask(result), ensure_ascii=False, indent=2))
        return 0
    except (ApiError, ValueError, OSError, zipfile.BadZipFile, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
