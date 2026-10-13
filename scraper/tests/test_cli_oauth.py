import json
import os
import tempfile
import threading
import unittest
import urllib.parse
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from unittest.mock import patch

from guaq_client import Guaq, load_credentials, save_credentials, run_oauth_flow


class TestCliOAuthFlow(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.creds_file = Path(self.tmp_dir.name) / ".employed" / "credentials.json"
        self.creds_file.parent.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_save_and_load_credentials(self):
        with patch("guaq_client.get_credentials_path", return_value=self.creds_file), \
             patch("pathlib.Path.home", return_value=Path(self.tmp_dir.name)):
            save_credentials({"access_token": "guaq_oauth_test123", "base": "https://test.guaqai.me"})
            data = load_credentials()
            self.assertEqual(data.get("access_token"), "guaq_oauth_test123")

            # Client should pick it up automatically
            with patch.dict(os.environ, {}, clear=True):
                client = Guaq()
                self.assertEqual(client.api_key, "guaq_oauth_test123")
                self.assertEqual(client.base, "https://test.guaqai.me")

    def test_run_oauth_flow_mock_server(self):
        # Create a mock remote server simulating jobs.guaqai.me /oauth/token
        class MockOAuthBackend(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                if self.path == "/oauth/token":
                    length = int(self.headers.get("Content-Length", 0))
                    body = self.rfile.read(length).decode("utf-8")
                    params = urllib.parse.parse_qs(body)
                    code = params.get("code", [""])[0]
                    if code == "test_auth_code":
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json")
                        self.end_headers()
                        self.wfile.write(json.dumps({
                            "access_token": "guaq_oauth_flow_token_xyz",
                            "token_type": "Bearer",
                            "expires_in": 2592000
                        }).encode("utf-8"))
                        return
                self.send_response(400)
                self.end_headers()

        mock_server = HTTPServer(("127.0.0.1", 0), MockOAuthBackend)
        mock_port = mock_server.server_port
        backend_thread = threading.Thread(target=mock_server.handle_request, daemon=True)
        backend_thread.start()

        base_url = f"http://127.0.0.1:{mock_port}"

        # We will mock webbrowser.open to simulate the browser callback
        def mock_open(url):
            parsed = urllib.parse.urlparse(url)
            qs = urllib.parse.parse_qs(parsed.query)
            state = qs.get("state", [""])[0]
            redirect_uri = qs.get("redirect_uri", [""])[0]
            cb_url = f"{redirect_uri}?code=test_auth_code&state={state}"
            def do_cb():
                import time, urllib.request
                time.sleep(0.05)
                try:
                    urllib.request.urlopen(cb_url, timeout=5)
                except Exception:
                    pass
            threading.Thread(target=do_cb, daemon=True).start()

        with patch("guaq_client.get_credentials_path", return_value=self.creds_file), \
             patch("pathlib.Path.home", return_value=Path(self.tmp_dir.name)), \
             patch("webbrowser.open", side_effect=mock_open):
            ok = run_oauth_flow(base_url=base_url)
            self.assertTrue(ok)
            creds = load_credentials()
            self.assertEqual(creds.get("access_token"), "guaq_oauth_flow_token_xyz")

        mock_server.server_close()


if __name__ == "__main__":
    unittest.main()
