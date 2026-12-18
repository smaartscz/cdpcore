"""Tests for update release repository configuration and /system/update/check."""
from pathlib import Path
import unittest
from unittest import mock

import httpx


class UpdateRepoTests(unittest.TestCase):
    def test_default_release_repo_and_url(self):
        import main
        self.assertEqual(main._DEFAULT_RELEASE_REPO, "smaartscz/cdpcore")
        with mock.patch.dict("os.environ", {}, clear=False):
            import os
            os.environ.pop("CDPCORE_RELEASE_REPO", None)
            self.assertEqual(main._release_repo_from_env(), "smaartscz/cdpcore")
        self.assertEqual(
            main._LATEST_RELEASE_URL,
            "https://api.github.com/repos/smaartscz/cdpcore/releases/latest",
        )

    def test_latest_release_404_is_reachable_with_no_release(self):
        import main
        req = httpx.Request("GET", main._LATEST_RELEASE_URL)
        resp_404 = httpx.Response(404, request=req)
        with mock.patch.object(httpx.Client, "get", return_value=resp_404):
            result = main._latest_release()
        self.assertTrue(result["reachable"])
        self.assertIsNone(result["latest"])
        self.assertFalse(result["update_available"])
        self.assertEqual(result["repo"], "smaartscz/cdpcore")

    def test_latest_release_200_reports_update_and_repo(self):
        import main
        req = httpx.Request("GET", main._LATEST_RELEASE_URL)
        resp_200 = httpx.Response(
            200,
            json={
                "tag_name": "v9.9.9",
                "html_url": "https://github.com/smaartscz/cdpcore/releases/tag/v9.9.9",
                "published_at": "2026-12-18T00:00:00Z",
            },
            request=req,
        )
        with mock.patch.object(httpx.Client, "get", return_value=resp_200):
            result = main._latest_release()
        self.assertTrue(result["reachable"])
        self.assertEqual(result["latest"], "v9.9.9")
        self.assertTrue(result["update_available"])
        self.assertEqual(result["repo"], "smaartscz/cdpcore")

    def test_api_system_update_check_returns_repo(self):
        import os
        import tempfile
        from fastapi.testclient import TestClient
        import auth
        import main
        payload = {
            "current": main.__version__,
            "latest": None,
            "update_available": False,
            "notes_url": None,
            "published_at": None,
            "reachable": True,
            "repo": "smaartscz/cdpcore",
        }
        with tempfile.TemporaryDirectory() as tmpdir, \
             mock.patch.dict(os.environ, {"CDPCORE_CONFIG_DIR": tmpdir}), \
             mock.patch.object(main, "_latest_release", return_value=payload):
            auth.set_mode("pin")
            token, _ = auth.issue_token()
            client = TestClient(main.app)
            self.addCleanup(client.close)
            client.cookies.set(auth.COOKIE_NAME, token)
            resp = client.get("/system/update/check")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["repo"], "smaartscz/cdpcore")

    def test_updater_script_uses_fork_and_lf_endings(self):
        repo_root = Path(__file__).resolve().parent.parent
        script = repo_root / "system" / "cdpcore-update"
        raw = script.read_bytes()
        self.assertNotIn(b"\r", raw, "system/cdpcore-update must use LF line endings")
        text = raw.decode("utf-8")
        self.assertIn('DEFAULT_RELEASE_REPO="smaartscz/cdpcore"', text)
        self.assertIn('cdpcore-extension', text)
        self.assertIn('printf \'%s\\n\' "${TAG#v}" > "$INSTALL_DIR/backend/VERSION"', text)
        install_raw = (repo_root / "install.sh").read_bytes()
        self.assertNotIn(b"\r", install_raw, "install.sh must use LF line endings")


if __name__ == "__main__":
    unittest.main()
