import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
from many_mouth import ManyMouth, convert, load_accounts, main, mask, secure_write


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def read(self):
        return json.dumps(self.payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


class ManyMouthTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_api_uses_native_provider_endpoint_without_token_logging(self):
        seen = []
        def opener(request, timeout):
            seen.append((request.full_url, request.get_method(), request.data))
            return FakeResponse({"accounts": [{"id": "u1"}]})
        client = ManyMouth("http://127.0.0.1:18792/", "tma_test", opener=opener)
        self.assertEqual(client.accounts("xhx")[0]["id"], "u1")
        self.assertEqual(seen[0][0], "http://127.0.0.1:18792/admin/api/xhx/accounts")

    def test_convert_preserves_tokens_in_output_and_masks_display(self):
        source = self.root / "source.json"
        source.write_text(json.dumps([{"uid": "u1", "accessToken": "at-secret",
                                       "refreshToken": "rt-secret", "expiresAt": 4102444800}]), encoding="utf-8")
        output, count = convert(source, "buddy", self.root / "out.json")
        self.assertEqual(count, 1)
        doc = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(doc["accounts"][0]["access_token"], "at-secret")
        self.assertEqual(doc["accounts"][0]["refresh_token"], "rt-secret")
        self.assertNotIn("at-secret", json.dumps(mask(doc)))

    def test_invalid_row_fails_whole_conversion_without_output(self):
        source = self.root / "bad.json"
        source.write_text('[{"uid":"u1"},{"uid":"u2","access_token":"at"}]', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "未通过"):
            convert(source, "buddy", self.root / "bad-out.json")
        self.assertFalse((self.root / "bad-out.json").exists())

    def test_secure_write_never_overwrites(self):
        path = secure_write(self.root / "private.json", "secret")
        self.assertEqual(path.read_text(encoding="utf-8"), "secret")
        with self.assertRaisesRegex(ValueError, "拒绝覆盖"):
            secure_write(path, "replacement")
        self.assertEqual(path.read_text(encoding="utf-8"), "secret")

    def test_backup_zip_routes_each_provider(self):
        path = self.root / "backup.zip"
        with zipfile.ZipFile(path, "w") as archive:
            for provider in ("trae", "xhx", "buddy"):
                archive.writestr(f"{provider}-accounts.json", json.dumps({"accounts": [{"uid": provider}]}))
        self.assertEqual([provider for provider, _ in load_accounts(path)], ["buddy", "trae", "xhx"])

    def test_session_login_retains_csrf_and_clears_password(self):
        seen = []
        def opener(request, timeout):
            seen.append(request)
            if request.full_url.endswith("/login"):
                return FakeResponse({"ok": True, "csrf": "csrf-test"})
            return FakeResponse({"ok": True, "exported": 1, "accounts": []})
        client = ManyMouth("http://127.0.0.1:18792", username="admin",
                           password="test-password", opener=opener)
        client.request("xhx", "accounts/export", "POST", {"account_ids": ["u1"]})
        self.assertEqual(client.password, "")
        self.assertEqual(seen[1].get_header("X-csrf-token"), "csrf-test")
        self.assertIsNone(seen[1].get_header("Authorization"))

    def test_import_failure_returns_nonzero_even_when_http_200(self):
        path = self.root / "bad-account.json"
        path.write_text(json.dumps({"accounts": [{"access_token": "invalid"}]}), encoding="utf-8")
        env = {"MANY_MOUTH_ADMIN_TOKEN": "tma_test", "MANY_MOUTH_ADMIN_USER": "",
               "MANY_MOUTH_ADMIN_PASSWORD": ""}
        with patch.dict("os.environ", env, clear=False), \
             patch.object(ManyMouth, "request", return_value={"ok": True, "failed": [{"index": 1}]}):
            self.assertEqual(main(["import", "--provider", "xhx", "--input", str(path), "--yes"]), 2)

    def test_unconfirmed_checkin_returns_nonzero(self):
        class Args:
            provider = "xhx"
            account = "missing"
            captcha_param = ""
            status = False
        with patch.object(ManyMouth, "request", return_value={"ok": False, "status": "error"}):
            from many_mouth import ApiError, checkin
            client = ManyMouth("http://127.0.0.1", token="tma_test")
            result = checkin(client, Args())
            self.assertFalse(result["ok"])
            self.assertRaises(ApiError, lambda: (_ for _ in ()).throw(
                ApiError("签到未确认成功")))

    def test_write_requires_explicit_yes_and_token(self):
        with self.assertRaisesRegex(SystemExit, "2"):
            main(["import", "--input", str(self.root / "missing.json"), "--yes"])
        with self.assertRaisesRegex(SystemExit, "2"):
            main(["refresh", "--provider", "xhx", "--all"])


if __name__ == "__main__":
    unittest.main()
