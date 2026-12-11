"""handoff.py: a deploy swaps the worker without the port ever refusing a connection."""
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKER = ROOT / "tests" / "_handoff_worker.py"


def _gen(port):
    import json
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=3) as r:
        return json.loads(r.read())["gen"]


class HandoffTest(unittest.TestCase):
    def test_handoff_never_refuses_and_retires_old_worker(self):
        import handoff
        import socket
        s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
        tmp = tempfile.mkdtemp()
        env = dict(os.environ, HANDOFF_STATUS_FILE=os.path.join(tmp, "st"), HANDOFF_DEMO_TMP=tmp)
        code = ("import sys; sys.path.insert(0, %r); import handoff; "
                "sys.exit(handoff.supervise(%d, %r))" % (str(ROOT), port, str(WORKER)))
        sup = subprocess.Popen([sys.executable, "-c", code], env=env)
        try:
            for _ in range(60):
                try:
                    self.assertEqual(_gen(port), 1); break
                except Exception:
                    time.sleep(0.2)
            else:
                self.fail("first worker never answered")
            sup.send_signal(signal.SIGUSR2)
            failures, seen = 0, set()
            end = time.time() + 20
            while time.time() < end:
                try:
                    seen.add(_gen(port))
                except Exception:
                    failures += 1
                if 2 in seen:
                    break
                time.sleep(0.02)
            self.assertIn(2, seen, "the new worker never took over")
            self.assertEqual(failures, 0, "a request failed during the handoff")
            old = int(Path(tmp, "pid.1").read_text())
            for _ in range(100):  # the old worker drains and exits
                try:
                    os.kill(old, 0)
                except ProcessLookupError:
                    break
                time.sleep(0.1)
            else:
                self.fail("the old worker was not retired")
        finally:
            sup.send_signal(signal.SIGTERM)
            sup.wait(30)

    def test_enabled_follows_override(self):
        import handoff
        for v, want in (("1", True), ("0", False), ("true", True)):
            os.environ["DASHBOARD_HANDOFF"] = v
            self.assertEqual(handoff.enabled(), want)
        del os.environ["DASHBOARD_HANDOFF"]


if __name__ == "__main__":
    unittest.main()
