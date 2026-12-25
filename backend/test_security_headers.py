"""Tests for CSP frame-ancestors and X-Frame-Options security headers."""
import unittest
from unittest import mock

from fastapi.testclient import TestClient


class SecurityHeadersTests(unittest.TestCase):
    def _get_headers(self, frame_ancestors: str):
        import main

        csp = main._build_csp(frame_ancestors)
        with mock.patch.object(main, "_FRAME_ANCESTORS", frame_ancestors), \
             mock.patch.object(main, "_CSP", csp):
            client = TestClient(main.app)
            self.addCleanup(client.close)
            resp = client.get("/status")
        self.assertEqual(resp.status_code, 200)
        return resp.headers

    def test_default_env_is_none(self):
        import os
        import main

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CDPCORE_FRAME_ANCESTORS", None)
            self.assertEqual(main._frame_ancestors_from_env(), "'none'")

        headers = self._get_headers("'none'")
        self.assertEqual(headers.get("x-frame-options"), "DENY")
        self.assertIn("frame-ancestors 'none';", headers.get("content-security-policy", ""))

    def test_self_sets_sameorigin_and_csp(self):
        import os
        import main

        with mock.patch.dict(os.environ, {"CDPCORE_FRAME_ANCESTORS": "'self'"}, clear=False):
            self.assertEqual(main._frame_ancestors_from_env(), "'self'")

        headers = self._get_headers("'self'")
        self.assertEqual(headers.get("x-frame-options"), "SAMEORIGIN")
        self.assertIn("frame-ancestors 'self';", headers.get("content-security-policy", ""))

    def test_custom_origins_omit_x_frame_options(self):
        import os
        import main

        origins = "'self' http://asta.local http://192.168.2.10"
        with mock.patch.dict(os.environ, {"CDPCORE_FRAME_ANCESTORS": origins}, clear=False):
            self.assertEqual(main._frame_ancestors_from_env(), origins)

        headers = self._get_headers(origins)
        self.assertNotIn("x-frame-options", headers)
        self.assertIn(f"frame-ancestors {origins};", headers.get("content-security-policy", ""))

    def test_invalid_values_fall_back_to_none(self):
        import os
        import main

        for bad in (
            "'self'; script-src *",
            "'self'\r\nX-Injected: 1",
            "'self'\nX-Injected: 1",
            "   ",
        ):
            with self.subTest(bad=bad), \
                 mock.patch.dict(os.environ, {"CDPCORE_FRAME_ANCESTORS": bad}, clear=False):
                self.assertEqual(main._frame_ancestors_from_env(), "'none'")


if __name__ == "__main__":
    unittest.main()
