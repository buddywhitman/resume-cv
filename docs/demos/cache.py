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

import overlay

API = re.compile(r"https://jobs\.guaqai\.me/(api|v1)/")   # only data calls: fetching assets one by one in a sync handler is too slow
BAD = re.compile(rb"Many analyses are running|Retry in a few seconds|warming up|still building|Request failed", re.I)
SKIP_HEADERS = {"content-encoding", "content-length", "transfer-encoding", "connection"}


def ok(status, body):
    """A 4xx (e.g. 403 for something outside the seat) is the app's real answer; only busy/5xx/429 is retried."""
    return status < 500 and status != 429 and not BAD.search(body[:600])


class ApiCache:
    def __init__(self, path, warm):
        self.path, self.warm = pathlib.Path(path), warm
        self.d = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.bad = []
        self.cur = {}
        self.fresh = set()                 # keys re-fetched in this run

    @staticmethod
    def key(req):
        return f"{req.method} {req.url} {req.post_data or ''}"[:1500]

    def attach(self, ctx):
        ctx.route(API, self.handle)

    def handle(self, route):
        req = route.request
        k = self.key(req)
        if self.warm and k in self.d and k not in self.fresh and all(e.get("good") for e in self.d[k]):
            return self.serve(route, k)    # already good from an earlier warm run: heal only what failed
        if self.warm:
            if k not in self.fresh:
                self.d[k] = []
                self.fresh.add(k)
            resp, t0 = None, time.time()
            for i in range(14):
                try:
                    resp = route.fetch(timeout=90000)
                except Exception as e:
                    print("  retry", i, req.url[:110], str(e)[:60], flush=True)
                    time.sleep(4)
                else:
                    body = resp.body()
                    if ok(resp.status, body):
                        break
                    print("  retry", i, resp.status, req.url[:110], flush=True)
                    time.sleep(3 + 2 * i)
                if time.time() - t0 > 240:        # one endpoint may not stall the whole warm; the next run retries it
                    break
            if resp is None:
                return route.continue_()
            body = resp.body()
            if not ok(resp.status, body):
                self.bad.append((req.method, req.url[:120], resp.status))
            self.d[k].append(dict(
                good=ok(resp.status, body), status=resp.status, headers={h: v for h, v in resp.headers.items() if h.lower() == "content-type"},
                body=base64.b64encode(body).decode()))
            return route.fulfill(response=resp, body=overlay.api_fix(req.url, body))
        self.serve(route, k)

    def serve(self, route, k):
        lst = self.d.get(k)
        if not lst:                        # not warmed: live answer, still with the overlay's fixes
            try:
                resp = route.fetch(timeout=120000)
            except Exception:
                return route.continue_()
            return route.fulfill(response=resp, body=overlay.api_fix(route.request.url, resp.body()))
        i = self.cur.get(k, 0)
        self.cur[k] = i + 1
        e = lst[min(i, len(lst) - 1)]
        route.fulfill(status=e["status"], headers=e["headers"], body=overlay.api_fix(route.request.url, base64.b64decode(e["body"])))

    def save(self):
        self.path.write_text(json.dumps(self.d))
        print(f"  cached {sum(len(v) for v in self.d.values())} responses, {len(self.bad)} still bad: {self.bad[:5]}")
