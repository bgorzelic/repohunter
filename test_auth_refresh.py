import io
import json
import unittest
from unittest.mock import patch

import repohunter_mcp as mcp


class AuthRefresh(unittest.TestCase):
    def test_process_started_before_login_recovers_existing_cli_auth(self):
        response = io.BytesIO(json.dumps({"ok": True}).encode())
        with patch.object(mcp, "GHTOK", ""), patch.object(mcp, "_token", return_value="test-only-token"), patch.object(mcp.urllib.request, "urlopen", return_value=response) as fetch:
            self.assertEqual(mcp.gh("/rate_limit"), {"ok": True})
            self.assertEqual(fetch.call_args.args[0].get_header("Authorization"), "Bearer test-only-token")

    def test_raw_read_uses_newly_available_auth_too(self):
        with patch.object(mcp, "GHTOK", ""), patch.object(mcp, "_token", return_value="test-only-token"), patch.object(mcp.urllib.request, "urlopen", return_value=io.BytesIO(b"readme")) as fetch:
            self.assertEqual(mcp.gh_text("/repos/example/project/readme"), "readme")
            self.assertEqual(fetch.call_args.args[0].get_header("Authorization"), "Bearer test-only-token")
