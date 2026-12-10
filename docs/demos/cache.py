"""Record-once, replay-instantly cache for the workspace's own API calls.

warm  : every /api and /v1 call goes to production; busy or failed answers are retried until they are good, then stored.
replay: the same calls are answered from the store, in the order they were first made, so a recording never shows a
        loading card, a Retry button or a failure. The data on screen is exactly what production returned.
"""
import base64
import json
import pathlib
import re
import time

API = re.compile(r"https://jobs\.guaqai\.me/(api|v1)/")
BAD = re.compile(rb"Many analyses are running|Retry in a few seconds|warming up|still building|Request failed", re.I)
SKIP_HEADERS = {"content-encoding", "content-length", "transfer-encoding", "connection"}


class ApiCache:
    def __init__(self, path, warm):
        self.path, self.warm = pathlib.Path(path), warm
        self.d = {} if warm else json.loads(self.path.read_text())
        self.bad = []

    @staticmethod
    def key(req):
        return f"{req.method} {req.url} {req.post_data or ''}"[:1500]

    def attach(self, ctx):
        ctx.route(API, self.handle)

    def handle(self, route):
        req = route.request
        k = self.key(req)
        if self.warm:
            resp = None
            for i in range(14):
                try:
                    resp = route.fetch(timeout=120000)
                except Exception:
                    time.sleep(4)
                    continue
                body = resp.body()
                if resp.status < 400 and not BAD.search(body[:600]):
                    break
                time.sleep(3 + 2 * i)
            if resp is None:
                return route.continue_()
            body = resp.body()
            if resp.status >= 400 or BAD.search(body[:600]):
                self.bad.append((req.method, req.url[:120], resp.status))
            self.d.setdefault(k, []).append(dict(
                status=resp.status, headers={h: v for h, v in resp.headers.items() if h.lower() not in SKIP_HEADERS},
                body=base64.b64encode(body).decode()))
            return route.fulfill(response=resp, body=body)
        lst = self.d.get(k)
        if not lst:
            return route.continue_()
        e = lst.pop(0) if len(lst) > 1 else lst[0]
        route.fulfill(status=e["status"], headers=e["headers"], body=base64.b64decode(e["body"]))

    def save(self):
        self.path.write_text(json.dumps(self.d))
        print(f"  cached {sum(len(v) for v in self.d.values())} responses, {len(self.bad)} still bad: {self.bad[:5]}")
