"""Stand-in worker for test_handoff: serves its generation on the inherited socket."""
import json, os, signal, socket, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import handoff

hw = handoff.worker_env()
open(os.path.join(os.environ['HANDOFF_DEMO_TMP'], 'pid.%d' % hw['gen']), 'w').write(str(os.getpid()))


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"gen": hw["gen"]}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), H, bind_and_activate=False)
srv.socket.close()
srv.socket = handoff.adopt_socket(hw["fd"])
signal.signal(signal.SIGTERM, lambda *_: threading.Thread(
    target=lambda: (srv.shutdown(), os._exit(0)), daemon=True).start())
if hw["ready_file"]:
    time.sleep(1.0)  # "warming"
    open(hw["ready_file"], "w").write("1")
srv.serve_forever()
