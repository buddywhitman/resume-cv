"""A handler that raises must answer 500 and log it: silently dropping the connection shows
the visitor a gateway 502 that no log explains. Also: Playwright's orphaned futures stay
quiet, and Workday requests back off together."""
import io
import os
import sys
import unittest
import unittest.mock as mock

os.environ.setdefault("SKIP_DB_POOL", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dashboard as D
import scraper as S


def handler(raises, status_sent=False):
    h = D.DashboardHandler.__new__(D.DashboardHandler)
    h.command, h.path = "POST", "/api/billing/checkout?email=x"
    h.headers, h.wfile = {}, io.BytesIO()
    sent = []

    def post():
        if status_sent:
            h._status_sent = True
        raise raises

    h._do_POST = post
    h._admit_request = lambda: True
    h._release_pool = lambda: None
    h.send_json = lambda data, status=200, **k: sent.append(status)
    return h, sent


class HandlerCrash(unittest.TestCase):
    def run_post(self, h):
        with mock.patch.object(D._request_slots, "release"), mock.patch.object(D.log, "exception") as ex:
            h.do_POST()
        return ex.call_count

    def test_a_crash_answers_500_and_is_logged(self):
        h, sent = handler(KeyError("boom"))
        self.assertEqual(self.run_post(h), 1)
        self.assertEqual(sent, [500])

    def test_a_crash_after_the_status_line_sends_nothing_more(self):
        h, sent = handler(KeyError("boom"), status_sent=True)
        self.assertEqual(self.run_post(h), 1)
        self.assertEqual(sent, [])
        self.assertTrue(h.close_connection)

    def test_a_client_that_hung_up_is_not_an_error(self):
        h, sent = handler(BrokenPipeError())
        self.assertEqual(self.run_post(h), 0)
        self.assertEqual(sent, [])


class OrphanedPlaywrightFutures(unittest.TestCase):
    def call(self, exc, message="Future exception was never retrieved"):
        loop = mock.MagicMock()
        S.quiet_orphaned_playwright(loop, {"message": message, "exception": exc})
        return loop.default_exception_handler.call_count

    def test_playwright_orphans_are_quiet(self):
        from playwright._impl._errors import TimeoutError as PWTimeout
        self.assertEqual(self.call(PWTimeout("Timeout 30000ms exceeded.")), 0)

    def test_everything_else_is_still_reported(self):
        self.assertEqual(self.call(KeyError("x")), 1)


class WorkdayBacksOffTogether(unittest.TestCase):
    def test_one_429_pauses_every_tenant_briefly(self):
        import asyncio
        S.WORKDAY_PACER.cool_until = 0.0
        S.workday_cool_down(600)
        with mock.patch.object(S.asyncio, "sleep", mock.AsyncMock()) as nap:
            asyncio.run(S.workday_pace())
        waited = nap.await_args[0][0]
        self.assertTrue(0 < waited <= S.WORKDAY_SHARED_COOLDOWN_MAX)
        S.WORKDAY_PACER.cool_until = 0.0


class AdaptivePacing(unittest.TestCase):
    def test_429_widens_gap_success_narrows_and_slots_queue(self):
        import asyncio
        p = S.AdaptivePacer(0.25, start=0.5)
        p.feedback(True)
        self.assertAlmostEqual(p.interval, 0.75)
        for _ in range(500):
            p.feedback(False)
        self.assertEqual(p.interval, 0.25)
        for _ in range(50):
            p.feedback(True)
        self.assertEqual(p.interval, p.ceiling)
        p.interval, p.next_at = 1.0, 0.0
        with mock.patch.object(S.asyncio, "sleep", mock.AsyncMock()) as nap:
            asyncio.run(p.wait()); asyncio.run(p.wait())
        self.assertEqual(nap.await_count, 1)          # first slot free, second queued a gap later
        self.assertTrue(0 < nap.await_args[0][0] <= 1.0)

    def test_paced_send_retries_429_then_returns_the_answer(self):
        import asyncio, httpx
        answers = [httpx.Response(429), httpx.Response(429, headers={"Retry-After": "3"}),
                   httpx.Response(200)]
        p = S.AdaptivePacer(0.01)

        async def send():
            return answers.pop(0)
        with mock.patch.object(S.asyncio, "sleep", mock.AsyncMock()) as nap, \
                mock.patch.object(S.random, "random", return_value=0):
            r = asyncio.run(S.paced_send(p, send))
        self.assertEqual(r.status_code, 200)
        waits = [c[0][0] for c in nap.await_args_list if c[0][0] >= 2]
        self.assertEqual(waits, [2.0, 6.0])           # growing waits beat the smaller Retry-After 3

    def test_paced_send_gives_the_429_back_when_retries_run_out(self):
        import asyncio, httpx
        p = S.AdaptivePacer(0.01)

        async def send():
            return httpx.Response(429)
        with mock.patch.object(S.asyncio, "sleep", mock.AsyncMock()):
            r = asyncio.run(S.paced_send(p, send, retries=1))
        self.assertEqual(r.status_code, 429)


if __name__ == "__main__":
    unittest.main()
